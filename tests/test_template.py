"""Tests for the template engine."""

import unittest

from mdsitegen.template import Template, TemplateError, render_template


class TestVariables(unittest.TestCase):
    def test_simple_variable(self):
        self.assertEqual(render_template("Hello {{ name }}!", {"name": "Ann"}),
                         "Hello Ann!")

    def test_variable_is_escaped_by_default(self):
        self.assertEqual(render_template("{{ x }}", {"x": "<b>&"}),
                         "&lt;b&gt;&amp;")

    def test_raw_filter(self):
        self.assertEqual(render_template("{{ x | raw }}", {"x": "<b>hi</b>"}),
                         "<b>hi</b>")
        self.assertEqual(render_template("{{ x|raw }}", {"x": "<i>y</i>"}),
                         "<i>y</i>")

    def test_undefined_variable_is_empty(self):
        self.assertEqual(render_template("[{{ missing }}]", {}), "[]")
        self.assertEqual(render_template("[{{ a.b.c }}]", {"a": {}}), "[]")

    def test_dotted_lookup(self):
        ctx = {"post": {"title": "T", "meta": {"n": 3}}}
        self.assertEqual(render_template("{{ post.title }}", ctx), "T")
        self.assertEqual(render_template("{{ post.meta.n }}", ctx), "3")

    def test_list_index_lookup(self):
        self.assertEqual(render_template("{{ items.1 }}", {"items": ["a", "b"]}),
                         "b")

    def test_plain_text_passthrough(self):
        self.assertEqual(render_template("no tags here", {}), "no tags here")


class TestLoops(unittest.TestCase):
    def test_for_loop(self):
        tpl = "{% for x in items %}{{ x }};{% endfor %}"
        self.assertEqual(render_template(tpl, {"items": [1, 2, 3]}), "1;2;3;")

    def test_for_loop_over_dicts(self):
        tpl = ("{% for p in posts %}{{ p.title }} ({{ p.date }})\n{% endfor %}")
        ctx = {"posts": [{"title": "A", "date": "2024-01-01"},
                         {"title": "B", "date": "2024-02-01"}]}
        self.assertEqual(render_template(tpl, ctx),
                         "A (2024-01-01)\nB (2024-02-01)\n")

    def test_loop_index(self):
        tpl = "{% for x in items %}{{ loop.index }}:{{ x }} {% endfor %}"
        self.assertEqual(render_template(tpl, {"items": ["a", "b"]}),
                         "1:a 2:b ")

    def test_loop_first_last(self):
        tpl = ("{% for x in items %}"
               "{% if loop.first %}[{% endif %}{{ x }}"
               "{% if loop.last %}]{% endif %}{% endfor %}")
        self.assertEqual(render_template(tpl, {"items": ["a", "b", "c"]}),
                         "[abc]")

    def test_nested_loops(self):
        tpl = ("{% for row in grid %}"
               "{% for cell in row %}{{ cell }}{% endfor %}|"
               "{% endfor %}")
        self.assertEqual(render_template(tpl, {"grid": [[1, 2], [3]]}),
                         "12|3|")

    def test_loop_over_missing_is_empty(self):
        self.assertEqual(
            render_template("{% for x in nope %}{{ x }}{% endfor %}", {}), "")

    def test_loop_variable_scoping(self):
        tpl = "{% for x in items %}{{ x }}{% endfor %}{{ x }}"
        self.assertEqual(render_template(tpl, {"items": ["a"], "x": "outer"}),
                         "aouter")


class TestConditionals(unittest.TestCase):
    def test_if_true_branch(self):
        tpl = "{% if flag %}yes{% else %}no{% endif %}"
        self.assertEqual(render_template(tpl, {"flag": True}), "yes")

    def test_if_false_branch(self):
        tpl = "{% if flag %}yes{% else %}no{% endif %}"
        self.assertEqual(render_template(tpl, {"flag": False}), "no")
        self.assertEqual(render_template(tpl, {}), "no")

    def test_if_without_else(self):
        tpl = "a{% if flag %}b{% endif %}c"
        self.assertEqual(render_template(tpl, {"flag": 1}), "abc")
        self.assertEqual(render_template(tpl, {"flag": 0}), "ac")

    def test_equality_string(self):
        tpl = '{% if status == "ok" %}good{% else %}bad{% endif %}'
        self.assertEqual(render_template(tpl, {"status": "ok"}), "good")
        self.assertEqual(render_template(tpl, {"status": "no"}), "bad")

    def test_equality_number(self):
        tpl = "{% if n == 42 %}answer{% else %}other{% endif %}"
        self.assertEqual(render_template(tpl, {"n": 42}), "answer")
        self.assertEqual(render_template(tpl, {"n": 7}), "other")

    def test_inequality(self):
        tpl = '{% if kind != "draft" %}published{% endif %}'
        self.assertEqual(render_template(tpl, {"kind": "post"}), "published")
        self.assertEqual(render_template(tpl, {"kind": "draft"}), "")

    def test_not_condition(self):
        tpl = "{% if not flag %}off{% endif %}"
        self.assertEqual(render_template(tpl, {"flag": False}), "off")
        self.assertEqual(render_template(tpl, {"flag": True}), "")

    def test_nested_if_in_for(self):
        tpl = ("{% for p in posts %}"
               "{% if p.draft %}D{% else %}P{% endif %}"
               "{% endfor %}")
        ctx = {"posts": [{"draft": False}, {"draft": True}, {"draft": False}]}
        self.assertEqual(render_template(tpl, ctx), "PDP")

    def test_nested_ifs(self):
        tpl = ("{% if a %}{% if b %}both{% else %}a only{% endif %}"
               "{% else %}neither{% endif %}")
        self.assertEqual(render_template(tpl, {"a": 1, "b": 1}), "both")
        self.assertEqual(render_template(tpl, {"a": 1, "b": 0}), "a only")
        self.assertEqual(render_template(tpl, {"a": 0, "b": 1}), "neither")


class TestTemplateErrors(unittest.TestCase):
    def test_unclosed_for(self):
        with self.assertRaises(TemplateError):
            Template("{% for x in y %}{{ x }}")

    def test_unclosed_if(self):
        with self.assertRaises(TemplateError):
            Template("{% if x %}hi")

    def test_unknown_tag(self):
        with self.assertRaises(TemplateError):
            Template("{% frobnicate %}")

    def test_unknown_filter(self):
        with self.assertRaises(TemplateError):
            Template("{{ x | upper }}")

    def test_template_reusable(self):
        tpl = Template("Hi {{ name }}")
        self.assertEqual(tpl.render({"name": "A"}), "Hi A")
        self.assertEqual(tpl.render({"name": "B"}), "Hi B")


if __name__ == "__main__":
    unittest.main()
