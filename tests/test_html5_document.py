"""Tests for HTML5 listing and document root rendering."""

from asciidoctype import AsciiDoctypeRenderer, get_document_title


def test_render_listing_node():
    """Test listing block rendering with language syntax highlighting and title."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = {
        "name": "listing",
        "type": "block",
        "form": "delimited",
        "delimiter": "----",
        "attributes": {"id": "listing-1", "language": "python"},
        "title": [{"name": "text", "type": "string", "value": "Example Code"}],
        "inlines": [
            {"name": "text", "type": "string", "value": "def hello():\n    print('world')"}
        ],
    }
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
    node = {
        "name": "document",
        "type": "block",
        "header": {"title": "Test Document Title"},
        "blocks": [
            {
                "name": "paragraph",
                "type": "block",
                "attributes": {},
                "inlines": [{"name": "text", "type": "string", "value": "Hello world!"}],
            }
        ],
    }
    output = renderer.render(node)
    assert "<!DOCTYPE html>" in output
    assert '<html lang="en">' in output
    assert "<title>Test Document Title</title>" in output
    expected_header = '<div id="header">\n        <h1>Test Document Title</h1>\n    </div>'
    assert expected_header in output or "<h1>Test Document Title</h1>" in output
    assert "Hello world!" in output


def test_get_document_title_helper():
    """Verify get_document_title extracts titles across header, root title, and inlines."""
    renderer = AsciiDoctypeRenderer(target_format="html5")

    # Header with string title
    doc_header_str = {"name": "document", "header": {"title": "Header String"}}
    assert renderer.get_document_title(doc_header_str) == "Header String"
    assert get_document_title(doc_header_str) == "Header String"

    # Header with inlines title
    doc_header_inlines = {
        "name": "document",
        "header": {
            "title": [
                {"name": "text", "type": "string", "value": "Formatted "},
                {
                    "name": "span",
                    "variant": "strong",
                    "inlines": [{"name": "text", "value": "Title"}],
                },
            ]
        },
    }
    assert renderer.get_document_title(doc_header_inlines) == "Formatted Title"

    # Root title fallback
    doc_root_title = {"name": "document", "title": "Root Title"}
    assert renderer.get_document_title(doc_root_title) == "Root Title"

    # Empty or missing title
    doc_no_title = {"name": "document", "blocks": []}
    assert renderer.get_document_title(doc_no_title) is None
    doc_empty_title = {"name": "document", "header": {"title": "   "}}
    assert renderer.get_document_title(doc_empty_title) is None


def test_render_document_node_without_title_html5_and_xhtml():
    """Verify document rendering without title falls back to 'Document' and omits header div."""
    node = {
        "name": "document",
        "type": "block",
        "blocks": [
            {
                "name": "paragraph",
                "type": "block",
                "inlines": [{"name": "text", "type": "string", "value": "Body text"}],
            }
        ],
    }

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
