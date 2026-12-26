"""Tests for RenderSourceOptions forwarding, ExtensionInline routing, and get_engine_digest()."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from asciidoctrine import ExtensionInline, MemoryLoader
from asciidoctrine.nodes import Paragraph, Text

import asciidoctype
from asciidoctype import (
    AsciiDoctypeRenderer,
    AsciiDoctypeRenderingError,
    AsciiDoctypeSecurityError,
    RenderSourceOptions,
    clear_caches,
    get_engine_digest,
    render,
    render_file,
    render_source,
)


def test_render_source_and_render_file_forward_all_parse_and_resolve_options(
    tmp_path: Path,
) -> None:
    """render_source() and render_file() forward asciidoctrine ParseOptions and ResolveOptions."""
    tpl_dir = tmp_path / "tpl"
    tpl_dir.mkdir()
    (tpl_dir / "badge.html").write_text(
        "<span class=\"badge\" data-color=\"${node.attributes.get('color', '')}\">"
        "${node.target}</span>",
        encoding="utf-8",
    )

    src = (
        "== Getting Started\n\n"
        "See xref:guide.adoc#_details[Details], custom://host/path, "
        "and badge:v2.0[color=green].\n"
    )
    html = render_source(
        src,
        extra_authority_schemes=["custom"],
        extra_inline_macros=["badge"],
        assign_section_ids=True,
        xref_ext=".html",
        search_paths=[tpl_dir],
    )
    assert 'id="_getting_started"' in html
    assert 'href="guide.html#_details"' in html
    assert 'href="custom://host/path"' in html
    assert '<span class="badge" data-color="green">v2.0</span>' in html

    # Opting out of auto section IDs forwards cleanly
    no_id_html = render_source("== Plain Heading\n\nBody.\n", assign_section_ids=False)
    assert 'id="_plain_heading"' not in no_id_html

    # render_file() forwards the exact same combined options via MemoryLoader
    loader = MemoryLoader({"page.adoc": src}, base_dir="/site")
    file_html = render_file(
        "page.adoc",
        base_dir="/site",
        loader=loader,
        extra_authority_schemes=["custom"],
        extra_inline_macros=["badge"],
        xref_ext=".html",
        search_paths=[tpl_dir],
    )
    assert 'href="guide.html#_details"' in file_html
    assert '<span class="badge" data-color="green">v2.0</span>' in file_html

    # Unknown keyword arguments raise TypeError
    with pytest.raises(TypeError, match="unexpected keyword argument"):
        render_source("Hello\n", nonexistent_option=True)  # type: ignore[call-arg]
    with pytest.raises(TypeError, match="unexpected keyword argument"):
        render_file("page.adoc", loader=loader, nonexistent_option=True)  # type: ignore[call-arg]


def test_extension_inline_routing_fallback_strict_and_security(tmp_path: Path) -> None:
    """ExtensionInline routes <kind>_inline.html -> <kind>.html -> fallback_inline.html."""
    ext = ExtensionInline(
        kind="pill",
        target="beta",
        inlines=[Text("Beta")],
        attributes={"tone": "amber"},
    )
    para = Paragraph([Text("Release "), ext, Text(".")])

    # 1. Default inline fallback renders valid <span> inside <p> (never <div>)
    fallback_html = render(para)
    assert '<p>Release <span class="adoc-fallback node-extension">Beta</span>.</p>' == fallback_html
    assert "<div" not in fallback_html

    # 2. strict_nodes=True raises AsciiDoctypeRenderingError when no template exists
    with pytest.raises(AsciiDoctypeRenderingError, match="unknown ASG node type"):
        render(ext, strict_nodes=True)

    # 3. <kind>.html matches when <kind>_inline.html is absent
    tpl_dir = tmp_path / "tpl"
    tpl_dir.mkdir()
    (tpl_dir / "pill.html").write_text('<em class="pill">${node.target}</em>', encoding="utf-8")
    assert render(para, search_paths=[tpl_dir]) == '<p>Release <em class="pill">beta</em>.</p>'

    # 4. <kind>_inline.html takes precedence over <kind>.html for ExtensionInline
    (tpl_dir / "pill_inline.html").write_text(
        '<span class="pill-inline">${node.target}</span>', encoding="utf-8"
    )
    clear_caches()
    assert (
        render(para, search_paths=[tpl_dir])
        == '<p>Release <span class="pill-inline">beta</span>.</p>'
    )

    # 5. Traversal/empty kind and dangerous URI target fail under strict_security=True
    bad_kind = ExtensionInline(kind="../escape", target="x")
    with pytest.raises(AsciiDoctypeSecurityError, match="invalid extension kind"):
        render(bad_kind, strict_security=True)

    empty_kind = ExtensionInline(kind="", target="x")
    with pytest.raises(AsciiDoctypeSecurityError, match="invalid extension kind"):
        render(empty_kind, strict_security=True)

    bad_uri = ExtensionInline(kind="pill", target="javascript:alert(1)")
    with pytest.raises(AsciiDoctypeSecurityError, match="dangerous URI scheme"):
        render(bad_uri, search_paths=[tpl_dir], strict_security=True)
    # Non-strict sanitizes dangerous URI on shallow copy without mutating caller node
    sanitized = render(bad_uri, search_paths=[tpl_dir], strict_security=False)
    assert sanitized == '<span class="pill-inline"></span>'
    assert bad_uri.target == "javascript:alert(1)"

    # 6. Custom loader without fallback_inline.html gracefully falls back to fallback_container.html
    minimal_dir = tmp_path / "minimal"
    minimal_dir.mkdir()
    (minimal_dir / "fallback_container.html").write_text("<span>minimal</span>", encoding="utf-8")
    from chameleon import PageTemplateLoader

    renderer = AsciiDoctypeRenderer()
    renderer.loader = PageTemplateLoader([str(minimal_dir)], default_extension=".html")
    assert renderer.render(ExtensionInline(kind="unknown", target="x")) == "<span>minimal</span>"


def test_get_engine_digest_and_module_exports() -> None:
    """get_engine_digest() returns a cached 64-char SHA-256 and public modules declare __all__."""
    assert "get_engine_digest" in asciidoctype.__all__
    assert "RenderSourceOptions" in asciidoctype.__all__
    assert asciidoctype.RenderSourceOptions is RenderSourceOptions

    clear_caches()
    d1 = get_engine_digest()
    d2 = get_engine_digest()
    assert d1 == d2
    assert re.fullmatch(r"[0-9a-f]{64}", d1)
    assert get_engine_digest.cache_info().hits >= 1

    clear_caches()
    assert get_engine_digest.cache_info().currsize == 0
    assert get_engine_digest() == d1

    pkg_dir = Path(asciidoctype.__file__).parent
    missing_all: list[str] = []
    for py_file in sorted(pkg_dir.glob("*.py")):
        if py_file.name.startswith("_") and py_file.name != "__init__.py":
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        has_all = any(
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets)
            for node in tree.body
        )
        if not has_all:
            missing_all.append(py_file.name)
    assert missing_all == [], f"Public submodules missing __all__: {missing_all}"
