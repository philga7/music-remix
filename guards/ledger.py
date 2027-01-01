"""Ledger guard: the pinned styling is untouched, and app styles use nothing but its tokens.

Parses CSS files and the styles inside Svelte, HTML, TypeScript and Python files.
"""

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import tinycss2
from tinycss2.color4 import parse_color

PIN = "design/ledger"
APP_DIRS = ("web", "src")
SKIP_DIRS = {"node_modules", "dist", "__pycache__"}
BUILT = Path("src/music_remix/static")
MARKUP = {".svelte", ".html", ".svg"}
CODE = {".ts", ".js", ".mjs", ".tsx", ".jsx", ".py"}
UNSUPPORTED = {".scss", ".sass", ".less", ".styl", ".pcss", ".postcss"}

FONT_TOKENS = {"--font-sans", "--font-mono"}
KEYWORDS = {"inherit", "initial", "unset", "revert", "revert-layer"}
COLOR_FUNCTIONS = set(
    "rgb rgba hsl hsla hwb lab lch oklab oklch color color-mix light-dark device-cmyk".split()
)
SHADOWS = {"box-shadow", "text-shadow"}
# Words in these properties are names chosen by the author, so "tan" there is not a color.
NAME_PROPERTIES = re.compile(
    r"^(grid|animation|transition|will-change|counter|content|container|view-transition|font)"
)

SYSTEM_COLORS = set(
    "accentcolor accentcolortext activetext buttonborder buttonface buttontext canvas canvastext field"
    " fieldtext graytext highlight highlighttext linktext mark marktext"
    " selecteditem selecteditemtext visitedtext".split()
)

HEX = re.compile(r"#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})", re.IGNORECASE)
COLOR_CALL = re.compile(rf"\b(?:{'|'.join(sorted(COLOR_FUNCTIONS, key=len, reverse=True))})\(", re.IGNORECASE)
PAINT = re.compile(r"fill|stroke|color|stop-color|flood-color|lighting-color|bgcolor")
BRACES = r"\{(?:[^{}]|\{[^{}]*\})*\}"
ATTRIBUTE = re.compile(rf"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|({BRACES})|([^\s"'>{{}}]+))""")
STYLE_BLOCK = re.compile(r"<style\b[^>]*>(.*?)</style\s*>", re.DOTALL | re.IGNORECASE)
SCRIPT_BLOCK = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.DOTALL | re.IGNORECASE)
REMOTE = re.compile(r"^\s*(?:https?:)?//", re.IGNORECASE)
STRING = re.compile(r""""((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`""")
COMMENT = re.compile(
    r"""("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`)|//[^\n]*|/\*.*?\*/""", re.DOTALL
)
QUOTED = r"""(["'`])((?:(?!\{0}).)*)\{0}"""
STYLE_NAMES = (
    "font|fontFamily|boxShadow|textShadow|color|fill|stroke|fillStyle|strokeStyle|backgroundColor|background|backgroundImage"
    r"|border(?:Top|Right|Bottom|Left)?(?:Color)?|border\w*Radius|outline(?:Color)?|caretColor|accentColor|stopColor"
)
# el.style.color = 'red', ctx.font = '…', { borderRadius: '5px' }
STYLE_VALUE = re.compile(rf"""\b({STYLE_NAMES})['"]?\]?\s*[:=]\s*{QUOTED.format(2)}""")
SET_PROPERTY = re.compile(rf"""setProperty\(\s*{QUOTED.format(1)}\s*,\s*{QUOTED.format(3)}""")
CSS_TEXT = re.compile(rf"""cssText\s*\+?=\s*{QUOTED.format(1)}""")
PACKAGE_CSS = re.compile(r"""import\s[^;\n]*?["']([^."'/][^"']*\.css(?:\?[^"']*)?)["']""")
SELECTOR_CALL = re.compile(r"""(?:querySelector(?:All)?|closest|matches)(?:<[^>]*>)?\([^)]*\)""")


def check_pin(root: Path) -> list[str]:
    folder = root / PIN
    listed = {
        entry["path"]: entry["sha256"] for entry in json.loads((folder / "SOURCE.json").read_text())["files"]
    }
    present = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} - {"SOURCE.json"}
    present = {
        name for name in present if not name.endswith(".DS_Store")
    }  # Finder makes these; git ignores them
    problems = [f"{PIN}/{name}: missing" for name in sorted(listed.keys() - present)]
    problems += [f"{PIN}/{name}: not listed in SOURCE.json" for name in sorted(present - listed.keys())]
    for name in sorted(present & listed.keys()):
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != listed[name]:
            problems.append(f"{PIN}/{name}: does not match its sha256 in SOURCE.json")
    return problems


def read_tokens(root: Path) -> dict[str, str]:
    css = re.sub(r"/\*.*?\*/", "", (root / PIN / "tokens.css").read_text(), flags=re.DOTALL)
    return {name: value.strip().lower() for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", css)}


class StyleChecker:
    def __init__(self, tokens: dict[str, str]) -> None:
        self.tokens = tokens
        self.colors = {v for k, v in tokens.items() if k.startswith("--ledger-")}
        self.radii = {v for k, v in tokens.items() if k.startswith("--radius-")}

    def file(self, path: Path) -> Iterator[str]:
        suffix, text = path.suffix.lower(), path.read_text()
        if suffix in UNSUPPORTED:
            yield f"{suffix} files cannot be checked; write plain CSS"
        elif suffix == ".css":
            yield from self.css(text)
        elif suffix in MARKUP:
            for block in STYLE_BLOCK.findall(text):
                yield from self.css(block)
            yield from self.markup(STYLE_BLOCK.sub("", text))
        elif suffix in CODE:
            yield from self.code(text)

    def css(self, text: str) -> Iterator[str]:
        yield from self.nodes(tinycss2.parse_blocks_contents(text, skip_comments=True, skip_whitespace=True))

    def nodes(self, nodes: list[Any]) -> Iterator[str]:
        for node in nodes:
            if node.type == "declaration":
                yield from self.declaration(node.lower_name, node.value)
            elif node.type == "error":
                yield f"CSS that cannot be read: {node.message}"
            elif node.type == "at-rule" and node.lower_at_keyword == "font-face":
                yield "@font-face: fonts come only from the Ledger pin"
            elif node.type in ("at-rule", "qualified-rule"):
                yield from self.remote(node.prelude)
                if node.type == "at-rule" and node.lower_at_keyword == "import":
                    yield from self.imported(node.prelude)
                if node.content is not None:
                    yield from self.nodes(
                        tinycss2.parse_blocks_contents(node.content, skip_comments=True, skip_whitespace=True)
                    )

    def declaration(self, prop: str, value: list[Any]) -> Iterator[str]:
        shown = f"{prop}: {tinycss2.serialize(value).strip()}"
        parts = list(walk(value))
        yield from self.remote(value)
        if prop in self.tokens:
            yield f"{shown} (redefines a Ledger token)"
        if prop in SHADOWS and tinycss2.serialize(value).strip().lower() not in KEYWORDS | {"none"}:
            yield f"{shown} (Ledger has no shadows)"
        is_font = prop in ("font", "font-family")
        for part in parts:
            if part.type == "function" and part.lower_name == "var":
                yield from self.variable(prop, part, shown)
            elif part.type == "function" and "gradient" in part.lower_name:
                yield f"{shown} (Ledger has no gradients)"
            elif part.type == "function" and part.lower_name == "drop-shadow":
                yield f"{shown} (Ledger has no shadows)"
            elif (part.type == "function" and part.lower_name in COLOR_FUNCTIONS) or (
                part.type == "hash" and f"#{part.value}".lower() not in self.colors
            ):
                yield f"{shown} (not a Ledger color)"
            elif (
                part.type == "ident" and not NAME_PROPERTIES.match(prop) and is_named_color(part.lower_value)
            ):
                yield f"{shown} (not a Ledger color)"
        if is_font and not self.is_ledger_font(prop, value):
            yield f"{shown} (not a Ledger font)"
        if prop.startswith("border-") and prop.endswith("radius"):
            for part in parts:
                if part.type in ("dimension", "percentage", "number") and not self.is_ledger_radius(part):
                    yield f"{shown} (not a Ledger radius)"
                elif part.type == "function" and part.lower_name != "var":
                    yield f"{shown} (not a Ledger radius)"

    def variable(self, prop: str, part: Any, shown: str) -> Iterator[str]:
        name = next((a.value for a in part.arguments if a.type == "ident"), "")
        if name in self.tokens:
            group = name.split("-")[2]
            if prop.startswith("border-") and prop.endswith("radius") and group != "radius":
                yield f"{shown} ({name} is not a radius)"
        elif not name.startswith("--app-"):
            yield f"{shown} ({name} is not a Ledger token; name your own variables --app-…)"
        elif prop in ("font", "font-family") or prop.endswith("radius"):
            yield f"{shown} (fonts and radii must name the Ledger token directly)"

    def is_ledger_font(self, prop: str, value: list[Any]) -> bool:
        if tinycss2.serialize(value).strip().lower() in KEYWORDS:
            return True
        families = value
        if prop == "font":  # the family follows the size
            sizes = [i for i, part in enumerate(value) if part.type in ("dimension", "percentage", "number")]
            families = value[sizes[-1] + 1 :] if sizes else value
        rest = [part for part in families if part.type not in ("whitespace", "comment")]
        return (
            len(rest) == 1
            and rest[0].type == "function"
            and rest[0].lower_name == "var"
            and [a.value for a in rest[0].arguments if a.type not in ("whitespace", "comment")][:1][0]
            in FONT_TOKENS
            and len(rest[0].arguments) == 1
        )

    def is_ledger_radius(self, part: Any) -> bool:
        return part.value == 0 or tinycss2.serialize([part]).lower() in self.radii

    def remote(self, value: list[Any]) -> Iterator[str]:
        for part in walk(value):
            text = part.value if part.type in ("url", "string") else ""
            if isinstance(text, str) and REMOTE.match(text):
                yield f"{text} (styles must not load remote files)"

    def imported(self, prelude: list[Any]) -> Iterator[str]:
        for part in prelude:
            if part.type in ("url", "string") and not part.value.startswith((".", "/")):
                yield f"@import {part.value} (only the app's own CSS can be checked)"

    def markup(self, text: str) -> Iterator[str]:
        for script in SCRIPT_BLOCK.findall(text):
            yield from self.code(script)
        text = SCRIPT_BLOCK.sub("", text)
        for name, *values in ATTRIBUTE.findall(text):
            name, value = name.lower(), next((v for v in values if v), "")
            # A value worked out at run time cannot be checked, but the strings written in it can.
            fixed = [] if "{" in value else [value]
            literals = [text for braces in re.findall(BRACES, value) for text in strings(braces)]
            if name == "style":
                yield from self.css(re.sub(BRACES, "app-dynamic", value))
                if re.search(r"(?:^|;)\s*[\w-]*color\s*:\s*\{", value):
                    for literal in literals:
                        yield from self.css(f"color: {literal}")
            elif name.startswith("style:"):
                for literal in fixed + literals:
                    yield from self.css(f"{name.removeprefix('style:').partition('|')[0]}: {literal}")
            elif PAINT.fullmatch(name) or name == "font-family":
                for literal in fixed + literals:
                    yield from self.css(f"{'font-family' if name == 'font-family' else 'color'}: {literal}")
            elif name not in ("href", "xlink:href", "id", "for"):
                for literal in fixed + literals:
                    yield from self.colors_in(literal)
        for tag in re.findall(r"<link\b[^>]*>", text, re.IGNORECASE):
            if re.search(r"""href\s*=\s*["']?\s*(?:https?:)?//""", tag, re.IGNORECASE):
                yield f"{tag} (styles must not load remote files)"

    def code(self, text: str) -> Iterator[str]:
        text = COMMENT.sub(lambda match: match[1] or " ", text)
        for name in PACKAGE_CSS.findall(text):
            yield f"import {name} (only the app's own CSS can be checked)"
        for prop, _, value in STYLE_VALUE.findall(text):
            css_name = {"fillStyle": "color", "strokeStyle": "color"}.get(prop) or re.sub(
                r"[A-Z]", lambda m: f"-{m[0].lower()}", prop
            )
            yield from self.css(f"{css_name}: {value}")
        for _, prop, _, value in SET_PROPERTY.findall(text):
            yield from self.css(f"{prop}: {value}" if "${" not in value else "")
        for _, value in CSS_TEXT.findall(text):
            yield from self.css(re.sub(r"\$" + BRACES, "app-dynamic", value))
        for value in strings(SELECTOR_CALL.sub(" ", text)):
            if "<" in value and "=" in value:
                yield from self.markup(value)
            else:
                yield from self.colors_in(value)

    def colors_in(self, text: str) -> Iterator[str]:
        """A string that is nothing but a hex color, or that calls a color function."""
        text = text.strip()
        if (HEX.fullmatch(text) and text.lower() not in self.colors) or COLOR_CALL.search(text):
            yield f"{text[:80]} (not a Ledger color)"


def strings(code: str) -> list[str]:
    return [next((g for g in groups if g), "") for groups in STRING.findall(code)]


def is_named_color(word: str) -> bool:
    return word in SYSTEM_COLORS or (
        word not in ("transparent", "currentcolor") and parse_color(word) is not None
    )


def walk(nodes: list[Any]) -> Iterator[Any]:
    for node in nodes:
        yield node
        yield from walk(getattr(node, "arguments", None) or getattr(node, "content", None) or [])


def check_styles(root: Path) -> list[str]:
    checker = StyleChecker(read_tokens(root))
    problems = []
    for folder in APP_DIRS:
        for path in sorted((root / folder).rglob("*")):
            name = path.relative_to(root)
            if path.is_file() and not SKIP_DIRS.intersection(name.parts) and not name.is_relative_to(BUILT):
                if path.suffix.lower() in MARKUP | CODE | UNSUPPORTED | {".css"}:
                    problems += [f"{name}: {problem}" for problem in dict.fromkeys(checker.file(path))]
    return problems


def check(root: Path) -> list[str]:
    return check_pin(root) + check_styles(root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the Ledger pin and the app's styles.")
    parser.add_argument("--repo", type=Path, default=Path(__file__).parents[1])
    problems = check(parser.parse_args(argv).repo)
    for problem in problems:
        print(f"ledger guard: {problem}")
    print(f"ledger guard: {len(problems)} problem(s)" if problems else "ledger guard: OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
