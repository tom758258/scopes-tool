"""Generate offline Help from the six canonical Markdown documents."""

from __future__ import annotations

import argparse
import html
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit, urlunsplit

import markdown
from markdown.extensions.toc import TocExtension, slugify_unicode
from markdown.preprocessors import Preprocessor


REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    ("docs/cli/USER_GUIDE.md", "cli.html", "en"),
    ("docs/cli/USER_GUIDE.zh-TW.md", "cli.zh-TW.html", "zh-TW"),
    ("docs/webui/USER_GUIDE.md", "webui.html", "en"),
    ("docs/webui/USER_GUIDE.zh-TW.md", "webui.zh-TW.html", "zh-TW"),
    ("docs/core/supported-models.md", "supported-models.html", "en"),
    ("docs/core/supported-models.zh-TW.md", "supported-models.zh-TW.html", "zh-TW"),
)


_ANCHOR_START = r'<a id="[\w.-]+">'
_ANCHOR_HTML = re.compile(rf'{_ANCHOR_START}|</a>|<div id="[\w.-]+">\s*</div>')
_EMPTY_INLINE_ANCHOR = re.compile(rf'{_ANCHOR_START}\s*</a>')
_HTML_ENTITY = re.compile(r"&(?:[A-Za-z][A-Za-z0-9]*|#[0-9]+|#[xX][0-9A-Fa-f]+);")
_TEMPLATE_TOKEN = re.compile(r"\{\{([^{}]*)\}\}")


class _RecordFencedCode(Preprocessor):
    """Mark trusted HTML stored by the fenced-code preprocessor."""

    count = 0

    def run(self, lines: list[str]) -> list[str]:
        self.count = len(self.md.htmlStash.rawHtmlBlocks)
        return lines


def _render_markdown(text: str, source: Path) -> str:
    renderer = markdown.Markdown(extensions=[
        "fenced_code", "tables", "sane_lists", TocExtension(slugify=slugify_unicode),
    ])
    fenced_code = _RecordFencedCode(renderer)
    # After fenced code (25), before Markdown's raw HTML blocks (20).
    renderer.preprocessors.register(fenced_code, "help_fenced_code_boundary", 21)
    content = renderer.convert(text)
    raw_tags = [raw.strip() for raw in renderer.htmlStash.rawHtmlBlocks[fenced_code.count:]]
    # Markdown also stashes entity references, which are text.
    if any(not (_ANCHOR_HTML.fullmatch(tag) or _HTML_ENTITY.fullmatch(tag)) for tag in raw_tags):
        raise ValueError(f"Raw HTML is not allowed in Offline Help: {source}")
    # Markdown stores inline opening and closing tags as separate entries.
    empty_anchors = len(_EMPTY_INLINE_ANCHOR.findall(content))
    if sum(tag.startswith("<a ") for tag in raw_tags) != empty_anchors or (
        raw_tags.count("</a>") != empty_anchors
    ):
        raise ValueError(f"Offline Help anchors must be empty and closed: {source}")
    return content


class _HelpLinks(HTMLParser):
    def __init__(self, content: str, source: Path) -> None:
        super().__init__()
        self.source = source
        self.targets = {(REPO_ROOT / name).resolve(): output for name, output, _ in SOURCES}
        self.line_offsets = [0, *(match.end() for match in re.finditer("\n", content))]
        self.replacements: list[tuple[int, int, str]] = []
        self.feed(content)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "img":
            raise ValueError(f"Offline Help has no bundled image assets: {self.source}")
        if tag != "a":
            return
        hrefs = [value for name, value in attrs if name == "href"]
        if not hrefs:
            return
        if len(hrefs) != 1 or hrefs[0] is None:
            raise ValueError(f"Invalid Offline Help anchor href: {self.source}")
        rewritten = self._rewrite_href(hrefs[0])
        if rewritten is None:
            return
        fields = [
            (name, rewritten if name == "href" else value) for name, value in attrs
        ]
        markup = "".join(
            f' {name}="{html.escape(value, quote=True)}"' if value is not None else f" {name}"
            for name, value in fields
        )
        line, column = self.getpos()
        start = self.line_offsets[line - 1] + column
        original = self.get_starttag_text()
        ending = " />" if original.endswith("/>") else ">"
        self.replacements.append((start, start + len(original), f"<a{markup}{ending}"))

    def _rewrite_href(self, href: str) -> str | None:
        link = urlsplit(href)
        if (
            any(ord(character) < 32 for character in href)
            or "\\" in href
            or (link.scheme or link.netloc) and (link.scheme != "https" or not link.netloc)
        ):
            raise ValueError(f"Unsafe Offline Help link: {self.source} -> {href!r}")
        if link.scheme or not link.path:
            return None
        target = (self.source.parent / unquote(link.path)).resolve()
        if link.path.startswith("/") or target not in self.targets:
            raise ValueError(
                f"Offline Help link is not bundled: {self.source} -> {link.path}"
            )
        return urlunsplit(("", "", self.targets[target], link.query, link.fragment))


def rewrite_links(content: str, source: Path) -> str:
    links = _HelpLinks(content, source)
    parts = []
    previous = 0
    for start, end, markup in links.replacements:
        parts.extend((content[previous:start], markup))
        previous = end
    parts.append(content[previous:])
    return "".join(parts)


def generate(output_dir: Path) -> None:
    template = (REPO_ROOT / "docs/help/template.html").read_text(encoding="utf-8")
    tokens = _TEMPLATE_TOKEN.findall(template)
    expected = {"lang", "title", "content"}
    unknown = set(tokens) - expected
    if unknown:
        raise ValueError(f"Unknown Help template token: {min(unknown)!r}")
    for token in sorted(expected):
        if tokens.count(token) != 1:
            raise ValueError(f"Help template must contain {{{{{token}}}}} exactly once")

    pages = {}
    for name, output, lang in SOURCES:
        source = REPO_ROOT / name
        text = source.read_text(encoding="utf-8")
        title = re.search(r"^# (.+)$", text, re.MULTILINE)
        if title is None:
            raise ValueError(f"Help source has no H1 title: {name}")
        values = {
            "lang": lang,
            "title": html.escape(title.group(1), quote=True),
            "content": rewrite_links(_render_markdown(text, source), source),
        }
        pages[output] = _TEMPLATE_TOKEN.sub(lambda match: values[match[1]], template)

    stylesheet = (REPO_ROOT / "docs/help/help.css").read_bytes()
    output_dir.mkdir(parents=True, exist_ok=True)
    for output, page in pages.items():
        (output_dir / output).write_text(page, encoding="utf-8", newline="\n")
    (output_dir / "help.css").write_bytes(stylesheet)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / ".tmp_tests/generated_help")
    args = parser.parse_args()
    generate(args.output_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
