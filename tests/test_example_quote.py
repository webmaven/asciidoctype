"""Tests for example and quote node rendering in HTML5 and XHTML."""

from asciidoctrine.nodes import Example, Paragraph, Quote, Text

from asciidoctype import AsciiDoctypeRenderer


def test_render_example_block_html5():
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Example(blocks=[Paragraph([Text("Sample output.")])])
    node.title = "Example 1"
    output = renderer.render(node)
    assert 'class="exampleblock"' in output
    assert "Example 1" in output
    assert "<p>Sample output.</p>" in output


def test_render_quote_block_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    node = Quote(
        blocks=[Paragraph([Text("Famous quote.")])],
        attribution="Author Name",
    )
    output = renderer.render(node)
    assert 'class="quoteblock"' in output
    assert "<blockquote>" in output
    assert "<p>Famous quote.</p>" in output
    assert "Author Name" in output
