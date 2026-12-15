"""Mail: Addanapp's business email, inside the consultant console (#admin/mail, added 2026-12-15).

Incoming: every email to anything@addanapp.com (MX record -> Anvil's mail server mx.anvilapp.net) or to
anything@<app>.anvil.app reaches `incoming()` (Anvil's Email service). It is kept in the table `mail` (folder inbox),
its attachments in `mail_files`, and replies are threaded by Message-ID / In-Reply-To / References. Consultants get a
short "New email from ..." notice (at most one every 10 minutes, never for mail that looks automatic).
Outgoing: `mail_send` sends from the address in Mail settings (default hello@addanapp.com, through Anvil's Email
service: 100,000 emails a month on the Business plan) with the signature, attachments and proper reply headers, and
keeps a copy in Sent. If Anvil doesn't accept addanapp.com as a sending domain it sends from its own address instead
(replies still come back here).
Only consultants (users.is_admin) can call anything here. Mail is shown as plain text: HTML from strangers is never
put on the page.
"""
import html as _html
import re
import secrets
from datetime import timedelta

import anvil.email
import anvil.server
import anvil.tables as tables
from anvil.tables import app_tables

from .common import require_admin, rid, by_id, now, admins, send_email, user_lang, Tr

FOLDERS = ['inbox', 'sent', 'archive', 'spam', 'trash']
DEFAULTS = {'from_address': 'hello@addanapp.com', 'from_name': 'Addanapp', 'signature': '', 'notify': True}
MAX_TEXT = 200000
MAX_FILES = 20
MAX_FILE_BYTES = 20 * 1024 * 1024
EMAIL_RE = re.compile(r"^[^@\s,;<>\"]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")


# ---------------------------------------------------------------- settings

def settings():
  row = app_tables.settings.get(key='mail')
  out = dict(DEFAULTS)
  if row is not None and isinstance(row['value'], dict):
    out.update({k: v for k, v in row['value'].items() if k in DEFAULTS})
  return out


def _save_settings(values):
  row = app_tables.settings.get(key='mail')
  if row is None:
    app_tables.settings.add_row(key='mail', value=values)
  else:
    row['value'] = values


# ---------------------------------------------------------------- helpers

def html_to_text(h):
  """Readable text from an HTML email (no tags ever reach the page)."""
  h = re.sub(r'(?is)<(script|style|head)[^>]*>.*?</\1>', ' ', h or '')
  h = re.sub(r'(?i)<br\s*/?>', '\n', h)
  h = re.sub(r'(?i)</(p|div|tr|h[1-6]|li|blockquote)>', '\n', h)
  h = re.sub(r'(?i)<li[^>]*>', '• ', h)
  h = re.sub(r'(?s)<[^>]+>', '', h)
  h = _html.unescape(h).replace('\xa0', ' ')
  h = re.sub(r'[ \t]+', ' ', h)
  h = re.sub(r' *\n *', '\n', h)
  h = re.sub(r'\n\s*\n\s*\n+', '\n\n', h)
  return h.strip()


def parse_addresses(raw):
  """'a@x.com, Bob <b@y.org>' -> (unique bare addresses, bad bits)."""
  good, wrong = [], []
  for part in re.split(r'[,;\n]+', str(raw or '')):
    part = part.strip()
    if not part:
      continue
    m = re.search(r'<([^>]+)>', part)
    addr = (m.group(1) if m else part).strip()
    if EMAIL_RE.match(addr):
      if addr.lower() not in [g.lower() for g in good]:
        good.append(addr)
    else:
      wrong.append(part[:80])
  return good, wrong


def _ids(header):
  return re.findall(r'<[^<>\s]+>', header or '')


def _who(address):
  """'client' / 'lead' / '' for an address: helps spot business mail."""
  a = (address or '').strip().lower()
  if not a:
    return ''
  if app_tables.users.get(email=a) is not None:
    return 'client'
  if len(app_tables.leads.search(email=a)) or len(app_tables.leads.search(email=address)):
    return 'lead'
  return ''


def _snippet(text):
  return re.sub(r'\s+', ' ', text or '')[:140]


def _files(row):
  return list(app_tables.mail_files.search(mail=row))


def item(row):
  """One message for the list."""
  return {'id': rid(row), 'folder': row['folder'], 'from_addr': row['from_addr'] or '', 'from_name': row['from_name'] or '',
          'to': row['to_addrs'] or '', 'subject': row['subject'] or '', 'snippet': _snippet(row['text']),
          'when': row['when'], 'unread': bool(row['unread']),
          'files': len(_files(row)), 'outgoing': row['folder'] == 'sent' or bool(row['outgoing']),
          'who': row['who'] or '', 'verified': row['verified'] is not False, 'thread': row['thread']}


def full(row):
  d = item(row)
  d.update(text=row['text'] or '', cc=row['cc_addrs'] or '', to_address=row['to_address'] or '',
           attachments=[{'id': rid(f), 'name': f['name'] or 'file', 'size': f['size'] or 0,
                         'type': f['content_type'] or ''} for f in _files(row)])
  return d


# ---------------------------------------------------------------- incoming

def _automatic(msg):
  auto = (msg.get_header('Auto-Submitted') or 'no').lower()
  prec = (msg.get_header('Precedence') or '').lower()
  return auto != 'no' or prec in ('bulk', 'junk', 'list') or bool(msg.get_header('List-Unsubscribe'))


def store_incoming(msg):
  """Keep one incoming Message. Returns the new row."""
  sender = msg.addressees.from_address if msg.addressees else None
  from_addr = (sender.address if sender else '') or (msg.envelope.from_address or '')
  from_name = (sender.name if sender else '') or ''
  text = msg.text or html_to_text(msg.html or '')
  mid = msg.get_header('Message-ID') or ''
  refs = _ids(msg.get_header('In-Reply-To')) + _ids(msg.get_header('References'))
  thread = None
  for ref in refs:
    hit = app_tables.mail.get(message_id=ref)
    if hit is not None:
      thread = hit['thread']
      break
  dkim_ok = bool(msg.dkim and msg.dkim.valid_from_sender)
  row = app_tables.mail.add_row(
    folder='inbox', thread=thread or ('t-' + secrets.token_hex(8)), message_id=mid, references=' '.join(refs)[:4000],
    from_addr=from_addr[:200], from_name=from_name[:200],
    to_addrs=', '.join(a.address for a in (msg.addressees.to_addresses if msg.addressees else []))[:2000],
    cc_addrs=', '.join(a.address for a in (msg.addressees.cc_addresses if msg.addressees else []))[:2000],
    to_address=(msg.envelope.recipient or '')[:200], subject=(msg.subject or '(no subject)')[:500],
    text=text[:MAX_TEXT], when=now(), unread=True, outgoing=False, verified=dkim_ok, who=_who(from_addr))
  total = 0
  for m in (msg.attachments or [])[:MAX_FILES]:
    size = m.length or 0
    total += size
    if total > 4 * MAX_FILE_BYTES:
      break
    app_tables.mail_files.add_row(mail=row, name=(m.name or 'file')[:200], size=size, content_type=m.content_type or '', file=m)
  return row, _automatic(msg)


def _notify(row):
  st = settings()
  if not st['notify']:
    return
  last = app_tables.settings.get(key='mail_notified')
  t = now()
  if last is not None and last['value'] and isinstance(last['value'], dict):
    try:
      from datetime import datetime
      if t - datetime.fromisoformat(last['value']['at']) < timedelta(minutes=10):
        return
    except (KeyError, ValueError, TypeError):
      pass
  own = (st['from_address'] or '').lower()
  for a in admins():
    if a['email_notifications'] is False or (a['email'] or '').lower() in (own, (row['from_addr'] or '').lower()):
      continue
    tr = Tr(user_lang(a))
    who = row['from_name'] or row['from_addr']
    send_email(a['email'], tr('New email from {who}', who=who), tr('New email from {who}', who=who),
               [_html.escape(row['subject'] or ''), _html.escape(_snippet(row['text']))], tr('Open mail'), 'admin/mail', tr)
  if last is None:
    app_tables.settings.add_row(key='mail_notified', value={'at': t.isoformat()})
  else:
    last['value'] = {'at': t.isoformat()}


@anvil.email.handle_message
def incoming(msg):
  row, automatic = store_incoming(msg)
  if not automatic:
    try:
      _notify(row)
    except Exception as e:  # the mail is kept either way; a failed notice is only logged
      print("mail notice failed: %r" % (e,))


# ---------------------------------------------------------------- console API

def _row(mail_id):
  r = by_id(app_tables.mail, mail_id)
  if r is None:
    raise Exception("That email isn't there any more.")
  return r


def _ready():
  """A clear message instead of a crash while the new tables don't exist yet."""
  try:
    app_tables.mail, app_tables.mail_files, app_tables.settings
  except AttributeError:
    raise Exception("Mail needs one step in the Anvil editor first: accept the Schema Mismatch (tables mail, "
                    "mail_files and settings).")


@anvil.server.callable
def mail_list(folder='inbox', query=''):
  require_admin()
  _ready()
  if folder not in FOLDERS:
    folder = 'inbox'
  q = str(query or '').strip().lower()[:100]
  rows = app_tables.mail.search(tables.order_by('when', ascending=False), folder=folder)
  out = []
  for r in rows:
    if q and q not in ' '.join([r['from_addr'] or '', r['from_name'] or '', r['to_addrs'] or '', r['subject'] or '',
                                r['text'] or '']).lower():
      continue
    out.append(item(r))
    if len(out) >= 300:
      break
  unread = len(app_tables.mail.search(folder='inbox', unread=True))
  return {'items': out, 'unread': unread, 'settings': settings()}


@anvil.server.callable
def mail_unread():
  require_admin()
  return len(app_tables.mail.search(folder='inbox', unread=True))


@anvil.server.callable
def mail_thread(mail_id):
  """The conversation an email belongs to (oldest first, trash left out unless it is the one opened). Marks it read."""
  require_admin()
  r = _row(mail_id)
  rows = [x for x in app_tables.mail.search(tables.order_by('when'), thread=r['thread']) if x['folder'] != 'trash' or x == r]
  for x in rows:
    if x['unread']:
      x['unread'] = False
  return {'messages': [full(x) for x in rows], 'opened': rid(r)}


@anvil.server.callable
def mail_file(file_id):
  require_admin()
  f = by_id(app_tables.mail_files, file_id)
  if f is None:
    raise Exception("That attachment isn't there any more.")
  return f['file']


@anvil.server.callable
def mail_move(mail_ids, folder):
  """Move emails (inbox, archive, spam, trash). Moving out of the trash to 'gone' deletes them for good."""
  require_admin()
  if folder not in FOLDERS + ['gone'] or folder == 'sent':
    raise Exception("Unknown folder.")
  n = 0
  for mid in list(mail_ids or [])[:500]:
    r = by_id(app_tables.mail, mid)
    if r is None:
      continue
    if folder == 'gone':
      if r['folder'] != 'trash':
        raise Exception("Only emails in the trash can be deleted for good.")
      for f in _files(r):
        f.delete()
      r.delete()
    else:
      r.update(folder=folder if not (r['outgoing'] and folder == 'inbox') else 'sent', unread=False if folder != 'inbox' else r['unread'])
    n += 1
  return n


@anvil.server.callable
def mail_mark(mail_ids, unread):
  require_admin()
  for mid in list(mail_ids or [])[:500]:
    r = by_id(app_tables.mail, mid)
    if r is not None:
      r['unread'] = bool(unread)
  return True


@anvil.server.callable
def mail_settings(values=None):
  """Read, or save, the sending address, name, signature and the new-mail notice."""
  require_admin()
  if values is None:
    return settings()
  st = settings()
  addr = str(values.get('from_address') or '').strip()
  if not EMAIL_RE.match(addr):
    raise Exception("The From address must be a full email address, like hello@addanapp.com.")
  st.update(from_address=addr[:200], from_name=str(values.get('from_name') or '').strip()[:80] or 'Addanapp',
            signature=str(values.get('signature') or '').strip()[:2000], notify=bool(values.get('notify')))
  _save_settings(st)
  return st


def _body_html(text):
  paras = _html.escape(text).replace('\n', '<br>')
  return ('<div style="font-family:Inter,Segoe UI,Arial,sans-serif;font-size:15px;line-height:1.6;color:#0B1220">'
          '%s</div>' % paras)


def send_mail(to, cc, subject, body, files=None, reply_row=None):
  """Send one email from the console's address and keep the copy in Sent. Returns the stored row."""
  st = settings()
  text = body.rstrip()
  if st['signature']:
    text += '\n\n' + st['signature']
  kw: dict = {'to': to, 'from_address': st['from_address'], 'from_name': st['from_name'], 'subject': subject,
              'text': text, 'html': _body_html(text)}
  if cc:
    kw['cc'] = cc
  if files:
    kw['attachments'] = files
  thread, refs = None, []
  if reply_row is not None:
    thread = reply_row['thread']
    refs = (reply_row['references'] or '').split() + ([reply_row['message_id']] if reply_row['message_id'] else [])
    if reply_row['message_id']:
      kw['in_reply_to'] = reply_row['message_id']
      kw['references'] = ' '.join(refs[-20:])
  report = anvil.email.send(**kw)  # a failure raises: the console shows it and nothing is stored as sent
  mid = getattr(report, 'message_id', None) or ''
  if mid and not mid.startswith('<'):
    mid = '<%s>' % mid
  row = app_tables.mail.add_row(
    folder='sent', thread=thread or ('t-' + secrets.token_hex(8)), message_id=mid, references=' '.join(refs)[:4000],
    from_addr=st['from_address'], from_name=st['from_name'], to_addrs=', '.join(to), cc_addrs=', '.join(cc or []),
    to_address='', subject=subject, text=text[:MAX_TEXT], when=now(), unread=False, outgoing=True, verified=True,
    who=_who(to[0]) if to else '')
  for m in files or []:
    app_tables.mail_files.add_row(mail=row, name=(m.name or 'file')[:200], size=m.length or 0,
                                  content_type=m.content_type or '', file=m)
  if reply_row is not None and reply_row['folder'] == 'inbox':
    reply_row['unread'] = False
  return row


@anvil.server.callable
def mail_send(data, files=None):
  """data: {to, cc, subject, body, reply_to_id, forward_id}. files: Media list (forward_id adds the original's files).
  Returns the sent email."""
  require_admin()
  _ready()
  data = dict(data or {})
  to, bad_to = parse_addresses(data.get('to'))
  cc, bad_cc = parse_addresses(data.get('cc'))
  if bad_to or bad_cc:
    raise Exception("This doesn't look like an email address: %s" % (bad_to + bad_cc)[0])
  if not to:
    raise Exception("Add at least one address in To.")
  if len(to) + len(cc) > 50:
    raise Exception("Up to 50 people per email.")
  subject = re.sub(r'\s+', ' ', str(data.get('subject') or '')).strip()[:300]
  body = str(data.get('body') or '').replace('\r\n', '\n')[:MAX_TEXT]
  if not subject:
    raise Exception("Add a subject.")
  if not body.strip():
    raise Exception("Write a message first.")
  files = list(files or [])
  if data.get('forward_id'):
    files += [f['file'] for f in _files(_row(data['forward_id'])) if f['file'] is not None]
  if len(files) > MAX_FILES or sum((f.length or 0) for f in files) > MAX_FILE_BYTES:
    raise Exception("Attachments can be up to 20 MB in all.")
  reply_row = _row(data['reply_to_id']) if data.get('reply_to_id') else None
  return item(send_mail(to, cc, subject, body, files, reply_row))
