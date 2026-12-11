# jaycassario.com

Jay Cassario's portfolio and journal. Plain static site, hosted on Cloudflare Pages.

## How it's put together

- `content/jaycassario-content.json` — every post and page, exported from Squarespace (Dec 2026)
- `content/img-manifest.json` — maps each original Squarespace photo to its file in `dist/img/`
- `static/` — styles, scripts, favicon and the Legacy film (`static/media/`)
- `build.py` — turns the content into the site in `dist/`
- `dist/` — the finished site that Cloudflare publishes (build output is committed)

Old Squarespace addresses keep working: posts stay at `/blog/...`, pages keep their paths, and renamed pages redirect (see `dist/_redirects`).

## Rebuilding

```
pip install beautifulsoup4 lxml pillow
python3 build.py
```

## Cloudflare settings

Deployed as a Cloudflare Worker with static assets (`wrangler.jsonc` points at `dist/`).

- Build command: *(none)*
- Deploy command: `npx wrangler deploy`

## Limits to remember

Cloudflare allows up to 20,000 static files per deploy and 25 MB per file.
