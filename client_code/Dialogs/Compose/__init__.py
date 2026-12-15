from anvil import *

from ._anvil_designer import ComposeTemplate
from ... import i18n, state, ui
from ...i18n import tp, tn

MAX_BYTES = 20 * 1024 * 1024


class Compose(ComposeTemplate):
    """Write an email from the console (mail_send): To, Cc, Subject, Message, attachments. Prefilled for Reply
    (reply_to_id keeps it in the conversation), Forward (forward_id re-attaches the original's files) and a lead's
    Reply. alert() returns True once it is sent, None if cancelled."""

    def __init__(self, to='', cc='', subject='', body='', reply_to_id=None, forward_id=None, forward_files=0, **properties):
        super().__init__(**properties)
        self.reply_to_id, self.forward_id, self.forward_files = reply_to_id, forward_id, forward_files or 0
        self.heading.text = tp('Reply') if reply_to_id else tp('Forward') if forward_id else tp('New email')
        self.to_box.text, self.cc_box.text, self.subject_box.text, self.body_box.text = to, cc, subject, body
        for box, nid in ((self.to_box, 'mc-to'), (self.cc_box, 'mc-cc'), (self.subject_box, 'mc-subject'), (self.body_box, 'mc-body')):
            state.set_control_attr(box, "id", nid)
        state.set_control_attr(self.to_box, "type", "email")
        state.set_control_attr(self.to_box, "multiple", "multiple")
        self._files_text()
        i18n.apply(self)

    @handle("", "show")
    def form_show(self, **event_args):
        box = self.to_box if not self.to_box.text else self.body_box
        box.focus()
        if box is self.body_box:
            try:
                node = state.control(self.body_box)
                node.setSelectionRange(0, 0)
                node.scrollTop = 0
            except Exception:
                pass

    def _files(self):
        return list(self.files_box.files or [])

    def _files_text(self):
        files = self._files()
        parts = []
        if files:
            parts.append(', '.join(f.name or 'file' for f in files))
        if self.forward_files:
            parts.append(tn(self.forward_files, '{n} attachment from the original', '{n} attachments from the original'))
        self.files_text.text = ' · '.join(parts)

    @handle("files_box", "change")
    def files_box_change(self, **event_args):
        if sum((f.length or 0) for f in self._files()) > MAX_BYTES:
            self.files_box.clear()
            self._error(tp('Attachments can be up to 20 MB in all.'))
        self._files_text()

    def _error(self, text):
        self.error.text = text
        self.error.visible = bool(text)

    @handle("send_button", "click")
    def send_button_click(self, **event_args):
        self._error('')
        if not (self.to_box.text or '').strip():
            self._error(tp('Add at least one address in To.'))
            return
        if not (self.subject_box.text or '').strip():
            self._error(tp('Add a subject.'))
            return
        if not (self.body_box.text or '').strip():
            self._error(tp('Write a message first.'))
            return
        self.send_button.enabled = False
        self.send_button.text = tp('Sending…')
        try:
            res = ui.call('mail_send', {'to': self.to_box.text, 'cc': self.cc_box.text, 'subject': self.subject_box.text,
                                        'body': self.body_box.text, 'reply_to_id': self.reply_to_id,
                                        'forward_id': self.forward_id}, self._files())
        finally:
            self.send_button.enabled = True
            self.send_button.text = tp('Send')
        if res is not ui.FAIL:
            self.raise_event("x-close-alert", value=True)

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        if (self.body_box.text or '').strip() and not self.reply_to_id and not self.forward_id:
            if not confirm(tp('Throw this email away?'), buttons=[(tp('Keep writing'), False), (tp('Discard'), True)]):
                return
        self.raise_event("x-close-alert", value=None)
