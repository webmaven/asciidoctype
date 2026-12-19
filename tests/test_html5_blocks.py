"""Tests for HTML5 block elements rendering (paragraph, section)."""

from asciidoctrine.nodes import Paragraph, Section, Span, Text

from asciidoctype import AsciiDoctypeRenderer


def test_render_paragraph_node():
    """Test paragraph block rendering with id and inlines."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Paragraph(
        inlines=[
            Text("This is a "),
            Span(variant="strong", inlines=[Text("paragraph")]),
            Text("."),
        ],
        attributes={"id": "p1", "role": "lead"},
    )
    output = renderer.render(node)
    assert 'id="p1"' in output
    assert 'class="lead"' in output
    assert "This is a <strong>paragraph</strong>." in output
    assert output.strip().startswith("<p")
    assert output.strip().endswith("</p>")


def test_render_section_node():
    """Test section block rendering with level 1 (h2) and child blocks."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Section(
        level=1,
        title="First Section",
        blocks=[Paragraph([Text("Section content.")])],
        attributes={"id": "section-1"},
    )
    output = renderer.render(node)
    assert 'class="adoc-section level-1"' in output
    assert 'id="section-1"' in output
    assert "<h2>First Section</h2>" in output
    assert "Section content." in output
    assert "</section>" in output
