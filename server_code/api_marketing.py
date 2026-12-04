"""Marketing (#apps/marketing[/<key>]): screenshot-free print + social kits for every app, made on the PC (APP_MAKER/marketing, 2026-12-04).

The PC pushes per client: docs 'marketing/index' (every app with a kit) and 'marketing/<key>' (the kit's idea, notes,
pieces with full-size and thumbnail JPGs, print PDFs). Files live on the media Worker (R2, mk/<key>/...), so only their
addresses are stored here. Comments go in as "Changes for Claude" requests on the app (api_apps.apps_add_change).
"""
import html
import re

import anvil.server

from . import apps_core as core
from .api_apps import _client

KEY = re.compile(r'[a-z0-9:_-]{1,60}')


def e(s):
  return html.escape(str(s if s is not None else ''))


def _overview(apps):
  cards = ''.join(
    '<a class="mk-tile" href="#apps/marketing/%s">%s<span class="mk-nm">%s</span><span class="mk-sub">%s</span></a>' % (
      e(a.get('key')), ('<img loading="lazy" src="%s" alt="">' % e(a['thumb'])) if a.get('thumb') else '<span class="mk-none"></span>',
      e(a.get('name')), 'Hand-made kit' if a.get('kind') == 'hand' else '%s pieces' % e(a.get('n') or 8))
    for a in apps)
  return ('<p class="ad-muted">No product screenshots: every visual is drawn in code in the app\'s own colours. Hand-made kits have '
          '13 pieces (A3 poster, A4 leave-behind, A6 card, 4 feed posts, 2 stories, LinkedIn banner, link preview); the shared-engine '
          'kits have 8. Pick an app to download its pieces.</p><div class="mk-tiles">%s</div>') % cards


def app_html(d):
  head = ('<div class="ad-head"><span class="ad-pri %s">%s</span><h2>%s</h2>%s</div><p class="mk-idea">%s</p>') % (
    'p1' if d.get('kind') == 'hand' else 'p3', 'Hand-made kit' if d.get('kind') == 'hand' else 'Shared-engine kit', e(d.get('name')),
    ('<a href="%s" target="_blank" rel="noopener">%s</a>' % (e(d['url']), e(d['url'].split('//')[-1].strip('/')))) if d.get('url') else '',
    e(d.get('idea')))
  pdfs = ''.join('<a class="mk-pdf" href="%s?dl=1">%s <span>%s KB</span></a>' % (e(p.get('href')), e(p.get('label')), e(p.get('kb')))
                 for p in d.get('pdfs') or [])
  out = head + ('<h3>For the print shop</h3><div class="mk-pdfs">%s</div><p class="ad-muted">The PDFs have no bleed: ask the print shop for 3 mm.</p>' % pdfs if pdfs else '')
  for grp, title in (('social', 'For social media'), ('print', 'Print pieces as pictures')):
    figs = ''.join(
      '<figure class="mk-fig mk-%s"><a href="%s" target="_blank" rel="noopener"><img loading="lazy" src="%s" alt="%s"></a>'
      '<figcaption><span>%s · %s</span><a href="%s?dl=1">Download</a></figcaption></figure>' % (
        e(p.get('id')), e(p.get('full')), e(p.get('thumb')), e(p.get('label')), e(p.get('label')), e(p.get('px')), e(p.get('full')))
      for p in d.get('pieces') or [] if p.get('group') == grp)
    if figs:
      out += '<h3>%s</h3><div class="mk-grid">%s</div>' % (title, figs)
  notes = ''.join('<li>%s</li>' % e(n) for n in d.get('notes') or [])
  if notes:
    out += '<h3>Before you use it</h3><ul>%s</ul>' % notes
  return out + '<p class="ad-muted">Made %s on the PC (%s). Ask Claude to change anything with the box below.</p>' % (e(d.get('made')), e(d.get('source')))


@anvil.server.callable
def apps_marketing(name='ALL', client_id=None):
  """The Marketing view: the app list + an overview of every kit, or one app's kit."""
  _u, client = _client(client_id)
  idx = core.doc_data(client, 'marketing/index', {}) or {}
  name = str(name or 'ALL')
  if name != 'ALL' and not KEY.fullmatch(name):
    name = 'ALL'
  apps = idx.get('apps') or []
  out = {'apps': apps, 'made': idx.get('made'), 'name': name, 'html': '', 'pieces': [], 'missing': False}
  if name == 'ALL':
    out['missing'] = not apps
    out['html'] = _overview(apps) if apps else ''
  else:
    d = core.doc_data(client, 'marketing/' + name, None)
    out['missing'] = not d
    if d:
      out['html'] = app_html(d)
      out['pieces'] = [[p.get('id'), p.get('label')] for p in d.get('pieces') or []]
  return out
