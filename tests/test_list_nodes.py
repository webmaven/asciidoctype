"""Tests for list and listItem rendering in HTML5 and XHTML."""

from asciidoctrine.nodes import List, ListItem, Text

from asciidoctype import AsciiDoctypeRenderer


def test_render_unordered_list_html5():
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = List(
        variant="unordered",
        marker="*",
        items=[
            ListItem(marker="*", principal=[Text("Item 1")]),
            ListItem(marker="*", principal=[Text("Item 2")]),
        ],
    )
    output = renderer.render(node)
    assert '<ul class="ulist">' in output
    assert "<li>Item 1</li>" in output
    assert "<li>Item 2</li>" in output
    assert "</ul>" in output


def test_render_ordered_list_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    node = List(
        variant="ordered",
        marker=".",
        items=[ListItem(marker=".", principal=[Text("First")])],
    )
    output = renderer.render(node)
    assert '<ol class="olist">' in output
    assert "<li>First</li>" in output
    assert "</ol>" in output
