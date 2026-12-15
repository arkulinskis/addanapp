"""Client workspace API: profile, requests, comments, approvals."""
import datetime

import anvil.server
import anvil.users
import anvil.tables as tables
from anvil.tables import app_tables

from . import apps_core, serial, quotes, signoff
from .common import (current_user, rid, by_id, clean, now, next_ref, add_note, touch, notify_admins,
                     KINDS, PRIORITIES, OPEN_STATUSES, KIND_LABEL, PRIORITY_LABEL)
from .i18n_server import set_user_lang
from .api_public import is_quiet_guide_lead


# ---------------------------------------------------------------- profile

@anvil.server.callable
def get_me(lang=None):
  u = current_user()
  touch(u)
  if lang:
    set_user_lang(u, lang)  # notification emails go out in this language
  d = serial.me(u)
  d['apps'] = apps_core.has_portfolio(u)  # an app portfolio (#apps) to show in the menu
  return d


@anvil.server.callable
def update_me(changes):
  u = current_user()
  ch = {}
  if 'name' in changes:
    name = clean(changes.get('name'), 80)
    if len(name) < 2:
      raise Exception("Please enter your name.")
    ch['name'] = name
  if 'company' in changes:
    ch['company'] = clean(changes.get('company'), 120)
  if 'phone' in changes:
    ch['phone'] = clean(changes.get('phone'), 40)
  if 'email_notifications' in changes:
    ch['email_notifications'] = bool(changes.get('email_notifications'))
  if ch:
    u.update(**ch)
  return serial.me(u)


def _mail_unread():
  try:
    mail = app_tables.mail
  except AttributeError:  # before the Schema Mismatch for Mail is accepted: no badge yet
    return 0
  return len(mail.search(folder='inbox', unread=True))


@anvil.server.callable
def poll_counts():
  u = current_user(required=False)
  if u is None:
    return {}
  touch(u)
  if u['is_admin']:
    return {'unread': len(app_tables.requests.search(admin_unread=True)),
            'leads': len([l for l in app_tables.leads.search(status='new') if not is_quiet_guide_lead(l)]),
            'mail': _mail_unread()}
  mine = list(app_tables.requests.search(client=u))
  pending = quotes.pending_map(mine)  # a change order waiting for their OK counts as "needs you" too
  unread = {rid(r) for r in mine if r['client_unread']} | set(pending.keys())
  return {'unread': len(unread), 'changes': len(pending)}


# ---------------------------------------------------------------- requests

def _load(request_id, u):
  r = by_id(app_tables.requests, request_id)
  if r is None:
    raise Exception("That request doesn't exist (or was removed).")
  if not u['is_admin'] and r['client'] != u:
    raise Exception("That request belongs to another workspace.")
  return r


def payload(r, u):
  admin = bool(u['is_admin'])
  notes = app_tables.notes.search(tables.order_by('created', ascending=True), request=r)
  out = [serial.note(n, u) for n in notes if admin or not n['internal']]
  orders = [quotes.order(c) for c in quotes.orders_of(r)]
  approval = quotes.approval_note(r) if r['quote_amount'] is not None else None
  so = signoff.row_of(r)
  return {'request': serial.request(r, admin), 'notes': out, 'is_admin': admin,
          'locked': approval is not None, 'approved_at': approval['created'] if approval is not None else None,
          'change_orders': orders, 'pending_change': next((c for c in orders if c['status'] == 'pending'), None),
          'signoff': serial.signoff(so), 'needs_signoff': signoff.needs(r), 'signoff_ready': signoff.ready(r, so)}


@anvil.server.callable
def my_requests():
  u = current_user()
  rows = app_tables.requests.search(tables.order_by('last_activity', ascending=False), client=u)
  rows = list(rows)
  reqs = [serial.request(r, False) for r in rows]
  pending = quotes.pending_map(rows)
  for d in reqs:
    d['pending_change'] = pending.get(d['id'])
  stats = {
    'open': len([r for r in reqs if r['status'] in OPEN_STATUSES]),
    'action': len([r for r in reqs if r['status'] in ('quoted', 'review') or r['pending_change']]),
    'in_progress': len([r for r in reqs if r['status'] == 'in_progress']),
    'delivered': len([r for r in reqs if r['status'] == 'delivered']),
    'total': len(reqs),
  }
  return {'requests': reqs, 'stats': stats, 'budget': quotes.budget(rows)}


def _validate_request(data):
  title = clean(data.get('title'), 140)
  desc = clean(data.get('description'), 8000)
  if len(title) < 4:
    raise Exception("Give your request a short title (4+ characters).")
  if len(desc) < 10:
    raise Exception("Describe what you need in a sentence or two.")
  kind = data.get('kind') if data.get('kind') in KINDS else 'feature'
  priority = data.get('priority') if data.get('priority') in PRIORITIES else 'normal'
  desired = data.get('desired_date')
  if desired is not None and not isinstance(desired, datetime.date):
    desired = None
  return {
    'title': title, 'description': desc, 'kind': kind, 'priority': priority, 'desired_date': desired,
    'acceptance': clean(data.get('acceptance'), 6000), 'project': clean(data.get('project'), 120),
    'budget': clean(data.get('budget'), 60),
  }


def create_request_row(client, data, created_by):
  fields = _validate_request(data)
  t = now()
  r = app_tables.requests.add_row(
    ref=next_ref(), client=client, status='new', progress=0, created=t, updated=t, last_activity=t,
    admin_unread=not created_by['is_admin'], client_unread=bool(created_by['is_admin']), **fields)
  who = client['name'] if created_by == client else f"{created_by['name']} for {client['name']}"
  add_note(r, created_by, 'status', f"Request submitted by {who}", status_to='new')
  return r


@anvil.server.callable
def create_request(data):
  u = current_user()
  r = create_request_row(u, data, u)
  notify_admins(lambda tr: (
    tr("New request {ref}: {title}", ref=r['ref'], title=r['title']), tr("New request from {name}", name=u['name']),
    [f"<b>{r['title']}</b>",
     (u['company'] or u['email']) + ' · ' + tr(KIND_LABEL.get(r['kind'], 'Other')) + ' · ' +
     tr('{level} priority', level=tr(PRIORITY_LABEL.get(r['priority'], 'Normal'))),
     r['description'][:600].replace('\n', '<br>')]), 'r/' + rid(r))
  return rid(r)


@anvil.server.callable
def get_request(request_id):
  u = current_user()
  r = _load(request_id, u)
  if u['is_admin'] and r['admin_unread']:
    r['admin_unread'] = False
  elif not u['is_admin'] and r['client_unread']:
    r['client_unread'] = False
  return payload(r, u)


def _set_status(r, u, status, body=''):
  old = r['status']
  if old == status:
    return
  ch = {'status': status, 'updated': now(), 'last_activity': now()}
  if status == 'delivered':
    ch['progress'] = 100
    ch['accepted_at'] = now()
  r.update(**ch)
  add_note(r, u, 'status', body, status_from=old, status_to=status)


@anvil.server.callable
def client_action(request_id, action, comment='', criteria=None):
  """A client's step on their request. criteria = the client's tick per acceptance criterion (accept and
  request_changes, when the delivery has a sign-off record)."""
  u = current_user()
  r = _load(request_id, u)
  comment = clean(comment, 8000)
  name = u['name']
  path = 'r/' + rid(r)

  if action == 'comment':
    if len(comment) < 1:
      raise Exception("Write a message first.")
    add_note(r, u, 'comment', comment)
    r.update(last_activity=now(), admin_unread=not u['is_admin'], client_unread=bool(u['is_admin']))
    if not u['is_admin']:
      notify_admins(lambda tr: (
        tr("{ref}: new comment from {name}", ref=r['ref'], name=name), tr("{name} commented on {ref}", name=name, ref=r['ref']),
        [f"<b>{r['title']}</b>", comment[:800].replace('\n', '<br>')]), path)
  elif action == 'approve_quote':
    if r['status'] != 'quoted':
      raise Exception("There's no quote waiting for approval on this request.")
    # the approval records the amount and ETA the client agreed to; from now on the quote is locked (quotes.py)
    _set_status(r, u, 'in_progress', quotes.approval_line(name, r) + (f": {comment}" if comment else ''))
    r['admin_unread'] = True
    notify_admins(lambda tr: (
      tr("{ref}: quote approved", ref=r['ref']), tr("{name} approved the quote for {ref}", name=name, ref=r['ref']),
      [f"<b>{r['title']}</b>", tr("Approved amount: {amount}. The quote is now locked: changes go through a change order.",
                                  amount=tr.money(r['quote_amount'])),
       tr("The request moved to In progress. Time to build.")]), path)
  elif action == 'accept':
    if r['status'] != 'review':
      raise Exception("This request isn't ready for review yet.")
    so = signoff.row_of(r)
    passed, n_crit = '', 0
    if so is not None and not u['is_admin']:
      result = signoff.client_result(so, criteria)
      if not result or not all(c['ok'] for c in result):
        raise Exception("Tick every acceptance criterion to accept the delivery, or request changes.")
      so.update(client_criteria=result, accepted=now())
      n_crit = len(result)
      passed = " · %d/%d criteria passed" % (n_crit, n_crit)
    _set_status(r, u, 'delivered', f"Delivery accepted by {name}" + passed + (f": {comment}" if comment else ''))
    r['admin_unread'] = True
    notify_admins(lambda tr: (
      tr("{ref}: delivery accepted", ref=r['ref']), tr("{name} accepted {ref}", name=name, ref=r['ref']),
      [f"<b>{r['title']}</b>"] + ([tr("Every acceptance criterion passed ({n}/{n}).", n=n_crit)] if passed else []) +
      [tr("Accepted. It can be invoiced now.")]), path)
  elif action == 'request_changes':
    if r['status'] != 'review':
      raise Exception("This request isn't in review.")
    if len(comment) < 3:
      raise Exception("Tell us what should change.")
    so = signoff.row_of(r)
    if so is not None and criteria is not None and not u['is_admin']:
      so['client_criteria'] = signoff.client_result(so, criteria)  # which criteria didn't pass (shown on the record)
    _set_status(r, u, 'in_progress', "Changes requested")
    add_note(r, u, 'comment', comment)
    r['admin_unread'] = True
    notify_admins(lambda tr: (
      tr("{ref}: changes requested", ref=r['ref']), tr("{name} requested changes on {ref}", name=name, ref=r['ref']),
      [f"<b>{r['title']}</b>", comment[:800].replace('\n', '<br>')]), path)
  elif action == 'withdraw':
    if r['status'] not in ('new', 'scoping', 'quoted', 'on_hold'):
      raise Exception("Work has already started on this request. Leave a comment and we'll sort it out together.")
    _set_status(r, u, 'declined', f"Withdrawn by {name}" + (f": {comment}" if comment else ''))
    r['admin_unread'] = True
    notify_admins(lambda tr: (
      tr("{ref}: withdrawn", ref=r['ref']), tr("{name} withdrew {ref}", name=name, ref=r['ref']),
      [f"<b>{r['title']}</b>", comment]), path)
  elif action in ('approve_change', 'decline_change'):
    if r['client'] != u:
      raise Exception("Only the client can approve or decline a change order.")
    co = quotes.pending_of(r)
    if co is None:
      raise Exception("There's no change order waiting on this request.")
    t = now()
    if action == 'approve_change':
      new_eta = co['eta_after'] if co['eta_after'] and co['eta_after'] != co['eta_before'] else None
      r.update(quote_amount=co['amount_after'], eta=co['eta_after'], updated=t, last_activity=t, admin_unread=True)
      co.update(status='approved', decided=t, decided_by=u)
      add_note(r, u, 'status', quotes.approved_line(name, co))
      notify_admins(lambda tr: (
        tr("{ref}: change order approved", ref=r['ref']), tr("{name} approved the change order on {ref}", name=name, ref=r['ref']),
        [f"<b>{r['title']}</b>", tr("New total: {amount}.", amount=tr.money(co['amount_after']))] +
        ([tr("New ETA: {date}.", date=tr.date(new_eta))] if new_eta else [])), path)
    else:
      co.update(status='declined', decided=t, decided_by=u)
      add_note(r, u, 'status', quotes.declined_line(name))
      if comment:
        add_note(r, u, 'comment', comment)
      r.update(last_activity=t, admin_unread=True)
      notify_admins(lambda tr: (
        tr("{ref}: change order declined", ref=r['ref']), tr("{name} declined the change order on {ref}", name=name, ref=r['ref']),
        [f"<b>{r['title']}</b>", tr("The approved price and ETA stay as they were.")] +
        ([comment[:800].replace('\n', '<br>')] if comment else [])), path)
  else:
    raise Exception("Unknown action.")
  return payload(r, u)
