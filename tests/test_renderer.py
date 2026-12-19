import os
from pathlib import Path

import pytest
from asciidoctrine import AsciiDocError, SourceSpan
from asciidoctrine.nodes import (
    BlockNode,
    Image,
    InlineImage,
    Paragraph,
    Ref,
    Span,
    Text,
)

import asciidoctype
from asciidoctype import (
    AsciiDoctypeError,
    AsciiDoctypeRenderer,
    AsciiDoctypeRenderingError,
    AsciiDoctypeSecurityError,
    ViewSpec,
    clear_caches,
    render,
    render_source,
)
from asciidoctype.exceptions import (
    AsciiDoctypeRenderingError as AsciiDoctypeRenderingErrorFromExceptions,
)


def test_asciidoctype_error_hierarchy_and_exports():
    """Test AsciiDoctypeError hierarchy and top-level __all__ exports."""
    assert issubclass(AsciiDoctypeError, AsciiDocError)
    assert issubclass(AsciiDoctypeRenderingError, AsciiDoctypeError)
    assert issubclass(AsciiDoctypeSecurityError, AsciiDoctypeRenderingError)
    assert AsciiDoctypeRenderingError is AsciiDoctypeRenderingErrorFromExceptions

    for name in (
        "__version__",
        "AsciiDoctypeError",
        "ViewSpec",
        "lint_template_source",
        "audit_template_directory",
        "clear_caches",
        "render_source",
    ):
        assert name in asciidoctype.__all__

    assert "clear_loader_cache" not in asciidoctype.__all__
    assert "clear_audit_cache" not in asciidoctype.__all__
    assert not hasattr(asciidoctype, "clear_loader_cache")
    assert not hasattr(asciidoctype, "clear_audit_cache")


def test_rendering_error_node_and_span_defaults():
    """Test AsciiDoctypeRenderingError attaches node and defaults span from node.location."""
    span = SourceSpan(start_line=4, start_col=2, end_line=4, end_col=10, file="doc.adoc")
    node = Paragraph([Text("hello")])
    node.location = span

    err = AsciiDoctypeRenderingError("boom", node=node)
    assert err.node is node
    assert err.span == span
    assert err.message == "boom"

    explicit_span = SourceSpan(start_line=9, start_col=1, end_line=9, end_col=3)
    err_explicit = AsciiDoctypeRenderingError("boom", node=node, span=explicit_span)
    assert err_explicit.span == explicit_span

    err_empty = AsciiDoctypeRenderingError("plain")
    assert err_empty.node is None
    assert err_empty.span is None


def test_renderer_initialization_html5():
    """Test AsciiDoctypeRenderer initializes properly with html5 format."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    assert renderer.target_format == "html5"
    assert hasattr(renderer, "loader")
    assert renderer.loader is not None


def test_renderer_initialization_xhtml():
    """Test AsciiDoctypeRenderer initializes properly with xhtml format."""
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    assert renderer.target_format == "xhtml"
    assert hasattr(renderer, "loader")
    assert renderer.loader is not None


def test_renderer_initialization_default():
    """Test AsciiDoctypeRenderer initializes properly with default target_format (html5)."""
    renderer = AsciiDoctypeRenderer()
    assert renderer.target_format == "html5"
    assert hasattr(renderer, "loader")
    assert renderer.loader is not None


def test_renderer_initialization_invalid_format():
    """Test ValueError is raised when initialized with an invalid format like markdown."""
    with pytest.raises(ValueError, match="target_format must be 'html5' or 'xhtml'"):
        AsciiDoctypeRenderer(target_format="markdown")


def test_renderer_search_paths_string_conversion(tmp_path):
    """Test search_paths accepts string representations of paths."""
    custom_dir = tmp_path / "custom"
    custom_dir.mkdir()
    renderer = AsciiDoctypeRenderer(search_paths=[str(custom_dir)])
    assert any(p == custom_dir for p in renderer.search_paths)


def test_top_level_render_function():
    """Test top-level render() convenience function renders Node properly."""
    from asciidoctype import render

    node = Paragraph([Text("Convenience function rendering")])
    output_html5 = render(node, target_format="html5")
    assert "<p>Convenience function rendering</p>" in output_html5

    output_xhtml = render(node, target_format="xhtml")
    assert "<p>Convenience function rendering</p>" in output_xhtml


def test_render_polymorphic_image_inline():
    """Test polymorphic dispatch for InlineImage node."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = InlineImage(target="icon.png", alt="icon")
    output = renderer.render(node)
    assert '<span class="image-inline">' in output
    assert '<img class="image-inline" src="icon.png" alt="icon">' in output
    assert '<div class="imageblock">' not in output


def test_render_polymorphic_image_block():
    """Test standard dispatch for block Image node."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Image(target="diagram.png", alt="Architecture Diagram")
    output = renderer.render(node)
    assert '<div class="imageblock">' in output
    assert '<img src="diagram.png" alt="Architecture Diagram">' in output


def test_render_polymorphic_ref_footnote():
    """Test polymorphic dispatch for ref node with variant='footnote'."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Ref(variant="footnote", target="fn-1", inlines=[Text("Footnote text.")])
    node.index = 1
    output = renderer.render(node)
    assert '<sup class="footnote"' in output
    assert '<a href="#_footnotedef_1">1</a>' in output


def test_render_polymorphic_ref_link():
    """Test standard dispatch for ref node with variant='link'."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Ref(variant="link", target="https://example.com", inlines=[Text("Example")])
    output = renderer.render(node)
    assert '<a href="https://example.com">Example</a>' in output


def test_render_polymorphic_image_inline_fallback_to_image(tmp_path):
    """Test that InlineImage falls back to image.html if image_inline missing."""
    custom_tpl_dir = tmp_path / "templates"
    custom_tpl_dir.mkdir()
    # Provide fallback_container.html and image.html only, but NOT image_inline.html
    tpl_content = '<div class="custom-image-fallback">${node.target}</div>'
    (custom_tpl_dir / "image.html").write_text(tpl_content)
    (custom_tpl_dir / "fallback_container.html").write_text("<div>fallback</div>")

    # Isolate loader to custom directory without image_inline.html to test fallback
    renderer = AsciiDoctypeRenderer(target_format="html5")
    from chameleon import PageTemplateLoader

    renderer.loader = PageTemplateLoader([str(custom_tpl_dir)], default_extension=".html")

    node = InlineImage(target="icon.png", alt="icon")
    output = renderer.render(node)
    assert '<div class="custom-image-fallback">icon.png</div>' in output


def test_render_polymorphic_ref_footnote_fallback_to_ref(tmp_path):
    """Test that ref node (variant='footnote') falls back to ref.html if footnote missing."""
    custom_tpl_dir = tmp_path / "templates"
    custom_tpl_dir.mkdir()
    ref_content = '<a class="custom-ref-fallback" href="${node.target}">ref</a>'
    (custom_tpl_dir / "ref.html").write_text(ref_content)
    (custom_tpl_dir / "fallback_container.html").write_text("<div>fallback</div>")

    renderer = AsciiDoctypeRenderer(target_format="html5")
    from chameleon import PageTemplateLoader

    renderer.loader = PageTemplateLoader([str(custom_tpl_dir)], default_extension=".html")

    node = Ref(variant="footnote", target="#fn-1")
    output = renderer.render(node)
    assert '<a class="custom-ref-fallback" href="#fn-1">ref</a>' in output


def test_render_fallback_container_for_unknown_node():
    """Test that unknown node names fall back to fallback_container.html."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = BlockNode()
    node.name = "unknown_custom_element"
    node.inlines = [Text("Fallback content")]  # type: ignore[attr-defined]
    output = renderer.render(node)
    assert "Fallback content" in output


def test_render_invalid_node():
    """Test that invalid nodes (including dicts) raise TypeError."""
    renderer = AsciiDoctypeRenderer(target_format="html5")
    with pytest.raises(TypeError):
        renderer.render("not a node")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        renderer.render({})  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        renderer.render({"name": "paragraph"})  # type: ignore[arg-type]


def test_render_error_wrapping():
    """Test rendering errors are wrapped in location-aware AsciiDoctypeRenderingError."""
    renderer = AsciiDoctypeRenderer(target_format="html5")

    class BrokenTemplate:
        def __call__(self, **kwargs):
            raise RuntimeError("Template broke")

    renderer.loader = {"broken.html": BrokenTemplate()}  # type: ignore[assignment]
    broken_node = BlockNode()
    broken_node.name = "broken"
    with pytest.raises(AsciiDoctypeRenderingError) as exc_info:
        renderer.render(broken_node)
    msg = str(exc_info.value)
    assert msg == "Failed to render BlockNode (broken) (format='html5'): Template broke"
    assert exc_info.value.node is broken_node
    assert exc_info.value.span is None


def test_render_error_wrapping_with_source_span():
    """Test render() error diagnostics include file:line:col or line:col when SourceSpan is set."""
    renderer = AsciiDoctypeRenderer(target_format="html5")

    class BrokenTemplate:
        def __call__(self, **kwargs):
            raise RuntimeError("boom")

    renderer.loader = {"paragraph.html": BrokenTemplate()}  # type: ignore[assignment]

    span_with_file = SourceSpan(
        start_line=12, start_col=3, end_line=12, end_col=8, file="intro.adoc"
    )
    node_with_file = Paragraph([Text("hi")])
    node_with_file.location = span_with_file
    with pytest.raises(AsciiDoctypeRenderingError) as exc_info:
        renderer.render(node_with_file)
    assert (
        str(exc_info.value)
        == "Failed to render Paragraph at intro.adoc:12:3 (format='html5'): boom"
    )
    assert exc_info.value.node is node_with_file
    assert exc_info.value.span == span_with_file

    span_no_file = SourceSpan(start_line=7, start_col=1, end_line=7, end_col=5, file=None)
    node_no_file = Paragraph([Text("hi")])
    node_no_file.location = span_no_file
    with pytest.raises(AsciiDoctypeRenderingError) as exc_info_no_file:
        renderer.render(node_no_file)
    assert str(exc_info_no_file.value) == "Failed to render Paragraph at 7:1 (format='html5'): boom"
    assert exc_info_no_file.value.span == span_no_file


def test_loader_caching_identical_search_paths():
    """Test renderers with identical search paths share the same PageTemplateLoader."""
    from asciidoctype.renderer import _LOADER_CACHE, clear_loader_cache

    clear_loader_cache()
    renderer1 = AsciiDoctypeRenderer(target_format="html5")
    renderer2 = AsciiDoctypeRenderer(target_format="html5")
    assert renderer1.loader is renderer2.loader
    assert len(_LOADER_CACHE) == 1


def test_loader_caching_different_search_paths(tmp_path):
    """Test that renderers with different search paths get different loader instances."""
    from asciidoctype.renderer import clear_loader_cache

    clear_loader_cache()
    dir1 = tmp_path / "theme1"
    dir2 = tmp_path / "theme2"
    dir1.mkdir()
    dir2.mkdir()

    renderer1 = AsciiDoctypeRenderer(target_format="html5", search_paths=[dir1])
    renderer2 = AsciiDoctypeRenderer(target_format="html5", search_paths=[dir2])
    assert renderer1.loader is not renderer2.loader


def test_loader_caching_relative_and_absolute_paths():
    """Test relative and absolute paths share the same loader in _LOADER_CACHE."""
    from asciidoctype.renderer import _LOADER_CACHE, clear_loader_cache

    clear_loader_cache()
    rel_path = Path("tests")
    abs_path = rel_path.resolve()

    renderer1 = AsciiDoctypeRenderer(target_format="html5", search_paths=[rel_path])
    renderer2 = AsciiDoctypeRenderer(target_format="html5", search_paths=[abs_path])

    assert renderer1.loader is renderer2.loader
    assert len(_LOADER_CACHE) == 1
    assert all(p.is_absolute() for p in renderer1.search_paths)
    assert all(p.is_absolute() for p in renderer2.search_paths)


def test_loader_cache_lock():
    """Verify _LOADER_CACHE_LOCK exists and is a threading.Lock."""
    import threading

    from asciidoctype.renderer import _LOADER_CACHE_LOCK

    assert isinstance(_LOADER_CACHE_LOCK, type(threading.Lock()))


def test_clear_loader_cache():
    """Test that clear_loader_cache empties the cache dictionary."""
    from asciidoctype.renderer import _LOADER_CACHE, clear_loader_cache

    clear_loader_cache()
    AsciiDoctypeRenderer(target_format="html5")
    assert len(_LOADER_CACHE) > 0
    clear_loader_cache()
    assert len(_LOADER_CACHE) == 0


def test_renderer_static_url_prefix_default():
    """Test AsciiDoctypeRenderer defaults static_url_prefix to '/'."""
    renderer = AsciiDoctypeRenderer()
    assert renderer.static_url_prefix == "/"


def test_renderer_static_url_prefix_custom():
    """Test AsciiDoctypeRenderer accepts custom static_url_prefix."""
    renderer = AsciiDoctypeRenderer(static_url_prefix="/static/")
    assert renderer.static_url_prefix == "/static/"


def test_top_level_render_static_url_prefix(tmp_path):
    """Test top-level render() accepts static_url_prefix and injects into template ctx."""
    from asciidoctype import render

    custom_tpl_dir = tmp_path / "templates"
    custom_tpl_dir.mkdir()
    tpl_content = "<p class=\"${ctx.get('static_url_prefix')}\">${node.plain_text}</p>"
    (custom_tpl_dir / "paragraph.html").write_text(tpl_content)

    node = Paragraph([Text("Test content")])
    output = render(node, search_paths=[custom_tpl_dir], static_url_prefix="/assets/")
    assert '<p class="/assets/">Test content</p>' in output


def test_render_static_url_prefix_in_context(tmp_path):
    """Test static_url_prefix is accessible in template ctx during rendering."""
    custom_tpl_dir = tmp_path / "templates"
    custom_tpl_dir.mkdir()
    tpl_content = "<span data-prefix=\"${ctx['static_url_prefix']}\">${node.plain_text}</span>"
    (custom_tpl_dir / "span.html").write_text(tpl_content)

    renderer = AsciiDoctypeRenderer(search_paths=[custom_tpl_dir], static_url_prefix="/cdn/")
    node = Span(variant="default", inlines=[Text("Prefix test")])
    output = renderer.render(node)
    assert '<span data-prefix="/cdn/">Prefix test</span>' in output


def test_render_static_url_prefix_context_override(tmp_path):
    """Test explicit context['static_url_prefix'] overrides renderer default and instance prefix."""
    custom_tpl_dir = tmp_path / "templates"
    custom_tpl_dir.mkdir()
    tpl_content = "<span data-prefix=\"${ctx['static_url_prefix']}\">${node.plain_text}</span>"
    (custom_tpl_dir / "span.html").write_text(tpl_content)

    renderer = AsciiDoctypeRenderer(
        search_paths=[custom_tpl_dir], static_url_prefix="/default_prefix/"
    )
    node = Span(variant="default", inlines=[Text("Override test")])
    output = renderer.render(node, context={"static_url_prefix": "/custom_override/"})
    assert '<span data-prefix="/custom_override/">Override test</span>' in output


def test_plugin_search_paths_adds_to_search_paths(tmp_path):
    """Test plugin_search_paths adds directory to search_paths ahead of core templates."""
    plugin_dir = tmp_path / "plugin_tpl"
    plugin_dir.mkdir()
    tpl_content = '<p class="plugin-paragraph">${node.plain_text}</p>'
    (plugin_dir / "paragraph.html").write_text(tpl_content)

    renderer = AsciiDoctypeRenderer(target_format="html5", plugin_search_paths=[plugin_dir])
    assert renderer.search_paths[0] == plugin_dir.resolve()

    node = Paragraph([Text("Plugin content")])
    output = renderer.render(node)
    assert '<p class="plugin-paragraph">Plugin content</p>' in output

    from asciidoctype import render

    top_level_output = render(node, plugin_search_paths=[plugin_dir])
    assert '<p class="plugin-paragraph">Plugin content</p>' in top_level_output


def test_user_search_paths_override_plugin_search_paths(tmp_path):
    """Test explicit user/theme search_paths take precedence ahead of plugin_search_paths."""
    plugin_dir = tmp_path / "plugin_tpl"
    plugin_dir.mkdir()
    (plugin_dir / "paragraph.html").write_text('<p class="plugin">${node.plain_text}</p>')

    custom_dir = tmp_path / "custom_tpl"
    custom_dir.mkdir()
    (custom_dir / "paragraph.html").write_text('<p class="custom">${node.plain_text}</p>')

    renderer = AsciiDoctypeRenderer(
        search_paths=[custom_dir],
        plugin_search_paths=[plugin_dir],
    )
    assert renderer.search_paths[0] == custom_dir.resolve()
    assert renderer.search_paths[1] == plugin_dir.resolve()

    node = Paragraph([Text("Precedence test")])
    output = renderer.render(node)
    assert '<p class="custom">Precedence test</p>' in output


def test_search_paths_deduplication(tmp_path):
    """Test passing duplicate search_paths / plugin_search_paths does not duplicate entries."""
    plugin_dir = tmp_path / "plugin_tpl"
    plugin_dir.mkdir()

    renderer = AsciiDoctypeRenderer(
        search_paths=[plugin_dir, str(plugin_dir)],
        plugin_search_paths=[plugin_dir.resolve()],
    )
    occurrences = [p for p in renderer.search_paths if p.resolve() == plugin_dir.resolve()]
    assert len(occurrences) == 1


def test_keyword_only_signatures():
    """Verify AsciiDoctypeRenderer.__init__ and render() enforce keyword-only options."""
    node = Paragraph([Text("hi")])
    with pytest.raises(TypeError):
        AsciiDoctypeRenderer("html5")  # type: ignore[misc]
    with pytest.raises(TypeError):
        render(node, "html5")  # type: ignore[misc]


def test_pathlike_search_paths(tmp_path: Path):
    """Verify custom os.PathLike[str] objects work in search_paths and plugin_search_paths."""

    class CustomPath:
        def __init__(self, path: Path) -> None:
            self._path = path

        def __fspath__(self) -> str:
            return os.fspath(self._path)

    user_dir = tmp_path / "user"
    plugin_dir = tmp_path / "plugin"
    user_dir.mkdir()
    plugin_dir.mkdir()
    (user_dir / "paragraph.html").write_text('<p class="pathlike">${node.plain_text}</p>')

    renderer = AsciiDoctypeRenderer(
        search_paths=[CustomPath(user_dir)],
        plugin_search_paths=[CustomPath(plugin_dir)],
    )
    output = renderer.render(Paragraph([Text("PathLike works")]))
    assert '<p class="pathlike">PathLike works</p>' in output


def test_render_source_one_shot(tmp_path: Path):
    """Verify render_source() parses AsciiDoc source and renders Document output."""
    html = render_source("= Guide\n\nHello *world*.\n")
    assert "Guide" in html
    assert "<strong>world</strong>" in html

    xhtml = render_source("Paragraph text.\n", target_format="xhtml")
    assert "<p>Paragraph text.</p>" in xhtml

    inc = tmp_path / "snippet.adoc"
    inc.write_text("Included line.\n", encoding="utf-8")
    included_html = render_source("include::snippet.adoc[]\n", base_dir=tmp_path)
    assert "Included line." in included_html


def test_clear_caches_clears_loader_and_audit_caches(tmp_path: Path):
    """Verify unified clear_caches() clears both _LOADER_CACHE and _audit_cache."""
    from asciidoctype.linter import _audit_cache
    from asciidoctype.renderer import _LOADER_CACHE

    clear_caches()
    assert len(_LOADER_CACHE) == 0
    assert len(_audit_cache) == 0

    custom_dir = tmp_path / "theme"
    custom_dir.mkdir()
    (custom_dir / "paragraph.html").write_text("<p>${node.plain_text}</p>", encoding="utf-8")

    AsciiDoctypeRenderer(search_paths=[custom_dir])
    assert len(_LOADER_CACHE) > 0
    assert len(_audit_cache) > 0

    clear_caches()
    assert len(_LOADER_CACHE) == 0
    assert len(_audit_cache) == 0


def test_view_spec_defaults():
    """Verify ViewSpec frozen/slotted dataclass fields and default language."""
    spec = ViewSpec(id="ast", label="AST", content="<pre/>")
    assert spec.id == "ast"
    assert spec.label == "AST"
    assert spec.content == "<pre/>"
    assert spec.language == ""
    assert not hasattr(spec, "__dict__")
