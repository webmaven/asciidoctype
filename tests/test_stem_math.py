"""Tests for block MathML display='block' on [asciimath] and [stem] (asciidoctype#11)."""

from __future__ import annotations

import pytest

from asciidoctype import AsciiDoctypeRenderer


@pytest.mark.parametrize("backend", ["html5", "xhtml"])
def test_block_stem_asciimath_emits_display_block(backend: str) -> None:
    renderer = AsciiDoctypeRenderer(target_format=backend)
    node = {
        "name": "stem",
        "type": "block",
        "variant": "asciimath",
        "value": "a^2 + b^2 = c^2",
    }
    html = renderer.render(node)
    assert "<math " in html
    assert 'display="block"' in html


@pytest.mark.parametrize("backend", ["html5", "xhtml"])
def test_block_stem_latexmath_emits_display_block(backend: str) -> None:
    renderer = AsciiDoctypeRenderer(target_format=backend)
    node = {
        "name": "stem",
        "type": "block",
        "variant": "latexmath",
        "value": r"\frac{1}{2}",
    }
    html = renderer.render(node)
    assert "<math " in html
    assert 'display="block"' in html


@pytest.mark.parametrize("backend", ["html5", "xhtml"])
def test_block_passthrough_asciimath_and_stem_emit_display_block(backend: str) -> None:
    renderer = AsciiDoctypeRenderer(target_format=backend)
    for style, val in (("asciimath", "x/y"), ("stem", r"\sqrt{2}")):
        node = {
            "name": "passthrough",
            "type": "block",
            "attributes": {"style": style},
            "value": val,
        }
        html = renderer.render(node)
        assert "<math " in html
        assert 'display="block"' in html
