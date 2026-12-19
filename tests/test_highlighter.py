"""Tests for syntax highlighter callable support and helpers in AsciiDoctypeRenderer."""

from asciidoctrine.nodes import BlockNode, Callout, Listing, Open, Paragraph, Span, Text

from asciidoctype import AsciiDoctypeRenderer, HighlighterCallable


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


def test_node_plain_text():
    """Verify Node.plain_text extracts plain text across leaf, inline, and container nodes."""
    # Single Text child
    node_val = Listing([Text("print('hello')")])
    assert node_val.plain_text == "print('hello')"

    # Inlines list
    node_inlines = Listing(
        [
            Text("def foo():\n"),
            Text("    return 42"),
        ]
    )
    assert node_inlines.plain_text == "def foo():\n    return 42"

    # Nested inlines
    node_nested = Paragraph(
        [
            Span(variant="strong", inlines=[Text("echo ")]),
            Text("done"),
        ]
    )
    assert node_nested.plain_text == "echo done"

    # Callout node
    callout_node = Callout(1)
    assert callout_node.plain_text == "<1>"

    # Block container with nested paragraphs
    blocks_node = Open(
        [
            Paragraph([Text("Line 1")]),
            Paragraph([Text("Line 2")]),
        ]
    )
    assert blocks_node.plain_text == "Line 1\nLine 2"

    # AST Node instance
    ast_para = Paragraph([Text("Hello AST")])
    assert ast_para.plain_text == "Hello AST"


def test_renderer_highlight_code():
    """Verify highlight_code delegates to configured highlighter."""
    renderer_no_hl = AsciiDoctypeRenderer()
    node = Listing(
        inlines=[Text("print('test')")],
        attributes={"language": "python"},
    )
    assert renderer_no_hl.highlight_code(node) is None

    def sample_highlighter(code: str, lang: str):
        if lang == "python":
            return f'<pre class="py">{code}</pre>'
        return None

    renderer_hl = AsciiDoctypeRenderer(highlighter=sample_highlighter)
    assert renderer_hl.highlight_code(node) == "<pre class=\"py\">print('test')</pre>"

    # Unsupported lang returns None
    ruby_node = Listing(
        inlines=[Text("puts 'test'")],
        attributes={"language": "ruby"},
    )
    assert renderer_hl.highlight_code(ruby_node) is None

    # Language set via property setter
    node_prop_lang = Listing(inlines=[Text("x = 1")])
    node_prop_lang.language = "python"
    assert renderer_hl.highlight_code(node_prop_lang) == '<pre class="py">x = 1</pre>'


def test_renderer_highlight_code_exception_fallback():
    """Verify highlight_code catches exceptions from highlighter and returns None."""

    def failing_highlighter(code: str, lang: str):
        raise RuntimeError("Highlighting failed")

    renderer = AsciiDoctypeRenderer(highlighter=failing_highlighter)
    node = Listing(
        inlines=[Text("print('fail')")],
        attributes={"language": "python"},
    )
    assert renderer.highlight_code(node) is None


def test_render_source_node_fallback_to_listing():
    """Verify 'source' node resolves candidates ['source.html', 'listing.html']."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = BlockNode(attributes={"language": "python"})
    node.name = "source"
    node.inlines = [Text("print('hello')")]  # type: ignore[attr-defined]
    output = renderer.render(node)
    # listing.html produces a listingblock
    assert '<div class="listingblock"' in output
    assert "print('hello')" in output


def test_render_listing_with_highlighter_html5():
    def mock_highlighter(code: str, lang: str) -> str:
        return f'<div class="custom-highlight" data-lang="{lang}">{code}</div>'

    renderer = AsciiDoctypeRenderer(target_format="html5", highlighter=mock_highlighter)
    node = Listing(
        inlines=[Text("x = 10")],
        attributes={"id": "code-1", "language": "python"},
    )
    output = renderer.render(node)
    assert '<div class="listingblock" id="code-1">' in output
    assert '<div class="custom-highlight" data-lang="python">x = 10</div>' in output
    assert "<code" not in output


def test_render_listing_highlighter_fallback_on_none_html5():
    def none_highlighter(code: str, lang: str):
        return None

    renderer = AsciiDoctypeRenderer(target_format="html5", highlighter=none_highlighter)
    node = Listing(
        inlines=[Text("x = 10")],
        attributes={"language": "python"},
    )
    output = renderer.render(node)
    expected = '<pre class="highlight python"><code class="language-python">x = 10</code></pre>'
    assert expected in output


def test_render_listing_highlighter_fallback_on_exception_html5():
    def broken_highlighter(code: str, lang: str):
        raise RuntimeError("Highlighter crashed")

    renderer = AsciiDoctypeRenderer(target_format="html5", highlighter=broken_highlighter)
    node = Listing(
        inlines=[Text("x = 10")],
        attributes={"language": "python"},
    )
    output = renderer.render(node)
    expected = '<pre class="highlight python"><code class="language-python">x = 10</code></pre>'
    assert expected in output


def test_render_listing_inlines_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    node_val = Listing(
        inlines=[Text("fn main() {}")],
        attributes={"language": "rust"},
    )
    out_val = renderer.render(node_val)
    expected = '<pre class="highlight rust"><code class="language-rust">fn main() {}</code></pre>'
    assert expected in out_val


def test_render_listing_with_highlighter_xhtml():
    def mock_highlighter(code: str, lang: str) -> str:
        return f'<div class="custom-highlight" data-lang="{lang}">{code}</div>'

    renderer = AsciiDoctypeRenderer(target_format="xhtml", highlighter=mock_highlighter)
    node = Listing(
        inlines=[Text("y = 20")],
        attributes={"id": "code-2", "language": "python"},
    )
    node.title = "Code Example"
    output = renderer.render(node)
    assert '<div class="listingblock" id="code-2">' in output
    assert '<div class="title">Code Example</div>' in output
    assert '<div class="custom-highlight" data-lang="python">y = 20</div>' in output
    assert "<code" not in output
