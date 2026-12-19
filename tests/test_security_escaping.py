"""Tests for XSS escaping, URI scheme sanitization, recursion limits, and strict mode."""

import pytest
from asciidoctrine.nodes import (
    BlockNode,
    Image,
    Listing,
    Open,
    Paragraph,
    Passthrough,
    Ref,
    Text,
)

from asciidoctype import AsciiDoctypeRenderer
from asciidoctype.exceptions import (
    AsciiDoctypeRenderingError,
    AsciiDoctypeSecurityError,
)


def test_text_node_html_entity_escaping():
    """Verify raw HTML in text nodes is escaped and does not inject tags."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Paragraph([Text("<script>alert('xss')</script> & a < b > c")])
    output = renderer.render(node)
    assert "<script>" not in output
    assert "&lt;script&gt;alert('xss')&lt;/script&gt;" in output
    assert "&amp; a &lt; b &gt; c" in output


def test_listing_code_html_entity_escaping():
    """Verify code inside listing blocks is safely escaped."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Listing(
        inlines=[Text("<div><img src=x onerror=alert(1)></div>")],
        attributes={"language": "html"},
    )
    output = renderer.render(node)
    assert "<img src=x onerror=alert(1)>" not in output
    assert "&lt;div&gt;&lt;img src=x onerror=alert(1)&gt;&lt;/div&gt;" in output


def test_passthrough_preserves_raw_html():
    """Verify explicit passthrough blocks preserve raw HTML markup intentionally."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Passthrough(inlines=[Text('<div class="custom-widget"><span>Safe Widget</span></div>')])
    output = renderer.render(node)
    assert '<div class="custom-widget"><span>Safe Widget</span></div>' in output


def test_uri_scheme_sanitization_in_ref():
    """Verify dangerous URI schemes like javascript: are neutralized without mutating Node."""
    renderer = AsciiDoctypeRenderer(target_format="html5", strict=False)
    node = Ref(
        variant="link",
        target="javascript:alert('pwned')",
        inlines=[Text("Click me")],
    )
    output = renderer.render(node)
    assert "javascript:" not in output
    assert '<a href=""' in output or 'href="#"' in output
    assert node.target == "javascript:alert('pwned')"


def test_src_scheme_sanitization_in_media():
    """Verify dangerous URI schemes in media target attributes are neutralized without mutating."""
    renderer = AsciiDoctypeRenderer(target_format="html5", strict=False)
    node = Image(target="javascript:alert(1)")
    output = renderer.render(node)
    assert "javascript:" not in output
    assert node.target == "javascript:alert(1)"


def test_strict_mode_rejects_dangerous_uri():
    """Verify strict=True raises AsciiDoctypeSecurityError on dangerous URI schemes."""
    renderer = AsciiDoctypeRenderer(target_format="html5", strict=True)
    node = Ref(
        variant="link",
        target="javascript:alert(1)",
        inlines=[Text("Click me")],
    )
    with pytest.raises(AsciiDoctypeSecurityError):
        renderer.render(node)


def test_recursion_depth_limit_protection():
    """Verify recursion depth limit prevents infinite loops on cyclic or deeply nested ASTs."""
    renderer = AsciiDoctypeRenderer(target_format="html5")

    # Create cyclic structure
    node_a = Open(blocks=[])
    node_b = Open(blocks=[node_a])
    node_a.blocks.append(node_b)

    with pytest.raises(AsciiDoctypeRenderingError) as exc_info:
        renderer.render(node_a)
    assert "Recursion depth limit exceeded" in str(exc_info.value) or "Cycle detected" in str(
        exc_info.value
    )


def test_strict_mode_rejects_unknown_node_type():
    """Verify strict=True raises AsciiDoctypeRenderingError instead of falling back to container."""
    renderer = AsciiDoctypeRenderer(target_format="html5", strict=True)
    node = BlockNode()
    node.name = "completely_unknown_macro_type"

    with pytest.raises(AsciiDoctypeRenderingError):
        renderer.render(node)
