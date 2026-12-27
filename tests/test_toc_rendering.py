"""Tests for auto-escaped Table of Contents rendering (`render_toc` and `toc.html`)."""

from __future__ import annotations

from pathlib import Path

import asciidoctrine
import pytest
from asciidoctrine.nodes import Document, Section, Text, Title, Toc

import asciidoctype
from asciidoctype import AsciiDoctypeRenderer, audit_search_paths, render_toc


def test_render_toc_exported_in_all() -> None:
    """render_toc is exported in asciidoctype.__all__."""
    assert "render_toc" in asciidoctype.__all__


def test_render_toc_nested_document_and_max_depth() -> None:
    """render_toc produces nested <nav class='toc'> markup and honors max_depth."""
    source = """= Guide

== Intro

Hello.

=== Details

More.

==== Deep

Deep text.

== Summary
"""
    doc = asciidoctrine.parse(source)
    html = render_toc(doc)

    assert '<nav class="toc">' in html
    assert '<ul class="toc-list">' in html
    assert '<li class="toc-item level-1"><a href="#_intro">Intro</a>' in html
    assert '<ul class="toc-level-2">' in html
    assert '<li class="toc-item level-2"><a href="#_details">Details</a>' in html
    assert '<ul class="toc-level-3">' in html
    assert '<li class="toc-item level-3"><a href="#_deep">Deep</a></li>' in html
    assert '<li class="toc-item level-1"><a href="#_summary">Summary</a></li>' in html
    assert "</nav>" in html

    shallow = render_toc(doc, max_depth=1)
    assert "Intro" in shallow
    assert "Summary" in shallow
    assert "Details" not in shallow
    assert "Deep" not in shallow

    assert render_toc(doc, max_depth=0) == ""


def test_render_toc_empty_document() -> None:
    """Documents without sections render an empty TOC string."""
    assert render_toc(Document(blocks=[])) == ""


def test_render_toc_escapes_adversarial_titles_and_ids() -> None:
    """Adversarial HTML in section titles and IDs is auto-escaped by Chameleon."""
    evil_sec = Section(
        level=1,
        title=Title(inlines=[Text('Map<K, V> & <script>alert("xss")</script>')]),
        attributes={"id": 'bad" onclick="alert(1)'},
    )
    doc = Document(blocks=[evil_sec])
    html = render_toc(doc)

    assert "<script>" not in html
    assert "Map&lt;K, V&gt; &amp; &lt;script&gt;" in html
    assert 'onclick="alert(1)"' not in html
    assert "&quot;" in html


def test_render_toc_custom_theme_override_and_strict_audit(tmp_path: Path) -> None:
    """Custom search_paths can override toc.html and pass strict template auditing."""
    core_html5 = Path(asciidoctype.__file__).parent / "core_templates" / "html5"
    assert audit_search_paths([core_html5], strict=True) == []

    custom_toc = tmp_path / "toc.html"
    custom_toc.write_text(
        '<nav class="custom-toc" tal:condition="entries">'
        '<a tal:repeat="e entries" tal:attributes="href string:#${e.id}" tal:content="e.title" />'
        "</nav>",
        encoding="utf-8",
    )
    doc = Document(blocks=[Section(level=1, title=Title(inlines=[Text("Alpha")]))])
    html = render_toc(doc, search_paths=[tmp_path], strict_security=True)
    assert '<nav class="custom-toc">' in html
    assert '<a href="#_alpha">Alpha</a>' in html


def test_render_toc_type_guard_and_toc_block_macro_safety() -> None:
    """Non-Node inputs raise TypeError; rendering a Toc block macro does not crash."""
    with pytest.raises(TypeError, match="Expected Node"):
        render_toc("not-a-node")  # type: ignore[arg-type]

    renderer = AsciiDoctypeRenderer(embedded=True)
    doc = Document(blocks=[Toc()])
    assert renderer.render(doc).strip() == ""


def test_render_toc_wraps_template_runtime_errors(tmp_path: Path) -> None:
    """Runtime errors inside a custom toc.html are wrapped in AsciiDoctypeRenderingError."""
    (tmp_path / "toc.html").write_text(
        '<nav tal:content="python: 1 / 0"></nav>',
        encoding="utf-8",
    )
    doc = Document(blocks=[Section(level=1, title=Title(inlines=[Text("Boom")]))])
    with pytest.raises(asciidoctype.AsciiDoctypeRenderingError, match="division by zero"):
        render_toc(doc, search_paths=[tmp_path])
