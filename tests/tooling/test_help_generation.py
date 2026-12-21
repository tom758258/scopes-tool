"""Protect canonical Help links and the packaged runtime mirrors."""

from html.parser import HTMLParser
from pathlib import Path
import re
import runpy

import pytest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[2]


class HelpPage(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.lang = None
        self.ids = set()
        self.links = []
        self.images = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.lang = attrs.get("lang")
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag in ("a", "link") and "href" in attrs:
            self.links.append(attrs["href"])
        if tag == "img":
            self.images.append(attrs.get("src"))


def test_generated_help_languages_links_and_runtime_sync(tmp_path):
    generator = runpy.run_path(str(ROOT / "scripts/generate_help.py"))
    generator["generate"](tmp_path)
    names = {"cli.html", "cli.zh-TW.html", "webui.html", "webui.zh-TW.html",
             "supported-models.html", "supported-models.zh-TW.html", "help.css"}
    assert {path.name for path in tmp_path.iterdir()} == names
    pages = {name: HelpPage((tmp_path / name).read_text(encoding="utf-8"))
             for name in names if name.endswith(".html")}
    for name, page in pages.items():
        assert page.lang == ("zh-TW" if ".zh-TW." in name else "en")
        assert "help-content" in page.ids
        assert not page.images
        rendered = (tmp_path / name).read_text(encoding="utf-8")
        assert not re.search(r"<code>(?:\.\./|docs/)[^<]*\.md</code>", rendered)
        for href in page.links:
            link = urlsplit(href)
            if link.scheme or link.netloc:
                assert link.scheme == "https", href
                continue
            target = unquote(link.path) or name
            assert target in names, (name, href)
            if link.fragment:
                assert unquote(link.fragment) in pages[target].ids, (name, href)
    for owner, guide in (("scopes_tool_cli/help", "cli"),
                         ("scopes_tool_webui/static/help", "webui")):
        for name in (f"{guide}.html", f"{guide}.zh-TW.html", "supported-models.html",
                     "supported-models.zh-TW.html", "help.css"):
            assert (ROOT / "src" / owner / name).read_bytes() == (tmp_path / name).read_bytes()


def test_help_rejects_unbundled_local_markdown_links():
    generator = runpy.run_path(str(ROOT / "scripts/generate_help.py"))
    rendered = '<a href="../contracts/scopes-cli-jsonl-contract.md">contract</a>'
    with pytest.raises(ValueError, match="Offline Help link is not bundled"):
        generator["rewrite_links"](rendered, ROOT / "docs/core/supported-models.md")


def test_help_preserves_link_title_fragment_and_attribute_order():
    rewrite = runpy.run_path(str(ROOT / "scripts/generate_help.py"))["rewrite_links"]
    source = ROOT / "docs/cli/USER_GUIDE.md"
    page = HelpPage(rewrite(
        '<a title="Models" href="../core/supported-models.md#contents">Models</a>',
        source,
    ))
    assert page.links == ["supported-models.html#contents"]
    assert 'title="Models"' in rewrite(
        '<a href="../core/supported-models.md#contents" title="Models">Models</a>',
        source,
    )


@pytest.fixture
def sample_help(tmp_path):
    generate = runpy.run_path(str(ROOT / "scripts/generate_help.py"))["generate"]
    globals_ = generate.__globals__
    globals_.update(REPO_ROOT=tmp_path, SOURCES=(
        ("first.md", "first.html", "en"), ("last.md", "last.html", "en"),
    ))
    (tmp_path / "docs/help").mkdir(parents=True)
    (tmp_path / "docs/help/template.html").write_text(
        '<html lang="{{lang}}"><title>{{title}}</title>{{content}}</html>', encoding="utf-8",
    )
    (tmp_path / "docs/help/help.css").touch()
    (tmp_path / "first.md").write_text("# First", encoding="utf-8")
    return generate, tmp_path / "last.md", tmp_path / "output"


@pytest.mark.parametrize("body", [
    '<div class="unapproved"></div>',
    '<a id="unclosed">',
    '<a id="has-content">Text</a>',
    '[Reference](../missing.md "Title")',
    '[Reference](file:///manual.html)',
    '![Picture](file:///x.png)',
    '![Picture](../missing.png)',
    '![Picture](https://example.invalid/a.png)',
])
def test_help_validates_all_sources_before_writing(sample_help, body):
    generate, source, output = sample_help
    source.write_text(f"# Help\n\n{body}", encoding="utf-8")
    with pytest.raises(ValueError):
        generate(output)
    assert not output.exists()


def test_help_preserves_markdown_character_entities(sample_help):
    generate, source, output = sample_help
    content = "A &amp; B &copy; &#169; &#xA9;"
    source.write_text(f"# Help\n\n{content}", encoding="utf-8")

    generate(output)

    assert content in (output / "last.html").read_text(encoding="utf-8")
