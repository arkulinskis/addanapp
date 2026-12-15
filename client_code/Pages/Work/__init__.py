from anvil import *
from anvil.js import window

from ._anvil_designer import WorkTemplate
from ... import i18n, portfolio, state, ui
from ...i18n import tp, tn
from ...Components.Shot import BY_KEY


SPOTS = 3  # spotlight cards shown side by side


class Work(WorkTemplate):
    """#work: the four homes (hubs) every product lives in, a spotlight of three live projects side by side (a shuffled
    deck of every live project: Next steps through it three at a time, Refresh reshuffles), then every project grouped
    by hub section, with a hub filter.
    Each index row opens in place to show the preview, what we built, the film and the live link; a spotlight card's
    Details opens its row."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.key = 'all'
        self.filters.add_event_handler("x-pick", self._pick)
        self.spots.add_event_handler("x-open", self._open_row)
        self.deck, self.at = [], 0
        self._shuffle()
        groups = []
        for hub, sec, items in portfolio.sections():  # grouped by section; the filter hides by hub (data-cat)
            groups.append({"key": hub, "label": "%s · %s" % (portfolio.HUB_NAME[hub], sec),
                           "keys": [p['key'] for p in items], "first": not groups})
        self.groups.items = groups
        buttons = {"yourupskill": self.dom_nodes["hub_yourupskill"], "arvifun": self.dom_nodes["hub_arvifun"],
                   "arvioffice": self.dom_nodes["hub_arvioffice"], "arkvital": self.dom_nodes["hub_arkvital"]}
        for hub, btn in buttons.items():  # the four homes: count + "See the apps" filters the index
            n = len(portfolio.in_category(hub))
            btn.textContent = tn(n, 'See the {n} app', 'See the {n} apps')
            btn.addEventListener("click", lambda e, h=hub: self._go_hub(h))
        self._draw_filters()
        self.dom_nodes["count"].textContent = (tn(len(portfolio.PROJECTS), '{n} product', '{n} products') + ' · '
                                               + tp('{n} live', n=portfolio.live_count()))
        i18n.apply(self)

    # ---------------------------------------------------------------- spotlight
    def _shuffle(self, shown=()):
        """A new random order of every live project; the ones on screen go last, so Refresh always shows new faces."""
        order = [p['key'] for p in portfolio.picks(portfolio.live_count())]
        self.deck = [k for k in order if k not in shown] + [k for k in order if k in shown]
        self.at = 0
        self._draw_spots()

    def _draw_spots(self):
        n = len(self.deck)
        keys = [self.deck[(self.at + j) % n] for j in range(min(SPOTS, n))]
        self.spots.items = [{"key": k, "i": (self.at + j) % n, "n": j} for j, k in enumerate(keys)]
        self.dom_nodes["grid"].scrollLeft = 0  # the swipeable row on phones starts at the first card again
        sets = (n + SPOTS - 1) // SPOTS
        self.dom_nodes["pos"].textContent = tp('Set {a} of {n}', a=self.at // SPOTS + 1, n=sets)

    @handle("refresh_button", "click")
    def refresh_button_click(self, **event_args):
        self._shuffle(shown=[it["key"] for it in self.spots.items])

    @handle("next_button", "click")
    def next_button_click(self, **event_args):
        if self.at + SPOTS >= len(self.deck):
            self._shuffle(shown=[it["key"] for it in self.spots.items])  # seen them all: start a fresh round
        else:
            self.at += SPOTS
            self._draw_spots()

    def _open_row(self, key, **event_args):
        p = BY_KEY.get(key)
        if self.key != 'all' and (p is None or p['cat'] != self.key):
            self._pick('all')
        window.aa.openWork(self.dom_nodes["index"], key)

    # ---------------------------------------------------------------- index
    def _draw_filters(self):
        self.filters.items = [{"key": key, "label": label, "on": key == self.key,
                               "count": len(portfolio.PROJECTS) if key == 'all' else len(portfolio.in_category(key))}
                              for key, label in portfolio.CATEGORIES]

    def _go_hub(self, hub):
        self._pick(hub)
        window.aa.scrollTo("work-index")

    def _pick(self, key, **event_args):
        self.key = key
        self._draw_filters()
        window.aa.filterWork(self.dom_nodes["index"], key)

    @handle("", "show")
    def form_show(self, **event_args):
        ui.reveal(self)
        self._mount_orbit()

    # ---------------------------------------------------------------- 3D navigator (theme/assets/orbit.js)
    def _mount_orbit(self):
        """Addanapp in the middle, the four homes around it, every product orbiting its home. The navigator's own bar
        (or a click on a home) flies to it, opens a panel of its products as links and filters the index below to that
        home; a product click opens its site. Addresses still waiting for a certificate say "Opens soon" (no link).
        Made once per page visit."""
        if getattr(self, "_orbit", None) or not hasattr(window, "PortfolioOrbit"):
            return
        colors = {"yourupskill": "#4f46e5", "arvifun": "#c2410c", "arvioffice": "#1f4d3a", "arkvital": "#a16207"}
        hubs = []
        for key, name, domain, line, _about in portfolio.HUBS:
            secs = [{"name": sec, "apps": [{"key": p['key'], "name": p['name'],
                                            "url": ('https://' + p['domain']) if p.get('domain') else None,
                                            "host": p.get('domain') or '', "pending": portfolio.pending(p)} for p in items]}
                    for hub, sec, items in portfolio.sections() if hub == key]
            n = sum(len(s["apps"]) for s in secs)
            hubs.append({"key": key, "name": name, "domain": domain, "pending": domain in portfolio.CERT_PENDING,
                         "line": line, "color": colors[key], "countText": tn(n, '{n} product', '{n} products'),
                         "sections": secs})
        self._orbit = window.PortfolioOrbit.mount(self.dom_nodes["orbit"], {"center": {"name": "Addanapp"}, "hubs": hubs}, {
            "ink": "#0B1220", "muted": "#3A4457", "font": "Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
            "pendingLabel": tp('Certificate pending'), "pendingTip": portfolio.PENDING_NOTE,
            "words": {"all": tp('All homes'), "zoomIn": tp('Zoom in'), "zoomOut": tp('Zoom out'),
                      "close": tp('Back to all homes'), "soon": tp('Opens soon'), "visit": tp('Visit'),
                      "nav": tp('Portfolio navigator')},
            "onHub": lambda key: self._pick(key or 'all'),
        })

    @handle("", "hide")
    def form_hide(self, **event_args):
        orbit = getattr(self, "_orbit", None)
        if orbit is not None:
            orbit.destroy()
        self._orbit = None
