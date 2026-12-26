"""Tests for HTML5 listing and document root rendering."""

from asciidoctrine.nodes import Document, Header, Listing, Paragraph, Span, Text

from asciidoctype import AsciiDoctypeRenderer


def test_render_listing_node():
    """Test listing block rendering with language syntax highlighting and title."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Listing(
        inlines=[Text("def hello():\n    print('world')")],
        attributes={"id": "listing-1", "language": "python"},
    )
    node.title = "Example Code"
    output = renderer.render(node)
    assert '<div class="listingblock" id="listing-1">' in output
    assert '<div class="title">Example Code</div>' in output
    expected_code = (
        '<pre class="highlight python">'
        "<code class=\"language-python\">def hello():\n    print('world')</code></pre>"
    )
    assert expected_code in output


def test_render_document_node():
    """Test document root rendering with DOCTYPE, head, body, header and content blocks."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Document(blocks=[Paragraph([Text("Hello world!")])])
    node.header = Header(title="Test Document Title")
    output = renderer.render(node)
    assert "<!DOCTYPE html>" in output
    assert '<html lang="en">' in output
    assert "<title>Test Document Title</title>" in output
    expected_header = '<div id="header">\n        <h1>Test Document Title</h1>\n    </div>'
    assert expected_header in output or "<h1>Test Document Title</h1>" in output
    assert "Hello world!" in output


def test_document_title_property():
    """Verify Document.document_title extracts titles across header, root title, and inlines."""
    # Header with string title
    doc_header_str = Document()
    doc_header_str.header = Header(title="Header String")
    assert doc_header_str.document_title == "Header String"

    # Header with inlines title
    doc_header_inlines = Document()
    doc_header_inlines.header = Header(
        title=[
            Text("Formatted "),
            Span(variant="strong", inlines=[Text("Title")]),
        ]
    )
    assert doc_header_inlines.document_title == "Formatted Title"

    # Root title fallback
    doc_root_title = Document()
    doc_root_title.title = "Root Title"
    assert doc_root_title.document_title == "Root Title"

    # Empty or missing title
    doc_no_title = Document(blocks=[])
    assert doc_no_title.document_title is None


def test_render_document_node_without_title_html5_and_xhtml():
    """Verify document rendering without title falls back to 'Document' and omits header div."""
    node = Document(blocks=[Paragraph([Text("Body text")])])

    # HTML5
    renderer_html5 = AsciiDoctypeRenderer(target_format="html5")
    out_html5 = renderer_html5.render(node)
    assert "<title>Document</title>" in out_html5
    assert '<div id="header">' not in out_html5
    assert "<h1>" not in out_html5
    assert "Body text" in out_html5

    # XHTML
    renderer_xhtml = AsciiDoctypeRenderer(target_format="xhtml")
    out_xhtml = renderer_xhtml.render(node)
    assert "<title>Document</title>" in out_xhtml
    assert '<div id="header">' not in out_xhtml
    assert "<h1>" not in out_xhtml
    assert "Body text" in out_xhtml


def test_render_document_embedded_fragment_with_footnotes():
    """Verify embedded=True renders body blocks + footnotes without DOCTYPE/html/body wrapper."""
    from asciidoctype import render_source

    src = "= Page Title\n\nHello *world*footnote:[First note.].\n"

    full_html = render_source(src, embedded=False)
    assert "<!DOCTYPE html>" in full_html
    assert "<html" in full_html
    assert "<body>" in full_html
    assert '<div id="footnotes">' in full_html

    frag_html = render_source(src, embedded=True)
    assert "<!DOCTYPE html>" not in frag_html
    assert "<html" not in frag_html
    assert "<body>" not in frag_html
    assert "<head>" not in frag_html
    assert "<strong>world</strong>" in frag_html
    assert '<div id="footnotes">' in frag_html
    assert "First note." in frag_html

    # XHTML embedded fragment also omits XML/DOCTYPE/html wrapper
    frag_xhtml = render_source(src, target_format="xhtml", embedded=True)
    assert "<?xml" not in frag_xhtml
    assert "<!DOCTYPE" not in frag_xhtml
    assert "<html" not in frag_xhtml
    assert '<div id="footnotes">' in frag_xhtml
    assert "First note." in frag_xhtml

    # Embedded document without footnotes omits footnotes div
    plain_frag = render_source("Simple paragraph.\n", embedded=True)
    assert "Simple paragraph." in plain_frag
    assert '<div id="footnotes">' not in plain_frag
