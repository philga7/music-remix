import json
import shutil
from pathlib import Path

import pytest

from guards import ledger

ROOT = Path(__file__).parents[1]


@pytest.fixture
def app(tmp_path: Path) -> Path:
    """A copy of the pinned Ledger next to an empty app."""
    shutil.copytree(ROOT / "design/ledger", tmp_path / "design/ledger")
    (tmp_path / "web/src").mkdir(parents=True)
    (tmp_path / "src").mkdir()
    return tmp_path


def css(app: Path, text: str, name: str = "web/src/app.css") -> list[str]:
    (app / name).parent.mkdir(exist_ok=True)
    (app / name).write_text(text)
    return ledger.check(app)


def test_this_repository_passes() -> None:
    assert ledger.check(ROOT) == []


@pytest.mark.parametrize("name", ["tokens.css", "LEDGER.md", "fonts/Geist-Variable.woff2", "fonts/OFL.txt"])
def test_tampered_file_fails(app: Path, name: str) -> None:
    with (app / "design/ledger" / name).open("ab") as file:
        file.write(b" ")
    assert any(name in p and "sha256" in p for p in ledger.check(app))


def test_missing_and_extra_files_fail(app: Path) -> None:
    (app / "design/ledger/fonts/OFL.txt").unlink()
    (app / "design/ledger/extra.css").write_text("")
    problems = ledger.check(app)
    assert any("OFL.txt" in p and "missing" in p for p in problems)
    assert any("extra.css" in p and "not listed" in p for p in problems)


def test_source_json_records_where_each_file_came_from() -> None:
    source = json.loads((ROOT / "design/ledger/SOURCE.json").read_text())
    assert source["repo"] == "philga7/informed-news"
    assert len(source["commit"]) == 40
    assert source["date"]
    for entry in source["files"]:
        assert entry["sources"], entry["path"]
        for origin in entry["sources"]:
            assert origin["path"] and len(origin["sha256"]) == 64
        if entry["kind"] == "copy":
            assert [o["sha256"] for o in entry["sources"]] == [entry["sha256"]]


def test_ledger_tokens_pass(app: Path) -> None:
    good = """
    @media (max-width: 40rem) { .a { border-radius: var(--radius-sm) var(--radius-lg); } }
    .a { color: var(--ledger-text); background: transparent; border: 1px solid var(--ledger-line);
         font-family: var(--font-mono); border-radius: 0; outline-color: currentColor; }
    .b { font: inherit; color: #8FB3FF; border-radius: 6px; }
    """
    assert css(app, good) == []


@pytest.mark.parametrize(
    "rule",
    [
        "color: #ff0000",
        "color: #f00",
        "background: #0a0a0bcc",
        "color: rebeccapurple",
        "border: 1px solid Red",
        "background: rgb(1 2 3)",
        "color: rgba(143, 179, 255, 0.5)",
        "color: oklch(0.7 0.1 200)",
        "color: color-mix(in srgb, var(--ledger-text), black)",
        "color: var(--not-a-token)",
        "color: var(--ledger-text, #123456)",
        "--mine: #123456",
        "--ledger-text: #ededed",
        "box-shadow: 0 1px 2px var(--ledger-line)",
        "background: linear-gradient(var(--ledger-bg), var(--ledger-panel))",
    ],
)
def test_stray_color_fails(app: Path, rule: str) -> None:
    assert css(app, f"@media screen {{ .a {{ & b {{ {rule}; }} }} }}") != []


@pytest.mark.parametrize(
    "text",
    [
        ".a { font-family: 'Comic Sans MS'; }",
        ".a { font-family: var(--font-sans), Arial; }",
        ".a { font: 12px/1.4 Helvetica, sans-serif; }",
        ".a { --app-font: Papyrus; font-family: var(--app-font); }",
        "@font-face { font-family: Foo; src: url('./foo.woff2'); }",
        "@import url('https://fonts.example/css');",
        ".a { background-image: url(https://example.com/x.png); }",
    ],
)
def test_stray_font_or_remote_file_fails(app: Path, text: str) -> None:
    assert css(app, text) != []


@pytest.mark.parametrize(
    "rule",
    ["border-radius: 5px", "border-radius: 50%", "border-top-left-radius: 1rem", "border-radius: 4px 7px"],
)
def test_stray_radius_fails(app: Path, rule: str) -> None:
    assert css(app, f".a {{ {rule}; }}") != []


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("web/src/A.svelte", "<p>hi</p>\n<style>\n.a { color: #123456; }\n</style>"),
        ("web/src/A.svelte", '<p style="color: red">hi</p>'),
        ("web/src/A.svelte", '<p style:color="#123456">hi</p>'),
        ("web/src/A.svelte", '<svg><path fill="#123456" /></svg>'),
        ("web/src/A.svelte", '<svg><path stroke="red" /></svg>'),
        ("web/index.html", '<meta name="theme-color" content="#123456" />'),
        ("web/index.html", '<link rel="stylesheet" href="https://fonts.example/css" />'),
        ("web/src/a.ts", "el.style.color = '#123456';"),
        ("web/src/a.ts", "ctx.fillStyle = `rgb(1, 2, 3)`;"),
        ("web/src/a.ts", "ctx.font = '12px Arial';"),
        ("web/src/A.svelte", "<p style:color={hot ? 'red' : 'blue'}>hi</p>"),
        ("web/src/A.svelte", "<p style:border-radius={'5px'}>hi</p>"),
        ("web/src/A.svelte", "<p style:font-family={'Arial'}>hi</p>"),
        ("web/src/A.svelte", "<path fill={'red'} />"),
        ("web/src/A.svelte", "<path fill=red />"),
        ("web/src/A.svelte", '<p style="color: {hot ? `red` : `blue`}">hi</p>'),
        ("web/src/A.svelte", "<script>\nimport 'some-package/theme.css';\n</script>"),
        ("web/src/a.ts", "el.style.setProperty('color', 'red');"),
        ("web/src/a.ts", "el.style.cssText = 'color: red; font-family: Arial';"),
        ("web/src/a.ts", "Object.assign(el.style, { fontFamily: 'Arial', borderRadius: '5px' });"),
        ("web/src/a.ts", "// don't\nconst c = '#123456'; // it's here"),
        ("web/src/a.ts", "import 'some-package/theme.css';"),
        ("web/src/app.css", "@import 'some-package/theme.css';"),
        ("web/src/app.css", ".a { color: CanvasText; }"),
        ("web/public/extra.css", ".a { color: red; }"),
        ("web/src/a.scss", ".a { color: var(--ledger-text); }"),
        ("src/page.py", "HTML = '<p style=\"color: #123456\">hi</p>'"),
    ],
)
def test_styles_outside_css_files_are_checked(app: Path, name: str, text: str) -> None:
    assert css(app, text, name) != []


def test_links_and_svelte_blocks_are_not_mistaken_for_colors(app: Path) -> None:
    text = '<a href="#add">Add</a>\n{#each [1] as n}<b id="bed">{n}</b>{/each}\n<p class="red">tan</p>'
    assert css(app, text, "web/src/A.svelte") == []


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("web/src/a.ts", "document.querySelector('#add')?.closest('#bed');"),
        ("web/src/a.ts", "const chord = 'C#add9'; const note = 'see #123';"),
        ("web/src/a.ts", "import './app.css';\nimport '../../design/ledger/tokens.css';"),
        ("web/src/a.ts", "el.style.setProperty('width', `${n}%`); el.style.color = 'var(--ledger-blue)';"),
        ("web/src/A.svelte", '<div style="width: {n}%" class="bar"></div>'),
        ("web/src/A.svelte", "<p style:color={hot ? 'var(--ledger-red)' : 'var(--ledger-text)'}>hi</p>"),
        ("web/src/A.svelte", '<svg><use href=\'#face\' /><path fill="none" stroke="currentColor" /></svg>'),
        ("src/a.py", '"""Fixes #123 and #add."""\n'),
    ],
)
def test_ordinary_code_passes(app: Path, name: str, text: str) -> None:
    assert css(app, text, name) == []


def test_finder_files_are_ignored(app: Path) -> None:
    (app / "design/ledger/.DS_Store").write_bytes(b"x")
    assert ledger.check(app) == []


def test_command_line_exit_codes(app: Path) -> None:
    assert ledger.main(["--repo", str(app)]) == 0
    css(app, ".a { color: red; }")
    assert ledger.main(["--repo", str(app)]) == 1
