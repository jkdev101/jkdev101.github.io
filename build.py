"""Static site builder: compiles content/<category>/*.md into dist/ HTML + sitemap."""

from dataclasses import dataclass
from datetime import date
import html
from pathlib import Path
import shutil
import markdown
import yaml

from config import AFFILIATE_CTAS, CATEGORIES, settings


def _url(path: str) -> str:
    clean = "/" + path.lstrip("/")
    return f"{settings.base_path}{clean}"


@dataclass
class Post:
    title: str
    description: str
    category: str
    date_str: str
    tags: list[str]
    slug: str
    url: str
    body_html: str
    read_minutes: int


BASE_CSS = """
:root { --bg:#0b0f19; --card:#121826; --border:#1f2937; --text:#f3f4f6; --muted:#9ca3af; --accent:#38bdf8; }
* { box-sizing:border-box; }
body { margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); line-height:1.7; }
a { color:var(--accent); text-decoration:none; }
a:hover { text-decoration:underline; }
header { border-bottom:1px solid var(--border); background:#0f1624; }
.nav { max-width:1040px; margin:0 auto; padding:16px 20px; display:flex; flex-wrap:wrap; gap:16px; align-items:center; justify-content:space-between; }
.brand { font-weight:700; font-size:1.2rem; color:white; }
.links { display:flex; flex-wrap:wrap; gap:14px; font-size:0.95rem; }
main { max-width:1040px; margin:0 auto; padding:28px 20px; }
.hero { background:var(--card); border:1px solid var(--border); border-radius:14px; padding:28px; margin-bottom:28px; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(280px,1fr)); gap:18px; }
.card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px; display:flex; flex-direction:column; justify-content:space-between; }
.meta { font-size:0.82rem; color:var(--muted); margin-bottom:8px; }
.badge { display:inline-block; background:#1e293b; color:#cbd5e1; padding:2px 9px; border-radius:999px; font-size:0.75rem; margin-right:6px; }
article { max-width:780px; margin:0 auto; background:var(--card); border:1px solid var(--border); border-radius:14px; padding:28px; }
article h1 { line-height:1.25; margin-top:0; }
article h2 { margin-top:28px; color:#e0f2fe; }
article table { width:100%; border-collapse:collapse; margin:16px 0; }
article th, article td { border:1px solid var(--border); padding:8px 10px; text-align:left; }
.ad-slot { margin:22px 0; padding:14px; border:1px dashed #334155; border-radius:10px; text-align:center; color:var(--muted); font-size:0.82rem; }
.cta-box { margin:28px 0; padding:20px; background:linear-gradient(135deg,#0f172a,#172554); border:1px solid #1d4ed8; border-radius:12px; }
.cta-box h3 { margin:6px 0 8px; color:#f8fafc; }
.cta-box p { margin:0 0 14px; color:#cbd5e1; font-size:0.94rem; }
.cta-btn { display:inline-block; background:var(--accent); color:#0b0f19; font-weight:700; padding:10px 18px; border-radius:8px; text-decoration:none; }
.cta-btn:hover { opacity:0.9; text-decoration:none; }
.cta-note { margin-top:10px; font-size:0.75rem; color:var(--muted); }
footer { border-top:1px solid var(--border); margin-top:48px; padding:24px 20px; text-align:center; color:var(--muted); font-size:0.88rem; }
"""


def _adsense_head() -> str:
    if not settings.adsense_client_id:
        return ""
    cid = html.escape(settings.adsense_client_id)
    return f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={cid}" crossorigin="anonymous"></script>'


def _affiliate_cta(category: str) -> str:
    cta = AFFILIATE_CTAS.get(category)
    if not cta or not cta.get("url"):
        return ""
    return (
        f'<aside class="cta-box">'
        f'<span class="badge">{html.escape(cta.get("badge", "Recommended"))}</span>'
        f'<h3>{html.escape(cta["title"])}</h3>'
        f'<p>{html.escape(cta["description"])}</p>'
        f'<a class="cta-btn" href="{html.escape(cta["url"])}" rel="sponsored noopener noreferrer" target="_blank">'
        f'{html.escape(cta["button_text"])} &rarr;</a>'
        f'<div class="cta-note">Disclosure: Some links may be affiliate links, at no extra cost to you.</div>'
        f'</aside>'
    )


def _render_layout(title: str, description: str, content_html: str) -> str:
    nav_cats = "".join(f'<a href="{_url(f"/{slug}/")}">{info["name"]}</a>' for slug, info in CATEGORIES.items())
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} | {html.escape(settings.site_name)}</title>
  <meta name="description" content="{html.escape(description)}" />
  <meta name="google-site-verification" content="TULKYt3RUgMf32ZOzpOu1Zg8N_4RwyiGE_ylS8lD5ps" />
  {_adsense_head()}
  <style>{BASE_CSS}</style>
</head>
<body>
  <header>
    <div class="nav">
      <a class="brand" href="{_url("/")}">{html.escape(settings.site_name)}</a>
      <nav class="links">
        {nav_cats}
        <a href="{_url("/about/")}">About</a>
      </nav>
    </div>
  </header>
  <main>{content_html}</main>
  <footer>
    <p>&copy; {date.today().year} {html.escape(settings.site_name)} ·
      <a href="{_url("/about/")}">About</a> ·
      <a href="{_url("/privacy-policy/")}">Privacy Policy</a> ·
      <a href="{_url("/contact/")}">Contact</a>
    </p>
  </footer>
</body>
</html>"""


def _parse_post(md_path: Path, category: str) -> Post:
    raw = md_path.read_text(encoding="utf-8")
    meta: dict = {}
    body = raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) == 3:
            meta = yaml.safe_load(parts[1]) or {}
            body = parts[2].strip()

    slug = md_path.stem
    title = str(meta.get("title", slug.replace("-", " ").title()))
    description = str(meta.get("description", ""))
    date_str = str(meta.get("date", date.today().isoformat()))
    raw_tags = meta.get("tags") or []
    tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else [str(raw_tags)]
    words = len(body.split())
    read_minutes = max(1, round(words / 200))
    body_html = markdown.markdown(body, extensions=["tables", "fenced_code"])

    return Post(
        title=title,
        description=description,
        category=category,
        date_str=date_str,
        tags=tags,
        slug=slug,
        url=f"/{category}/{slug}/",
        body_html=body_html,
        read_minutes=read_minutes,
    )


def _post_card(p: Post) -> str:
    cat_name = CATEGORIES[p.category]["name"]
    return f"""<div class="card">
  <div>
    <div class="meta"><span class="badge">{html.escape(cat_name)}</span>{html.escape(p.date_str)} · {p.read_minutes} min read</div>
    <h3 style="margin:6px 0 8px;"><a href="{_url(p.url)}">{html.escape(p.title)}</a></h3>
    <p style="color:var(--muted);font-size:0.92rem;margin:0;">{html.escape(p.description)}</p>
  </div>
</div>"""


def build_site() -> int:
    if settings.dist_dir.exists():
        shutil.rmtree(settings.dist_dir)
    settings.dist_dir.mkdir(parents=True, exist_ok=True)

    posts: list[Post] = []
    for cat_slug in CATEGORIES:
        cat_dir = settings.content_dir / cat_slug
        if not cat_dir.exists():
            continue
        for md_file in cat_dir.glob("*.md"):
            posts.append(_parse_post(md_file, cat_slug))

    posts.sort(key=lambda p: p.date_str, reverse=True)

    # Home page
    cat_cards = "".join(
        f'<div class="card"><h3 style="margin-top:0;"><a href="{_url(f"/{slug}/")}">{info["name"]}</a></h3>'
        f'<p style="color:var(--muted);margin:0;">{info["description"]}</p></div>'
        for slug, info in CATEGORIES.items()
    )
    home_html = (
        f'<section class="hero"><h1 style="margin-top:0;">{html.escape(settings.site_name)}</h1>'
        f'<p style="color:var(--muted);margin-bottom:0;">Practical guides on AI Tools, Personal Finance, Tech Tutorials, and E-Commerce.</p></section>'
        f'<div class="grid" style="margin-bottom:32px;">{cat_cards}</div>'
        f'<h2>Latest Guides</h2><div class="grid">{"".join(_post_card(p) for p in posts[:12])}</div>'
    )
    (settings.dist_dir / "index.html").write_text(
        _render_layout("Home", "Practical guides on AI Tools, Personal Finance, Tech Tutorials, and E-Commerce.", home_html),
        encoding="utf-8",
    )

    # Category pages
    for cat_slug, info in CATEGORIES.items():
        cat_posts = [p for p in posts if p.category == cat_slug]
        cat_dir = settings.dist_dir / cat_slug
        cat_dir.mkdir(parents=True, exist_ok=True)
        cat_html = (
            f'<h1>{html.escape(info["name"])}</h1>'
            f'<p style="color:var(--muted);">{html.escape(info["description"])}</p>'
            f'<div class="grid">{"".join(_post_card(p) for p in cat_posts)}</div>'
        )
        (cat_dir / "index.html").write_text(
            _render_layout(info["name"], info["description"], cat_html),
            encoding="utf-8",
        )

    # Post pages
    for p in posts:
        post_dir = settings.dist_dir / p.category / p.slug
        post_dir.mkdir(parents=True, exist_ok=True)
        ad_block = '<div class="ad-slot">Advertisement</div>' if settings.adsense_client_id else ""
        tags_html = "".join(f'<span class="badge">#{html.escape(t)}</span>' for t in p.tags)
        art_html = (
            f'<article>'
            f'<div class="meta"><a href="{_url(f"/{p.category}/")}">{html.escape(CATEGORIES[p.category]["name"])}</a> · {html.escape(p.date_str)} · {p.read_minutes} min read</div>'
            f'<h1>{html.escape(p.title)}</h1>'
            f'{ad_block}'
            f'{p.body_html}'
            f'{_affiliate_cta(p.category)}'
            f'{ad_block}'
            f'<div style="margin-top:20px;">{tags_html}</div>'
            f'</article>'
        )
        (post_dir / "index.html").write_text(
            _render_layout(p.title, p.description, art_html),
            encoding="utf-8",
        )

    # Static compliance pages (required for Google AdSense)
    static_pages = {
        "about": (
            "About Us",
            f"<article><h1>About {html.escape(settings.site_name)}</h1>"
            f"<p>{html.escape(settings.site_name)} publishes practical, step-by-step guides across AI Tools, Personal Finance, Tech Tutorials, and E-Commerce.</p></article>",
        ),
        "privacy-policy": (
            "Privacy Policy",
            "<article><h1>Privacy Policy</h1>"
            "<p>We use standard web analytics and third-party advertising partners such as Google AdSense, which may use cookies to serve relevant ads. You may opt out of personalized advertising in Google Ad Settings.</p></article>",
        ),
        "contact": (
            "Contact",
            "<article><h1>Contact</h1>"
            "<p>For editorial inquiries, corrections, or partnership requests, please reach out via our GitHub repository or site contact email.</p></article>",
        ),
    }
    for slug, (title, body) in static_pages.items():
        pdir = settings.dist_dir / slug
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "index.html").write_text(_render_layout(title, title, body), encoding="utf-8")

    # sitemap.xml, robots.txt, ads.txt
    urls = [f"{settings.site_url}/"] + [f"{settings.site_url}/{c}/" for c in CATEGORIES] + [f"{settings.site_url}{p.url}" for p in posts]
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{html.escape(u)}</loc></url>\n" for u in urls)
        + "</urlset>\n"
    )
    (settings.dist_dir / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    (settings.dist_dir / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {settings.site_url}/sitemap.xml\n",
        encoding="utf-8",
    )
    if settings.adsense_client_id:
        pub_id = settings.adsense_client_id.replace("ca-", "")
        (settings.dist_dir / "ads.txt").write_text(
            f"google.com, {pub_id}, DIRECT, f08c47fec0942fa0\n",
            encoding="utf-8",
        )
    (settings.dist_dir / "googlea610356f0fe17eeb.html").write_text(
        "google-site-verification: googlea610356f0fe17eeb.html\n",
        encoding="utf-8",
    )

    print(f"Built {len(posts)} posts into {settings.dist_dir}/")
    return len(posts)


if __name__ == "__main__":
    build_site()
