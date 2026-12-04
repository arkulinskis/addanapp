from anvil import *
from anvil.js import window

from ._anvil_designer import ApMarketingTemplate
from ... import apps_data, router, state, ui


class ApMarketing(ApMarketingTemplate):
    """#apps/marketing[/<key>]: screenshot-free marketing kits per app (APP_MAKER/marketing, pushed by the PC). doc = ALL | <app key>.
    The server renders each page (api_marketing.app_html, escaped); this view adds the comment box, which files a
    "Changes for Claude" request on the app (apps_add_change), like every other change."""

    def __init__(self, arg=None, **properties):
        super().__init__(**properties)
        self.doc = arg or state.store_get('apps.mkDoc', 'ALL')
        self.data: dict = {}
        self.docs.add_event_handler("x-pick", self._pick)
        state.set_control_attr(self.piece_dd, "aria-label", "Which piece")
        state.set_control_attr(self.comment_box, "aria-label", "What to change")
        self._load()

    def set_arg(self, arg):
        if arg and arg != self.doc:
            self.doc = arg
            self._load()

    def _pick(self, key, **event_args):
        router.go("apps/marketing/" + key)

    def _load(self):
        res = apps_data.call('apps_marketing', self.doc)
        if res is ui.FAIL:
            return
        self.data = res
        self.doc = res['name']
        state.store_set('apps.mkDoc', self.doc)
        self.redraw()

    def redraw(self, key=None):
        d = self.data
        if not d:
            return
        q = apps_data.query()
        apps = [a for a in d.get('apps') or [] if not q or q in (a.get('name', '') + ' ' + a.get('key', '')).lower()]
        items = [{"key": "ALL", "label": "🖼 Every kit", "on": self.doc == 'ALL'}]
        for kind, grp in (('hand', '✍ Hand-made (13 pieces)'), ('engine', '⚙ Shared engine (8 pieces)')):
            group = [a for a in apps if a.get('kind') == kind]
            if group:
                items.append({"grp": grp})
                items += [{"key": a['key'], "label": a.get('name') or a['key'], "on": self.doc == a['key']} for a in group]
        self.docs.items = items
        app = self.doc != 'ALL'
        self.comment_part.visible = app and not d.get('missing')
        self.piece_dd.items = [("Whole kit", "all")] + [(lbl, pid) for pid, lbl in d.get('pieces') or []]
        links = []
        if app:
            p = apps_data.project(self.doc) if hasattr(apps_data, 'project') else None
            if p:
                links = apps_data.links(p) + [{"label": "Checklist", "href": "#app/" + window.encodeURIComponent(p['key'])},
                                              {"label": "Ads", "href": "#apps/ads/" + window.encodeURIComponent(p['key'])}]
        js = apps_data.js()
        if js and links:
            js.links(self.dom_nodes["links"], links)
        elif not links:
            self.dom_nodes["links"].innerHTML = ''
        # the server builds this HTML from escaped text (server_code/api_marketing.py)
        self.dom_nodes["md"].innerHTML = d.get('html') or (
            '<p class="muted">These kits aren’t on Addanapp yet. The PC sends them with the next push (python marketing/publish.py).</p>')

    @handle("send_button", "click")
    def send_button_click(self, **event_args):
        text = (self.comment_box.text or '').strip()
        if not text or self.doc == 'ALL':
            state.toast("Write what to change first.", "error")
            return
        which = self.piece_dd.selected_value or 'all'
        msg = "Marketing kit (%s): %s" % ("whole kit" if which == 'all' else which, text)
        if apps_data.add_change(self.doc, msg) is not ui.FAIL:
            self.comment_box.text = ''
