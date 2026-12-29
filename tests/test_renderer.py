import os
from pathlib import Path

import pytest
from asciidoctrine import AsciiDocError, MemoryLoader, SourceSpan, WorkspaceCatalog
from asciidoctrine.nodes import (
    BlockNode,
    Icon,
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
    render_file,
    render_source,
)
from asciidoctype.exceptions import (
    AsciiDoctypeRenderingError as AsciiDoctypeRenderingErrorFromExceptions,
)


def test_asciidoctype_error_hierarchy_and_exports():
    """Test AsciiDoctypeError hierarchy and top-level __all__ exports."""
    assert issubclass(AsciiDoctypeError, AsciiDocError)
    assert issubclass(AsciiDoctypeRenderingError, AsciiDoctypeError)
    assert issubclass(AsciiDoctypeSecurityError, AsciiDoctypeError)
    assert not issubclass(AsciiDoctypeSecurityError, AsciiDoctypeRenderingError)
    assert AsciiDoctypeRenderingError is AsciiDoctypeRenderingErrorFromExceptions

    for name in (
        "__version__",
        "AsciiDoctypeError",
        "ViewSpec",
        "lint_template_directory",
        "lint_template_file",
        "lint_template_source",
        "audit_template_directory",
        "clear_caches",
        "compile_template",
        "CompiledTemplate",
        "render_file",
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
    assert msg == "Template broke (format='html5') [BlockNode (broken)]"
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
    assert str(exc_info.value) == "boom (format='html5') [Paragraph at intro.adoc:12:3]"
    assert exc_info.value.node is node_with_file
    assert exc_info.value.span == span_with_file

    span_no_file = SourceSpan(start_line=7, start_col=1, end_line=7, end_col=5, file=None)
    node_no_file = Paragraph([Text("hi")])
    node_no_file.location = span_no_file
    with pytest.raises(AsciiDoctypeRenderingError) as exc_info_no_file:
        renderer.render(node_no_file)
    assert str(exc_info_no_file.value) == "boom (format='html5') [Paragraph at 7:1]"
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


def test_static_url_prefix_removed_from_core_signatures(tmp_path):
    """Test static_url_prefix is removed from core signatures while context still passes through."""
    node = Paragraph([Text("Test content")])
    with pytest.raises(TypeError):
        AsciiDoctypeRenderer(static_url_prefix="/static/")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        render(node, static_url_prefix="/static/")  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        render_source("Hello\n", static_url_prefix="/static/")  # type: ignore[call-arg]

    custom_tpl_dir = tmp_path / "templates"
    custom_tpl_dir.mkdir()
    tpl_content = "<span data-prefix=\"${ctx.get('static_url_prefix')}\">${node.plain_text}</span>"
    (custom_tpl_dir / "span.html").write_text(tpl_content)

    renderer = AsciiDoctypeRenderer(search_paths=[custom_tpl_dir])
    span = Span(variant="default", inlines=[Text("Context pass-through")])
    output = renderer.render(span, context={"static_url_prefix": "/assets/"})
    assert '<span data-prefix="/assets/">Context pass-through</span>' in output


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
    """Verify ViewSpec frozen/slotted dataclass fields and default language/content_type."""
    spec = ViewSpec(id="ast", label="AST", content="<pre/>")
    assert spec.id == "ast"
    assert spec.label == "AST"
    assert spec.content == "<pre/>"
    assert spec.language == ""
    assert spec.content_type == "text"
    assert not hasattr(spec, "__dict__")

    html_spec = ViewSpec(id="preview", label="Preview", content="<b>ok</b>", content_type="html")
    assert html_spec.content_type == "html"


def test_get_derived_views_validates_viewspec_returns():
    """Verify get_derived_views validates ViewSpec sequence returns and rejects str/bytes."""
    node = Paragraph([Text("hi")])

    def valid_provider(_n, ctx):
        assert isinstance(ctx, dict)
        return [ViewSpec(id="v1", label="V1", content="ok", content_type="code", language="py")]

    renderer = AsciiDoctypeRenderer(view_providers=[lambda _n, _c: None, valid_provider])
    views = renderer.get_derived_views(node)
    assert len(views) == 1
    assert views[0].content_type == "code"

    for bad_ret in ("not-a-view", b"bytes", {"id": "x"}, ["raw-str"]):
        bad_renderer = AsciiDoctypeRenderer(view_providers=[lambda _n, _c, r=bad_ret: r])
        with pytest.raises(TypeError):
            bad_renderer.get_derived_views(node)


def test_search_paths_rejects_bare_str_bytes_pathlike(tmp_path: Path):
    """Verify bare str, bytes, and os.PathLike are rejected for search_paths/plugin_search_paths."""
    for bad in (str(tmp_path), b"/tmp/foo", tmp_path):
        with pytest.raises(TypeError):
            AsciiDoctypeRenderer(search_paths=bad)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            AsciiDoctypeRenderer(plugin_search_paths=bad)  # type: ignore[arg-type]


def test_render_source_forwards_parse_options():
    """Verify render_source forwards parser and resolver options to asciidoctrine.parse()."""
    loader = MemoryLoader(
        {"inc.adoc": "From memory loader.\n"},
        base_dir="/virtual",
    )
    catalog = WorkspaceCatalog()

    out_included = render_source(
        "= Doc\n\ninclude::inc.adoc[]\n",
        base_dir="/virtual",
        loader=loader,
        catalog=catalog,
        current_file_id="main.adoc",
    )
    assert "From memory loader." in out_included

    out_no_pre = render_source(
        "include::inc.adoc[]\n",
        base_dir="/virtual",
        preprocess_directives=False,
        loader=loader,
    )
    assert "From memory loader." not in out_no_pre

    def custom_macro(node, _resolver):
        return Paragraph([Text("Expanded macro")])

    out_macro = render_source(
        "widget::demo[]\n",
        macro_handlers={"widget": custom_macro},
    )
    assert "Expanded macro" in out_macro


def test_render_file_one_shot(tmp_path: Path):
    """Verify render_file parses and renders files from disk or MemoryLoader."""
    adoc_file = tmp_path / "sample.adoc"
    adoc_file.write_text("= File Guide\n\nHello *file*.\n", encoding="utf-8")

    html = render_file(adoc_file)
    assert "File Guide" in html
    assert "<strong>file</strong>" in html

    xhtml = render_file(adoc_file, target_format="xhtml")
    assert "<?xml" in xhtml
    assert "<strong>file</strong>" in xhtml

    mem = MemoryLoader({"sub.adoc": "Virtual *content*.\n"}, base_dir="/docs")
    mem_html = render_file("sub.adoc", base_dir="/docs", loader=mem)
    assert "<strong>content</strong>" in mem_html


def test_template_cache_key_includes_node_type_and_is_thread_safe():
    """Verify dispatch cache_key includes type(effective_node) and concurrent render is safe."""
    import concurrent.futures

    renderer = AsciiDoctypeRenderer(target_format="html5")
    img_block = Image(target="block.png", alt="b")
    img_inline = InlineImage(target="inline.png", alt="i")

    out_block = renderer.render(img_block)
    out_inline = renderer.render(img_inline)
    assert '<div class="imageblock">' in out_block
    assert '<span class="image-inline">' in out_inline

    keys = list(renderer._template_cache.keys())
    assert any(k[0] is Image and k[1] == "image" for k in keys)
    assert any(k[0] is InlineImage and k[1] == "image" for k in keys)

    def worker(idx: int) -> str:
        return renderer.render(Paragraph([Text(f"msg-{idx}")]))

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(worker, range(24)))
    assert len(results) == 24
    assert all("<p>msg-" in r for r in results)


def test_icon_rendering_html5_and_xhtml():
    """Verify Icon nodes render via core icon.html under strict_nodes=True in HTML5 and XHTML."""
    icon = Icon(target="heart", alt="Heart", attributes={"role": "red"})
    for fmt in ("html5", "xhtml"):
        renderer = AsciiDoctypeRenderer(target_format=fmt, strict_nodes=True)
        out = renderer.render(icon)
        assert '<span class="icon red">' in out
        assert '<i class="fa fa-heart" title="Heart"></i>' in out


def test_exception_str_includes_node_and_span():
    """Verify __str__() on rendering and security errors includes node/span info."""
    span = SourceSpan(start_line=3, start_col=5, end_line=3, end_col=12, file="guide.adoc")
    node = Paragraph([Text("bad")])
    node.location = span

    r_err = AsciiDoctypeRenderingError("render failed", node=node)
    assert "render failed" in str(r_err)
    assert "Paragraph at guide.adoc:3:5" in str(r_err)

    s_err = AsciiDoctypeSecurityError("unsafe uri", node=node, uri="javascript:alert(1)")
    assert "unsafe uri" in str(s_err)
    assert "Paragraph at guide.adoc:3:5" in str(s_err)
    assert s_err.uri == "javascript:alert(1)"
    assert s_err.findings == ()


def test_compile_template_caches_by_mtime_ns_and_size_and_clears(tmp_path: Path):
    """compile_template caches by (path, st_mtime_ns, st_size) and honors clear_caches()."""
    import os

    from asciidoctype import compile_template
    from asciidoctype.renderer import _TEMPLATE_FILE_AUDIT_CACHE, _TEMPLATE_FILE_CACHE

    clear_caches()
    tpl_path = tmp_path / "layout.pt"
    tpl_path.write_text(
        '<html metal:define-macro="layout"><body><main>${title}</main></body></html>',
        encoding="utf-8",
    )

    compiled1 = compile_template(tpl_path)
    compiled2 = compile_template(tpl_path)
    assert compiled1 is compiled2
    assert "layout" in compiled1.macros.names
    assert compiled1.macros["layout"] is not None
    assert "<main>Hello</main>" in compiled1(title="Hello")

    # Same mtime_ns, different size -> must invalidate!
    orig_stat = tpl_path.stat()
    tpl_path.write_text(
        '<html metal:define-macro="layout"><body><main>V2: ${title}</main></body></html>',
        encoding="utf-8",
    )
    os.utime(tpl_path, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

    compiled3 = compile_template(tpl_path)
    assert compiled3 is not compiled1
    assert "<main>V2: Hello</main>" in compiled3(title="Hello")

    # Same size, newer mtime_ns -> must invalidate!
    tpl_path.write_text(
        '<html metal:define-macro="layout"><body><main>V3: ${title}</main></body></html>',
        encoding="utf-8",
    )
    os.utime(tpl_path, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns + 1_000_000_000))

    compiled4 = compile_template(tpl_path)
    assert compiled4 is not compiled3
    assert "<main>V3: Hello</main>" in compiled4(title="Hello")

    assert len(_TEMPLATE_FILE_CACHE) > 0
    assert len(_TEMPLATE_FILE_AUDIT_CACHE) > 0
    clear_caches()
    assert len(_TEMPLATE_FILE_CACHE) == 0
    assert len(_TEMPLATE_FILE_AUDIT_CACHE) == 0


def test_compile_template_audits_with_trusted_vars_and_strict_mode(tmp_path: Path):
    """compile_template trusts declared vars, warns on untrusted, and raises when strict."""
    import warnings

    from asciidoctype import AsciiDoctypeSecurityWarning, compile_template

    clear_caches()
    tpl_path = tmp_path / "theme.pt"
    tpl_path.write_text(
        '<html><body><div tal:content="structure body_html" />'
        "<p>${structure: raw_var}</p></body></html>",
        encoding="utf-8",
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        compiled = compile_template(tpl_path, trusted_vars=("body_html",))
    sec_warnings = [w for w in caught if issubclass(w.category, AsciiDoctypeSecurityWarning)]
    assert len(sec_warnings) == 1
    assert "raw_var" in str(sec_warnings[0].message)
    assert "<b>ok</b>" in compiled(body_html="<b>ok</b>", raw_var="<i>x</i>")

    # Subsequent strict_security=True call on same cached file must still raise!
    with pytest.raises(AsciiDoctypeSecurityError, match="raw_var"):
        compile_template(tpl_path, strict_security=True, trusted_vars=("body_html",))

    # Passing raw_var as trusted yields zero warnings.
    with warnings.catch_warnings(record=True) as clean:
        warnings.simplefilter("always")
        compile_template(tpl_path, strict_security=True, trusted_vars=("body_html", "raw_var"))
    assert [w for w in clean if issubclass(w.category, AsciiDoctypeSecurityWarning)] == []

    # audit=False on a fresh uncached file reads and compiles without warnings.
    unchecked_tpl = tmp_path / "unchecked.pt"
    unchecked_tpl.write_text(
        "<html><body><p>${structure: raw_var}</p></body></html>",
        encoding="utf-8",
    )
    with warnings.catch_warnings(record=True) as skipped:
        warnings.simplefilter("always")
        compile_template(unchecked_tpl, audit=False)
    assert [w for w in skipped if issubclass(w.category, AsciiDoctypeSecurityWarning)] == []


def test_compile_template_missing_and_corrupt_files_raise(tmp_path: Path):
    """compile_template raises FileNotFoundError for missing files and errors on corrupt syntax."""
    import warnings

    from chameleon.exc import TemplateError

    from asciidoctype import AsciiDoctypeSecurityWarning, compile_template

    with pytest.raises(FileNotFoundError):
        compile_template(tmp_path / "missing.pt")

    bad_tpl = tmp_path / "bad.pt"
    bad_tpl.write_text('<div tal:content="a b c"></div>', encoding="utf-8")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises((TemplateError, SyntaxError)):
            compile_template(bad_tpl)
    assert any(issubclass(w.category, AsciiDoctypeSecurityWarning) for w in caught)

    with pytest.raises(AsciiDoctypeSecurityError):
        compile_template(bad_tpl, strict_security=True)


def test_lint_template_source_trusted_vars_shadowed_by_reassignment():
    """trusted_vars marks initial bindings safe; untrusted local reassignment still flags."""
    from asciidoctype import lint_template_source

    ok = lint_template_source(
        '<div tal:content="structure body_html" />',
        trusted_vars=("body_html",),
    )
    assert ok == []

    shadowed = lint_template_source(
        '<div tal:define="body_html user_input" tal:content="structure body_html" />',
        trusted_vars=("body_html",),
    )
    assert len(shadowed) == 1
    assert shadowed[0].code == "unsafe-structure"


def test_renderer_get_template_uses_path_check_not_value_error(tmp_path: Path, monkeypatch):
    """_get_template checks PageTemplateLoader.search_path without catching ValueError."""
    from chameleon import PageTemplateLoader

    tpl_dir = tmp_path / "tpl"
    tpl_dir.mkdir()
    (tpl_dir / "paragraph.html").write_text("<p>${node.plain_text}</p>", encoding="utf-8")
    renderer = AsciiDoctypeRenderer()
    renderer.loader = PageTemplateLoader([str(tpl_dir)], default_extension=".html")

    orig_getitem = PageTemplateLoader.__getitem__

    def explode_on_missing(self, key: str):
        raise AssertionError(f"loader[{key!r}] should not be called for missing template")

    monkeypatch.setattr(PageTemplateLoader, "__getitem__", explode_on_missing)
    assert renderer._get_template("does_not_exist.html") is None

    monkeypatch.setattr(PageTemplateLoader, "__getitem__", orig_getitem)
    assert renderer._get_template("paragraph.html") is not None


def test_discrete_heading_uses_heading_template_and_no_legacy_probes(tmp_path: Path):
    """DiscreteHeading resolves strictly to heading.html; floatingTitle/source probes are gone."""
    from importlib.resources import files

    from asciidoctrine.nodes import DiscreteHeading, Title

    html5_dir = files("asciidoctype").joinpath("core_templates", "html5")
    assert html5_dir.joinpath("heading.html").is_file()
    assert not html5_dir.joinpath("floatingTitle.html").is_file()
    assert not html5_dir.joinpath("source.html").is_file()

    legacy_dir = tmp_path / "legacy_theme"
    legacy_dir.mkdir()
    (legacy_dir / "floatingTitle.html").write_text(
        '<h2 class="legacy-floating">${node.plain_text}</h2>',
        encoding="utf-8",
    )
    heading = DiscreteHeading(level=2, title=Title([Text("Discrete Title")]))
    legacy_renderer = AsciiDoctypeRenderer(search_paths=[legacy_dir])
    legacy_out = legacy_renderer.render(heading)
    assert "legacy-floating" not in legacy_out
    assert '<h3 class="discrete">Discrete Title</h3>' in legacy_out

    custom_dir = tmp_path / "canonical_theme"
    custom_dir.mkdir()
    (custom_dir / "heading.html").write_text(
        '<h2 class="canonical-heading">${node.plain_text}</h2>',
        encoding="utf-8",
    )
    custom_renderer = AsciiDoctypeRenderer(search_paths=[custom_dir])
    assert '<h2 class="canonical-heading">Discrete Title</h2>' in custom_renderer.render(heading)

    source_node = BlockNode(attributes={"language": "python"})
    source_node.name = "source"
    source_node.inlines = [Text("print('hello')")]  # type: ignore[attr-defined]
    strict_renderer = AsciiDoctypeRenderer(strict_nodes=True)
    with pytest.raises(AsciiDoctypeRenderingError, match="source"):
        strict_renderer.render(source_node)
