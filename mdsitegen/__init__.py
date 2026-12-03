"""md-site-gen: a static site generator from Markdown, stdlib only."""

from .builder import build, init_site, load_config, slugify
from .frontmatter import extract_title, parse_front_matter
from .markdown import markdown_to_html, parse_inline
from .template import Template, TemplateError, render_template

__version__ = "1.0.0"

__all__ = [
    "__version__",
    "markdown_to_html",
    "parse_inline",
    "parse_front_matter",
    "extract_title",
    "Template",
    "TemplateError",
    "render_template",
    "build",
    "init_site",
    "load_config",
    "slugify",
]
