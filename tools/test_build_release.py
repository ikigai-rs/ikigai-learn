"""The builder's refusals, pinned word for word.

Run it with the Python of the environment tools/install_lectern.sh made, and LECTERN_COMMIT
set to the commit installed there:

    LECTERN_COMMIT=<commit> VENV/bin/python tools/test_build_release.py
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "sample" / "course"
PIN = os.environ["LECTERN_COMMIT"]


def refusal(edit, env=None):
    with tempfile.TemporaryDirectory() as tmp:
        course = Path(tmp) / "course"
        shutil.copytree(SAMPLE, course)
        edit(course)
        run = subprocess.run(
            [sys.executable, str(HERE / "build_release.py"), str(course), "v1", str(Path(tmp) / "out")],
            capture_output=True, text=True, env=dict(os.environ, **(env or {})),
        )
        assert run.returncode == 2, run
        assert "Traceback" not in run.stderr, run.stderr
        assert not (Path(tmp) / "out").exists(), "a refused release writes nothing"
        return run.stderr.strip()


def same(_course):
    pass


def asset_base(url):
    # At the top of deck.toml: after the [reveal] table the key would land inside it.
    def edit(course):
        deck = course / "units" / "intro" / "deck.toml"
        deck.write_text(f'asset_base = "{url}"\n' + deck.read_text())
    return edit


def cdn_assets(course):
    deck = course / "units" / "recall" / "deck.toml"
    deck.write_text(deck.read_text().replace('assets = "vendored"', 'assets = "cdn"'))


def no_reveal_table(course):
    deck = course / "units" / "recall" / "deck.toml"
    deck.write_text(deck.read_text().replace('\n[reveal]\nassets = "vendored"\n', ""))


def unknown_kind(course):
    manifest = course / "course.toml"
    manifest.write_text(manifest.read_text().replace(
        '[unit.recall]\nkind = "lectern-deck"', '[unit.recall]\nkind = "mdbook-chapter"'))


def no_deck(course):
    (course / "units" / "recall" / "deck.toml").unlink()


def bad_format(course):
    manifest = course / "course.toml"
    manifest.write_text(manifest.read_text().replace("urn:iki:learn:manifest:v1", "urn:example:unknown"))


def bad_toml(course):
    (course / "units" / "intro" / "deck.toml").write_text('title = "unclosed\n')


checks = [
    (asset_base(url), None,
     f"build_release: The unit 'intro' sets asset_base to the URL '{url}', "
     "and a release must be self-contained: set asset_base to a local directory, or remove it.")
    for url in ("https://cdn.example/assets", "//cdn.example/assets", "data:text/css,a",
                "ftp://files.example/assets", "file:///srv/assets", "HTTPS://CDN.EXAMPLE/a",
                "git+ssh://git.example/assets")
] + [
    (edit, None,
     f"build_release: The unit 'recall' loads reveal.js from a CDN (its [reveal] assets is "
     "'cdn'), and a release must be self-contained: set assets = \"vendored\" under [reveal] "
     "in its deck.toml.")
    for edit in (cdn_assets, no_reveal_table)
] + [
    (bad_format, None,
     'build_release: The course manifest must say format = "urn:iki:learn:manifest:v1": add that line.'),
    (unknown_kind, None,
     "build_release: The unit 'recall' has source kind 'mdbook-chapter', which this builder does "
     'not know: set kind = "lectern-deck".'),
    (no_deck, None,
     "build_release: The unit 'recall' has no deck.toml in units/recall: add the deck's deck.toml "
     "there, or set the unit's path in course.toml to the directory that holds it."),
    (same, {"LECTERN_COMMIT": ""},
     "build_release: LECTERN_COMMIT is not set to a full 40-character commit: set it to the "
     "Lectern commit tools/install_lectern.sh installed."),
    (same, {"LECTERN_COMMIT": "0" * 40},
     f"build_release: The installed Lectern is commit {PIN}, not LECTERN_COMMIT {'0' * 40}: "
     "reinstall Lectern at LECTERN_COMMIT with tools/install_lectern.sh, or set LECTERN_COMMIT "
     "to the installed commit."),
]
def builder_is_url(value):
    spec = importlib.util.spec_from_file_location("build_release_url", HERE / "build_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.is_url(value)


for edit, env, want in checks:
    got = refusal(edit, env)
    assert got == want, f"\n got: {got}\nwant: {want}"

# Malformed TOML is a sentence too, naming the file (the parser's detail varies by version).
got = refusal(bad_toml)
assert got.startswith("build_release: ") and "deck.toml is not valid UTF-8 TOML" in got, got
assert got.endswith(": fix it there."), got

# A local asset_base is a path, not a URL, a Windows drive included.
for path in ("assets", "./assets", "/srv/assets", "C:\\decks\\assets", "c:/decks/assets"):
    assert not builder_is_url(path), path

# A built page that loads from another host is refused; a plain link is not a load.
spec = importlib.util.spec_from_file_location("build_release", HERE / "build_release.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
# 0.1.0 manifests remain accepted during the compatibility release.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE, course)
    manifest = course / "course.toml"
    manifest.write_text(manifest.read_text().replace(
        "urn:iki:learn:manifest:v1", "urn:learn:manifest:v1"))
    _, parsed, _ = builder.load_manifest(course)
    assert parsed["format"] == "urn:learn:manifest:v1"
loads = [
    '<script src="https://cdn.example/reveal.js"></script>',
    '<link rel="stylesheet" href="//cdn.example/reveal.css">',
    "import mermaid from 'https://cdn.example/mermaid.mjs';",
    "body { background: url(https://cdn.example/bg.png) }",
    "![a chart](https://cdn.example/chart.png)",
]
for load in loads:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "index.html").write_text(load)
        try:
            builder.check_self_contained("intro", Path(tmp))
        except builder.Refusal as refusal_:
            assert str(refusal_).startswith("The unit 'intro' builds a page that loads "), refusal_
            assert str(refusal_).endswith(
                "from another host, and a release must be self-contained: remove that load from "
                "the deck, or build with a Lectern that copies it into the release."), refusal_
        else:
            raise AssertionError(f"not refused: {load}")
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "index.html").write_text('<a href="https://example.org/">a link</a> <script src="reveal/reveal.js"></script>')
    builder.check_self_contained("intro", Path(tmp))

print(f"ok: {len(checks) + 1} refusals, {len(loads)} remote loads refused, a link and a local load kept")
