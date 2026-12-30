"""Regression tests for dependencies in relocated chapter pages."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import build_release as builder
import chapter_assets as assets


class ChapterAssets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.out = self.base / 'book'
        self.out.mkdir()
        self.local = self.base / 'local'
        self.shared = self.base / 'shared'
        (self.out / 'toc.html').write_text('')
        self.page = self.out / 'page.html'

    def build(self, markup, files=None, named=()):
        self.page.write_text(markup)
        for name, content in (files or {}).items():
            path = self.out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        assets.publish(self.out, self.page, self.local, self.shared, named, self.out, None)
        return (self.local / 'page.html').read_text()

    def test_roots(self):
        for keyword in ('const', 'let', 'var'):
            with self.subTest(keyword=keyword):
                text = self.build(f'<script>{keyword} path_to_root = "../";</script>')
                self.assertIn(f'{keyword} path_to_root = "../shared/";', text)

    def test_all_root_declarations(self):
        declaration = 'var path_to_root = "";'
        text = self.build(f'<script>{declaration}\n{declaration}</script><script>{declaration}</script>')
        self.assertEqual(text.count('var path_to_root = "../shared/";'), 3)

    def test_leading_blank_lines(self):
        blank = "\n" * 50
        declaration = 'var path_to_root = "";'
        text = self.build(f'<script>{blank}{declaration}</script>')
        self.assertIn('var path_to_root = "../shared/";', text)

    def test_leading_blank_lines_before_comment(self):
        blank = "\n" * 50
        comment = '// const path_to_root = "";'
        text = self.build(f'<script>{blank}{comment}\n{" " * 50}var path_to_root = "";</script>')
        self.assertIn(comment, text)
        self.assertIn('var path_to_root = "../shared/";', text)

    def test_root_quotes_and_semicolon(self):
        for value in ("'../';", '"../"', "'../'"):
            with self.subTest(value=value):
                text = self.build(f'<script>let path_to_root = {value}\nrun();</script>')
                self.assertIn('let path_to_root = "../shared/";', text)
                self.assertIn('let mdbook_navigation_root = "../";', text)
                self.assertIn('\nrun();', text)

    def test_parent_folder_at_book_root(self):
        with self.assertRaisesRegex(assets.AssetError, "links to the folder.*page.html.*link directly"):
            self.build('<script>const path_to_root = "";</script><a href="../">up</a>')

    def test_remote_shared_import(self):
        with self.assertRaisesRegex(assets.AssetError, "loads https://e.org/y.js from another host"):
            self.build('<script>const path_to_root = "";</script><script src="x.js"></script>',
                       {"x.js": 'import "https://e.org/y.js"'})

    def test_dynamic_template_literal(self):
        self.build('<script>const path_to_root = "";</script><script src="x.js"></script>',
                   {"x.js": 'import(`./y.js`); import(`./lang-${n}.js`)', "y.js": "export default 1"})
        self.assertTrue((self.shared / "y.js").is_file())

    def test_missing_root_and_examples(self):
        for markup in ('<!-- const path_to_root = ""; -->',
                       '<pre><code>const path_to_root = "";</code></pre>',
                       '<script>// const path_to_root = "";\n</script>',
                       '<script type="text/template">const path_to_root = "";</script>'):
            with self.subTest(markup=markup):
                with self.assertRaisesRegex(assets.AssetError, 'page.html.*template.*path_to_root'):
                    self.build(markup)
        text = self.build('<!-- const path_to_root = ""; --><pre><code>const path_to_root = "";</code></pre><script>var path_to_root = "";</script>')
        self.assertIn('<!-- const path_to_root = ""; -->', text)
        self.assertIn('<code>const path_to_root = "";</code>', text)

    def test_folder_link(self):
        with self.assertRaisesRegex(assets.AssetError, "links to the folder.*page.html.*link directly"):
            self.build('<script>const path_to_root = "";</script><a href="demo/">demo</a>', {'demo/index.html': 'demo'})

    def test_import_map(self):
        with self.assertRaisesRegex(assets.AssetError, "import map.*page.html.*direct module paths"):
            self.build('<script>const path_to_root = "";</script><script type="importmap">{"imports":{"x":"./x.js"}}</script>', {'x.js': ''})

    def test_shared_module_import(self):
        self.build('<script>const path_to_root = "";</script><script type="module" src="main.js"></script>', {'main.js': 'import "./dep.js";', 'dep.js': 'export { x } from "./third.mjs";', 'third.mjs': 'export const x = 1;'})
        self.assertTrue((self.shared / 'dep.js').is_file())
        self.assertTrue((self.shared / 'third.mjs').is_file())

    def test_missing_shared_module_import(self):
        with self.assertRaisesRegex(assets.AssetError, 'imports.*missing.js.*main.js.*relative path'):
            self.build('<script>const path_to_root = "";</script><script src="main.js"></script>', {'main.js': 'import "./missing.js";'})

    def test_bare_shared_module_import(self):
        with self.assertRaisesRegex(assets.AssetError, 'imports.*package.*main.js.*relative path'):
            self.build('<script>const path_to_root = "";</script><script type="module" src="main.js"></script>', {'main.js': 'import "package";'})

    def test_computed_imports_with_named_assets(self):
        for prefix in ("./", "./lang-"):
            with self.subTest(prefix=prefix):
                self.shared = self.base / ("lang" if "lang" in prefix else "plain")
                target = prefix[2:] + "en.js"
                self.build('<script>const path_to_root = "";</script><script src="x.js"></script>',
                           {"x.js": f'import("{prefix}" + n + ".js")', target: "export default 1"},
                           named=[target])
                self.assertTrue((self.shared / target).is_file())

    def test_import_methods_and_dynamic_bare_names(self):
        for index, code in enumerate(('System.import("lit")', 'this.import("lit")', 'a?.import("b")',
                     'if (inNode) await import("node:fs")', 'obj.import("./missing.js")')):
            with self.subTest(code=code):
                self.shared = self.base / str(index)
                self.build('<script>const path_to_root = "";</script><script src="x.js"></script>',
                           {"x.js": code})

    def test_dynamic_literal_with_options(self):
        self.build('<script>const path_to_root = "";</script><script src="x.js"></script>',
                   {"x.js": 'import("./data.json" /* type */, {with: {type: "json"}})',
                    "data.json": "{}"})
        self.assertTrue((self.shared / "data.json").is_file())

    def test_bare_reexport(self):
        with self.assertRaisesRegex(assets.AssetError, 'imports.*package.*x.js.*relative path'):
            self.build('<script>const path_to_root = "";</script><script src="x.js"></script>',
                       {"x.js": 'export * from "package"'})

    def test_svg_stylesheet(self):
        with self.assertRaisesRegex(assets.AssetError, "XML stylesheet instruction.*image.svg.*stylesheet"):
            self.build('<script>const path_to_root = "";</script><img src="image.svg">', {'image.svg': '<?xml-stylesheet href="style.css"?><svg/>' , 'style.css': ''})

    def test_xhtml_references(self):
        self.build('<script>const path_to_root = "";</script><iframe src="doc.xhtml"></iframe>', {'doc.xhtml': '<html><img src="image.png"/></html>', 'image.png': 'image'})
        self.assertTrue((self.shared / 'image.png').is_file())

    def test_xht_read_as_xhtml(self):
        # Ledger #5507: an .xht page is followed and checked as an .xhtml page is.
        self.build('<script>const path_to_root = "";</script><iframe src="doc.xht"></iframe>',
                   {'doc.xht': '<html><img src="picture.png"/></html>', 'picture.png': 'image'})
        self.assertTrue((self.shared / 'picture.png').is_file())
        with self.assertRaisesRegex(assets.AssetError, "XML stylesheet instruction.*sheet.xht"):
            self.build('<script>const path_to_root = "";</script><iframe src="sheet.xht"></iframe>',
                       {'sheet.xht': '<?xml-stylesheet href="style.css"?><html/>', 'style.css': ''})

    def test_shared_xhtml_checks(self):
        course = self.base / "course"
        shutil.copytree(Path(__file__).resolve().parent.parent / "sample/course", course)
        source = course / "books/learning/src/practice"
        chapter = source / "retrieval.md"
        chapter.write_text(chapter.read_text().replace(
            "## Spacing it out", '## Spacing it out\n\n<iframe src="q.xhtml"></iframe>\n'))
        cases = (
            ('<img src="https://e.org/p.png"/>', "loads https://e.org/p.png from another host"),
            ("<p>A made-up sample list: two, <b>five</b> and eleven days.</p>",
             "key of question 'plan-reviews'"),
        )
        page = chapter.read_text()
        for suffix in ("xhtml", "xht"):
            chapter.write_text(page.replace('"q.xhtml"', f'"q.{suffix}"'))
            for content, message in cases:
                with self.subTest(content=content, suffix=suffix):
                    (source / f"q.{suffix}").write_text(content)
                    release = self.base / (("image" if "img" in content else "text") + suffix)
                    with self.assertRaisesRegex(builder.Refusal, message):
                        builder.build(course, "v1", release, False)
                    self.assertFalse(release.exists())
            (source / f"q.{suffix}").unlink()

    def test_shared_page_key_forms(self):
        course = self.base / "course"
        shutil.copytree(Path(__file__).resolve().parent.parent / "sample/course", course)
        key = course / "sealed/keys/spacing.toml"
        key.write_text(key.read_text().replace(
            "A made-up sample list: two, five and eleven days.", "purple heron"))
        source = course / "books/learning/src/practice"
        chapter = source / "retrieval.md"
        original = chapter.read_text()
        forms = (
            ("xhtml", "<p><![CDATA[purple heron]]></p>"),
            ("xhtml", '<script src="x.js"/><p>purple heron</p><script src="y.js"></script>'),
            ("xhtml", '<style/><p>purple heron</p><style></style>'),
            ("xhtml", "<script>purple heron</script>"),
            ("xhtml", "<?note purple heron?>"),
            ("xhtml", '<p data-note="purple heron">text</p>'),
            ("xhtml", "<p>purple <b>heron</b></p>"),
            # Ledger #5507: an inline script and a data- attribute in HTML, a comment splitting
            # the key in XHTML, a CDATA holding a < before a split key, and an .xht page.
            ("html", '<script>var k="purple heron"</script>'),
            ("html", '<p data-k="purple heron">text</p>'),
            ("htm", "<script type='module'>const k = 'purple heron';</script>"),
            ("html", '<p class="x"data-k="purple heron">text</p>'),
            ("html", """<button onclick="show('purple heron')">text</button>"""),
            ("html", '<!-- <script>var k = "purple heron"</script> -->'),
            ("html", '<script>var k = "<!-- purple heron -->"</script>'),
            ("xhtml", "<p>purple <!-- x -->heron</p>"),
            ("xhtml", "<p><![CDATA[a < b]]> purple <b>heron</b></p>"),
            ("xht", "<p>purple <b>heron</b></p>"),
            ("xht", "<p>purple <!-- x -->heron</p>"),
        )
        for index, (suffix, content) in enumerate(forms):
            with self.subTest(suffix=suffix, content=content):
                filename = f"q{index}.{suffix}"
                chapter.write_text(original.replace(
                    "## Spacing it out", f'## Spacing it out\n\n<iframe src="{filename}"></iframe>\n'))
                (source / filename).write_text(content)
                release = self.base / f"refused-{index}"
                with self.assertRaisesRegex(builder.Refusal, "key of question 'plan-reviews'"):
                    builder.build(course, "v1", release, False)
                self.assertFalse(release.exists())
                (source / filename).unlink()

    def test_short_key_beside_html_markup(self):
        # A key `5` builds beside a shared HTML page whose markup holds 5, and its scripts and
        # data- attributes do not: only their values are read.
        course = self.base / "course"
        shutil.copytree(Path(__file__).resolve().parent.parent / "sample/course", course)
        key = course / "sealed/keys/spacing.toml"
        key.write_text(key.read_text().replace(
            '"A made-up sample list: two, five and eleven days."', '"5"'))
        source = course / "books/learning/src/practice"
        chapter = source / "retrieval.md"
        chapter.write_text(chapter.read_text().replace(
            "## Spacing it out", '## Spacing it out\n\n<iframe src="q.html"></iframe>\n'))
        (source / "q.html").write_text(
            '<table border="5" width="5%"><tr><td colspan="5" data-k="ok">text</td></tr></table>'
            '<svg viewBox="0 0 5 5"><rect x="5" y="5"/></svg>'
            '<script src="x5.js"></script><script>var k = "ok";</script>')
        (source / "x5.js").write_text("")
        builder.build(course, "v1", self.base / "release", False)
        for content in ('<script>var n = 5;</script>', '<p data-n="5">text</p>'):
            with self.subTest(content=content):
                (source / "q.html").write_text(content)
                release = self.base / f"refused-{len(content)}"
                with self.assertRaisesRegex(builder.Refusal, "key of question 'plan-reviews'"):
                    builder.build(course, "v1", release, False)
                self.assertFalse(release.exists())

    def test_readable_xhtml(self):
        import directive
        for markup in ("<p><![CDATA[purple <b>heron</b>]]></p>",
                       '<script src="x.js"/><p>purple <b>heron</b></p><script></script>',
                       '<style/><p>purple <b>heron</b></p><style></style>'):
            with self.subTest(markup=markup):
                self.assertTrue(directive.holds(directive.readable(markup), "purple heron"))

    def test_root_block_comment_without_semicolon(self):
        text = self.build('<script>var path_to_root = "../" /* note */\nrun();</script>')
        self.assertIn('var path_to_root = "../shared/";', text)
        self.assertIn('/* note */', text)
        with self.assertRaisesRegex(assets.AssetError, 'no path_to_root declaration'):
            self.build('<script>var path_to_root = "../" /* note */ + suffix;</script>')

    def test_folder_link_other_book_guidance(self):
        with self.assertRaises(assets.AssetError) as refusal:
            self.build('<script>const path_to_root = "";</script><a href="../gonk/">Gonk Book</a>')
        self.assertEqual(str(refusal.exception),
                         "links to the folder '../gonk/' in 'page.html': link directly to a file instead; "
                         "for a page on another site or Book, use its full https:// address.")

    def test_custom_template_in_a_real_build(self):
        mdbook = os.environ.get("MDBOOK", str(Path(sys.executable).parent / "mdbook"))
        template_book = self.base / "template"
        subprocess.run([mdbook, "init", "--theme", "--force", "--title", "Test", str(template_book)],
                       check=True, capture_output=True)
        course = self.base / "course"
        shutil.copytree(Path(__file__).resolve().parent.parent / "sample/course", course)
        theme = course / "books/learning/theme"
        shutil.copytree(template_book / "theme", theme)
        template = theme / "index.hbs"
        original = template.read_text()
        declaration = 'const path_to_root = "{{ path_to_root }}";'
        self.assertIn(declaration, original)
        template.write_text(original.replace(declaration, declaration.replace("const", "var")))
        command = [sys.executable, str(Path(__file__).with_name("build_release.py")),
                   str(course), "v1", str(self.base / "release")]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.base / "release/v1/unit/retrieval/page/practice/retrieval.html"
        self.assertIn('var path_to_root = "../../../../assets/', page.read_text())
        template.write_text(original.replace(declaration, '// ' + declaration))
        command[-1] = str(self.base / "refused")
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('practice/retrieval.html', result.stderr)
        self.assertIn('page template must contain', result.stderr)
        self.assertFalse((self.base / "refused").exists())
        template.write_text(original)
        chapter = course / "books/learning/src/practice/retrieval.md"
        chapter.write_text(chapter.read_text().replace("## Spacing it out", "[Demo](demo/)\n\n## Spacing it out"))
        folder = chapter.parent / "demo"
        folder.mkdir()
        (folder / "index.html").write_text("Demo")
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("links to the folder 'demo/'", result.stderr)
        self.assertFalse((self.base / "refused").exists())


if __name__ == '__main__':
    unittest.main()
