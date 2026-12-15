from anvil import *

from ._anvil_designer import MailMsgTemplate
from ... import i18n, ui
from ...i18n import tp


class MailMsg(MailMsgTemplate):
    """One message in a conversation (Dialogs/MailRead). item = mail.full() on the server. The body is plain text in a
    Label, so nothing a sender writes can run on the page; attachments download through mail_file (Items/MailFile)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        m = self.item
        self.dom_nodes["who"].textContent = m['from_name'] or m['from_addr']
        self.dom_nodes["addr"].textContent = ('<%s>' % m['from_addr']) if m['from_name'] else ''
        to = tp('to {who}', who=m['to'] or m['to_address'])
        if m['cc']:
            to += ' · ' + tp('cc {who}', who=m['cc'])
        self.dom_nodes["to"].textContent = to
        self.dom_nodes["when"].textContent = ui.fmt_dt(m['when'])
        ui.chip(self.c_unverified, '' if m['verified'] or m['outgoing'] else tp('Sender not verified'), 'amber')
        self.c_unverified.tooltip = tp('The sending server did not sign this email. Be careful with links and attachments.')
        self.body.text = m['text'] or ''
        self.files.items = m['attachments']
        self.files_part.visible = bool(m['attachments'])
        i18n.apply(self)
