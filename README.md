# md-site-gen

A static site generator that turns Markdown files into a complete
website — blog index, per-post pages, tag pages, an RSS feed and a
sitemap. It is written in pure Python (3.10+) using **only the
standard library**: the Markdown parser and the template engine are
implemented from scratch in this repository, so there is nothing to
`pip install` and nothing to break when a dependency changes.

## Features

- **Markdown parser from scratch** — headings, emphasis, links,
  images, fenced code blocks, nested lists, blockquotes, tables and
  horizontal rules, with proper HTML escaping throughout.
- **Front matter** — `title`, `date`, `tags`, `draft` and `slug`
  per post; posts without front matter still work.
- **Template engine from scratch** — `{{ var }}` substitution
  (escaped, with a `| raw` filter), `{% for %}` loops with
  `loop.index`, and `{% if %}` conditionals with `==` / `!=`
  comparisons. Loops and conditionals nest.
- **Complete site output** — one page per post, a newest-first blog
  index, a page per tag, `rss.xml` (RSS 2.0, RFC 822 dates) and
  `sitemap.xml` (with `lastmod`).
- **Static assets** copied verbatim (binary-safe) from `assets/`.
- **Incremental rebuilds** — unchanged posts are skipped based on
  file modification times; the build reports rendered/skipped counts.
- **CLI** with `init`, `build` and `serve` commands, plus a small
  Python API (`build()`, `init_site()`, `markdown_to_html()`,
  `render_template()`).

## Quickstart

```bash
# 1. Scaffold a new site (site.json, sample posts, templates, CSS)
python3 -m mdsitegen init mysite

# 2. Build it
python3 -m mdsitegen build --src mysite --out mysite/_site

# 3. Preview it locally
python3 -m mdsitegen serve --out mysite/_site --port 8000
# -> open http://127.0.0.1:8000/
```

Run these commands from the repository root (or install the package
with `pip install .` to get the `mdsitegen` console script). Building
again only re-renders posts that changed:

```
Built 2 post(s): 0 rendered, 2 skipped (up to date), 0 draft(s) excluded -> mysite/_site
```

## Site layout

```
mysite/
  site.json            site configuration (see below)
  content/             your posts, one .md file each
    hello-world.md
  templates/           HTML templates
    base.html          page shell (header/footer) wrapping every page
    post.html          a single post
    index.html         the blog index
    tag.html           a per-tag listing
  assets/              copied as-is to <out>/assets/
    style.css
```

The build writes:

```
_site/
  index.html           blog index, newest post first
  <slug>.html          one page per published post
  tags/<tag>.html      one page per tag, plus tags/index.html
  rss.xml              RSS 2.0 feed
  sitemap.xml          sitemap for search engines
  assets/              your static files
```

## Configuration — `site.json`

```json
{
  "title": "My Site",
  "base_url": "http://localhost:8000",
  "author": "Your Name",
  "description": "A site built with md-site-gen."
}
```

| Key           | Meaning                                             | Default                     |
| ------------- | --------------------------------------------------- | --------------------------- |
| `title`       | Site title shown in templates, RSS and the sitemap  | `"My Site"`                 |
| `base_url`    | Absolute base URL used in RSS/sitemap links         | `"http://localhost:8000"`   |
| `author`      | Shown in the footer and as the feed's editor        | `""`                        |
| `description` | Site description for the index and RSS channel      | `"A site built with..."`    |

Pass `--config path/to/site.json` to `build` to use a config file
from somewhere else. A missing config file is fine — the defaults
above are used.

## Writing posts — front matter

Each file in `content/` is a post. An optional front-matter block
between `---` lines at the very top sets its metadata:

```markdown
---
title: My First Post
date: 2024-01-15
tags: [python, web]
draft: false
slug: my-first-post
---

# My First Post

Post body in Markdown...
```

| Key     | Format                                              | Notes                                             |
| ------- | --------------------------------------------------- | ------------------------------------------------- |
| `title` | text                                                | Falls back to the first `#` heading, then filename |
| `date`  | `YYYY-MM-DD`                                        | Drives sorting, RSS `pubDate` and sitemap `lastmod`; falls back to the file's modification date |
| `tags`  | `a, b, c` or `[a, b, c]`                            | Each tag gets a page under `tags/`                |
| `draft` | `true` / `false`                                    | Drafts are excluded from pages, index, tags, RSS and sitemap |
| `slug`  | text                                                | Output filename is `<slug>.html`; defaults to the filename (slugified) |

Unknown keys are kept as strings and are available to templates
through the post metadata, so you can add your own fields.

## Markdown support

| Construct        | Syntax                                   | Output                                        |
| ---------------- | ---------------------------------------- | --------------------------------------------- |
| Headings         | `#` … `######`                           | `<h1>` … `<h6>`                               |
| Paragraphs       | blank-line separated text                | `<p>`                                         |
| Bold             | `**text**` or `__text__`                 | `<strong>`                                    |
| Italic           | `*text*` or `_text_`                     | `<em>`                                        |
| Inline code      | `` `code` ``                             | `<code>` — markup inside stays literal        |
| Links            | `[text](url)`                            | `<a href="url">`                              |
| Images           | `![alt](url)`                            | `<img src="url" alt="alt">`                   |
| Code blocks      | ` ```python ` … ` ``` `                  | `<pre><code class="language-python">`         |
| Unordered lists  | `-`, `*` or `+` items                    | `<ul>`                                        |
| Ordered lists    | `1.` / `1)` items                        | `<ol>`                                        |
| Nested lists     | indent items by 2+ spaces                | nested `<ul>`/`<ol>` inside `<li>`            |
| Blockquotes      | `> text`                                 | `<blockquote>` (inner Markdown is parsed)     |
| Tables           | pipe rows + `---` separator, `:---:` etc.| `<table>` with `text-align` from `:` markers  |
| Horizontal rules | `---`, `***` or `___`                    | `<hr>`                                        |

Safety: raw HTML in a post is **escaped, not passed through** —
`<script>` in your Markdown renders as visible text. Code (inline
and fenced) is escaped too, and link/image URLs are escaped for
attribute use. The only unescaped HTML in the output is what the
generator itself produces (plus `| raw` template output, below).

## Template syntax

Templates live in `templates/`. `base.html` is the page shell: page
templates (`post.html`, `index.html`, `tag.html`) render first and
their result is inserted into the base template as
`{{ content | raw }}`. A page template that already starts with
`<!DOCTYPE html>` or `<html>` is used as a full page instead.

### Variables

```
{{ post.title }}          HTML-escaped substitution
{{ content | raw }}       unescaped (trusted HTML only)
{{ site.title }}          dotted lookup into dicts/objects
{{ missing }}             undefined variables render as ""
```

Available variables depend on the page:

- **Every page:** `site` (the config dict), `site_title`,
  `site_description`, `site_author`, `base_url`, `page_title`,
  and `root` (`""` for top-level pages, `"../"` for tag pages —
  use it to prefix links like `{{ root }}assets/style.css`).
- **Post pages:** `post` (`title`, `slug`, `url`, `date`, `tags`
  as `{name, slug, url}` dicts, `excerpt`), plus `title`, `date`,
  `tags` and `content` (the rendered post HTML).
- **Index page:** `posts` — every published post, newest first.
- **Tag pages:** `tag` (`name`, `slug`, `count`) and `posts`
  (only the posts carrying that tag, newest first).
- **Tags index:** `tags` — all tags with their post counts.

### Loops

```
{% for post in posts %}
  <h2>{{ loop.index }}. <a href="{{ root }}{{ post.url }}">{{ post.title }}</a></h2>
{% endfor %}
```

Inside a loop, `loop.index` (1-based), `loop.index0`,
`loop.first`, `loop.last` and `loop.length` are available. Loops
nest, and looping over a missing or empty value renders nothing.

### Conditionals

```
{% if post.tags %}Tagged{% else %}Untagged{% endif %}
{% if site.author %}by {{ site.author }}{% endif %}
{% if post.title == "Hello World" %}the first post{% endif %}
{% if status != "draft" %}published{% endif %}
{% if not flag %}off{% endif %}
```

A condition is a variable (truthiness test), `not <variable>`, or
`<operand> == <operand>` / `<operand> != <operand>` where an operand
is a variable, a quoted string, a number, or `true`/`false`.
Conditionals nest and combine freely with loops.

## Incremental rebuilds

Rebuilding is cheap. For each post, the builder compares
modification times: if the post's `.md` file, every template and
`site.json` are all older than (or as old as) the existing output
page, the page is left untouched and counted as *skipped*. Touching
a template or the config therefore re-renders every post, while
editing one post re-renders only that post. The index, tag pages,
`rss.xml` and `sitemap.xml` are always regenerated (they depend on
the whole post set), and assets are always copied. `build()` returns
`{"rendered": ..., "skipped": ..., "total": ..., "drafts": ...}`
so scripts and tests can assert on the counts.

## Python API

```python
from mdsitegen import build, init_site, markdown_to_html, render_template

init_site("mysite")
stats = build("mysite", "mysite/_site")
print(stats["rendered"], stats["skipped"])

html = markdown_to_html("# Hi\n\nSome **bold** text.")
page = render_template("Hello {{ name }}!", {"name": "World"})
```

For serving, `mdsitegen.cli.make_server(out_dir, port=0)` returns a
`ThreadingHTTPServer` you can run in a thread and shut down cleanly
(the test suite uses exactly this).

## Project layout

```
md-site-gen/
  mdsitegen/
    __init__.py      public API exports
    __main__.py      python3 -m mdsitegen entry point
    markdown.py      Markdown -> HTML parser (blocks + inline)
    frontmatter.py   front-matter parsing and title fallback
    template.py      template engine (variables, loops, conditionals)
    builder.py       site builder, RSS/sitemap, init scaffold
    cli.py           argparse CLI: build / init / serve
  tests/
    test_markdown.py parser + front-matter tests
    test_template.py template engine tests
    test_builder.py  end-to-end build, feeds, incremental, CLI tests
  pyproject.toml
  README.md
```

## Testing

The test suite uses only the standard-library `unittest` runner:

```bash
python3 -m unittest discover -v
```

It covers every Markdown construct (including nesting, tables and
escaping), front-matter parsing and fallbacks, template variables /
loops / conditionals / nesting, and full end-to-end builds in
temporary directories — page output, newest-first ordering, draft
exclusion, tag pages, RSS and sitemap XML validity, binary-safe
asset copying, incremental skip behaviour, the CLI, and actually
serving the built site over HTTP.

## Limitations

- This is a deliberately small Markdown subset, **not full
  CommonMark**: no setext (`===`) headings, no reference-style
  links, no footnotes, no raw-HTML passthrough (by design — raw
  HTML is escaped), and list items are single-paragraph.
- The template engine has no includes, inheritance blocks or
  filters beyond `| raw` / `| escape`; `base.html` wrapping covers
  the common layout case.
- Dates are date-only (`YYYY-MM-DD`); RSS timestamps are midnight
  UTC on that date.
- One flat post collection: all posts live directly in `content/`
  and render to `<slug>.html` at the site root.

## License

MIT.
