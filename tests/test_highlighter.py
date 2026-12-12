"""Tests for syntax highlighter callable support and helpers in AsciiDoctypeRenderer."""

from asciidoctrine.nodes import Paragraph, Text

from asciidoctype import AsciiDoctypeRenderer, HighlighterCallable, extract_plain_text


def test_highlighter_callable_export():
    """Verify HighlighterCallable type alias is exported from asciidoctype."""
    assert HighlighterCallable is not None


def test_renderer_highlighter_initialization():
    """Verify AsciiDoctypeRenderer accepts and stores optional highlighter."""
    renderer_default = AsciiDoctypeRenderer()
    assert renderer_default.highlighter is None

    def custom_highlighter(code: str, lang: str) -> str:
        return f'<div class="pygments">{lang}:{code}</div>'

    renderer = AsciiDoctypeRenderer(highlighter=custom_highlighter)
    assert renderer.highlighter is custom_highlighter


def test_renderer_extract_text():
    """Verify extract_text extracts plain text from value or inlines."""
    renderer = AsciiDoctypeRenderer()

    # Leaf with value
    node_val = {"name": "source", "value": "print('hello')"}
    assert renderer.extract_text(node_val) == "print('hello')"

    # Inlines list
    node_inlines = {
        "name": "source",
        "inlines": [
            {"name": "text", "value": "def foo():\n"},
            {"name": "text", "value": "    return 42"},
        ],
    }
    assert renderer.extract_text(node_inlines) == "def foo():\n    return 42"

    # Nested inlines
    node_nested = {
        "name": "source",
        "inlines": [
            {
                "name": "span",
                "inlines": [{"name": "text", "value": "echo "}],
            },
            {"name": "text", "value": "done"},
        ],
    }
    assert renderer.extract_text(node_nested) == "echo done"

    # Empty / non-dict / string node
    assert renderer.extract_text("direct string") == "direct string"
    assert renderer.extract_text({}) == ""
    assert renderer.extract_text(None) == ""

    # Callout node
    callout_node = {"name": "callout", "value": 1}
    assert renderer.extract_text(callout_node) == "<1>"

    # Block container with nested paragraphs
    blocks_node = {
        "name": "open",
        "blocks": [
            {"name": "paragraph", "inlines": [{"name": "text", "value": "Line 1"}]},
            {"name": "paragraph", "inlines": [{"name": "text", "value": "Line 2"}]},
        ],
    }
    assert renderer.extract_text(blocks_node) == "Line 1\nLine 2"

    # AST Node instance
    ast_para = Paragraph([Text("Hello AST")])
    assert renderer.extract_text(ast_para) == "Hello AST"

    # Direct extract_plain_text export parity
    assert extract_plain_text(node_nested) == "echo done"
    assert extract_plain_text(ast_para) == "Hello AST"


def test_renderer_highlight_code():
    """Verify highlight_code delegates to configured highlighter."""
    renderer_no_hl = AsciiDoctypeRenderer()
    node = {
        "name": "source",
        "attributes": {"language": "python"},
        "value": "print('test')",
    }
    assert renderer_no_hl.highlight_code(node) is None

    def sample_highlighter(code: str, lang: str):
        if lang == "python":
            return f'<pre class="py">{code}</pre>'
        return None

    renderer_hl = AsciiDoctypeRenderer(highlighter=sample_highlighter)
    assert renderer_hl.highlight_code(node) == "<pre class=\"py\">print('test')</pre>"

    # Unsupported lang returns None
    ruby_node = {
        "name": "source",
        "attributes": {"language": "ruby"},
        "value": "puts 'test'",
    }
    assert renderer_hl.highlight_code(ruby_node) is None

    # Language from root attribute fallback
    node_root_lang = {
        "name": "source",
        "language": "python",
        "value": "x = 1",
    }
    assert renderer_hl.highlight_code(node_root_lang) == '<pre class="py">x = 1</pre>'


def test_renderer_highlight_code_exception_fallback():
    """Verify highlight_code catches exceptions from highlighter and returns None."""

    def failing_highlighter(code: str, lang: str):
        raise RuntimeError("Highlighting failed")

    renderer = AsciiDoctypeRenderer(highlighter=failing_highlighter)
    node = {
        "name": "source",
        "attributes": {"language": "python"},
        "value": "print('fail')",
    }
    assert renderer.highlight_code(node) is None


def test_render_source_node_fallback_to_listing():
    """Verify 'source' node resolves candidates ['source.html', 'listing.html']."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = {
        "name": "source",
        "type": "block",
        "attributes": {"language": "python"},
        "value": "print('hello')",
    }
    output = renderer.render(node)
    # listing.html produces a listingblock
    assert '<div class="listingblock"' in output
    assert "print('hello')" in output


def test_render_listing_with_highlighter_html5():
    def mock_highlighter(code: str, lang: str) -> str:
        return f'<div class="custom-highlight" data-lang="{lang}">{code}</div>'

    renderer = AsciiDoctypeRenderer(target_format="html5", highlighter=mock_highlighter)
    node = {
        "name": "listing",
        "type": "block",
        "attributes": {"id": "code-1", "language": "python"},
        "inlines": [{"name": "text", "value": "x = 10"}],
    }
    output = renderer.render(node)
    assert '<div class="listingblock" id="code-1">' in output
    assert '<div class="custom-highlight" data-lang="python">x = 10</div>' in output
    assert "<code" not in output


def test_render_listing_highlighter_fallback_on_none_html5():
    def none_highlighter(code: str, lang: str):
        return None

    renderer = AsciiDoctypeRenderer(target_format="html5", highlighter=none_highlighter)
    node = {
        "name": "listing",
        "type": "block",
        "attributes": {"language": "python"},
        "inlines": [{"name": "text", "value": "x = 10"}],
    }
    output = renderer.render(node)
    expected = '<pre class="highlight python"><code class="language-python">x = 10</code></pre>'
    assert expected in output


def test_render_listing_highlighter_fallback_on_exception_html5():
    def broken_highlighter(code: str, lang: str):
        raise RuntimeError("Highlighter crashed")

    renderer = AsciiDoctypeRenderer(target_format="html5", highlighter=broken_highlighter)
    node = {
        "name": "listing",
        "type": "block",
        "attributes": {"language": "python"},
        "inlines": [{"name": "text", "value": "x = 10"}],
    }
    output = renderer.render(node)
    expected = '<pre class="highlight python"><code class="language-python">x = 10</code></pre>'
    assert expected in output


def test_render_listing_value_and_inlines_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    node_val = {
        "name": "listing",
        "type": "block",
        "attributes": {"language": "rust"},
        "value": "fn main() {}",
    }
    out_val = renderer.render(node_val)
    expected = '<pre class="highlight rust"><code class="language-rust">fn main() {}</code></pre>'
    assert expected in out_val


def test_render_listing_with_highlighter_xhtml():
    def mock_highlighter(code: str, lang: str) -> str:
        return f'<div class="custom-highlight" data-lang="{lang}">{code}</div>'

    renderer = AsciiDoctypeRenderer(target_format="xhtml", highlighter=mock_highlighter)
    node = {
        "name": "listing",
        "type": "block",
        "title": "Code Example",
        "attributes": {"id": "code-2", "language": "python"},
        "value": "y = 20",
    }
    output = renderer.render(node)
    assert '<div class="listingblock" id="code-2">' in output
    assert '<div class="title">Code Example</div>' in output
    assert '<div class="custom-highlight" data-lang="python">y = 20</div>' in output
    assert "<code" not in output
