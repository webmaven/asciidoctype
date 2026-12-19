"""Tests for admonition and sidebar node rendering in HTML5 and XHTML."""

from asciidoctrine.nodes import Admonition, Paragraph, Sidebar, Text

from asciidoctype import AsciiDoctypeRenderer


def test_render_admonition_html5():
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Admonition(
        variant="note",
        blocks=[Paragraph([Text("Note body.")])],
    )
    node.title = "Note Title"
    output = renderer.render(node)
    assert 'class="admonitionblock note"' in output
    assert "Note Title" in output
    assert '<div class="title">' in output
    assert "<p>Note body.</p>" in output


def test_render_sidebar_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    node = Sidebar(
        blocks=[Paragraph([Text("Sidebar text.")])],
        attributes={"id": "sidebar-1"},
    )
    node.title = "Sidebar Title"
    output = renderer.render(node)
    assert 'class="sidebarblock"' in output
    assert 'id="sidebar-1"' in output
    assert "Sidebar Title" in output
    assert '<div class="title">' in output
    assert "<p>Sidebar text.</p>" in output
