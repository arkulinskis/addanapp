from anvil import *

from ._anvil_designer import MailRowTemplate
from ... import state, ui
from ...i18n import tp

TAGS = {'client': tp('Client'), 'lead': tp('Lead')}


class MailRow(MailRowTemplate):
    """One email in the Mail list (Components/MailBox). item = mail.item() on the server.
    A click raises x-open(mail_id) on its RepeatingPanel."""

    def __init__(self, **properties):
        super().__init__(**properties)
        m = self.item
        if m['outgoing']:
            who = tp('To: {who}', who=(m['to'] or '').split(',')[0])
        else:
            who = m['from_name'] or m['from_addr']
        self.dom_nodes["who"].textContent = who
        self.dom_nodes["tag"].textContent = TAGS.get(m['who'], '')
        self.dom_nodes["subject"].textContent = m['subject'] or tp('(no subject)')
        self.dom_nodes["snippet"].textContent = m['snippet']
        self.dom_nodes["when"].textContent = ui.ago(m['when'])
        self.clip.visible = bool(m['files'])
        self.btn.classes["unread"] = bool(m['unread'])
        state.set_attr(self.btn, "aria-label", "%s%s: %s" % (tp('Unread. ') if m['unread'] else '', who, m['subject'] or ''))

    def btn_click(self, event):
        if self.parent is not None:
            self.parent.raise_event("x-open", mail_id=self.item['id'])
