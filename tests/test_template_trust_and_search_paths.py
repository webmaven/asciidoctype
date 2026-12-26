"""Tests for template trust, search-path auditing, and view providers."""

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from asciidoctrine import ExtensionBlock, Node
from asciidoctrine.nodes import Callout, Document, Listing, Paragraph, Text

import asciidoctype
from asciidoctype import AsciiDoctypeRenderer, ViewSpec
from asciidoctype.linter import audit_search_paths, audit_template_directory, clear_audit_cache


def test_highlight_code_preserves_callout_conum_badges():
    seen_codes: list[str] = []

    def fake_highlighter(code: str, lang: str) -> str:
        seen_codes.append(code)
        # Simulate a syntax highlighter that wraps code without knowing about callouts
        return f'<pre class="highlight"><code class="language-{lang}">{code}</code></pre>'

    renderer = AsciiDoctypeRenderer(highlighter=fake_highlighter)
    node = Listing(
        inlines=[
            Text("x = 1 "),
            Callout(1),
            Text("\ny = 2 "),
            Callout(2),
        ],
        attributes={"language": "python"},
    )
    html = renderer.highlight_code(node)
    assert seen_codes == ["x = 1 \ny = 2 "]
    assert html is not None
    assert '<i class="conum" data-value="1"><b>1</b></i>' in html
    assert '<i class="conum" data-value="2"><b>2</b></i>' in html


def test_get_listing_uid_deterministic_without_mutating_node(tmp_path: Path):
    renderer = AsciiDoctypeRenderer()
    node = Listing([Text("print(1)")])
    ctx: dict[str, Any] = {}

    uid1 = renderer.get_listing_uid(node, ctx)
    uid2 = renderer.get_listing_uid(node, ctx)
    assert uid1 == uid2 == "listing-1"
    assert node.id is None

    titled_node = Listing([Text("print(2)")])
    titled_node.title = "My Example!"
    assert renderer.get_listing_uid(titled_node, ctx) == "my-example-2"

    explicit_node = Listing([Text("print(3)")], attributes={"id": "custom-id"})
    assert renderer.get_listing_uid(explicit_node, ctx) == "custom-id"

    # Multi-listing document render must produce distinct IDs across sibling listings
    tpl_dir = tmp_path / "uid_tpl"
    tpl_dir.mkdir()
    (tpl_dir / "listing.html").write_text(
        '<div tal:attributes="data-uid python:renderer.get_listing_uid(node, ctx)" />',
        encoding="utf-8",
    )
    doc_renderer = AsciiDoctypeRenderer(search_paths=[tpl_dir])
    doc = Document(
        blocks=[
            Listing([Text("a")]),
            Listing([Text("b")]),
        ]
    )
    rendered = doc_renderer.render(doc)
    assert 'data-uid="listing-1"' in rendered
    assert 'data-uid="listing-2"' in rendered


def test_render_math_variant_routing():
    renderer = AsciiDoctypeRenderer()
    am_inline = renderer.render_math("x^2", "asciimath", display="inline")
    assert "<math" in am_inline
    am_block = renderer.render_math("x^2", "asciimath", display="block")
    assert 'display="block"' in am_block

    lx_block = renderer.render_math(r"\frac{1}{2}", "latexmath", display="block")
    assert "<math" in lx_block
    stem_block = renderer.render_math(r"\frac{1}{2}", "stem", display="block")
    assert "<math" in stem_block


def test_trusted_markup_decorator_and_clean_core_templates():
    from asciidoctype import trusted_markup
    from asciidoctype.linter import SAFE_EXPRESSIONS, lint_template_source

    assert callable(trusted_markup)
    assert "asciimath2mathml" not in SAFE_EXPRESSIONS
    assert "latex2mathml" not in SAFE_EXPRESSIONS

    # passthrough.html is no longer special-cased; unsafe structure in passthrough.html must warn
    findings = lint_template_source(
        "<div tal:content=\"structure node.get('raw')\" />",
        template_name="passthrough.html",
    )
    assert len(findings) == 1

    # Unannotated renderer.render_* must still warn (word/paren boundary check)
    untrusted_findings = lint_template_source(
        '<div tal:replace="structure python:renderer.render_untrusted(node)" />'
    )
    assert len(untrusted_findings) == 1

    # tal:define binding to @trusted_markup method works with structure python:var
    assert (
        lint_template_source(
            '<div tal:define="highlighted python:renderer.highlight_code(node)" '
            'tal:replace="structure python:highlighted" />'
        )
        == []
    )

    # Core templates (html5 + xhtml) must pass lint_template_source with zero warnings/errors
    core_dir = Path(asciidoctype.__file__).parent / "core_templates"
    for fmt in ("html5", "xhtml"):
        assert audit_template_directory(core_dir / fmt, recursive=True) == []


def test_layered_search_paths_and_view_providers(tmp_path: Path):
    assert not hasattr(AsciiDoctypeRenderer, "register_template_directory")
    assert not hasattr(AsciiDoctypeRenderer, "_PLUGIN_TEMPLATE_DIRS")

    for attr in ("extract_plain_text", "get_document_title", "partition_table_rows"):
        assert attr not in asciidoctype.__all__
    for method in ("extract_text", "get_document_title", "partition_table_rows"):
        assert not hasattr(AsciiDoctypeRenderer, method)

    plugin_dir = tmp_path / "plugin"
    user_dir = tmp_path / "user"
    plugin_dir.mkdir()
    user_dir.mkdir()
    (plugin_dir / "paragraph.html").write_text(
        "<p class='plugin' tal:content='node.plain_text' />", encoding="utf-8"
    )
    (user_dir / "paragraph.html").write_text(
        "<p class='user' tal:content='node.plain_text' />", encoding="utf-8"
    )

    def my_view_provider(node: Node, ctx: dict[str, Any] | None) -> list[ViewSpec] | None:
        if node.name == "paragraph":
            return [ViewSpec(id="preview", label="Preview", content="<p>ok</p>")]
        return None

    renderer = AsciiDoctypeRenderer(
        search_paths=[user_dir],
        plugin_search_paths=[plugin_dir],
        view_providers=[my_view_provider],
    )
    node = Paragraph([Text("hi")])
    html = renderer.render(node)
    assert 'class="user"' in html or "class='user'" in html
    views = renderer.get_derived_views(node, {})
    assert views == [ViewSpec(id="preview", label="Preview", content="<p>ok</p>", language="")]
    assert dataclasses.is_dataclass(views[0])
    with pytest.raises(dataclasses.FrozenInstanceError):
        views[0].label = "Changed"  # type: ignore[misc]


def test_audit_search_paths_recursive_and_size_cache(tmp_path: Path):
    clear_audit_cache()
    sub = tmp_path / "sub"
    sub.mkdir()
    tpl = sub / "custom.html"
    tpl.write_text('<div tal:content="structure evil()" />', encoding="utf-8")

    with pytest.warns(UserWarning, match="custom.html"):
        findings = audit_search_paths([tmp_path], strict=False)
    assert len(findings) == 1


def test_extension_block_kind_routing(tmp_path: Path):
    tpl_dir = tmp_path / "ext_tpl"
    tpl_dir.mkdir()
    (tpl_dir / "custom-widget.html").write_text(
        "<div class=\"widget\" tal:content=\"python:node.attributes.get('label', '')\" />",
        encoding="utf-8",
    )
    renderer = AsciiDoctypeRenderer(search_paths=[tpl_dir])
    node = ExtensionBlock(kind="custom-widget", attributes={"label": "ok"})
    html = renderer.render(node)
    assert '<div class="widget">ok</div>' in html
