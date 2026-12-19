"""Tests for HTML5 inline elements rendering (text, span)."""

import pytest
from asciidoctrine.nodes import Section, Span, Text

from asciidoctype import AsciiDoctypeRenderer, AsciiDoctypeRenderingError


def test_render_text_node():
    """Test text leaf node renders value raw."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Text("Hello World!")
    output = renderer.render(node)
    assert output.strip() == "Hello World!"


def test_render_span_strong():
    """Test span node with strong variant."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Span(
        variant="strong",
        inlines=[Text("Bold Text")],
        attributes={"role": "highlight"},
    )
    output = renderer.render(node)
    assert '<strong class="highlight">Bold Text</strong>' in output


def test_render_span_emphasis():
    """Test span node with emphasis variant."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Span(
        variant="emphasis",
        inlines=[Text("Italic Text")],
    )
    output = renderer.render(node)
    assert "<em>Italic Text</em>" in output


def test_render_invalid_node_structure():
    """Test invalid node structure (non-Node, including dicts) raises TypeError."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    with pytest.raises(TypeError):
        renderer.render("not a node")  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        renderer.render({"name": "paragraph"})  # type: ignore[arg-type]


def test_render_rendering_error():
    """Test rendering failure raises AsciiDoctypeRenderingError."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    # Invalid non-iterable structure for blocks causes template execution failure
    bad_node = Section(level=1)
    bad_node.blocks = 12345  # type: ignore[assignment]
    with pytest.raises(AsciiDoctypeRenderingError):
        renderer.render(bad_node)
