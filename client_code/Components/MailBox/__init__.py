from anvil import *

from ._anvil_designer import MailBoxTemplate
from ... import i18n, router, state, ui
from ...i18n import tp

FOLDERS = [('inbox', tp('Inbox'), 'inbox'), ('sent', tp('Sent'), 'arrow'), ('archive', tp('Archive'), 'database'),
           ('spam', tp('Spam'), 'flag'), ('trash', tp('Trash'), 'trash')]
EMPTY = {'inbox': tp('Your inbox is empty'), 'sent': tp('Nothing sent yet'), 'archive': tp('Nothing archived'),
         'spam': tp('No spam'), 'trash': tp('The trash is empty')}


def compose(**kw):
    """Open the Write dialog (prefilled with kw: to, cc, subject, body, reply_to_id). True if it was sent."""
    from ...Dialogs.Compose import Compose
    return alert(Compose(**kw), buttons=[], large=True, dismissible=False)


class MailBox(MailBoxTemplate):
    """The Mail tab of the consultant console (#admin/mail; server mail.py): folders, search, the list (Items/MailRow),
    a conversation (Dialogs/MailRead) and Write / Reply / Forward (Dialogs/Compose), plus Mail settings (send-from
    address, name, signature, new-mail notice). Call load() to fill it."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.folder, self.query, self.items, self.unread = 'inbox', '', [], 0
        self.settings: dict = {}
        self.settings_part.visible = False
        self.folders.add_event_handler("x-pick", self._pick)
        self.rows.add_event_handler("x-open", self._open)
        state.set_control_attr(self.search_box, "type", "search")
        state.set_control_attr(self.search_box, "aria-label", tp('Search mail'))
        state.set_control_attr(self.from_box, "id", "mb-from")
        state.set_control_attr(self.name_box, "id", "mb-name")
        state.set_control_attr(self.sig_box, "id", "mb-sig")
        i18n.apply(self)

    def load(self):
        res = ui.call('mail_list', self.folder, self.query)
        if res is ui.FAIL:
            self.rows.items = []
            self.none.visible, self.list_part.visible = False, False
            return
        self.items, self.unread, self.settings = res['items'], res['unread'], res['settings']
        self._draw()

    def _draw(self):
        self.folders.items = [{"key": k, "label": label, "icon": ic, "on": self.folder == k,
                               "count": self.unread if k == 'inbox' and self.unread else None} for k, label, ic in FOLDERS]
        self.rows.items = self.items
        self.list_part.visible = bool(self.items)
        self.none.visible = not self.items
        self.none_title.text = tp('Nothing matches “{q}”', q=self.query) if self.query else EMPTY[self.folder]
        sh = router.shell()
        if sh is not None:
            sh.poll_timer_tick()

    def _pick(self, key, **event_args):
        self.folder = key
        self.load()

    @handle("search_box", "pressed_enter")
    def search_box_pressed_enter(self, **event_args):
        self.query = (self.search_box.text or '').strip()
        self.load()

    @handle("search_box", "change")
    def search_box_change(self, **event_args):
        if not (self.search_box.text or '').strip() and self.query:
            self.query = ''
            self.load()

    # ---------------------------------------------------------------- reading
    def _open(self, mail_id, **event_args):
        from ...Dialogs.MailRead import MailRead
        res = ui.call('mail_thread', mail_id)
        if res is ui.FAIL:
            return
        act = alert(MailRead(thread=res, folder=self.folder), buttons=[], large=True)
        if act and act.get('compose'):
            if compose(**act['compose']):
                state.toast(tp('Sent.'), 'ok')
        self.load()

    # ---------------------------------------------------------------- writing
    @handle("write_button", "click")
    def write_button_click(self, **event_args):
        if compose():
            state.toast(tp('Sent.'), 'ok')
            if self.folder == 'sent':
                self.load()

    # ---------------------------------------------------------------- settings
    @handle("settings_button", "click")
    def settings_button_click(self, **event_args):
        st = self.settings or {}
        self.from_box.text = st.get('from_address') or 'hello@addanapp.com'
        self.name_box.text = st.get('from_name') or 'Addanapp'
        self.sig_box.text = st.get('signature') or ''
        self.notify_box.checked = st.get('notify') is not False
        self.settings_part.visible = not self.settings_part.visible

    @handle("close_settings", "click")
    def close_settings_click(self, **event_args):
        self.settings_part.visible = False

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        res = ui.call('mail_settings', {'from_address': self.from_box.text, 'from_name': self.name_box.text,
                                        'signature': self.sig_box.text, 'notify': self.notify_box.checked})
        if res is not ui.FAIL:
            self.settings = res
            self.settings_part.visible = False
            state.toast(tp('Mail settings saved.'), 'ok')
