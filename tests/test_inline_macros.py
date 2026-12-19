"""TCK Integration tests for inline macros and break nodes in HTML5 and XHTML."""

from asciidoctrine import WorkspaceCatalog, parse
from asciidoctrine.nodes import Break, Callout, PageBreak, ThematicBreak

from asciidoctype import AsciiDoctypeRenderer


def test_render_inline_macros_html5():
    text = """
kbd:[Ctrl+S]

btn:[Save]

menu:File[Save]
"""
    catalog = WorkspaceCatalog()
    doc = parse(text, catalog=catalog, current_file_id="test.adoc")

    renderer = AsciiDoctypeRenderer(target_format="html5")
    output = renderer.render(doc)

    assert "<kbd>Ctrl</kbd>" in output
    assert "<kbd>S</kbd>" in output
    assert '<b class="button">Save</b>' in output
    assert '<span class="menuseq">' in output
    assert '<b class="menu">File</b>' in output
    assert '<b class="menuitem">Save</b>' in output


def test_render_breaks_and_callout_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")

    node_break = Break()
    node_thematic = ThematicBreak()
    node_page = PageBreak()
    node_callout = Callout(1)

    out_break = renderer.render(node_break)
    out_thematic = renderer.render(node_thematic)
    out_page = renderer.render(node_page)
    out_callout = renderer.render(node_callout)

    assert out_break.strip() == "<br />"
    assert out_thematic.strip() == "<hr />"
    assert 'style="break-after: page;"' in out_page or 'class="page-break"' in out_page
    assert 'class="conum"' in out_callout
