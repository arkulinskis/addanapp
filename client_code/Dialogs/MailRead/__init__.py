from anvil import *

from ._anvil_designer import MailReadTemplate
from ... import i18n, state, ui
from ...i18n import tp

OWN_DOMAINS = ('@addanapp.com', '.anvil.app')


def _own(addr):
    a = (addr or '').strip().lower()
    return not a or any(a.endswith(d) for d in OWN_DOMAINS)


def _split(s):
    return [a.strip() for a in (s or '').split(',') if a.strip()]


def _quote(m):
    head = tp('On {when}, {who} wrote:', when=ui.fmt_dt(m['when']), who=m['from_name'] or m['from_addr'])
    return '\n\n\n' + head + '\n' + '\n'.join('> ' + line for line in (m['text'] or '').split('\n'))


def _prefixed(prefix, subject):
    s = subject or ''
    return s if s.lower().startswith(prefix.lower()) else prefix + s


class MailRead(MailReadTemplate):
    """A conversation (mail_thread): every message, oldest first (Items/MailMsg), then Reply / Reply all / Forward and
    Archive / Spam / Delete / Move to Inbox for the messages of this folder. alert() returns {"compose": {...}} for
    the Mail tab to open the Write dialog (one dialog at a time), {"moved": n}, or None."""

    def __init__(self, thread, folder='inbox', **properties):
        super().__init__(**properties)
        self.folder = folder
        self.messages = thread['messages']
        last = self.messages[-1]
        incoming = [m for m in self.messages if not m['outgoing']]
        self.target = incoming[-1] if incoming else last  # what Reply answers
        self.subject.text = last['subject'] or tp('(no subject)')
        self.msgs.items = self.messages
        here = [m for m in self.messages if m['folder'] == folder]
        self.ids = [m['id'] for m in here] or [thread['opened']]
        self.archive_button.visible = folder == 'inbox'
        self.spam_button.visible = folder in ('inbox', 'archive')
        self.inbox_button.visible = folder in ('archive', 'spam', 'trash')
        if folder == 'trash':
            self.trash_button.text = tp('Delete forever')
        self.reply_all_button.visible = len([a for a in self._everyone() if not _own(a)]) > 1
        i18n.apply(self)

    def _everyone(self):
        t = self.target
        if t['outgoing']:
            return _split(t['to']) + _split(t['cc'])
        return [t['from_addr']] + _split(t['to']) + _split(t['cc'])

    def _close(self, value):
        self.raise_event("x-close-alert", value=value)

    # ---------------------------------------------------------------- answers
    @handle("reply_button", "click")
    def reply_button_click(self, **event_args):
        t = self.target
        to = ', '.join(_split(t['to'])) if t['outgoing'] else t['from_addr']
        self._close({"compose": {"to": to, "subject": _prefixed('Re: ', t['subject']), "body": _quote(t),
                                 "reply_to_id": t['id']}})

    @handle("reply_all_button", "click")
    def reply_all_button_click(self, **event_args):
        t = self.target
        people = []
        for a in self._everyone():
            if not _own(a) and a.lower() not in [p.lower() for p in people]:
                people.append(a)
        self._close({"compose": {"to": ', '.join(people[:1]), "cc": ', '.join(people[1:]),
                                 "subject": _prefixed('Re: ', t['subject']), "body": _quote(t), "reply_to_id": t['id']}})

    @handle("forward_button", "click")
    def forward_button_click(self, **event_args):
        t = self.messages[-1]
        head = '\n\n\n---------- %s ----------\n%s: %s\n%s: %s\n%s: %s\n\n' % (
            tp('Forwarded message'), tp('From'), (t['from_name'] + ' <' + t['from_addr'] + '>') if t['from_name'] else t['from_addr'],
            tp('Date'), ui.fmt_dt(t['when']), tp('Subject'), t['subject'])
        self._close({"compose": {"subject": _prefixed('Fwd: ', t['subject']), "body": head + (t['text'] or ''),
                                 "forward_id": t['id'], "forward_files": len(t['attachments'])}})

    # ---------------------------------------------------------------- folders
    def _move(self, folder, done):
        n = ui.call('mail_move', self.ids, folder)
        if n is not ui.FAIL:
            state.toast(done, 'ok')
            self._close({"moved": n})

    @handle("archive_button", "click")
    def archive_button_click(self, **event_args):
        self._move('archive', tp('Archived.'))

    @handle("spam_button", "click")
    def spam_button_click(self, **event_args):
        self._move('spam', tp('Moved to Spam.'))

    @handle("inbox_button", "click")
    def inbox_button_click(self, **event_args):
        self._move('inbox', tp('Moved to the Inbox.'))

    @handle("trash_button", "click")
    def trash_button_click(self, **event_args):
        if self.folder == 'trash':
            if confirm(tp('Delete this conversation for good? Its attachments go too.'),
                       buttons=[(tp('Cancel'), False), (tp('Delete forever'), True)]):
                self._move('gone', tp('Deleted.'))
        else:
            self._move('trash', tp('Moved to the Trash.'))

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self._close(None)
