"""Tests for block MathML display='block' on [asciimath] and [stem] (asciidoctype#11)."""

from __future__ import annotations

import pytest
from asciidoctrine.nodes import Passthrough, Stem, Text

from asciidoctype import AsciiDoctypeRenderer


@pytest.mark.parametrize("backend", ["html5", "xhtml"])
def test_block_stem_asciimath_emits_display_block(backend: str) -> None:
    renderer = AsciiDoctypeRenderer(target_format=backend)
    node = Stem(variant="asciimath", inlines=[Text("a^2 + b^2 = c^2")])
    html = renderer.render(node)
    assert "<math " in html
    assert 'display="block"' in html


@pytest.mark.parametrize("backend", ["html5", "xhtml"])
def test_block_stem_latexmath_emits_display_block(backend: str) -> None:
    renderer = AsciiDoctypeRenderer(target_format=backend)
    node = Stem(variant="latexmath", inlines=[Text(r"\frac{1}{2}")])
    html = renderer.render(node)
    assert "<math " in html
    assert 'display="block"' in html


@pytest.mark.parametrize("backend", ["html5", "xhtml"])
def test_block_passthrough_asciimath_and_stem_emit_display_block(backend: str) -> None:
    renderer = AsciiDoctypeRenderer(target_format=backend)
    for style, val in (("asciimath", "x/y"), ("stem", r"\sqrt{2}")):
        node = Passthrough(inlines=[Text(val)], attributes={"style": style})
        html = renderer.render(node)
        assert "<math " in html
        assert 'display="block"' in html
