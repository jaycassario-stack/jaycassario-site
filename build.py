#!/usr/bin/env python3
"""Build jaycassario.com from the Squarespace export.

  python3 build.py            -> writes the site to ./dist

Inputs:
  content/jaycassario-content.json   the export (posts, pages, galleries)
  content/img-manifest.json          {squarespace image key: file under img/}
  content/site.json                  optional: {"email": "..."} shown in the footer and contact page
  static/                            css, js, media, copied as-is
"""
import datetime, html, json, math, os, re, shutil
from bs4 import BeautifulSoup
from PIL import Image

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, 'dist')
DATA = json.load(open(os.path.join(ROOT, 'content', 'jaycassario-content.json')))
MAN_PATH = os.path.join(ROOT, 'content', 'img-manifest.json')
MANIFEST = json.load(open(MAN_PATH)) if os.path.exists(MAN_PATH) else None
CFG_PATH = os.path.join(ROOT, 'content', 'site.json')
CFG = json.load(open(CFG_PATH)) if os.path.exists(CFG_PATH) else {}
EMAIL = CFG.get('email', '')
FORM = CFG.get('form_action', 'https://formspree.io/f/xqpenrgk')
CHECKOUT = CFG.get('presets_checkout', '')      # Stripe payment link, https://buy.stripe.com/...
PRICE = CFG.get('presets_price', '')            # shown on the buy button, e.g. "$60"
DOWNLOAD = CFG.get('presets_download', '')      # where buyers download the presets after paying
SITE = 'https://www.jaycassario.com'
import hashlib
# Version tag on css/js links, so browsers fetch the new file whenever it changes
ASSET_V = hashlib.sha1(b''.join(open(os.path.join(ROOT, 'static', 'assets', f), 'rb').read() for f in ('site.css', 'site.js'))).hexdigest()[:8]
SQS_PREFIX = 'content/v1/5046029284ae39da43aa47a2/'
# Pages on hold: each shows a short "being updated" note, is left out of the menu, links and sitemap,
# and is hidden from search engines. Remove an address to bring that page back.
#   /my-tools  My Gear page (put on hold Dec 24, 2026)
#   /video     Video page and its video posts (put on hold Dec 24, 2026)
#   /twisted-presets-home  Twisted Presets page at /presets/ (put on hold Dec 24, 2026; its samples,
#              featured-artists and installation pages stay live)
ON_HOLD = {'/my-tools', '/video', '/twisted-presets-home'}
# The site address for each held page whose address differs from its old Squarespace one
HOLD_PATHS = {'/twisted-presets-home': '/presets'}
# What the hold page suggests instead (default: gear reviews)
HOLD_NOTE = {'/twisted-presets-home': 'Check back soon, or <a href="/contact/" style="border-bottom:1px solid #777">get in touch</a> with any preset questions in the meantime.'}
MISSING = set()

# ---------------------------------------------------------------- helpers
def esc(s): return html.escape(html.unescape(s or ''), quote=True)
def txt(s): return html.unescape(s or '').strip()

def titlecase(s):
    s = txt(s)
    if s.isupper() and len(s) > 3:
        small = {'a', 'an', 'and', 'the', 'of', 'on', 'in', 'to', 'for', 'with', 'vs', 'vs.', 'at', 'by'}
        out = []
        for i, w in enumerate(s.lower().split(' ')):
            keep = re.fullmatch(r'(sl2|slr|bts|ocf|ssd|hdd|nas|b&h|wppi|dg|dn|usa|nj|ny|pa|ga|pnw|lr|f/[\d.]+|\d+mm|ii|iv|v\.2)', w)
            out.append(w.upper() if keep else (w if i and w in small else w[:1].upper() + w[1:]))
        return ' '.join(out)
    return s

def img_key(url):
    u = url.split('?')[0]
    u = re.sub(r'^https?://[^/]+/', '', u)
    u = re.sub(r'[^A-Za-z0-9._/-]', '_', u)
    return re.sub(r'\.[A-Za-z0-9]+$', '', u)

def local_img(url):
    if not url or 'squarespace' not in url:
        return url
    k = img_key(url)
    if MANIFEST is not None:
        f = MANIFEST.get(k)
        if not f:
            MISSING.add(url.split('?')[0])
            return url.split('?')[0] + '?format=1500w'
        return '/img/' + f
    return '/img/' + k.replace(SQS_PREFIX, '') + '.webp'

_DIMS = {}
def dims(local):
    """' width=".." height=".."' for a local /img/ file, so the browser reserves space before it loads."""
    if not local or not local.startswith('/img/'):
        return ''
    if local not in _DIMS:
        try:
            with Image.open(os.path.join(OUT, local.lstrip('/'))) as im:
                _DIMS[local] = f' width="{im.width}" height="{im.height}"'
        except Exception:
            _DIMS[local] = ''
    return _DIMS[local]

def fmt_date(ms):
    d = datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC)
    return d.strftime('%B %-d, %Y'), d.strftime('%b %Y'), d.strftime('%Y-%m-%d')

def internal(href):
    if not href:
        return href
    return re.sub(r'^https?://(www\.)?jaycassario\.com', '', href) or '/'

def write(path, content):
    p = os.path.join(OUT, path.strip('/'), 'index.html')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w').write(content)

# ---------------------------------------------------------------- content conversion
ALLOWED = {'p', 'h2', 'h3', 'h4', 'strong', 'em', 'a', 'ul', 'ol', 'li', 'blockquote', 'br', 'b', 'i', 'u', 's', 'sup', 'sub'}

def clean_html(node):
    soup = BeautifulSoup(str(node), 'lxml')
    for t in soup.find_all(['script', 'style', 'noscript', 'iframe', 'img', 'form', 'svg']):
        t.decompose()
    for t in soup.find_all('h1'):
        t.name = 'h2'
    for t in soup.find_all(True):
        if t.name in ('html', 'body'):
            continue
        if t.name not in ALLOWED:
            t.unwrap()
            continue
        attrs = {}
        if t.name == 'a' and t.get('href'):
            attrs['href'] = internal(t['href'])
            if attrs['href'].startswith('http'):
                attrs['rel'] = 'noopener'
        t.attrs = attrs
    body = soup.body or soup
    out = body.decode_contents()
    out = re.sub(r'<p>(\s|&nbsp;|\xa0|<br/?>)*</p>', '', out)
    out = re.sub(r'(<br/?>\s*){3,}', '<br><br>', out)
    return out.strip()

def alt_for(img, title, n):
    a = txt(img.get('alt', '')) if img else ''
    if not a or re.search(r'\.(jpe?g|png|webp|gif|tiff?)$', a, re.I) or re.fullmatch(r'[\w-]+', a):
        return f'{txt(title)} — photo {n}'
    return a

def figure(src, alt, caption='', link=None):
    s = local_img(src)
    img = f'<img src="{esc(s)}" alt="{esc(alt)}"{dims(s)} loading="lazy" decoding="async">'
    if link and not link.startswith('#'):
        img = f'<a href="{esc(internal(link))}">{img}</a>'
    cap = f'<figcaption>{esc(caption)}</figcaption>' if caption else ''
    return f'<figure>{img}{cap}</figure>'

def gallery_html(items, title):
    out = []
    for n, (src, alt) in enumerate(items, 1):
        s = esc(local_img(src))
        a = esc(alt or f'{txt(title)} — photo {n}')
        out.append(f'<a href="{s}" data-full="{s}"><img src="{s}" alt="{a}"{dims(html.unescape(s))} loading="lazy" decoding="async"></a>')
    return '<div class="gallery">' + ''.join(out) + '</div>' if out else ''

def iframe_from(s):
    m = re.search(r'<iframe[^>]+src="([^"]+)"', html.unescape(s or ''))
    return m.group(1) if m else None

def embed(src):
    if not src:
        return ''
    if src.startswith('//'):
        src = 'https:' + src
    if 'mEMDrMKknkM' in src or 'E8d4TA7x_ko' in src:  # the Legacy film: play the self-hosted copy, not YouTube
        return '<div class="embed"><video controls preload="none" playsinline poster="/media/legacy-poster.jpg" src="/media/legacy-full-1080p.mp4" style="position:absolute;inset:0;width:100%;height:100%"></video></div>'
    cls = 'embed audio' if re.search(r'soundcloud|spotify|anchor\.fm|podbean|libsyn|buzzsprout', src) else 'embed'
    return f'<div class="{cls}"><iframe src="{esc(src)}" loading="lazy" allowfullscreen title="Embedded media"></iframe></div>'

def convert(body, title):
    if not body:
        return ''
    soup = BeautifulSoup(body, 'lxml')
    blocks = [b for b in soup.select('div.sqs-block') if not b.find_parent('div', class_='sqs-block')]
    if not blocks:
        return clean_html(soup)
    out, n = [], 0
    for b in blocks:
        cls = b.get('class', [])
        name = b.get('data-definition-name', '')
        btype = b.get('data-block-type', '')
        if 'html-block' in cls or btype == '2':
            h = clean_html(b.select_one('.sqs-html-content') or b)
            if h:
                out.append(h)
        elif 'gallery-block' in cls or btype == '8':
            items, seen = [], set()
            for img in b.find_all('img'):
                src = img.get('data-src') or img.get('data-image') or img.get('src')
                if not src or 'squarespace' not in src:
                    continue
                k = img_key(src)
                if k in seen:
                    continue
                seen.add(k); n += 1
                items.append((src, alt_for(img, title, n)))
            out.append(gallery_html(items, title))
        elif name.endswith('imageLayout') or 'image-block' in cls or btype == '5':
            img = b.find('img')
            src = img and (img.get('data-src') or img.get('data-image') or img.get('src'))
            if not src:
                continue
            n += 1
            capel = b.select_one('.image-caption, figcaption')
            cap = capel.get_text(' ', strip=True) if capel else ''
            a = b.find('a', href=True)
            link = a['href'] if a and not a['href'].startswith('#') and 'squarespace-cdn' not in a['href'] else None
            out.append(figure(src, alt_for(img, title, n), cap, link))
        elif name.endswith('video') or 'video-block' in cls or btype == '32' or name.endswith('.embed') or 'embed-block' in cls:
            w = b.select_one('[data-html]')
            src = iframe_from(w['data-html']) if w else iframe_from(str(b))
            if src:
                out.append(embed(src))
            cap = b.select_one('.video-caption, .embed-block-caption, .sqs-block-caption, figcaption, .video-caption-wrapper')
            if not cap:
                for t in b.find_all(['p', 'div']):
                    if t.find(['p', 'div']) is None and t.get_text(strip=True) and not t.find_parent(class_='sqs-video-wrapper'):
                        cap = t; break
            if cap and cap.get_text(strip=True):
                out.append(clean_html(cap) if cap.find('p') else f'<p>{esc(cap.get_text(" ", strip=True))}</p>')
        elif name.endswith('.code') or 'code-block' in cls:
            src = iframe_from(str(b))
            if src:
                out.append(embed(src))
            h = clean_html(b.select_one('.sqs-block-content') or b)
            if BeautifulSoup(h, 'lxml').get_text(strip=True):
                out.append(h if h.lstrip().startswith('<') else f'<p>{h}</p>')
        elif name.endswith('quote') or 'quote-block' in cls:
            t = (b.find('blockquote') or b).get_text(' ', strip=True)
            if t:
                out.append(f'<blockquote>{esc(t)}</blockquote>')
        elif name.endswith('button') or 'button-block' in cls:
            a = b.find('a', href=True)
            if a and a.get_text(strip=True):
                out.append(f'<p class="cta"><a class="btn ghost" href="{esc(internal(a["href"]))}">{esc(a.get_text(" ", strip=True))}</a></p>')
        elif name.endswith('horizontalrule') or 'horizontalrule-block' in cls:
            out.append('<hr>')
    return '\n'.join(x for x in out if x)

def first_image(body):
    m = re.search(r'(?:data-src|data-image|src)="(https?://(?:images|static1)\.squarespace-cdn\.com/[^"]+)"', body or '')
    return m.group(1) if m else None

# ---------------------------------------------------------------- layout
NAV = [('Galleries', '/galleries/'), ('Journal', '/blog/'), ('Video', '/video/'), ('Presets', '/presets/'),
       ('Education', '/education/'), ('Press', '/press/'), ('Bio', '/about/'), ('Contact', '/contact/')]
IG = '<a href="https://www.instagram.com/jaycassario/" rel="noopener">@jaycassario</a>'
MAIL = f'<a href="mailto:{esc(EMAIL)}">{esc(EMAIL)}</a>' if EMAIL else '<a href="/contact/">Send a message</a>'

def page(title, body, path='', desc='', over=False, image=None, section=None):
    t = esc(txt(title))
    full = 'Jay Cassario — Leica Pro Photographer' if path == '/' else f'{t} — Jay Cassario'
    d = esc(desc or 'Leica Pro Photographer and owner of the award-winning Twisted Oaks Studio. Personal projects, gear reviews, workshops and collaborations.')
    og = f'<meta property="og:image" content="{SITE}{esc(image)}">' if image and image.startswith('/') else ''
    links = ''.join(f'<a href="{u}"' + (' aria-current="page"' if section == u else '') + f'>{n}</a>' for n, u in NAV if u.rstrip('/') not in ON_HOLD | set(HOLD_PATHS.values()))
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#f6f1e7" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0d0d0d" media="(prefers-color-scheme: dark)">
<title>{full}</title>
<meta name="description" content="{d}">
<link rel="canonical" href="{SITE}{esc(path)}">
<meta property="og:title" content="{full}">
<meta property="og:description" content="{d}">
<meta property="og:type" content="website">
{og}
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;700&family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/assets/site.css?v={ASSET_V}">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header{' over' if over else ''}">
<div class="wrap">
<a class="logo" href="/"><span class="dot" aria-hidden="true"></span>Jay Cassario</a>
<button class="menu-btn" aria-expanded="false" aria-controls="nav">Menu</button>
<nav class="nav" id="nav" aria-label="Main">{links}</nav>
</div>
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
<div class="wrap">
<div class="top">
<h2 class="display">Let’s make<br>something.</h2>
<div class="reach">{MAIL}{IG}</div>
</div>
<div class="bottom">
<div class="links"><a href="https://www.instagram.com/jaycassario/" rel="noopener">Instagram</a><a href="https://www.facebook.com/jaycassario" rel="noopener">Facebook</a><a href="https://www.flickr.com/photos/jaycassario" rel="noopener">Flickr</a><a href="https://www.twistedoaksstudio.com" rel="noopener">Twisted Oaks Studio</a><a href="https://www.harbourmediaco.com" rel="noopener">Harbour Media</a><a href="/press/">Press</a></div>
<p>© {datetime.date.today().year} Jay Cassario. Some links on this site are affiliate links; I may earn a small commission at no extra cost to you.</p>
</div>
</div>
</footer>
<script src="/assets/site.js?v={ASSET_V}" defer></script>
</body>
</html>
'''

def card(p):
    img = p.get('_img')
    ph = f'<div class="ph"><img src="{esc(local_img(img))}" alt="" loading="lazy" decoding="async"></div>' if img else '<div class="ph"></div>'
    return f'<a class="card" href="{esc(p["_path"])}">{ph}<span class="kicker">{esc(p["_cat"])} · {p["_short"]}</span><h3>{esc(p["_title"])}</h3></a>'

# ---------------------------------------------------------------- blog
CATS = {
    'equipment': ('gear-reviews', 'Gear Reviews'), 'Personal': ('personal', 'Personal'), 'SLR Lounge': ('slr-lounge', 'SLR Lounge'),
    'Education/Workshop': ('education', 'Education & Workshops'), 'Casual Shoots': ('shoots', 'Shoots'),
    'Cassimaging': ('weddings-studio', 'Weddings & Studio'), 'Leica': ('leica', 'Leica'), 'HOW I SHOT IT': ('how-i-shot-it', 'How I Shot It'),
    'Harbour': ('harbour-media', 'Harbour Media'), 'Guest Posts': ('guest-posts', 'Guest Posts'),
}

# New main photo for specific posts: post address -> (image, description, width, height).
# It goes at the top of the post and is used for the journal thumbnail and link previews;
# the post's old top photo moves down to just before its second section.
POST_COVER = {'/blog/2026/5/synology-ds1525': ('/img/posts/beyond-the-shutter-data-workflow.webp',
    'Hand-drawn sketch of the Beyond the Shutter data workflow: card reader to Mac, an OWC ThunderBay 4 RAID as local photo copy 1, TWISTED-1 (Synology DS1525+) as local copy 2 and HARBOUR-1 (DS1618+) as the six-bay video backup over a 10GbE switch, and Backblaze as the off-site photo backup',
    1670, 942)}

# Homepage main photo, and a smaller copy for link previews
HERO_IMAGE = '/img/hero/forest-fog-color.webp'
HERO_SHARE = '/img/hero/forest-fog-color-share.jpg'

posts = sorted(DATA['blog'], key=lambda p: p['date'], reverse=True)
for p in posts:
    p['_path'] = p['url'].rstrip('/') + '/'
    p['_title'] = titlecase(p['title'])
    p['_long'], p['_short'], p['_iso'] = fmt_date(p['date'])
    p['_cats'] = [c for c in p['categories'] if c in CATS]
    p['_cat'] = CATS[p['_cats'][0]][1] if p['_cats'] else 'Journal'
    fi = p.get('featuredImage') or ''
    p['_img'] = fi if 'squarespace-cdn.com' in fi else first_image(p['body'])
    if p['url'] in POST_COVER:
        p['_img'] = POST_COVER[p['url']][0]

# Wording fixes inside specific posts: post address -> [(old, new), ...]
POST_FIX = {'/blog/2026/5/synology-ds1525': [('>the uncomfortable truth', '>The Uncomfortable Truth'),
                                             ('Real-World WorkflowS', 'Real-World Workflows'),
                                             ('MY PERSONAL backup solution', 'My Personal Backup Solution')]}

def cap_headings(content):
    """Start every heading in a post with a capital letter (leaves web addresses, hashtags and @handles alone)."""
    def fix(m):
        inner = m.group(2)
        t = re.match(r'((?:\s|<[^>]+>)*)([a-z])', inner)
        if not t or re.match(r'(?:\s|<[^>]+>)*(?:www\.|https?:|[a-z0-9.-]+\.(?:com|net|org)\b)', inner):
            return m.group(0)
        return m.group(1) + inner[:t.end(1)] + t.group(2).upper() + inner[t.end(2):] + m.group(3)
    return re.sub(r'(<h[1-6][^>]*>)(.*?)(</h[1-6]>)', fix, content, flags=re.S)

def build_posts():
    for i, p in enumerate(posts):
        content = convert(p['body'], p['_title'])
        for a, b in POST_FIX.get(p.get('url', ''), []):
            content = content.replace(a, b)
        if p['url'] in POST_COVER:
            src, alt, w, h = POST_COVER[p['url']]
            m = re.match(r'\s*(<figure>.*?</figure>)', content, re.S)
            if m:  # move the old top photo down to just before the second section heading
                rest = content[m.end():]
                h2s = [x.start() for x in re.finditer(r'<h2', rest)]
                content = rest[:h2s[1]] + m.group(1) + rest[h2s[1]:] if len(h2s) > 1 else rest + m.group(1)
            content = f'<figure><img src="{src}" alt="{esc(alt)}" width="{w}" height="{h}" decoding="async" fetchpriority="high"></figure>' + content
        content = cap_headings(content) or '<p>This post doesn’t have any text or photos yet.</p>'
        catlinks = ' '.join(f'<a href="/blog/category/{CATS[c][0]}/">{CATS[c][1]}</a>' for c in p['_cats']) or '<a href="/blog/">Journal</a>'
        tags = ''.join(f'<span>{esc(t)}</span>' for t in p['tags'][:12])
        newer = posts[i - 1] if i > 0 else None
        older = posts[i + 1] if i + 1 < len(posts) else None
        pn = '<nav class="prevnext" aria-label="More posts">'
        pn += f'<a href="{older["_path"]}"><span>← Older</span><b>{esc(older["_title"])}</b></a>' if older else '<span></span>'
        pn += f'<a class="next" href="{newer["_path"]}"><span>Newer →</span><b>{esc(newer["_title"])}</b></a>' if newer else ''
        pn += '</nav>'
        related = [q for q in posts if q is not p and set(q['_cats']) & set(p['_cats'])][:3]
        rel = f'<section class="wrap section"><div class="section-head"><h2>Keep reading</h2><a class="more" href="/blog/">All posts →</a></div><div class="cards">{"".join(card(q) for q in related)}</div></section>' if related else ''
        desc = txt(BeautifulSoup(p.get('excerpt') or '', 'lxml').get_text(' ', strip=True))[:160] or None
        body = f'''<article>
<header class="narrow post-head">
<p class="meta">{catlinks}<time datetime="{p["_iso"]}">{p["_long"]}</time><span>By Jay Cassario</span></p>
<h1>{esc(p["_title"])}</h1>
</header>
<div class="prose post-body">
{content}
</div>
<div class="narrow">
{f'<div class="tags">{tags}</div>' if tags else ''}
<div class="author"><p><b style="color:var(--ink);font-family:var(--display);font-weight:500;font-size:18px">Jay Cassario</b><br>Leica Pro Photographer and owner of Twisted Oaks Studio. <a href="/about/" style="border-bottom:1px solid #777">More about me</a></p></div>
{pn}
</div>
</article>
{rel}'''
        write(p['_path'], page(p['_title'], body, p['_path'], desc, image=local_img(p['_img']) if p['_img'] else None, section='/blog/'))

def build_blog_index():
    per = 24
    groups = [('/blog/', 'Journal', posts, None)]
    for key, (slug, label) in CATS.items():
        ps = [p for p in posts if key in p['_cats']]
        if ps:
            groups.append((f'/blog/category/{slug}/', label, ps, slug))
    chips_all = [('/blog/', 'All', None)] + [(f'/blog/category/{s}/', l, s) for k, (s, l) in CATS.items() if any(k in p['_cats'] for p in posts)]
    for base, label, ps, slug in groups:
        pages = math.ceil(len(ps) / per)
        for n in range(pages):
            chunk = ps[n * per:(n + 1) * per]
            path = base if n == 0 else f'{base}page/{n + 1}/'
            chips = ''.join(f'<a class="pill{" on" if s == slug else ""}" href="{u}">{esc(l)}</a>' for u, l, s in chips_all)
            prev = (base if n == 1 else f'{base}page/{n}/') if n > 0 else None
            nxt = f'{base}page/{n + 2}/' if n + 1 < pages else None
            pager = '<nav class="pager" aria-label="Pages">' + (f'<a class="btn ghost" href="{prev}">← Newer posts</a>' if prev else '<span></span>') + (f'<a class="btn ghost" href="{nxt}">Older posts →</a>' if nxt else '') + '</nav>'
            kicker = f'Journal · {len(ps)} posts' if slug else f'{len(ps)} posts since 2013'
            body = f'''<section class="wrap page-head">
<p class="label">{kicker}{f" · page {n + 1} of {pages}" if pages > 1 else ""}</p>
<h1 class="display">{esc(label)}</h1>
</section>
<section class="wrap"><nav class="pills" aria-label="Categories" style="margin-bottom:48px">{chips}</nav>
<div class="cards">{"".join(card(p) for p in chunk)}</div>
{pager if pages > 1 else ''}
</section>'''
            write(path, page(label, body, path, section='/blog/'))

# ---------------------------------------------------------------- pages
PAGES = {p['url']: p for p in DATA['pages']}
RENAME = {
    '/jay-bio-1': '/about/', '/contact-foster': '/contact/', '/faq-foster': '/contact/', '/twisted-presets-home': '/presets/',
    '/twisted-preset-samples': '/presets/samples/', '/featured-artists': '/presets/featured-artists/',
    '/lr-preset-installation': '/presets/installation/', '/jay-cassario-education': '/education/',
}
SKIP = {'/home-foster', '/new-page-1', '/latest-more', '/featured-blog-summary', '/featured-more', '/personal', '/personal-more',
        '/slr-lounge', '/slr-lounge-more', '/gear-reviews', '/gear-reviews-more', '/menu', '/galleries', '/preset-store/twisted-lr-presets',
        '/video', '/blog', '/contact-foster', '/faq-foster'}
SHOWCASE = [('Leica', '/leica-galleries'), ('Panos', '/brenizer-method'), ('Drone', '/drone-1'), ('Double Exposures', '/dub-exp'),
            ('Film Scans', '/film-gallery-page'), ('Polaroids', '/polaroid'), ('Tilt-Shift', '/tiltshift'),
            ('Headshots', '/headshot-portfolio'), ('Environmental Portraits', '/environmental-portraits-page')]
SHOW_URLS = {u for _, u in SHOWCASE}
TITLES = {'/about/': 'About', '/faq/': 'FAQ', '/presets/': 'Twisted Presets', '/presets/samples/': 'Preset Samples',
          '/presets/featured-artists/': 'Featured Artists', '/presets/installation/': 'Installing the Presets', '/education/': 'Education & Workshops',
          '/press/': 'Press', '/my-tools/': 'My Gear'}
TITLES.update({path: name for name, path in ((n, u.rstrip('/') + '/') for n, u in SHOWCASE)})

def path_of(u):
    return RENAME.get(u, u.rstrip('/') + '/')

def page_cover(u):
    p = PAGES.get(u)
    if not p:
        return None
    if p['items']:
        return p['items'][0].get('image')
    return first_image(p['mainContent'])

def buy_box():
    label = f'Buy Twisted Presets{" — " + PRICE if PRICE else ""}'
    if CHECKOUT:
        btn = f'<a class="btn" href="{esc(CHECKOUT)}" rel="noopener">{esc(label)}</a>'
        note = 'Secure checkout by Stripe. Your download link appears right after payment.'
    else:
        btn = '<a class="btn" href="/contact/">Ask about Twisted Presets</a>'
        note = 'Online checkout is coming soon. Send a message and I’ll get you set up.'
    return f'<div class="buybox"><div><b>Twisted Presets</b><p>{note}</p></div>{btn}</div>'

def build_preset_thanks():
    if DOWNLOAD:
        body = f'<p>Thanks for your purchase! Download your presets below, then follow the <a href="/presets/installation/">installation guide</a>.</p><p class="cta"><a class="btn" href="{esc(DOWNLOAD)}">Download Twisted Presets</a></p>'
    else:
        body = '<p>Thanks for your purchase! Your download link will arrive by email shortly. Questions? <a href="/contact/">Send a message</a>.</p>'
    html_ = f'<section class="wrap page-head"><p class="label">Order complete</p><h1 class="display">Thank you!</h1></section><div class="prose post-body">{body}</div>'
    out = page('Thank you', html_, '/presets/thank-you/').replace('<head>', '<head>\n<meta name="robots" content="noindex">', 1)
    write('/presets/thank-you/', out)


# Photos to leave off specific pages: page address -> words in the photo's file name
HIDE_IMAGES = {'/press/': ['Oberwerth-logo', 'Badge_nominee_BLACK', 'educational-ambassador-line-logo-black'],
               '/about/': ['jay-cassario-photographer.webp'],
               '/education/': ['Workshop-Iceland-Hero-Image']}

# List items or paragraphs to leave off specific pages: page address -> words the item starts with
HIDE_TEXT = {'/about/': ['My first DSLR camera was a Nikon D60', 'I have 3 full breed Mainecoon cats', 'I only have one tattoo', 'PERSONAL GALLERIES']}

# List items to reword on specific pages: page address -> {words the item starts with: new wording}
REWORD = {'/about/': {
    'I am a Christian and grew up': 'I am a Christian and grew up in a strict christian family with my father being a deacon in our church.',
    'My wife and I had our first and only child': 'My wife and I had our first and only child, Luke Valentino Cassario, on September 30th, 2014, after 8 long years of fighting infertility.',
    'I have been on 3 missions trips to Guatemala': 'I have been on several missions trips to Guatemala, and sponsored a young Mayan girl for 5 years to help fund her schooling.',
}}

# Exact wording fixes on specific pages: page address -> [(old words, new words)]
FIX_WORDS = {'/about/': [('6 long difficult years of trying', '8 long difficult years of trying')]}

# Headings to swap for other content on specific pages: page address -> {heading text: replacement HTML}
SWAP_HEADINGS = {'/education/': {'5 Day Iceland Workshop': '<p class="lede" style="margin:0 auto 24px">Announcements coming soon.</p>'}}

# Pages whose two-photo galleries are before/after pairs (first photo = edited, second = RAW) -> shown as a drag slider
BEFORE_AFTER = {'/presets/'}

def before_after(content):
    soup = BeautifulSoup(content, 'lxml')
    for g in soup.select('div.gallery'):
        imgs = g.find_all('img')
        if len(imgs) != 2 or imgs[0].get('width') != imgs[1].get('width') or imgs[0].get('height') != imgs[1].get('height'):
            continue
        after, before = imgs
        w, h = after.get('width', '3'), after.get('height', '2')
        box = BeautifulSoup(
            f'<div class="ba" style="aspect-ratio:{w}/{h};width:min(100%,calc(82vh*{w}/{h}))">'
            f'<img src="{esc(after["src"])}" alt="After: edited with Twisted Presets" loading="lazy" decoding="async">'
            f'<div class="ba-before"><img src="{esc(before["src"])}" alt="Before: straight out of camera" loading="lazy" decoding="async"></div>'
            '<span class="ba-tag ba-l">Before</span><span class="ba-tag ba-r">After</span>'
            '<span class="ba-line" aria-hidden="true"><span class="ba-knob"></span></span>'
            '<input type="range" min="0" max="100" value="50" step="0.5" aria-label="Drag to compare before and after">'
            '</div>', 'lxml').div
        g.replace_with(box)
    body = soup.body
    return ''.join(str(c) for c in body.children) if body else content

def hide_images(content, path):
    if path in BEFORE_AFTER:
        content = before_after(content)
    for old, new in FIX_WORDS.get(path, []):
        content = content.replace(old, new)
    for head, new in SWAP_HEADINGS.get(path, {}).items():
        content = re.sub(r'<h([234])>\s*' + re.escape(head) + r'\s*</h\1>', new, content)
    names = HIDE_IMAGES.get(path, [])
    texts = HIDE_TEXT.get(path, [])
    reword = REWORD.get(path, {})
    if not names and not texts and not reword:
        return content
    soup = BeautifulSoup(content, 'lxml')
    for li in soup.find_all('li'):
        t = li.get_text(' ', strip=True)
        for start, new in reword.items():
            if t.startswith(start):
                li.clear()
                li.append(BeautifulSoup(f'<p><strong>{html.escape(new)}</strong></p>', 'lxml').p)
    for el in soup.find_all(['li', 'p', 'h2', 'h3', 'h4']):
        if el.parent is None:
            continue
        t = el.get_text(' ', strip=True)
        if any(t.startswith(x) for x in texts):
            (el if el.name == 'li' else (el.find_parent('li') or el)).decompose()
    for img in soup.find_all('img'):
        if any(n in img.get('src', '') for n in names):
            (img.find_parent('figure') or img.find_parent('a') or img).decompose()
    body = soup.body or soup
    return body.decode_contents()

def build_pages():
    nav_urls = {u for _, u in NAV}
    for u, p in PAGES.items():
        if u in SKIP:
            continue
        path = path_of(u)
        title = TITLES.get(path) or titlecase(p['title'])
        if u in ON_HOLD:
            hold = f'<section class="wrap page-head"><h1 class="display">{esc(title)}</h1><p class="lede">This page is being updated. {HOLD_NOTE.get(u, 'Check back soon, or browse the <a href="/blog/category/gear-reviews/" style="border-bottom:1px solid #777">gear reviews</a> in the meantime.')}</p></section>'
            write(path, page(title, hold, path).replace('<head>', '<head>\n<meta name="robots" content="noindex">', 1))
            continue
        if p['type'] == 'gallery':
            content = gallery_html([(i['image'], None) for i in p['items'] if i.get('image')], title)
        elif p['type'] == 'products':
            content = ''.join(f'<h2>{esc(i["title"])}</h2>' + (figure(i['image'], i['title']) if i.get('image') else '') + (convert(i.get('body') or '', i['title']) or clean_html(BeautifulSoup(i.get('description') or '', 'lxml'))) for i in p['items'])
            content = buy_box() + content
        else:
            content = convert(p['mainContent'], title)
        content = hide_images(content, path)
        if path in ('/presets/', '/presets/samples/', '/presets/featured-artists/'):
            content = buy_box() + content
        cover = page_cover(u)
        if cover and any(n in cover for n in HIDE_IMAGES.get(path, [])):
            m = re.search(r'<img[^>]+src="(/img/[^"]+)"', content)
            cover = m.group(1) if m else None
        if path in SHARE_IMAGES:
            cover = SHARE_IMAGES[path]
        body = f'''<section class="wrap page-head"><h1 class="display">{esc(title)}</h1></section>
<div class="prose post-body">
{content}
</div>'''
        sect = '/galleries/' if (u in SHOW_URLS or p['type'] == 'gallery') else (path if path in nav_urls else None)
        write(path, page(title, body, path, image=local_img(cover) if cover else None, section=sect))

# Hand-picked tile covers: gallery address -> image under static/img/covers/
# Share-preview image per page (what shows when the link is shared)
SHARE_IMAGES = {'/education/': '/img/1541568900444-H8Q9641AO0CW950VQT63/26722250928_36c105132c_k.webp'}

COVERS = {'/film-gallery-page': '/img/covers/film-scans.webp'}

def tile(name, u, i, wide_at=(0, 4)):
    cover = COVERS.get(u) or (page_cover('/leica-m') if u == '/leica-galleries' else page_cover(u))
    img = f'<img src="{esc(local_img(cover))}" alt="" loading="lazy">' if cover else ''
    return f'<a class="tile{" wide" if i in wide_at else ""}" href="{path_of(u)}">{img}<span>{esc(name)}</span></a>'

def build_galleries_index():
    tiles = ''.join(tile(n, u, i, wide_at=(0, 4, 8)) for i, (n, u) in enumerate(SHOWCASE))
    more = sorted([(titlecase(p['title']).replace('Gallery - ', ''), path_of(u)) for u, p in PAGES.items() if p['type'] == 'gallery' and u not in SHOW_URLS and u not in SKIP], key=lambda x: x[0].lower())
    body = f'''<section class="wrap page-head"><p class="label">Personal work</p><h1 class="display">Galleries</h1>
<p class="lede">Nine ways of seeing — from the Leica M to tilt-shift, film and the sky.</p></section>
<section class="wrap"><div class="mosaic">{tiles}</div></section>
<section class="wrap section"><div class="section-head"><h2>More galleries</h2><p>Shoots, trips and gear tests from the journal.</p></div>
<div class="pills">{"".join(f'<a class="pill" href="{u}">{esc(t)}</a>' for t, u in more)}</div></section>'''
    write('/galleries/', page('Galleries', body, '/galleries/', section='/galleries/'))

def hold_page(title, path, note):
    body = f'<section class="wrap page-head"><h1 class="display">{esc(title)}</h1><p class="lede">{note}</p></section>'
    write(path, page(title, body, path).replace('<head>', '<head>\n<meta name="robots" content="noindex">', 1))

def build_video():
    if '/video' in ON_HOLD:
        note = 'This page is being updated. Check back soon — for films and brand work, visit <a href="https://www.harbourmediaco.com" style="border-bottom:1px solid #777">Harbour Media</a>.'
        hold_page('Video', '/video/', note)
        for v in DATA['videoBlog']:
            hold_page(titlecase(v['title']), v['url'].rstrip('/') + '/', note)
        return
    vb = sorted(DATA['videoBlog'], key=lambda p: p['date'], reverse=True)
    cards = []
    for v in vb:
        path = v['url'].rstrip('/') + '/'
        t = titlecase(v['title'])
        content = convert(v['body'], t) or embed(iframe_from(v['body']))
        long, short, iso = fmt_date(v['date'])
        write(path, page(t, f'<article><header class="narrow post-head"><p class="meta"><a href="/video/">Video</a><time datetime="{iso}">{long}</time></p><h1>{esc(t)}</h1></header><div class="prose post-body">{content}</div></article>', path, section='/video/'))
        img = v.get('featuredImage') if 'squarespace-cdn.com' in (v.get('featuredImage') or '') else first_image(v['body'])
        ph = f'<div class="ph"><img src="{esc(local_img(img))}" alt="" loading="lazy"></div>' if img else ''
        cards.append(f'<a class="card" href="{path}">{ph}<span class="kicker">Video · {short}</span><h3>{esc(t)}</h3></a>')
    old = PAGES.get('/video')
    extra = convert(old['mainContent'], 'Video') if old else ''
    body = f'''<section class="wrap page-head"><p class="label">Films &amp; behind the scenes</p><h1 class="display">Video</h1>
<p class="lede">Short films, behind-the-scenes and how-tos. For client films and brand work, see <a href="https://www.harbourmediaco.com" style="border-bottom:1px solid #777">Harbour Media</a>.</p></section>
<div class="prose post-body">{extra}</div>
<section class="wrap section"><div class="section-head"><h2>Video journal</h2></div><div class="cards">{"".join(cards)}</div></section>'''
    write('/video/', page('Video', body, '/video/', section='/video/'))

def build_contact():
    body = f'''<section class="wrap page-head"><p class="label">Contact</p><h1 class="display">Let’s make something.</h1></section>
<section class="wrap"><div class="contact-box">
<div><p style="margin:0;font-size:17px;color:var(--muted)">Collaborations, workshops, brand work or just talking gear — send a note. Booking a wedding? Head to <a href="https://www.twistedoaksstudio.com" style="border-bottom:1px solid #777">Twisted Oaks Studio</a>.</p>
<div style="display:flex;flex-direction:column;gap:10px;font-size:17px">{MAIL if EMAIL else ''}{IG}</div></div>
<form class="form" id="contact-form" action="{esc(FORM)}" method="POST">
<input type="hidden" name="_subject" value="New message from jaycassario.com">
<input type="hidden" name="source" value="jaycassario.com">
<div class="row"><label>Name<input type="text" name="name" autocomplete="name" required></label><label>Email<input type="email" name="email" autocomplete="email" required></label></div>
<label>What’s this about?<select name="topic"><option>Collaboration</option><option>Workshops &amp; education</option><option>Presets</option><option>Press</option><option>Something else</option></select></label>
<label>Message<textarea name="message" rows="6" required></textarea></label>
<div><button class="btn" type="submit">Send message</button></div>
<p class="form-status" role="status"></p>
</form></div></section>'''
    write('/contact/', page('Contact', body, '/contact/', section='/contact/'))
    write('/contact/thanks/', page('Thanks', '<section class="wrap page-head"><p class="label">Message sent</p><h1 class="display">Thanks!</h1><p class="lede">I’ll get back to you soon.</p><p style="margin-top:32px"><a class="btn ghost" href="/">Back to the homepage</a></p></section>', '/contact/thanks/'))

# Legacy film section on the homepage. Set SHOW_FILM = True to bring it back.
SHOW_FILM = True
FILM = '''<section class="wrap section" id="legacy">
<div class="section-head" style="align-items:flex-end">
<div style="max-width:760px"><p class="label">Film · Leica SL2</p><h2 class="display film-title" style="margin-bottom:16px">Legacy</h2>
<p style="margin:0;font-size:18px;color:var(--muted)">A short film made for the Leica SL2 about why I picked up a camera in the first place — and the legacy every photograph carries.</p></div>
__MOREFILMS__
</div>
<div class="film" data-loop="/media/legacy-loop-1080p.mp4" data-full="/media/legacy-full-1080p.mp4">
<video autoplay muted loop playsinline preload="auto" poster="/media/legacy-poster.jpg" aria-label="Silent preview of the film Legacy"><source src="/media/legacy-loop-1080p.mp4" type="video/mp4"></video>
<div class="controls">
<button class="play" type="button"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13l11-6.5z"/></svg>Play the full film with sound</button>
<span class="muted"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H2v6h4l5 4z"/><path d="m23 9-6 6"/><path d="m17 9 6 6"/></svg>Muted preview</span>
</div>
</div>
</section>'''

def build_home():
    g = PAGES.get('/gallery-main-images')
    hero = HERO_IMAGE or (g['items'][0]['image'] if g and g['items'] else None)
    latest = posts[0]
    tiles = ''.join(tile(n, u, i) for i, (n, u) in enumerate(SHOWCASE[:6]))
    leica_img = page_cover('/leica-sl')
    body = f'''<section class="hero">
{f'<img src="{esc(local_img(hero))}" alt="Photograph by Jay Cassario" fetchpriority="high">' if hero else ''}
<div class="hero-copy"><div class="wrap">
<div><p class="tag">Leica Pro Photographer · Twisted Oaks Studio</p><h1 class="display">Observe.<br>Compose.<br>Capture.</h1></div>
<a class="newcard" href="{latest["_path"]}"><span>New on the journal</span><span>{esc(latest["_title"])} →</span></a>
</div></div>
</section>

{FILM.replace('__MOREFILMS__', '' if '/video' in ON_HOLD else '<a class="more" href="/video/">More films →</a>') if SHOW_FILM else ""}

<section class="wrap section">
<div class="section-head"><h2>From the journal</h2><a class="more" href="/blog/">All posts →</a></div>
<div class="cards">{"".join(card(p) for p in posts[1:4])}</div>
</section>

<section class="wrap section">
<div class="split">
<div class="ph">{f'<img src="{esc(local_img(leica_img))}" alt="" loading="lazy">' if leica_img else ''}</div>
<div class="txt"><p class="label" style="margin:0">Leica Pro Photographer</p>
<h2>Working side by side with Leica Camera USA.</h2>
<p>Field reviews, sample galleries and honest notes on the cameras and lenses I trust on wedding days and personal work.</p>
<div style="display:flex;flex-wrap:wrap;gap:14px;margin-top:8px"><a class="btn" href="/blog/category/gear-reviews/">Gear reviews</a>{'' if '/my-tools' in ON_HOLD else '<a class="btn ghost" href="/my-tools/">My kit</a>'}</div></div>
</div>
</section>

<section class="wrap section"><div class="boxes">
{'' if '/twisted-presets-home' in ON_HOLD else '<a class="box" href="/presets/"><span class="kicker">Shop</span><b>Twisted Presets</b><p>Lightroom presets, sample edits and featured artists.</p></a>'}
<a class="box" href="/education/"><span class="kicker">Learn</span><b>Workshops &amp; Education</b><p>Workshops, webinars and SLR Lounge features.</p></a>
<a class="box" href="https://www.harbourmediaco.com" rel="noopener"><span class="kicker">Motion</span><b>Video by Harbour Media</b><p>Films and brand work from Harbour Media Co.</p></a>
</div></section>'''
    write('/', page('Home', body, '/', over=True, image=HERO_SHARE))

def build_404():
    body = '<section class="wrap page-head"><p class="label">404</p><h1 class="display">Lost the light.</h1><p class="lede">That page isn’t here. Try the journal or the galleries.</p><p style="margin-top:32px;display:flex;gap:14px;flex-wrap:wrap"><a class="btn" href="/blog/">Journal</a><a class="btn ghost" href="/galleries/">Galleries</a></p></section>'
    open(os.path.join(OUT, '404.html'), 'w').write(page('Page not found', body, '/404'))

def build_meta():
    red = ['# Old Squarespace addresses -> new ones', '/home-foster / 301', '/menu /galleries/ 301',
           '/new-page-1 /blog/ 301', '/latest-more /blog/ 301', '/featured-blog-summary /blog/ 301', '/featured-more /blog/ 301', '/blog-summary /blog/ 301',
           '/personal /blog/category/personal/ 301', '/personal-more /blog/category/personal/ 301',
           '/slr-lounge /blog/category/slr-lounge/ 301', '/slr-lounge-more /blog/category/slr-lounge/ 301',
           '/gear-reviews /blog/category/gear-reviews/ 301', '/gear-reviews-more /blog/category/gear-reviews/ 301',
           '/preset-store /presets/ 301', '/preset-store/* /presets/ 301', '/products-foster /presets/ 301', '/products-foster/* /presets/ 301',
           '/cart / 302', '/search /blog/ 302', '/video-blog /video/ 301', '/videos /video/ 301']
    red += [f'{old} {new} 301' for old, new in RENAME.items()]
    open(os.path.join(OUT, '_redirects'), 'w').write('\n'.join(red) + '\n')
    open(os.path.join(OUT, '_headers'), 'w').write('/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n  X-Frame-Options: SAMEORIGIN\n\n/img/*\n  Cache-Control: public, max-age=31536000, immutable\n\n/assets/*\n  Cache-Control: public, max-age=604800\n\n/media/*\n  Cache-Control: public, max-age=2592000\n')
    urls = ['/', '/galleries/', '/blog/'] + ([] if '/video' in ON_HOLD else ['/video/']) + ['/contact/'] + [p['_path'] for p in posts] + [path_of(u) for u in PAGES if u not in SKIP and u not in ON_HOLD and not ('/video' in ON_HOLD and u == '/videos')]
    sm = ''.join(f'<url><loc>{SITE}{esc(u)}</loc></url>' for u in dict.fromkeys(urls))
    open(os.path.join(OUT, 'sitemap.xml'), 'w').write(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>\n')
    open(os.path.join(OUT, 'robots.txt'), 'w').write(f'User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n')

if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f in ('img', 'media'):
            continue
        fp = os.path.join(OUT, f)
        shutil.rmtree(fp) if os.path.isdir(fp) else os.remove(fp)
    shutil.copytree(os.path.join(ROOT, 'static'), OUT, dirs_exist_ok=True)
    build_posts(); build_blog_index(); build_pages(); build_galleries_index(); build_video(); build_contact(); build_preset_thanks(); build_home(); build_404(); build_meta()
    n = sum(len(fs) for _, _, fs in os.walk(OUT))
    print(f'built {len(posts)} posts, {len(PAGES)} pages -> {n} files; images not in manifest: {len(MISSING)}')
    if MISSING:
        open(os.path.join(ROOT, 'missing-images.txt'), 'w').write('\n'.join(sorted(MISSING)) + '\n')
