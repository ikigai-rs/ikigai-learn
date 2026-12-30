"""Reader navigation through the pinned mdBook and the release builder."""
import contextlib
import io
import shutil
import subprocess
import tempfile
import unittest
from html import escape
from pathlib import Path
from urllib.parse import unquote, urlsplit

import build_release as builder
import chapter


class ChapterLinks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.course = Path(tmp.name) / "course"
        self.out = Path(tmp.name) / "out"
        books = Path(__file__).resolve().parent.parent / "sample/course/books"
        shutil.copytree(books, self.course / "books")
        self.src = self.course / "books/learning/src"

    def build(self, link="", summary="",
              settings='[book."books/learning"]\npublished = "https://books.example/v1"',
              *, source="lesson.md", entry="[Lesson](lesson.md)"):
        if self.out.exists():
            shutil.rmtree(self.out)
        (self.course / "course.toml").write_text(
            'format = "urn:iki:learn:manifest:v1"\nname = "test"\n'
            '[[module]]\nname = "reading"\nunits = ["lesson"]\n'
            '[unit.lesson]\nkind = "mdbook-chapter"\npath = "books/learning"\n'
            f'chapter = "{source}"\n{settings}\n')
        (self.src / "SUMMARY.md").write_text(f"# Summary\n\n- [First](first.md)\n- {entry}\n{summary}")
        (self.src / "first.md").write_text("# First\n")
        (self.src / source).write_text("# Lesson\n\n" + link + "\n")
        builder.build(self.course, "v1", self.out, False)
        return (self.out / "v1/unit/lesson/page" / Path(source).with_suffix(".html")).read_text()

    def test_published_pages(self):
        for entry, source, link, page in (
            ("[S](my%20ch.md)", "my ch.md", "my%20ch.md", "my%20ch.html"),
            ("[S](<my ch.md>)", "my ch.md", "<my ch.md>", "my%20ch.html"),
            ("[S [1]](o.md)", "o.md", "o.md", "o.html"),
            ('[S](o.md "t")', "o.md", "o.md", "o.html"),
            ("[S](d/README.md)", "d/README.md", "d/", "d/index.html"),
            ("[S](d/README.md)", "d/README.md", "d/?q=1#s", "d/index.html?q=1#s"),
            ("", "first.md", "index.html", "index.html"),
        ):
            target = self.src / source
            target.parent.mkdir(exist_ok=True)
            target.write_text("# S\n")
            summary = f"- {entry}\n" if entry else ""
            with self.subTest(link=link, entry=entry, published=True):
                html = self.build(f"[Read]({link})", summary)
                self.assertIn(f'href="https://books.example/v1/{page}"', html)
                self.assertIn('aria-describedby="learn-leaves-course"', html)
                # Check each destination against a full build of this controlled fixture.
                with tempfile.TemporaryDirectory() as book:
                    subprocess.run([chapter.mdbook_command(), "build", str(self.src.parent),
                                    "--dest-dir", book], check=True, capture_output=True)
                    self.assertTrue((Path(book) / unquote(urlsplit(page).path)).is_file())
            with self.subTest(link=link, entry=entry, published=False):
                with self.assertRaisesRegex(builder.Refusal, "outside this unit: set published"):
                    self.build(f"[Read]({link})", summary, "")

    def test_selected_chapter_with_spaces_and_brackets(self):
        self.build(source="my ch.md", entry='[S [1]](<my ch.md> "t")')
        self.assertIn("S [1]", (self.out / "v1/unit/lesson/page/toc.html").read_text())

    def test_chapter_titles(self):
        for title, expected in (
            ("Use `Vec<T>` here", "Use Vec<T> here"),
            ("`<head>` and `&amp;`", "<head> and &amp;"),
            ("`_x_`", "_x_"),
            ("S [1]", "S [1]"),
        ):
            page = self.build(entry=f"[{title}](lesson.md)")
            sidebar = (self.out / "v1/unit/lesson/page/toc.html").read_text()
            with self.subTest(title=title, location="page"):
                self.assertIn(f"<title>{escape(expected)} - Learning to learn: the reading</title>", page)
            with self.subTest(title=title, location="sidebar"):
                self.assertIn(f'>{escape(expected)}</a>', sidebar)

    def test_local_targets(self):
        (self.src / "notes.txt").write_text("Notes")
        html = self.build(
            '[Heading](#lesson) [Note](#note) [Named](#old) [File](notes.txt)\n\n'
            '<span id="note">Note</span> <a name="old">Older note</a>', settings="")
        for target in ("#lesson", "#note", "#old"):
            self.assertIn(f'href="{target}"', html)
        self.assertIn("assets/test/lesson/notes.txt", html)
        self.assertNotIn("Leaves this course.", html)

    def test_browser_fragments(self):
        for link in ("#top", "#:~:text=Lesson"):
            with self.subTest(link=link):
                page = self.build(f"[Read]({link})", settings="")
                self.assertIn(f'href="{link}"', page)
                self.assertNotIn("Leaves this course.", page)

    def test_unresolved_links(self):
        (self.src / "hidden.md").write_text("# Hidden\n")
        for link, rendered, elsewhere in (
                ("hidden.md", "hidden.html", True), ("lost.html", "lost.html", True),
                ("gonk/index.html", "gonk/index.html", True),
                ("#absent", "#absent", False), ("lesson.html#missing", "lesson.html#missing", False)):
            for published in (True, False):
                with self.subTest(link=link, published=published):
                    with self.assertRaises(builder.Refusal) as error:
                        self.build(f"[Read]({link})", "\n<!--\n- [Hidden](hidden.md)\n-->\n",
                                   **({} if published else {"settings": ""}))
                    if published and elsewhere:
                        # Ledger #5509: with an address to resolve against, the refusal names it.
                        message = (f"The unit 'lesson' has the link {rendered!r} in 'lesson.html', "
                                   "which matches nothing in the book and would lead to "
                                   f"'https://books.example/v1/{rendered}': add the published address "
                                   'that contains it to linked under [book."books/learning"] in '
                                   "course.toml, or change the link.")
                    else:
                        message = (f"The unit 'lesson' has an unresolved link {rendered!r} in 'lesson.html': "
                                   "link to a chapter, a file in the book or a heading on this page; "
                                   "for a page on another site or Book, use its full https:// address.")
                    self.assertEqual(str(error.exception), message)
                    self.assertFalse(self.out.exists())

    def test_first_link_in_list_item(self):
        for name in ("h", "k"):
            (self.src / f"{name}.md").write_text(f"# {name.upper()}\n")
        summary = "- [H](h.md) [K](k.md)\n"
        page = self.build("[H](h.md)", summary)
        self.assertIn('href="https://books.example/v1/h.html"', page)
        with tempfile.TemporaryDirectory() as book:
            subprocess.run([chapter.mdbook_command(), "build", str(self.src.parent),
                            "--dest-dir", book], check=True, capture_output=True)
            self.assertTrue((Path(book) / "h.html").is_file())
            self.assertFalse((Path(book) / "k.html").exists())
        with self.assertRaisesRegex(builder.Refusal, "the link 'k.html' .* would lead to 'https://books.example/v1/k.html'"):
            self.build("[K](k.md)", summary)

    def test_file_address(self):
        settings = '[book."books/learning"]\npublished = "{}"'
        folder = "https://user.github.io/my.book"
        for address in ("https://books.example/v1/index.html", folder):
            with self.subTest(address=address):
                with self.assertRaises(builder.Refusal) as error:
                    self.build(settings=settings.format(address))
                self.assertEqual(str(error.exception),
                                 'The unit \'lesson\' has a file address under [book."books/learning"] '
                                 'in course.toml: set published to the HTTPS directory containing the '
                                 'book, without the file name, or add a slash at the end if it is a folder.')
        page = self.build("[First](first.md)", settings=settings.format(folder + "/"))
        self.assertIn(f'href="{folder}/first.html"', page)

    def test_book_settings(self):
        for settings, message in (
            ('[book."books/typo"]', 'No chapter unit uses [book."books/typo"] in course.toml: '
             "match the table name to a chapter unit's path or remove the table."),
            ('[book."books/learning"]\npublish = "https://books.example/"',
             'The field \'publish\' under [book."books/learning"] in course.toml is unknown: '
             "use published or linked, or remove the field."),
        ):
            with self.subTest(settings=settings):
                with self.assertRaises(builder.Refusal) as error:
                    self.build(settings=settings)
                self.assertEqual(str(error.exception), message)


LINKED = ('[book."books/learning"]\npublished = "https://books.example/v1"\n'
          'linked = ["https://books.example/v1/gonk/", "https://books.example/v1/toolbox"]')


class LinkedPlaces(unittest.TestCase):
    """Ledger #5509: links to pages published beside the book, listed in `linked`."""

    setUp = ChapterLinks.setUp
    build = ChapterLinks.build

    def build_printing(self, link, settings=LINKED, **kwargs):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            html = self.build(link, settings=settings, **kwargs)
        return html, printed.getvalue()

    def refusal(self, settings):
        with self.assertRaises(builder.Refusal) as error:
            self.build(settings=settings)
        return str(error.exception)

    # 1. The field, its addresses and its dependency on published.
    def test_linked_settings(self):
        table = '[book."books/learning"]\n'
        published = 'published = "https://books.example/v1"\n'
        for linked, message in (
            ('linked = ["http://books.example/gonk/"]',
             "The unit 'lesson' has an invalid linked address 'http://books.example/gonk/': set each "
             'address in linked under [book."books/learning"] in course.toml to an HTTPS address '
             "without credentials, a query or a fragment."),
            ('linked = ["https://books.example/gonk/?x=1"]',
             "The unit 'lesson' has an invalid linked address 'https://books.example/gonk/?x=1': set each "
             'address in linked under [book."books/learning"] in course.toml to an HTTPS address '
             "without credentials, a query or a fragment."),
            ('linked = ["https://u@books.example/gonk/"]',
             "The unit 'lesson' has an invalid linked address 'https://u@books.example/gonk/': set each "
             'address in linked under [book."books/learning"] in course.toml to an HTTPS address '
             "without credentials, a query or a fragment."),
            ('linked = [7]',
             "The unit 'lesson' has an invalid linked address 7: set each "
             'address in linked under [book."books/learning"] in course.toml to an HTTPS address '
             "without credentials, a query or a fragment."),
            ('linked = ["https://books.example/gonk/index.html"]',
             "The unit 'lesson' has the file address 'https://books.example/gonk/index.html' in linked "
             'under [book."books/learning"] in course.toml: list the HTTPS directory containing the '
             "pages, without the file name, or add a slash at the end if it is a folder."),
            ('linked = "https://books.example/gonk/"',
             "The unit 'lesson' has linked under [book.\"books/learning\"] in course.toml that is not "
             'a list: write linked = ["https://…/"] with one HTTPS address per place.'),
        ):
            with self.subTest(linked=linked):
                self.assertEqual(self.refusal(table + published + linked), message)
                self.assertFalse(self.out.exists())
        self.assertEqual(
            self.refusal(table + 'linked = ["https://books.example/gonk/"]'),
            "The unit 'lesson' lists linked addresses under [book.\"books/learning\"] in course.toml "
            "without published: set published to the HTTPS address of the book, since relative "
            "links are resolved against it, or remove linked.")

    # 2, 6 and 8. Resolved as a browser would, kept query and fragment, described, printed.
    def test_linked_pages(self):
        for link, href, printed in (
            ("gonk/index.html", "https://books.example/v1/gonk/index.html", None),
            ("gonk/index.html?a=1&b=2#s", "https://books.example/v1/gonk/index.html?a=1&amp;b=2#s",
             "https://books.example/v1/gonk/index.html"),
            ("gonk/", "https://books.example/v1/gonk/", None),
            ("toolbox/LICENSE.turtle-lsp", "https://books.example/v1/toolbox/LICENSE.turtle-lsp", None),
            ("%67onk/a%20b.html", "https://books.example/v1/gonk/a%20b.html", None),
            ("x/../gonk/a.html", "https://books.example/v1/gonk/a.html", None),
        ):
            with self.subTest(link=link):
                html, out = self.build_printing(f"[Other Book]({link})")
                self.assertIn(f'<a aria-describedby="learn-leaves-course" href="{href}">', html)
                self.assertIn('id="learn-leaves-course">Leaves this course.</span>', html)
                self.assertEqual(out.splitlines()[1:], ["  " + (printed or href)])

    def test_linked_from_a_nested_page(self):
        entry = "[Lesson](building/checking.md)"
        (self.src / "building").mkdir()
        html, _ = self.build_printing("[T](../toolbox/toolbox.html?q=1)", source="building/checking.md",
                                      entry=entry)
        self.assertIn('href="https://books.example/v1/toolbox/toolbox.html?q=1"', html)

    # 3. Whole segments, after `..` and percent-encoding are settled.
    def test_spellings_that_leave_the_list(self):
        for link, address in (
            ("gonk-old/x.html", "https://books.example/v1/gonk-old/x.html"),
            ("gonk/../secret.html", "https://books.example/v1/secret.html"),
            ("gonk/%2e%2e/secret.html", "https://books.example/v1/secret.html"),
            ("gonk%2F..%2Fsecret.html", "https://books.example/v1/secret.html"),
            ("gonk%2Fx.html", "https://books.example/v1/gonk/x.html"),
            ("GONK/x.html", "https://books.example/v1/GONK/x.html"),
            ("toolboxes/x.html", "https://books.example/v1/toolboxes/x.html"),
        ):
            with self.subTest(link=link):
                with self.assertRaises(builder.Refusal) as error:
                    self.build(f"[Read]({link})", settings=LINKED)
                self.assertIn(f"would lead to {address!r}", str(error.exception))
                self.assertFalse(self.out.exists())

    def test_covered_segments(self):
        listed = ["https://books.example/v1/gonk/"]
        for address, expected in (
            ("https://books.example/v1/gonk/", True),
            ("https://books.example/v1/gonk", True),
            ("https://BOOKS.example:443/v1/gonk/a.html", True),
            ("https://books.example/v1/gonk-old/a.html", False),
            ("https://books.example/v1/gonk/../a.html", False),
            ("https://books.example/v1/gonk/%2E%2E/a.html", False),
            ("https://books.example/v1/gonk\\..\\a.html", False),
            ("https://books.example:8443/v1/gonk/a.html", False),
            ("https://other.example/v1/gonk/a.html", False),
        ):
            with self.subTest(address=address):
                self.assertIs(chapter.covered(address, listed), expected)

    # 4. What is in the book wins.
    def test_book_wins(self):
        (self.src / "gonk").mkdir()
        (self.src / "gonk/notes.txt").write_text("Notes")
        (self.src / "gonk/index.md").write_text("# Gonk chapter\n")
        html, out = self.build_printing("[C](gonk/index.md) [N](gonk/notes.txt)",
                                        summary="- [Gonk](gonk/index.md)\n")
        self.assertIn('href="https://books.example/v1/gonk/index.html"', html)
        self.assertIn('assets/test/lesson/gonk/notes.txt"', html)
        self.assertEqual(out, "")

    # 5. The refusal for an unlisted link.
    def test_unlisted_refusal(self):
        (self.src / "building").mkdir()
        for settings in (LINKED, '[book."books/learning"]\npublished = "https://books.example/v1"'):
            with self.subTest(settings=settings):
                with self.assertRaises(builder.Refusal) as error:
                    self.build("[Read](../other/x.html#s)", settings=settings,
                               source="building/checking.md", entry="[L](building/checking.md)")
                self.assertEqual(
                    str(error.exception),
                    "The unit 'lesson' has the link '../other/x.html#s' in 'building/checking.html', "
                    "which matches nothing in the book and would lead to "
                    "'https://books.example/v1/other/x.html': add the published address that "
                    'contains it to linked under [book."books/learning"] in course.toml, '
                    "or change the link.")

    # A link out of the book, or from the site's root, is not left as it is: nothing is there.
    def test_links_that_climb_out(self):
        for link, address in (("../v2/x.html", "https://books.example/v2/x.html"),
                              ("../x.html", "https://books.example/x.html"),
                              ("/x.html", "https://books.example/x.html"),
                              ("../v1/nope.html", "https://books.example/v1/nope.html")):
            with self.subTest(link=link):
                with self.assertRaises(builder.Refusal) as error:
                    self.build(f"[Read]({link})", settings=LINKED)
                self.assertIn(f"would lead to {address!r}", str(error.exception))
                with self.assertRaisesRegex(builder.Refusal, "has an unresolved link"):
                    self.build(f"[Read]({link})", settings="")
        for link in ("../v1/gonk/x.html", "/v1/gonk/x.html"):
            with self.subTest(link=link):
                html, _ = self.build_printing(f"[Read]({link})")
                self.assertIn('href="https://books.example/v1/gonk/x.html"', html)

    # A sibling Book lists the site's root to link to the main Book. Its own typos stay refused.
    def test_a_place_that_holds_the_book(self):
        settings = ('[book."books/learning"]\npublished = "https://books.example/v1/gonk/"\n'
                    'linked = ["https://books.example/v1/"]')
        html, _ = self.build_printing("[Read](../index.html)", settings=settings)
        self.assertIn('href="https://books.example/v1/index.html"', html)
        with self.assertRaisesRegex(builder.Refusal, "would lead to 'https://books.example/v1/gonk/typo.html'"):
            self.build("[Read](typo.html)", settings=settings)

    # A browser drops tabs and line breaks from an address. No part of the path is added twice.
    def test_tabs_in_a_link(self):
        for link in ("go\tnk/a.html#s", "g\t\t\t\t\t\t\t\tonk/b/../a.html#s"):
            with self.subTest(link=link):
                html, _ = self.build_printing(f'<a href="{link}">Read</a>')
                self.assertIn('href="https://books.example/v1/gonk/a.html#s"', html)

    # 7. Only links a reader follows: a load from a listed place is never led there.
    def test_loads_still_refused(self):
        for markup in ('<img src="https://books.example/v1/gonk/logo.png" alt="Logo">',
                       '<script src="https://books.example/v1/gonk/x.js"></script>',
                       '<link rel="stylesheet" href="https://books.example/v1/toolbox/t.css">',
                       '<iframe src="https://books.example/v1/gonk/" title="G"></iframe>'):
            with self.subTest(markup=markup):
                with self.assertRaisesRegex(builder.Refusal, "loads .*books.example/v1/"):
                    self.build(markup, settings=LINKED)
                self.assertFalse(self.out.exists())
        for markup in ('<img src="gonk/logo.png" alt="Logo">', '<script src="gonk/x.js"></script>',
                       '<iframe src="gonk/x.html" title="G"></iframe>'):
            with self.subTest(markup=markup):
                html, out = self.build_printing(markup)
                self.assertIn(markup.split(" ", 1)[1].split(">")[0], html)
                self.assertNotIn("books.example/v1/gonk", html)
                self.assertEqual(out, "")

    # 8. Each address once, sorted, and no network request.
    def test_printed_once_sorted(self):
        _, out = self.build_printing(
            "[T](toolbox/t.html?x=1) [G](gonk/b.html) [G again](gonk/b.html#top) [A](gonk/a.html)")
        self.assertEqual(out.splitlines(), [
            "build_release: chapter links lead to these pages beside the book, which the builder "
            "did not check; open each to see that it exists:",
            "  https://books.example/v1/gonk/a.html",
            "  https://books.example/v1/gonk/b.html",
            "  https://books.example/v1/toolbox/t.html",
        ])

    # 9. A Book that is also in this course still leads to its published site.
    def test_book_in_this_course(self):
        shutil.copytree(self.course / "books/learning", self.course / "books/gonk")
        (self.course / "books/gonk/src/SUMMARY.md").write_text("# Summary\n\n- [Lesson](lesson.md)\n")
        (self.course / "books/gonk/src/lesson.md").write_text("# Gonk\n")
        (self.src / "SUMMARY.md").write_text("# Summary\n\n- [Lesson](lesson.md)\n")
        (self.src / "lesson.md").write_text("# Lesson\n\n[Gonk](gonk/lesson.html)\n")
        (self.course / "course.toml").write_text(
            'format = "urn:iki:learn:manifest:v1"\nname = "test"\n'
            '[[module]]\nname = "reading"\nunits = ["lesson", "other"]\n'
            '[unit.lesson]\nkind = "mdbook-chapter"\npath = "books/learning"\nchapter = "lesson.md"\n'
            '[unit.other]\nkind = "mdbook-chapter"\npath = "books/gonk"\nchapter = "lesson.md"\n'
            + LINKED + '\n[book."books/gonk"]\npublished = "https://books.example/v1/gonk/"\n')
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            builder.build(self.course, "v1", self.out, False)
        html = (self.out / "v1/unit/lesson/page/lesson.html").read_text()
        out = printed.getvalue()
        self.assertIn('href="https://books.example/v1/gonk/lesson.html"', html)
        self.assertTrue((self.out / "v1/unit/other/page/lesson.html").is_file())
        self.assertIn("  https://books.example/v1/gonk/lesson.html", out.splitlines())
