"""P1 contract tests for Task 4.4 in asciidoctype."""

from pathlib import Path
from typing import Any

import pytest

import asciidoctype
from asciidoctype import AsciiDoctypeRenderer
from asciidoctype.linter import audit_search_paths, audit_template_directory, clear_audit_cache


def test_highlight_code_preserves_callout_conum_badges():
    seen_codes: list[str] = []

    def fake_highlighter(code: str, lang: str) -> str:
        seen_codes.append(code)
        # Simulate a syntax highlighter that wraps code without knowing about callouts
        return f'<pre class="highlight"><code class="language-{lang}">{code}</code></pre>'

    renderer = AsciiDoctypeRenderer(highlighter=fake_highlighter)
    node = {
        "name": "listing",
        "type": "block",
        "attributes": {"language": "python"},
        "inlines": [
            {"name": "text", "type": "string", "value": "x = 1 "},
            {"name": "callout", "type": "inline", "value": "1"},
            {"name": "text", "type": "string", "value": "\ny = 2 "},
            {"name": "callout", "type": "inline", "value": "2"},
        ],
    }
    html = renderer.highlight_code(node, {})
    assert seen_codes == ["x = 1 \ny = 2 "]
    assert html is not None
    assert '<i class="conum" data-value="1"><b>1</b></i>' in html
    assert '<i class="conum" data-value="2"><b>2</b></i>' in html


def test_get_listing_uid_deterministic_without_mutating_node(tmp_path: Path):
    renderer = AsciiDoctypeRenderer()
    node = {"name": "listing", "type": "block", "value": "print(1)"}
    ctx: dict[str, Any] = {}

    uid1 = renderer.get_listing_uid(node, ctx)
    uid2 = renderer.get_listing_uid(node, ctx)
    assert uid1 == uid2 == "listing-1"
    assert node == {"name": "listing", "type": "block", "value": "print(1)"}

    titled_node = {"name": "listing", "type": "block", "title": "My Example!", "value": "print(2)"}
    assert renderer.get_listing_uid(titled_node, ctx) == "my-example-2"

    explicit_node = {
        "name": "listing",
        "type": "block",
        "attributes": {"id": "custom-id"},
        "value": "print(3)",
    }
    assert renderer.get_listing_uid(explicit_node, ctx) == "custom-id"

    # Multi-listing document render must produce distinct IDs across sibling listings
    tpl_dir = tmp_path / "uid_tpl"
    tpl_dir.mkdir()
    (tpl_dir / "listing.html").write_text(
        '<div tal:attributes="data-uid python:renderer.get_listing_uid(node, ctx)" />',
        encoding="utf-8",
    )
    doc_renderer = AsciiDoctypeRenderer(search_paths=[tpl_dir])
    doc = {
        "name": "document",
        "blocks": [
            {"name": "listing", "type": "block", "value": "a"},
            {"name": "listing", "type": "block", "value": "b"},
        ],
    }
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
            '<div tal:define="highlighted python:renderer.highlight_code(node, ctx)" '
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
        "<p class='plugin' tal:content='node.get(\"value\", \"\")' />", encoding="utf-8"
    )
    (user_dir / "paragraph.html").write_text(
        "<p class='user' tal:content='node.get(\"value\", \"\")' />", encoding="utf-8"
    )

    def my_view_provider(
        node: dict[str, Any], ctx: dict[str, Any] | None
    ) -> list[dict[str, Any]] | None:
        if node.get("name") == "paragraph":
            return [{"id": "preview", "label": "Preview", "content": "<p>ok</p>"}]
        return None

    renderer = AsciiDoctypeRenderer(
        search_paths=[user_dir],
        plugin_search_paths=[plugin_dir],
        view_providers=[my_view_provider],
    )
    node = {"name": "paragraph", "type": "block", "value": "hi"}
    html = renderer.render(node)
    assert 'class="user"' in html or "class='user'" in html
    assert renderer.get_derived_views(node, {}) == [
        {"id": "preview", "label": "Preview", "content": "<p>ok</p>"}
    ]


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
        "<div class=\"widget\" tal:content=\"node.get('attributes', {}).get('label', '')\" />",
        encoding="utf-8",
    )
    renderer = AsciiDoctypeRenderer(search_paths=[tpl_dir])
    node = {
        "name": "extension",
        "type": "block",
        "kind": "custom-widget",
        "attributes": {"label": "ok"},
    }
    html = renderer.render(node)
    assert '<div class="widget">ok</div>' in html
