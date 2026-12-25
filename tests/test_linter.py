"""Tests for template linter and security auditor."""

import dataclasses
import os
import unittest.mock
from pathlib import Path

import pytest

import asciidoctype.linter as linter_mod
from asciidoctype import AsciiDoctypeRenderer, TemplateFinding
from asciidoctype.exceptions import AsciiDoctypeSecurityError, AsciiDoctypeSecurityWarning
from asciidoctype.linter import (
    _audit_cache,
    audit_search_paths,
    audit_template,
    audit_template_directory,
    clear_audit_cache,
    lint_template_directory,
    lint_template_file,
    lint_template_source,
    trusted_markup,
)


def test_lint_safe_template():
    """Verify safe core template passes linter without warnings."""
    safe_code = """
<div class="paragraph" tal:attributes="id node.get('attributes', {}).get('id')">
    <tal:block tal:repeat="inline node.get('inlines', [])"
               tal:replace="structure renderer.render(inline, ctx)" />
</div>
"""

    findings = lint_template_source(safe_code, template_name="paragraph.html")
    assert len(findings) == 0


def test_linter_flags_raw_highlighter_and_allows_highlight_code():
    """Verify renderer.highlighter(...) is flagged while @trusted_markup highlight_code passes."""
    unsafe_raw_cb = """
<div class="listing">
    <pre tal:replace="structure renderer.highlighter(source, lang)" />
</div>
"""
    findings = lint_template_source(unsafe_raw_cb, template_name="listing.html")
    assert len(findings) == 1
    assert findings[0].code == "unsafe-structure"

    safe_method = """
<div class="listing">
    <pre tal:replace="structure renderer.highlight_code(node)" />
    <span tal:replace="structure renderer.render_math('x^2', 'asciimath', 'inline')" />
    <div tal:replace="structure renderer.render_passthrough(node, ctx)" />
</div>
"""
    assert lint_template_source(safe_method, template_name="listing.html") == []


def test_lint_suspicious_structure_directive():
    """Verify linter catches suspicious structure usage on raw node value."""
    bad_code = """
<div class="custom">
    <tal:block tal:replace="structure python: node['value']" />
</div>
"""
    findings = lint_template_source(bad_code, template_name="custom.html")
    assert len(findings) == 1
    assert "structure python: node['value']" in findings[0].expression


def test_linter_warns_on_custom_search_path(tmp_path: Path):
    """Verify renderer audits custom template search paths and warns on unsafe templates."""
    custom_dir = tmp_path / "custom_theme"
    custom_dir.mkdir()
    bad_template = custom_dir / "paragraph.html"
    bad_template.write_text(
        "<p tal:replace=\"structure node.get('value')\"></p>",
        encoding="utf-8",
    )

    with pytest.warns(AsciiDoctypeSecurityWarning):
        AsciiDoctypeRenderer(search_paths=[custom_dir], strict_security=False)


def test_strict_mode_raises_on_unsafe_template(tmp_path: Path):
    """Verify strict_security=True raises AsciiDoctypeSecurityError on unsafe templates."""
    custom_dir = tmp_path / "custom_theme_strict"
    custom_dir.mkdir()
    bad_template = custom_dir / "heading.html"
    bad_template.write_text(
        "<h1 tal:replace=\"structure node.get('title')\"></h1>",
        encoding="utf-8",
    )

    with pytest.raises(AsciiDoctypeSecurityError) as exc_info:
        AsciiDoctypeRenderer(search_paths=[custom_dir], strict_security=True)
    assert len(exc_info.value.findings) == 1


def test_lint_compilation_syntax_error():
    """Verify linter catches broken Chameleon syntax."""
    bad_syntax = "<div tal:condition='not valid python: :::'>"
    findings = lint_template_source(bad_syntax, template_name="syntax_error.html")
    assert len(findings) >= 1
    assert findings[0].severity == "error"


def test_audit_nonexistent_paths(tmp_path: Path):
    """Verify auditing nonexistent files or directories returns empty list cleanly."""
    non_file = tmp_path / "does_not_exist.html"
    assert audit_template(non_file) == []

    non_dir = tmp_path / "does_not_exist_dir"
    assert audit_template_directory(non_dir) == []


@pytest.fixture(autouse=True)
def reset_audit_cache():
    """Reset audit cache before and after each test."""
    clear_audit_cache()
    yield
    clear_audit_cache()


def test_audit_cache_hit_avoids_reaudit(tmp_path: Path):
    """Verify that repeated audit of the same directory hits cache and avoids re-auditing."""
    custom_dir = tmp_path / "custom"
    custom_dir.mkdir()
    tmpl = custom_dir / "custom.html"
    tmpl.write_text('<div tal:content="string:hello"></div>', encoding="utf-8")

    findings1 = audit_search_paths([custom_dir])
    assert findings1 == []
    assert len(_audit_cache) == 1

    with unittest.mock.patch("asciidoctype.linter.audit_template_directory") as mock_audit:
        findings2 = audit_search_paths([custom_dir])
        assert findings2 == []
        mock_audit.assert_not_called()


def test_audit_cache_invalidation_on_mtime_change(tmp_path: Path):
    """Verify cache invalidates when a template file mtime changes."""
    custom_dir = tmp_path / "custom"
    custom_dir.mkdir()
    tmpl = custom_dir / "custom.html"
    tmpl.write_text('<div tal:content="string:hello"></div>', encoding="utf-8")

    findings1 = audit_search_paths([custom_dir])
    assert findings1 == []

    # Modify template file and advance mtime
    new_mtime = tmpl.stat().st_mtime + 10.0
    tmpl.write_text("<div tal:replace=\"structure python: node['leak']\"></div>", encoding="utf-8")
    os.utime(tmpl, (new_mtime, new_mtime))

    with pytest.warns(AsciiDoctypeSecurityWarning):
        findings2 = audit_search_paths([custom_dir])
    assert len(findings2) == 1
    assert "structure python: node['leak']" in findings2[0].expression


def test_audit_cache_strict_mode_cached_findings(tmp_path: Path):
    """Verify strict mode raises AsciiDoctypeSecurityError even on cached findings."""
    custom_dir = tmp_path / "custom"
    custom_dir.mkdir()
    tmpl = custom_dir / "custom.html"
    tmpl.write_text("<div tal:replace=\"structure python: node['leak']\"></div>", encoding="utf-8")

    with pytest.warns(AsciiDoctypeSecurityWarning):
        findings = audit_search_paths([custom_dir], strict=False)
    assert len(findings) == 1

    # Second call with strict=True should raise using cached findings without re-audit
    with unittest.mock.patch("asciidoctype.linter.audit_template_directory") as mock_audit:
        with pytest.raises(AsciiDoctypeSecurityError):
            audit_search_paths([custom_dir], strict=True)
        mock_audit.assert_not_called()


def test_clear_audit_cache(tmp_path: Path):
    """Verify clear_audit_cache resets the cache dictionary."""
    custom_dir = tmp_path / "custom"
    custom_dir.mkdir()
    tmpl = custom_dir / "custom.html"
    tmpl.write_text("<div></div>", encoding="utf-8")

    audit_search_paths([custom_dir])
    assert len(_audit_cache) > 0
    clear_audit_cache()
    assert len(_audit_cache) == 0


def test_audit_cache_nonexistent_and_empty_dirs(tmp_path: Path):
    """Verify cache handles nonexistent directories and empty directories cleanly."""
    non_dir = tmp_path / "non_existent"
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    findings = audit_search_paths([non_dir, empty_dir])
    assert findings == []
    assert len(_audit_cache) == 1

    with unittest.mock.patch("asciidoctype.linter.audit_template_directory") as mock_audit:
        findings2 = audit_search_paths([non_dir, empty_dir])
        assert findings2 == []
        mock_audit.assert_not_called()


def test_audit_cache_sorted_after_resolving():
    """Verify search paths in cache key are sorted and use per-file fingerprint."""
    clear_audit_cache()
    dir_a = Path("src").resolve()
    dir_b = Path("tests")
    audit_search_paths([dir_a, dir_b])
    key = list(_audit_cache.keys())[0]
    assert key == tuple(sorted(str(p.resolve()) for p in [dir_a, dir_b]))
    val = _audit_cache[key]
    assert isinstance(val, tuple) and len(val) == 3
    fingerprint, allowed_names, findings = val
    assert isinstance(fingerprint, tuple) and len(fingerprint) > 0
    for fp_entry in fingerprint:
        resolved_path, mtime_ns, size = fp_entry
        assert isinstance(resolved_path, str)
        assert isinstance(mtime_ns, int)
        assert isinstance(size, int)
    assert isinstance(allowed_names, tuple)
    assert isinstance(findings, list)


def test_audit_cache_memory_is_bounded_on_mtime_change(tmp_path: Path):
    """Verify repeated audits with mtime changes update the entry rather than growing cache."""
    clear_audit_cache()
    custom_dir = tmp_path / "theme"
    custom_dir.mkdir()
    tmpl = custom_dir / "test.html"
    tmpl.write_text("<div>1</div>", encoding="utf-8")

    audit_search_paths([custom_dir])
    assert len(_audit_cache) == 1

    # Modify file and advance mtime
    os.utime(tmpl, (tmpl.stat().st_mtime + 5.0, tmpl.stat().st_mtime + 5.0))
    audit_search_paths([custom_dir])
    assert len(_audit_cache) == 1


def test_audit_cache_thread_safety(tmp_path: Path):
    """Verify concurrent thread access to audit_search_paths and clear_audit_cache
    is thread-safe.
    """
    import concurrent.futures

    custom_dir = tmp_path / "theme"
    custom_dir.mkdir()
    (custom_dir / "page.html").write_text("<div>safe</div>", encoding="utf-8")

    errors: list[Exception] = []

    def worker(idx: int) -> None:
        try:
            for _ in range(20):
                if idx % 5 == 0:
                    clear_audit_cache()
                else:
                    findings = audit_search_paths([custom_dir])
                    assert findings == []
        except Exception as err:
            errors.append(err)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(worker, i) for i in range(16)]
        concurrent.futures.wait(futures)

    assert errors == []


def test_audit_cache_file_count_invalidation(tmp_path: Path):
    """Verify adding a file with older mtime invalidates audit cache via file count."""
    clear_audit_cache()
    custom_dir = tmp_path / "theme"
    custom_dir.mkdir()
    tmpl1 = custom_dir / "safe.html"
    tmpl1.write_text("<div>safe</div>", encoding="utf-8")
    os.utime(tmpl1, (1000.0, 1000.0))

    findings1 = audit_search_paths([custom_dir])
    assert len(findings1) == 0

    # Add a new file with older mtime than 1000.0
    tmpl2 = custom_dir / "unsafe.html"
    tmpl2.write_text("<div tal:replace=\"structure python: node['leak']\"></div>", encoding="utf-8")
    os.utime(tmpl2, (500.0, 500.0))

    with pytest.warns(AsciiDoctypeSecurityWarning):
        findings2 = audit_search_paths([custom_dir])
    assert len(findings2) == 1
    assert "leak" in findings2[0].expression


def test_audit_cache_defensive_copy(tmp_path: Path):
    """Verify audit_search_paths returns a defensive copy of findings that callers cannot mutate."""
    clear_audit_cache()
    custom_dir = tmp_path / "theme"
    custom_dir.mkdir()
    tmpl = custom_dir / "unsafe.html"
    tmpl.write_text("<div tal:replace=\"structure python: node['leak']\"></div>", encoding="utf-8")

    with pytest.warns(AsciiDoctypeSecurityWarning):
        findings = audit_search_paths([custom_dir])
    assert len(findings) == 1

    findings.clear()
    assert len(findings) == 0

    with pytest.warns(AsciiDoctypeSecurityWarning):
        cached_findings = audit_search_paths([custom_dir])
    assert len(cached_findings) == 1


def test_template_finding_frozen_and_slotted():
    """Verify TemplateFinding is a frozen, slotted dataclass."""
    finding = TemplateFinding(
        template_name="t.html",
        line_number=3,
        expression="structure x",
        severity="warning",
        message="unsafe",
    )
    assert finding.severity == "warning"
    assert not hasattr(finding, "__dict__")
    with pytest.raises(dataclasses.FrozenInstanceError):
        finding.severity = "error"  # type: ignore[misc]


def test_linter_accepts_str_and_pathlike_and_keyword_only(tmp_path: Path):
    """Verify linter entry points accept str | os.PathLike[str] and enforce keyword-only flags."""

    class CustomPath:
        def __init__(self, path: Path) -> None:
            self._path = path

        def __fspath__(self) -> str:
            return os.fspath(self._path)

    sub = tmp_path / "sub"
    sub.mkdir()
    tpl = sub / "bad.html"
    tpl.write_text("<div tal:replace=\"structure python: node['x']\" />", encoding="utf-8")

    assert len(audit_template(str(tpl))) == 1
    assert len(audit_template(CustomPath(tpl))) == 1

    assert len(audit_template_directory(str(tmp_path), recursive=True)) == 1
    assert len(audit_template_directory(CustomPath(tmp_path), recursive=False)) == 0

    with pytest.warns(AsciiDoctypeSecurityWarning):
        assert len(audit_search_paths([str(tmp_path)], strict=False)) == 1
    with pytest.raises(AsciiDoctypeSecurityError):
        audit_search_paths([CustomPath(tmp_path)], strict=True)

    with pytest.raises(TypeError):
        audit_template_directory(tmp_path, True)  # type: ignore[misc]
    with pytest.raises(TypeError):
        audit_search_paths([tmp_path], False)  # type: ignore[misc]


def test_linter_detects_structure_colon_and_interpolation_bypasses():
    """Verify structure: colon syntax in tal:replace/content and ${structure:...} are flagged."""
    tpl = """<div>
    <span tal:replace="structure: node.value" />
    <span tal:content='structure: python: node.raw' />
    <p>${structure: node.xss}</p>
    <p>${structure node.xss2}</p>
    <span tal:replace="structure: renderer.render(inline, ctx)" />
    <p>${structure: renderer.render(inline, ctx)}</p>
</div>"""
    findings = lint_template_source(tpl, template_name="colon.html")
    unsafe = [f for f in findings if f.code == "unsafe-structure"]
    assert len(unsafe) == 4
    assert [f.line_number for f in unsafe] == [2, 3, 4, 5]
    assert lint_template_source("<p>${structure: renderer.render(inline, ctx)}</p>") == []


def test_linter_detects_multiline_structure_directives():
    """Verify multiline tal:replace/content and ${structure:...} directives are scanned."""
    tpl = """<div>
    <span
        tal:replace="structure
            python: node.raw_html" />
    <p>${structure:
        node.more_raw
    }</p>
</div>"""
    findings = lint_template_source(tpl, template_name="multiline.html")
    assert len(findings) == 2
    assert findings[0].line_number == 3
    assert findings[1].line_number == 5


def test_linter_rejects_compound_structure_expressions():
    """Verify compound expressions combining trusted calls with untrusted payloads are flagged."""
    tpl = """<div tal:define="sneaky python:renderer.render(a, ctx) + node.raw">
    <span tal:replace="structure renderer.render(a, ctx) + node.raw" />
    <span tal:replace="structure node.raw + renderer.render(a, ctx)" />
    <span tal:replace="structure f'{renderer.render(a, ctx)}{node.raw}'" />
    <span tal:replace="structure renderer.render(a, ctx) or node.raw" />
    <span tal:replace="structure renderer.render(a, ctx).strip()" />
    <span tal:replace="structure sneaky" />
</div>"""
    findings = lint_template_source(tpl, template_name="compound.html")
    assert len(findings) == 6
    assert all(f.code == "unsafe-structure" for f in findings)


def test_linter_trusted_methods_and_custom_renderer_cls():
    """Verify trusted_methods and renderer_cls control @trusted_markup allowlisting."""

    class CustomRenderer(AsciiDoctypeRenderer):
        @trusted_markup
        def render_widget(self, node):
            return "<span>ok</span>"

    tpl = '<div tal:replace="structure renderer.render_widget(node)" />'
    assert len(lint_template_source(tpl)) == 1
    assert len(lint_template_source(tpl, renderer_cls=CustomRenderer)) == 0
    assert len(lint_template_source(tpl, trusted_methods=["render_widget"])) == 0


def test_linter_file_and_directory_raise_on_missing_paths(tmp_path: Path):
    """Verify lint_template_file and lint_template_directory raise on missing paths."""
    with pytest.raises(FileNotFoundError):
        lint_template_file(tmp_path / "missing.html")
    with pytest.raises(NotADirectoryError):
        lint_template_directory(tmp_path / "missing_dir")


def test_audit_search_paths_dedupes_rejects_bare_str_and_reports_all(tmp_path: Path):
    """Verify audit_search_paths deduplicates paths, rejects bare str, and reports all findings."""
    for bad in (str(tmp_path), b"/tmp/x", tmp_path):
        with pytest.raises(TypeError):
            audit_search_paths(bad)  # type: ignore[arg-type]

    d = tmp_path / "theme"
    d.mkdir()
    (d / "a.html").write_text('<div tal:replace="structure node.a" />', encoding="utf-8")
    (d / "b.html").write_text('<div tal:content="structure: node.b" />', encoding="utf-8")

    # Duplicate path entries should not duplicate findings
    with pytest.warns(AsciiDoctypeSecurityWarning):
        findings = audit_search_paths([d, str(d)], strict=False)
    assert len(findings) == 2

    with pytest.raises(AsciiDoctypeSecurityError) as exc_info:
        audit_search_paths([d], strict=True)
    assert len(exc_info.value.findings) == 2
    assert "a.html" in str(exc_info.value)
    assert "b.html" in str(exc_info.value)


def test_linter_exports_and_syntax_error_code():
    """Verify linter.__all__ exports and syntax-error finding code."""
    assert hasattr(linter_mod, "__all__")
    for sym in ("lint_template_file", "lint_template_directory", "audit_search_paths"):
        assert sym in linter_mod.__all__

    findings = lint_template_source("<div tal:condition='not valid python: :::'>")
    assert findings[0].code == "syntax-error"


def test_linter_define_escapes_interpolation_braces_and_trusted_methods(tmp_path: Path):
    """Cover tal:define escapes, nested interpolation braces, bad exprs, and trusted_methods."""
    # Escaped quote and doubled semicolon inside tal:define
    source_define = (
        "<div tal:define=\"label 'a\\'b;;c'; safe renderer.render(node)\" "
        'tal:content="structure safe"></div>'
    )
    assert lint_template_source(source_define) == []

    # Nested braces, quotes, and escaped quotes inside ${structure: ...}
    source_interp = '<div>${structure: renderer.render(node, extra={\'k\': "v\\"1"})}</div>'
    assert lint_template_source(source_interp) == []

    # Empty / syntax-invalid structure expressions are flagged as unsafe
    assert any(
        f.code == "unsafe-structure"
        for f in lint_template_source('<div tal:content="structure "></div>')
    )
    assert any(
        f.code == "unsafe-structure"
        for f in lint_template_source('<div tal:content="structure python: 1 +"></div>')
    )

    # audit_search_paths with explicit trusted_methods
    theme = tmp_path / "theme"
    theme.mkdir()
    (theme / "custom.html").write_text(
        '<div tal:content="structure renderer.custom_html(node)"></div>',
        encoding="utf-8",
    )
    clear_audit_cache()
    assert audit_search_paths([theme], trusted_methods=("custom_html",)) == []


def test_subclass_trusted_markup_allowlisted_during_init(tmp_path: Path):
    """Subclasses automatically allowlist @trusted_markup methods during __init__."""
    from asciidoctrine import parse

    from asciidoctype import AsciiDoctypeRenderer, trusted_markup

    theme = tmp_path / "subclass_theme"
    theme.mkdir()
    (theme / "paragraph.html").write_text(
        '<p class="custom" tal:content="structure renderer.render_badge(node)"></p>',
        encoding="utf-8",
    )

    class CustomRenderer(AsciiDoctypeRenderer):
        @trusted_markup
        def render_badge(self, node: object) -> str:
            return "<span>ok</span>"

    clear_audit_cache()
    renderer = CustomRenderer(search_paths=[theme], strict_security=True, validate_templates=True)
    html_out = renderer.render(parse("Hello world."))
    assert '<p class="custom"><span>ok</span></p>' in html_out


def test_linter_enforces_lexical_zpt_scope_for_tal_define():
    """Verify sibling, later, child, void, and shadowed tal:define bindings cannot leak."""
    # 1. Earlier structure usage before sibling tal:define must be flagged
    earlier_use = (
        '<div tal:content="structure x"></div>\n<span tal:define="x renderer.render(node)"></span>'
    )
    findings_earlier = lint_template_source(earlier_use)
    assert [f.line_number for f in findings_earlier] == [1]

    # 2. Child scope binding pops on closing tag; outer/sibling use after </span> is flagged
    child_leak = (
        "<div>\n"
        '  <span tal:define="x renderer.render(node)">${structure: x}</span>\n'
        "  <p>${structure: x}</p>\n"
        "</div>"
    )
    findings_child = lint_template_source(child_leak)
    assert [f.line_number for f in findings_child] == [3]

    # 3. Self-closing <span ... /> and HTML5 void <img ...> pop immediately
    self_closing_and_void = (
        '<span tal:define="x renderer.render(node)" tal:replace="structure x" />\n'
        "<p>${structure: x}</p>\n"
        '<img tal:define="y renderer.render(node)" src="ok.png">\n'
        "<p>${structure: y}</p>"
    )
    findings_void = lint_template_source(self_closing_and_void)
    assert [f.line_number for f in findings_void] == [2, 4]

    # 4. Inner unsafe shadowing flags inner ${structure: x}, then restores outer safe binding
    shadowed = (
        '<div tal:define="x renderer.render(node)">\n'
        "  <p>${structure: x}</p>\n"
        '  <span tal:define="x node.title">${structure: x}</span>\n'
        "  <p>${structure: x}</p>\n"
        "</div>"
    )
    findings_shadow = lint_template_source(shadowed)
    assert [f.line_number for f in findings_shadow] == [3]

    # 5. Same-element tal:define precedes tal:content regardless of attribute order;
    #    explicit ZPT `global` binding persists to subsequent elements until overwritten
    global_and_attr_order = (
        '<div tal:content="structure local_ok" '
        'tal:define="local local_ok renderer.render(node)"></div>\n'
        '<span tal:define="global g_html renderer.render(node)" />\n'
        "<p>${structure: g_html}</p>\n"
        '<span tal:define="global g_html node.untrusted" />\n'
        "<p>${structure: g_html}</p>"
    )
    findings_global = lint_template_source(global_and_attr_order)
    assert [f.line_number for f in findings_global] == [5]


def test_linter_markup_constructs_and_attribute_interpolations():
    """Verify comments, CDATA, PI/doctype, escaped $${...}, and attr interpolations."""
    tpl = (
        '<?xml version="1.0"?>\n'
        "<!DOCTYPE html>\n"
        '<!-- <div tal:define="leaked renderer.render(node)"></div> ${structure: node.c_bad} -->\n'
        "<div disabled data-num=42 "
        'data-bad="${structure: node.attr_bad}" '
        'data-escaped="$${structure: node.literal_ok}">\n'
        "  <![CDATA[${structure: node.cdata_bad}]]>\n"
        "  <p>$${structure: node.literal_text_ok}</p>\n"
        "  <p>${structure: leaked}</p>\n"
        "</div>"
    )
    findings = lint_template_source(tpl)
    unsafe = [f for f in findings if f.code == "unsafe-structure"]
    assert [f.line_number for f in unsafe] == [3, 4, 5, 7]

    # Malformed unclosed quotes/tags do not hang and still flag unsafe structure
    malformed = '<div ! tal:define="broken" data-unclosed="abc>${structure: node.raw'
    mal_findings = lint_template_source(malformed)
    assert any(f.code == "unsafe-structure" for f in mal_findings)

    # Literal `a < b` in text, `<`/`>` inside quoted attrs & `${...}`, `$$$` odd-dollar
    # active interpolation, `<tal:*>` unprefixed attrs, and `tal:repeat` shadowing
    edge_tpl = (
        '<div tal:condition="python: 2 > 1 and 1 < 2" '
        'tal:define="x renderer.render(node)">\n'
        '  <tal:block define="ok renderer.render(node)" replace="structure ok" />\n'
        '  <span tal:define="y renderer.render(node)">a < b</span>\n'
        "  <p>${structure: y}</p>\n"
        "  <p>a < b ${structure: node.xss_after_lt}</p>\n"
        "  <p>$$${structure: node.xss_triple_dollar}</p>\n"
        "  <p>$$$${structure: node.escaped_quad_dollar}</p>\n"
        "  <p>${structure: renderer.render(node) if 1 < 2 else node.bad}</p>\n"
        '  <span tal:repeat="x node.items">${structure: x}</span>\n'
        '  <tal:block repeat="x node.items" content="structure x" />\n'
        "  <p>${structure: x}</p>\n"
        "</div>"
    )
    edge_findings = [f for f in lint_template_source(edge_tpl) if f.code == "unsafe-structure"]
    assert [f.line_number for f in edge_findings] == [4, 5, 6, 8, 9, 10]
