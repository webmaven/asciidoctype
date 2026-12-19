"""Tests for XSS escaping, URI scheme sanitization, recursion limits, and strict mode."""

import pytest
from asciidoctrine.nodes import (
    BlockNode,
    ExtensionBlock,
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
    renderer = AsciiDoctypeRenderer(target_format="html5", strict_security=False)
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
    renderer = AsciiDoctypeRenderer(target_format="html5", strict_security=False)
    node = Image(target="javascript:alert(1)")
    output = renderer.render(node)
    assert "javascript:" not in output
    assert node.target == "javascript:alert(1)"


def test_strict_mode_rejects_dangerous_uri():
    """Verify strict_security=True raises AsciiDoctypeSecurityError on dangerous URI schemes."""
    renderer = AsciiDoctypeRenderer(target_format="html5", strict_security=True)
    node = Ref(
        variant="link",
        target="javascript:alert(1)",
        inlines=[Text("Click me")],
    )
    with pytest.raises(AsciiDoctypeSecurityError) as exc_info:
        renderer.render(node)
    assert exc_info.value.uri == "javascript:alert(1)"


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
    """Verify strict_nodes=True raises AsciiDoctypeRenderingError instead of falling back."""
    renderer = AsciiDoctypeRenderer(target_format="html5", strict_nodes=True)
    node = BlockNode()
    node.name = "completely_unknown_macro_type"

    with pytest.raises(AsciiDoctypeRenderingError):
        renderer.render(node)


@pytest.mark.parametrize(
    "bad_uri",
    [
        "java\tscript:alert(1)",
        " \x00javascript:alert(1)",
        "vb\nscript:msgbox(1)",
        "data:image/svg+xml,<svg onload=alert(1)/>",
        "data:application/xhtml+xml,<html><script>alert(1)</script></html>",
    ],
)
def test_uri_sanitization_blocks_control_ws_and_svg_xhtml_data_uris(bad_uri: str):
    """Verify control/whitespace obfuscation and svg/xhtml data URIs are blocked."""
    permissive = AsciiDoctypeRenderer(strict_security=False)
    ref = Ref(variant="link", target=bad_uri, inlines=[Text("link")])
    out = permissive.render(ref)
    assert 'href=""' in out
    assert ref.target == bad_uri

    strict_r = AsciiDoctypeRenderer(strict_security=True)
    with pytest.raises(AsciiDoctypeSecurityError) as exc_info:
        strict_r.render(ref)
    assert exc_info.value.uri == bad_uri


def test_uri_sanitization_checks_target_and_src_independently():
    """Verify a safe target does not short-circuit checking a dangerous src attribute."""
    node = Image(target="https://safe.example/img.png")
    node.src = "java\tscript:alert(1)"  # type: ignore[attr-defined]

    permissive = AsciiDoctypeRenderer(strict_security=False)
    out = permissive.render(node)
    assert "https://safe.example/img.png" in out

    strict_r = AsciiDoctypeRenderer(strict_security=True)
    with pytest.raises(AsciiDoctypeSecurityError) as exc_info:
        strict_r.render(node)
    assert exc_info.value.uri == "java\tscript:alert(1)"


def test_template_path_traversal_rejected_or_falls_back():
    """Verify invalid node_name and node_kind reject traversal attempts."""
    bad_node = BlockNode()
    bad_node.name = "../../etc/passwd"
    bad_node.blocks = [Paragraph([Text("safe-inner")])]  # type: ignore[attr-defined]

    bad_ext = ExtensionBlock(kind="../secret", blocks=[Paragraph([Text("ext-inner")])])

    permissive = AsciiDoctypeRenderer(strict_security=False)
    assert "adoc-fallback" in permissive.render(bad_node)
    assert "adoc-fallback" in permissive.render(bad_ext)

    strict_r = AsciiDoctypeRenderer(strict_security=True)
    with pytest.raises(AsciiDoctypeSecurityError):
        strict_r.render(bad_node)
    with pytest.raises(AsciiDoctypeSecurityError):
        strict_r.render(bad_ext)


def test_allow_passthrough_policy():
    """Verify allow_passthrough=False escapes raw markup or raises under strict_security."""
    node = Passthrough(inlines=[Text("<script>alert(1)</script>")])

    escaped_renderer = AsciiDoctypeRenderer(allow_passthrough=False, strict_security=False)
    out = escaped_renderer.render(node)
    assert "<script>" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out

    strict_renderer = AsciiDoctypeRenderer(allow_passthrough=False, strict_security=True)
    with pytest.raises(AsciiDoctypeSecurityError):
        strict_renderer.render(node)


def test_loader_lookup_only_ignores_template_not_found_value_error():
    """Verify non-'Template not found:' ValueError propagates as AsciiDoctypeRenderingError."""
    renderer = AsciiDoctypeRenderer()

    class BadLoader:
        def __getitem__(self, key: str):
            raise ValueError("Corrupted template header")

    renderer.loader = BadLoader()  # type: ignore[assignment]
    with pytest.raises(AsciiDoctypeRenderingError, match="Corrupted template header"):
        renderer.render(Paragraph([Text("hi")]))
