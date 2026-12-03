"""Tests for the Markdown parser and front-matter parsing."""

import unittest

from mdsitegen.frontmatter import extract_title, parse_front_matter
from mdsitegen.markdown import markdown_to_html, parse_inline


class TestHeadingsAndParagraphs(unittest.TestCase):
    def test_heading_levels(self):
        self.assertEqual(markdown_to_html("# One"), "<h1>One</h1>")
        self.assertEqual(markdown_to_html("### Three"), "<h3>Three</h3>")
        self.assertEqual(markdown_to_html("###### Six"), "<h6>Six</h6>")

    def test_heading_with_inline_markup(self):
        self.assertIn("<h2>A <strong>bold</strong> title</h2>",
                      markdown_to_html("## A **bold** title"))

    def test_paragraph(self):
        self.assertEqual(markdown_to_html("Hello world."),
                         "<p>Hello world.</p>")

    def test_paragraphs_separated_by_blank_line(self):
        html = markdown_to_html("First.\n\nSecond.")
        self.assertEqual(html, "<p>First.</p>\n<p>Second.</p>")

    def test_multiline_paragraph_joins(self):
        self.assertEqual(markdown_to_html("line one\nline two"),
                         "<p>line one line two</p>")


class TestInline(unittest.TestCase):
    def test_bold_and_italic(self):
        self.assertEqual(parse_inline("**bold**"), "<strong>bold</strong>")
        self.assertEqual(parse_inline("*italic*"), "<em>italic</em>")
        self.assertEqual(parse_inline("__bold__"), "<strong>bold</strong>")

    def test_bold_inside_text(self):
        self.assertEqual(parse_inline("a **b** c"),
                         "a <strong>b</strong> c")

    def test_inline_code(self):
        self.assertEqual(parse_inline("use `x = 1` here"),
                         "use <code>x = 1</code> here")

    def test_code_span_protects_markup(self):
        # Markup inside backticks must stay literal.
        self.assertEqual(parse_inline("`**not bold**`"),
                         "<code>**not bold**</code>")
        self.assertEqual(parse_inline("`<b>tag</b>`"),
                         "<code>&lt;b&gt;tag&lt;/b&gt;</code>")

    def test_link(self):
        self.assertEqual(
            parse_inline("[Example](https://example.com)"),
            '<a href="https://example.com">Example</a>',
        )

    def test_link_text_formatting(self):
        self.assertEqual(
            parse_inline("[**bold link**](https://example.com)"),
            '<a href="https://example.com"><strong>bold link</strong></a>',
        )

    def test_image(self):
        self.assertEqual(
            parse_inline("![alt text](pic.png)"),
            '<img src="pic.png" alt="alt text">',
        )

    def test_html_escaping_in_text(self):
        html = markdown_to_html("Watch out: <script>alert(1)</script> & more")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; more", html)
        self.assertNotIn("<script>", html)

    def test_attribute_escaping(self):
        html = parse_inline('[x](https://example.com/?a=1&b=2)')
        self.assertIn('href="https://example.com/?a=1&amp;b=2"', html)


class TestBlocks(unittest.TestCase):
    def test_fenced_code_with_language(self):
        html = markdown_to_html("```python\nprint('hi')\n```")
        self.assertEqual(
            html,
            '<pre><code class="language-python">print(\'hi\')</code></pre>',
        )

    def test_fenced_code_escapes_html(self):
        html = markdown_to_html("```\nif a < b && c > d:\n```")
        self.assertIn("if a &lt; b &amp;&amp; c &gt; d:", html)
        self.assertIn("<pre><code>", html)

    def test_unordered_list(self):
        html = markdown_to_html("- one\n- two")
        self.assertEqual(html, "<ul>\n<li>one</li>\n<li>two</li>\n</ul>")

    def test_ordered_list(self):
        html = markdown_to_html("1. first\n2. second")
        self.assertEqual(
            html, "<ol>\n<li>first</li>\n<li>second</li>\n</ol>")

    def test_nested_list(self):
        html = markdown_to_html("- parent\n  - child\n  - child two\n- sibling")
        self.assertIn("<li>parent\n<ul>", html)
        self.assertIn("<li>child</li>", html)
        self.assertIn("<li>sibling</li>", html)
        # Two <ul> elements: outer and nested.
        self.assertEqual(html.count("<ul>"), 2)

    def test_nested_mixed_list(self):
        html = markdown_to_html("1. step\n   - note\n2. next")
        self.assertIn("<ol>", html)
        self.assertIn("<ul>", html)
        self.assertIn("<li>note</li>", html)

    def test_list_item_inline_markup(self):
        html = markdown_to_html("- a **bold** item")
        self.assertIn("<li>a <strong>bold</strong> item</li>", html)

    def test_blockquote(self):
        html = markdown_to_html("> wise words")
        self.assertEqual(
            html, "<blockquote>\n<p>wise words</p>\n</blockquote>")

    def test_blockquote_with_markup(self):
        html = markdown_to_html("> **bold** quote\n> second line")
        self.assertIn("<strong>bold</strong> quote second line", html)

    def test_horizontal_rules(self):
        for marker in ("---", "***", "___"):
            self.assertEqual(markdown_to_html(marker), "<hr>")

    def test_table(self):
        md = ("| Name | Age |\n"
              "| :--- | ---: |\n"
              "| Ann | 30 |\n"
              "| Bob | 25 |")
        html = markdown_to_html(md)
        self.assertIn("<table>", html)
        self.assertIn('<th style="text-align:left">Name</th>', html)
        self.assertIn('<th style="text-align:right">Age</th>', html)
        self.assertIn('<td style="text-align:left">Ann</td>', html)
        self.assertIn('<td style="text-align:right">25</td>', html)

    def test_table_center_alignment_and_inline(self):
        md = "| **H** |\n| :---: |\n| cell |"
        html = markdown_to_html(md)
        self.assertIn('style="text-align:center"', html)
        self.assertIn("<strong>H</strong>", html)

    def test_table_without_outer_pipes(self):
        md = "A | B\n--- | ---\n1 | 2"
        html = markdown_to_html(md)
        self.assertIn("<th>A</th>", html)
        self.assertIn("<td>2</td>", html)


class TestFrontMatter(unittest.TestCase):
    def test_full_front_matter(self):
        text = ("---\n"
                "title: My Post\n"
                "date: 2024-03-05\n"
                "tags: python, web\n"
                "draft: true\n"
                "slug: custom-slug\n"
                "---\n\n"
                "# Body\n")
        meta, body = parse_front_matter(text)
        self.assertEqual(meta["title"], "My Post")
        self.assertEqual(meta["date"], "2024-03-05")
        self.assertEqual(meta["tags"], ["python", "web"])
        self.assertTrue(meta["draft"])
        self.assertEqual(meta["slug"], "custom-slug")
        self.assertTrue(body.startswith("# Body"))

    def test_tags_bracket_list(self):
        meta, _ = parse_front_matter("---\ntags: [a, b, c]\n---\nx")
        self.assertEqual(meta["tags"], ["a", "b", "c"])

    def test_draft_false_and_quoted_title(self):
        meta, _ = parse_front_matter(
            '---\ntitle: "Quoted Title"\ndraft: false\n---\nx')
        self.assertEqual(meta["title"], "Quoted Title")
        self.assertFalse(meta["draft"])

    def test_missing_front_matter(self):
        meta, body = parse_front_matter("# Just a heading\n\nText.")
        self.assertEqual(meta["title"], "")
        self.assertEqual(meta["tags"], [])
        self.assertFalse(meta["draft"])
        self.assertEqual(body, "# Just a heading\n\nText.")

    def test_unclosed_front_matter_is_body(self):
        meta, body = parse_front_matter("---\ntitle: Nope\nno closing fence")
        self.assertEqual(meta["title"], "")
        self.assertIn("Nope", body)

    def test_title_fallback_from_heading(self):
        meta, body = parse_front_matter("# Heading Title\n\nText.")
        self.assertEqual(extract_title(meta, body, "file.md"),
                         "Heading Title")

    def test_title_fallback_from_filename(self):
        meta, body = parse_front_matter("No heading here.")
        self.assertEqual(extract_title(meta, body, "my-first-post.md"),
                         "My First Post")

    def test_title_prefers_front_matter(self):
        meta, body = parse_front_matter(
            "---\ntitle: FM Title\n---\n# Heading")
        self.assertEqual(extract_title(meta, body, "x.md"), "FM Title")


if __name__ == "__main__":
    unittest.main()
