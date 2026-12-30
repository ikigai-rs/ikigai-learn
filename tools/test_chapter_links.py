"""Reader navigation through the pinned mdBook and the release builder."""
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
        for link, rendered in (("hidden.md", "hidden.html"), ("lost.html", "lost.html"),
                               ("gonk/index.html", "gonk/index.html"),
                               ("#absent", "#absent"), ("lesson.html#missing", "lesson.html#missing")):
            with self.subTest(link=link):
                with self.assertRaises(builder.Refusal) as error:
                    self.build(f"[Read]({link})", "\n<!--\n- [Hidden](hidden.md)\n-->\n")
                self.assertEqual(str(error.exception),
                                 f"The unit 'lesson' has an unresolved link {rendered!r} in 'lesson.html': "
                                 "link to a chapter, a file in the book or a heading on this page; "
                                 "for a page on another site or Book, use its full https:// address.")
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
        with self.assertRaisesRegex(builder.Refusal, "unresolved link 'k.html'"):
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
             "use published or remove the field."),
        ):
            with self.subTest(settings=settings):
                with self.assertRaises(builder.Refusal) as error:
                    self.build(settings=settings)
                self.assertEqual(str(error.exception), message)
