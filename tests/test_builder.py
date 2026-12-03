"""End-to-end tests for the builder, scaffold and CLI."""

import json
import os
import threading
import unittest
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

from mdsitegen.builder import build, init_site, load_config, slugify
from mdsitegen.cli import main, make_server


def write_post(content_dir: Path, name: str, text: str) -> Path:
    path = content_dir / name
    path.write_text(text, encoding="utf-8")
    return path


class BuilderTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / "site"
        self.out = self.root / "out"
        init_site(self.src)

    def add_posts(self):
        content = self.src / "content"
        write_post(content, "old-post.md",
                   "---\ntitle: Old Post\ndate: 2024-01-01\n"
                   "tags: [python]\n---\n\n# Old Post\n\nOld body.")
        write_post(content, "new-post.md",
                   "---\ntitle: New Post\ndate: 2024-06-01\n"
                   "tags: python, web\n---\n\n# New Post\n\nNew **body**.")
        write_post(content, "secret-draft.md",
                   "---\ntitle: Secret Draft\ndate: 2024-07-01\n"
                   "draft: true\ntags: [python]\n---\n\n# Draft\n\nHidden.")


class TestInitAndBuild(BuilderTestCase):
    def test_init_scaffold_builds(self):
        stats = build(self.src, self.out)
        self.assertEqual(stats["total"], 2)
        self.assertTrue((self.out / "index.html").is_file())
        self.assertTrue((self.out / "hello-world.html").is_file())
        self.assertTrue((self.out / "markdown-cheatsheet.html").is_file())
        self.assertTrue((self.out / "rss.xml").is_file())
        self.assertTrue((self.out / "sitemap.xml").is_file())
        self.assertTrue((self.out / "assets" / "style.css").is_file())

    def test_scaffold_files_exist(self):
        self.assertTrue((self.src / "site.json").is_file())
        for name in ("base", "post", "index", "tag"):
            self.assertTrue((self.src / "templates" / f"{name}.html").is_file())
        config = json.loads((self.src / "site.json").read_text())
        self.assertIn("title", config)
        self.assertIn("base_url", config)

    def test_post_page_content(self):
        build(self.src, self.out)
        page = (self.out / "hello-world.html").read_text()
        self.assertIn("<h1>Hello World</h1>", page)
        self.assertIn("<strong>new site</strong>", page)
        self.assertIn("assets/style.css", page)

    def test_index_sorted_newest_first(self):
        self.add_posts()
        build(self.src, self.out)
        index = (self.out / "index.html").read_text()
        self.assertLess(index.index("New Post"), index.index("Old Post"))

    def test_draft_excluded_everywhere(self):
        self.add_posts()
        stats = build(self.src, self.out)
        self.assertEqual(stats["drafts"], 1)
        self.assertFalse((self.out / "secret-draft.html").exists())
        self.assertNotIn("Secret Draft",
                         (self.out / "index.html").read_text())
        self.assertNotIn("Secret Draft",
                         (self.out / "rss.xml").read_text())
        self.assertNotIn("secret-draft",
                         (self.out / "sitemap.xml").read_text())

    def test_tag_pages(self):
        self.add_posts()
        build(self.src, self.out)
        tag_page = self.out / "tags" / "python.html"
        self.assertTrue(tag_page.is_file())
        text = tag_page.read_text()
        self.assertIn("New Post", text)
        self.assertIn("Old Post", text)
        self.assertTrue((self.out / "tags" / "web.html").is_file())
        self.assertTrue((self.out / "tags" / "index.html").is_file())

    def test_custom_slug(self):
        write_post(self.src / "content", "whatever.md",
                   "---\ntitle: Slugged\ndate: 2024-03-01\n"
                   "slug: my-custom-url\n---\n\nBody.")
        build(self.src, self.out)
        self.assertTrue((self.out / "my-custom-url.html").is_file())

    def test_post_without_front_matter(self):
        write_post(self.src / "content", "plain-post.md",
                   "# Plain Title\n\nJust text.")
        build(self.src, self.out)
        page = (self.out / "plain-post.html").read_text()
        self.assertIn("Plain Title", page)

    def test_assets_copied_binary_safe(self):
        blob = bytes(range(256))
        (self.src / "assets" / "blob.bin").write_bytes(blob)
        stats = build(self.src, self.out)
        self.assertEqual((self.out / "assets" / "blob.bin").read_bytes(), blob)
        self.assertGreaterEqual(stats["assets_copied"], 2)

    def test_config_used(self):
        config = load_config(self.src)
        self.assertEqual(config["title"], "My Site")
        build(self.src, self.out)
        self.assertIn("My Site", (self.out / "index.html").read_text())


class TestFeeds(BuilderTestCase):
    def test_rss_is_valid_xml_with_items(self):
        self.add_posts()
        build(self.src, self.out)
        root = ET.parse(self.out / "rss.xml").getroot()
        self.assertEqual(root.tag, "rss")
        self.assertEqual(root.get("version"), "2.0")
        channel = root.find("channel")
        self.assertIsNotNone(channel)
        self.assertEqual(channel.findtext("title"), "My Site")
        items = channel.findall("item")
        self.assertEqual(len(items), 4)  # 2 scaffold + 2 added, draft out
        titles = [item.findtext("title") for item in items]
        self.assertIn("New Post", titles)
        first = items[0]
        self.assertTrue(first.findtext("link").startswith("http"))
        # RFC 822 date, e.g. "Sat, 01 Jun 2024 00:00:00 GMT"
        self.assertIn("GMT", first.findtext("pubDate"))

    def test_rss_escapes_xml(self):
        write_post(self.src / "content", "amp.md",
                   "---\ntitle: Fish & Chips <Deluxe>\ndate: 2024-05-01\n"
                   "---\n\nBody & more.")
        build(self.src, self.out)
        raw = (self.out / "rss.xml").read_text()
        self.assertIn("Fish &amp; Chips &lt;Deluxe&gt;", raw)
        ET.parse(self.out / "rss.xml")  # must still parse

    def test_sitemap_is_valid_xml(self):
        self.add_posts()
        build(self.src, self.out)
        root = ET.parse(self.out / "sitemap.xml").getroot()
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in root.findall("sm:url/sm:loc", ns)]
        self.assertTrue(any(loc.endswith("/new-post.html") for loc in locs))
        self.assertTrue(any(loc.endswith("/tags/python.html") for loc in locs))
        lastmods = [el.text for el in root.findall("sm:url/sm:lastmod", ns)]
        self.assertIn("2024-06-01", lastmods)


class TestIncremental(BuilderTestCase):
    def test_second_build_skips_unchanged_posts(self):
        first = build(self.src, self.out)
        self.assertEqual(first["rendered"], 2)
        self.assertEqual(first["skipped"], 0)

        page = self.out / "hello-world.html"
        mtime_before = page.stat().st_mtime

        second = build(self.src, self.out)
        self.assertEqual(second["rendered"], 0)
        self.assertEqual(second["skipped"], 2)
        self.assertEqual(page.stat().st_mtime, mtime_before)

    def test_touching_source_rerenders(self):
        build(self.src, self.out)
        source = self.src / "content" / "hello-world.md"
        newer = (self.out / "hello-world.html").stat().st_mtime + 5
        os.utime(source, (newer, newer))
        stats = build(self.src, self.out)
        self.assertEqual(stats["rendered"], 1)
        self.assertEqual(stats["skipped"], 1)

    def test_touching_template_rerenders_all(self):
        build(self.src, self.out)
        template = self.src / "templates" / "base.html"
        newer = (self.out / "hello-world.html").stat().st_mtime + 5
        os.utime(template, (newer, newer))
        stats = build(self.src, self.out)
        self.assertEqual(stats["rendered"], 2)
        self.assertEqual(stats["skipped"], 0)

    def test_index_always_regenerated(self):
        build(self.src, self.out)
        index = self.out / "index.html"
        newer = index.stat().st_mtime + 5
        build(self.src, self.out)
        self.assertGreaterEqual(index.stat().st_mtime, newer - 5)


class TestHelpers(unittest.TestCase):
    def test_slugify(self):
        self.assertEqual(slugify("Hello World!"), "hello-world")
        self.assertEqual(slugify("C++ & Python"), "c-python")
        self.assertEqual(slugify(""), "post")


class TestCLI(BuilderTestCase):
    def test_cli_build_returns_zero(self):
        code = main(["build", "--src", str(self.src), "--out", str(self.out)])
        self.assertEqual(code, 0)
        self.assertTrue((self.out / "index.html").is_file())

    def test_cli_init_then_build(self):
        dest = self.root / "fresh"
        self.assertEqual(main(["init", str(dest)]), 0)
        out = self.root / "fresh-out"
        self.assertEqual(
            main(["build", "--src", str(dest), "--out", str(out)]), 0)
        self.assertTrue((out / "hello-world.html").is_file())

    def test_cli_no_command_returns_two(self):
        self.assertEqual(main([]), 2)

    def test_cli_build_help_exits_zero(self):
        with self.assertRaises(SystemExit) as ctx:
            main(["build", "--help"])
        self.assertEqual(ctx.exception.code, 0)

    def test_serve_missing_dir_returns_one(self):
        self.assertEqual(
            main(["serve", "--out", str(self.root / "nope")]), 1)

    def test_make_server_serves_files(self):
        build(self.src, self.out)
        server = make_server(self.out, port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/index.html", timeout=5) as resp:
                body = resp.read().decode("utf-8")
            self.assertIn("My Site", body)
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/hello-world.html",
                    timeout=5) as resp:
                self.assertIn("Hello World", resp.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
