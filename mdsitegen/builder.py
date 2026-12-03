"""Site builder: Markdown posts in, a complete static site out.

Layout expected under the source directory::

    site.json            (optional config)
    content/*.md         (posts with optional front matter)
    templates/*.html     (base.html, post.html, index.html, tag.html)
    assets/              (copied verbatim to <out>/assets/)

Output::

    <out>/index.html         blog index, newest first
    <out>/<slug>.html        one page per published post
    <out>/tags/<tag>.html    one page per tag (+ tags/index.html)
    <out>/rss.xml            RSS 2.0 feed
    <out>/sitemap.xml        sitemap with lastmod dates
    <out>/assets/...         copied static files

Incremental rebuilds: a post page is re-rendered only when its
source file, any template, or the config is newer than the existing
output page.  Index, tag pages, RSS and the sitemap are always
regenerated.  ``build()`` returns a stats dict with ``rendered`` and
``skipped`` counts so callers (and tests) can verify the behaviour.
"""

from __future__ import annotations

import json
import re
import shutil
import xml.sax.saxutils
from datetime import date, datetime, time, timezone
from email.utils import format_datetime
from pathlib import Path

from .frontmatter import extract_title, parse_front_matter
from .markdown import markdown_to_html
from .template import Template

__all__ = [
    "build",
    "init_site",
    "load_config",
    "slugify",
    "DEFAULT_CONFIG",
    "DEFAULT_TEMPLATES",
]

DEFAULT_CONFIG = {
    "title": "My Site",
    "base_url": "http://localhost:8000",
    "author": "",
    "description": "A site built with md-site-gen.",
}

# Fallback templates used when the source dir has none.  The scaffold
# written by init_site() ships the same ideas as editable files.
DEFAULT_TEMPLATES = {
    "base": """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ page_title }} - {{ site.title }}</title>
<link rel="stylesheet" href="{{ root }}assets/style.css">
</head>
<body>
<header><a href="{{ root }}index.html">{{ site.title }}</a></header>
<main>
{{ content | raw }}
</main>
<footer>Built with md-site-gen{% if site.author %} by {{ site.author }}{% endif %}</footer>
</body>
</html>
""",
    "post": """<article>
<h1>{{ post.title }}</h1>
<p class="meta">{{ post.date }}{% if post.tags %} - {% for tag in post.tags %}<a href="{{ root }}tags/{{ tag.slug }}.html">{{ tag.name }}</a> {% endfor %}{% endif %}</p>
{{ content | raw }}
</article>
""",
    "index": """<h1>{{ site.title }}</h1>
<p>{{ site.description }}</p>
{% for post in posts %}<article>
<h2><a href="{{ root }}{{ post.url }}">{{ post.title }}</a></h2>
<p class="meta">{{ post.date }}</p>
<p>{{ post.excerpt }}</p>
</article>
{% endfor %}""",
    "tag": """<h1>Posts tagged {{ tag.name }}</h1>
{% for post in posts %}<article>
<h2><a href="{{ root }}{{ post.url }}">{{ post.title }}</a></h2>
<p class="meta">{{ post.date }}</p>
<p>{{ post.excerpt }}</p>
</article>
{% endfor %}""",
    "tags_index": """<h1>Tags</h1>
<ul>
{% for tag in tags %}<li><a href="{{ tag.slug }}.html">{{ tag.name }}</a> ({{ tag.count }})</li>
{% endfor %}</ul>
""",
}


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "post"


def load_config(src: Path, config_path: str | Path | None = None) -> dict:
    """Load site.json (explicit path wins), merged over the defaults."""
    config = dict(DEFAULT_CONFIG)
    path: Path | None = None
    if config_path is not None:
        path = Path(config_path)
    elif (src / "site.json").is_file():
        path = src / "site.json"
    if path is not None and path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            config.update({k: v for k, v in data.items() if v is not None})
    config["base_url"] = str(config.get("base_url", "")).rstrip("/")
    return config


def _parse_date(value: str, fallback: date) -> date:
    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return fallback


def _rfc822(d: date) -> str:
    dt = datetime.combine(d, time.min, tzinfo=timezone.utc)
    return format_datetime(dt, usegmt=True)


def _excerpt(body_html: str, limit: int = 200) -> str:
    text = re.sub(r"<[^>]+>", " ", body_html)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + "..."
    return text


class _Post:
    __slots__ = (
        "source", "slug", "title", "date", "tags", "draft",
        "body", "metadata", "html", "excerpt",
    )

    def __init__(self, source: Path, metadata: dict, body: str) -> None:
        self.source = source
        self.metadata = metadata
        self.body = body
        raw_slug = metadata.get("slug") or source.stem
        self.slug = slugify(str(raw_slug))
        self.title = extract_title(metadata, body, source.name)
        fallback = datetime.fromtimestamp(
            source.stat().st_mtime, tz=timezone.utc
        ).date()
        self.date = _parse_date(str(metadata.get("date", "")), fallback)
        self.tags = [str(t) for t in metadata.get("tags", [])]
        self.draft = bool(metadata.get("draft", False))
        self.html = ""
        self.excerpt = ""

    @property
    def url(self) -> str:
        return f"{self.slug}.html"

    def tag_dicts(self) -> list[dict]:
        return [
            {"name": t, "slug": slugify(t), "url": f"tags/{slugify(t)}.html"}
            for t in self.tags
        ]

    def as_dict(self) -> dict:
        return {
            "title": self.title,
            "slug": self.slug,
            "url": self.url,
            "date": self.date.isoformat(),
            "tags": self.tag_dicts(),
            "excerpt": self.excerpt,
            "draft": self.draft,
        }


def _load_templates(src: Path) -> tuple[dict[str, Template], float]:
    """Load templates/*.html over the built-in defaults.

    Returns the template map and the newest template mtime (0.0 when
    only built-in defaults are in use).
    """
    sources = dict(DEFAULT_TEMPLATES)
    newest = 0.0
    tdir = src / "templates"
    if tdir.is_dir():
        for path in sorted(tdir.glob("*.html")):
            sources[path.stem] = path.read_text(encoding="utf-8")
            newest = max(newest, path.stat().st_mtime)
    return {name: Template(text) for name, text in sources.items()}, newest


def _render_page(templates: dict[str, Template], name: str, context: dict) -> str:
    """Render a page template, wrapping it in base.html when present."""
    inner = templates[name].render(context)
    base = templates.get("base")
    if base is None or name == "base":
        return inner
    if inner.lstrip().lower().startswith(("<!doctype", "<html")):
        return inner  # template is already a full page
    wrapped = dict(context)
    wrapped["content"] = inner
    return base.render(wrapped)


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _build_rss(config: dict, posts: list[_Post]) -> str:
    esc = xml.sax.saxutils.escape
    base = config["base_url"]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0">',
        "<channel>",
        f"<title>{esc(str(config['title']))}</title>",
        f"<link>{esc(base + '/')}</link>",
        f"<description>{esc(str(config.get('description', '')))}</description>",
    ]
    if config.get("author"):
        lines.append(f"<managingEditor>{esc(str(config['author']))}</managingEditor>")
    for post in posts:
        link = f"{base}/{post.url}"
        lines += [
            "<item>",
            f"<title>{esc(post.title)}</title>",
            f"<link>{esc(link)}</link>",
            f'<guid isPermaLink="true">{esc(link)}</guid>',
            f"<pubDate>{_rfc822(post.date)}</pubDate>",
            f"<description>{esc(post.excerpt)}</description>",
            "</item>",
        ]
    lines += ["</channel>", "</rss>", ""]
    return "\n".join(lines)


def _build_sitemap(config: dict, posts: list[_Post],
                   tag_slugs: list[str]) -> str:
    esc = xml.sax.saxutils.escape
    base = config["base_url"]
    today = date.today().isoformat()
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        "<url>",
        f"<loc>{esc(base + '/')}</loc>",
        f"<lastmod>{today}</lastmod>",
        "</url>",
    ]
    for post in posts:
        lines += [
            "<url>",
            f"<loc>{esc(base + '/' + post.url)}</loc>",
            f"<lastmod>{post.date.isoformat()}</lastmod>",
            "</url>",
        ]
    for slug in sorted(tag_slugs):
        lines += [
            "<url>",
            f"<loc>{esc(base + '/tags/' + slug + '.html')}</loc>",
            f"<lastmod>{today}</lastmod>",
            "</url>",
        ]
    lines += ["</urlset>", ""]
    return "\n".join(lines)


def build(src: str | Path, out: str | Path,
          config_path: str | Path | None = None) -> dict:
    """Build the site in *src* into *out*; return a stats dict."""
    src = Path(src)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    config = load_config(src, config_path)
    config_mtime = 0.0
    cfg_file = Path(config_path) if config_path else src / "site.json"
    if cfg_file.is_file():
        config_mtime = cfg_file.stat().st_mtime

    templates, template_mtime = _load_templates(src)

    content_dir = src / "content" if (src / "content").is_dir() else src
    posts: list[_Post] = []
    drafts = 0
    for md_path in sorted(content_dir.glob("*.md")):
        metadata, body = parse_front_matter(
            md_path.read_text(encoding="utf-8")
        )
        post = _Post(md_path, metadata, body)
        if post.draft:
            drafts += 1
            continue
        post.html = markdown_to_html(body)
        post.excerpt = _excerpt(post.html)
        posts.append(post)

    # Newest first; title breaks ties deterministically.
    posts.sort(key=lambda p: (p.date, p.title), reverse=True)

    site_ctx = {
        "site": config,
        "site_title": config["title"],
        "site_description": config.get("description", ""),
        "site_author": config.get("author", ""),
        "base_url": config["base_url"],
    }

    rendered = 0
    skipped = 0
    for post in posts:
        out_path = out / post.url
        fresh = (
            out_path.is_file()
            and post.source.stat().st_mtime <= out_path.stat().st_mtime
            and template_mtime <= out_path.stat().st_mtime
            and config_mtime <= out_path.stat().st_mtime
        )
        if fresh:
            skipped += 1
            continue
        context = dict(site_ctx)
        context.update({
            "post": post.as_dict(),
            "title": post.title,
            "page_title": post.title,
            "date": post.date.isoformat(),
            "tags": post.tag_dicts(),
            "content": post.html,
            "root": "",
        })
        _write(out_path, _render_page(templates, "post", context))
        rendered += 1

    post_dicts = [p.as_dict() for p in posts]

    # Index (always regenerated)
    context = dict(site_ctx)
    context.update({
        "posts": post_dicts,
        "page_title": "Home",
        "title": config["title"],
        "root": "",
    })
    _write(out / "index.html", _render_page(templates, "index", context))

    # Tag pages (always regenerated)
    tags_map: dict[str, dict] = {}
    for post in posts:
        for tag in post.tags:
            slug = slugify(tag)
            entry = tags_map.setdefault(
                slug, {"name": tag, "slug": slug, "posts": []}
            )
            entry["posts"].append(post.as_dict())
    for slug, entry in sorted(tags_map.items()):
        context = dict(site_ctx)
        context.update({
            "tag": {"name": entry["name"], "slug": slug,
                    "count": len(entry["posts"])},
            "posts": entry["posts"],
            "page_title": f"Tag: {entry['name']}",
            "root": "../",
        })
        _write(out / "tags" / f"{slug}.html",
               _render_page(templates, "tag", context))
    context = dict(site_ctx)
    context.update({
        "tags": [
            {"name": e["name"], "slug": s, "count": len(e["posts"])}
            for s, e in sorted(tags_map.items())
        ],
        "page_title": "Tags",
        "root": "../",
    })
    _write(out / "tags" / "index.html",
           _render_page(templates, "tags_index", context))

    # Feeds (always regenerated)
    _write(out / "rss.xml", _build_rss(config, posts))
    _write(out / "sitemap.xml", _build_sitemap(config, posts, list(tags_map)))

    # Static assets: copy as-is (binary safe)
    assets_copied = 0
    assets_dir = src / "assets"
    if assets_dir.is_dir():
        for asset in sorted(assets_dir.rglob("*")):
            if asset.is_file():
                dest = out / "assets" / asset.relative_to(assets_dir)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(asset, dest)
                assets_copied += 1

    return {
        "rendered": rendered,
        "skipped": skipped,
        "total": len(posts),
        "drafts": drafts,
        "posts": [p.slug for p in posts],
        "tags": sorted(tags_map),
        "assets_copied": assets_copied,
        "output_dir": str(out),
    }


# ---------------------------------------------------------------------------
# Scaffold (init)
# ---------------------------------------------------------------------------

_SAMPLE_POST_1 = """---
title: Hello World
date: 2024-01-15
tags: [intro, python]
draft: false
---

Welcome to my **new site**, built with *md-site-gen*. It turns plain
Markdown files into a fast static website - no database, no server code.

## What you can do

- Write posts in Markdown
- Tag them and get per-tag pages for free
- Publish with one `build` command

> Static sites are simple, secure and easy to host anywhere.
"""

_SAMPLE_POST_2 = """---
title: Markdown Cheatsheet
date: 2024-02-01
tags: intro, markdown
draft: false
---

A quick tour of the syntax this generator understands, from
[links](https://example.com) to tables.

```python
def greet(name):
    return f"Hello, {name}!"
```

| Feature | Supported |
| :--- | ---: |
| Tables | yes |
| Code blocks | yes |

1. First item
2. Second item
   - nested note

---

That is all for now.
"""

_SAMPLE_CSS = """/* md-site-gen default theme */
:root { color-scheme: light; }
body {
  font-family: system-ui, -apple-system, "Segoe UI", sans-serif;
  line-height: 1.6;
  color: #1a1a1a;
  background: #fdfdfd;
  max-width: 44rem;
  margin: 0 auto;
  padding: 1rem;
}
header a { font-weight: 700; text-decoration: none; color: inherit; }
h1, h2, h3 { line-height: 1.25; }
.meta { color: #666; font-size: 0.9rem; }
pre {
  background: #f4f4f4;
  padding: 0.75rem;
  overflow-x: auto;
  border-radius: 0.375rem;
}
code { font-family: ui-monospace, Consolas, monospace; font-size: 0.92em; }
table { border-collapse: collapse; }
th, td { border: 1px solid #ddd; padding: 0.35rem 0.6rem; }
blockquote { border-left: 3px solid #ccc; margin-left: 0; padding-left: 1rem; color: #444; }
footer { margin-top: 3rem; color: #888; font-size: 0.85rem; }
"""


def init_site(dest: str | Path) -> Path:
    """Scaffold a new site in *dest* and return the destination path."""
    dest = Path(dest)
    (dest / "content").mkdir(parents=True, exist_ok=True)
    (dest / "templates").mkdir(parents=True, exist_ok=True)
    (dest / "assets").mkdir(parents=True, exist_ok=True)

    config = {
        "title": "My Site",
        "base_url": "http://localhost:8000",
        "author": "Your Name",
        "description": "A site built with md-site-gen.",
    }
    _write(dest / "site.json", json.dumps(config, indent=2) + "\n")
    _write(dest / "content" / "hello-world.md", _SAMPLE_POST_1)
    _write(dest / "content" / "markdown-cheatsheet.md", _SAMPLE_POST_2)
    for name in ("base", "post", "index", "tag"):
        _write(dest / "templates" / f"{name}.html", DEFAULT_TEMPLATES[name])
    _write(dest / "assets" / "style.css", _SAMPLE_CSS)
    return dest
