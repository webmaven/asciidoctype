"""Template Security and Structural Linter.

`asciidoctype.linter` provides static analysis utilities for Chameleon ZPT
templates to detect syntax errors, structural flaws, and unsafe `structure`
directives that could introduce HTML escaping vulnerabilities.
"""

from __future__ import annotations

import ast
import html
import os
import re
import threading
import warnings
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, TypeVar

from chameleon.zpt.template import PageTemplate

from ._paths import normalize_search_paths
from .exceptions import AsciiDoctypeSecurityError, AsciiDoctypeSecurityWarning

if TYPE_CHECKING:
    from .renderer import AsciiDoctypeRenderer

__all__ = [
    "TemplateFinding",
    "audit_search_paths",
    "audit_template",
    "audit_template_directory",
    "clear_audit_cache",
    "lint_template_directory",
    "lint_template_file",
    "lint_template_source",
    "trusted_markup",
]

_INTERP_STRUCTURE_START_RE = re.compile(r"\$\{\s*structure(?:\s*:|\s+)")
_STRUCTURE_VALUE_RE = re.compile(r"^\s*structure(?:\s*:|\s+)(.*)$", re.DOTALL)
_DEFINE_BINDING_PATTERN = re.compile(
    r"^\s*(?:(local|global)\s+)?([a-zA-Z_][a-zA-Z0-9_]*)\s+(.+?)\s*$",
    re.DOTALL,
)
_REPEAT_BINDING_PATTERN = re.compile(
    r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+.+\s*$",
    re.DOTALL,
)
_OPEN_TAG_START_RE = re.compile(r"<([a-zA-Z_][a-zA-Z0-9_:.-]*)")
_CLOSE_TAG_RE = re.compile(r"</([a-zA-Z_][a-zA-Z0-9_:.-]*)\s*>")
_ATTR_NAME_RE = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:.-]*")
_VOID_HTML_TAGS: frozenset[str] = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

SAFE_EXPRESSIONS: tuple[str, ...] = ("render",)

_F = TypeVar("_F", bound=Callable[..., object])


def trusted_markup(fn: _F) -> _F:
    """Mark a renderer method as emitting trusted, pre-escaped HTML/MathML markup."""
    fn._trusted_markup = True  # type: ignore[attr-defined]
    return fn


def _resolve_trusted_methods(
    trusted_methods: Collection[str] | None = None,
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> tuple[str, ...]:
    """Return the deduplicated tuple of trusted `renderer.<method>(...)` names."""
    names: list[str] = list(SAFE_EXPRESSIONS)
    if trusted_methods is not None:
        for method_name in trusted_methods:
            if method_name not in names:
                names.append(method_name)
    if renderer_cls is None and trusted_methods is None:
        from .renderer import AsciiDoctypeRenderer

        renderer_cls = AsciiDoctypeRenderer
    if renderer_cls is not None:
        for base in renderer_cls.__mro__:
            for attr_name, attr_val in vars(base).items():
                if getattr(attr_val, "_trusted_markup", False) and attr_name not in names:
                    names.append(attr_name)
    return tuple(names)


def _split_tal_define_bindings(define_expr: str) -> list[str]:
    """Split a ``tal:define`` attribute value on unescaped, unquoted semicolons."""
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    escaped = False
    i = 0
    n = len(define_expr)
    while i < n:
        ch = define_expr[i]
        if escaped:
            buf.append(ch)
            escaped = False
            i += 1
            continue
        if quote is not None:
            buf.append(ch)
            if ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            if i + 1 < n and define_expr[i + 1] == ";":
                buf.append(";")
                i += 2
                continue
            parts.append("".join(buf))
            buf.clear()
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf:
        parts.append("".join(buf))
    return parts


def _scan_balanced_interp(source: str, start: int) -> tuple[int, bool]:
    """Scan a ``${...}`` expression starting at *start*, returning ``(end_pos, closed)``."""
    i = start + 2
    n = len(source)
    depth = 1
    quote: str | None = None
    escaped = False
    while i < n:
        ch = source[i]
        if escaped:
            escaped = False
            i += 1
            continue
        if quote is not None:
            if ch == "\\":
                escaped = True
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i + 1, True
        i += 1
    return n, False


def _is_escaped_dollar(source: str, dollar_brace_pos: int) -> bool:
    """Return True iff ``${`` at *dollar_brace_pos* is preceded by an odd run of ``$``."""
    k = dollar_brace_pos
    while k > 0 and source[k - 1] == "$":
        k -= 1
    return ((dollar_brace_pos - k) % 2) == 1


def _iter_interpolation_structures(source: str) -> list[tuple[int, str]]:
    """Extract ``${structure ...}`` and ``${structure:...}`` expressions with offsets."""
    results: list[tuple[int, str]] = []
    i = 0
    n = len(source)
    while i < n:
        idx = source.find("${", i)
        if idx == -1:
            break
        if _is_escaped_dollar(source, idx):
            i = idx + 2
            continue
        end_pos, closed = _scan_balanced_interp(source, idx)
        m_struct = _INTERP_STRUCTURE_START_RE.match(source, idx)
        if m_struct:
            expr_end = end_pos - 1 if closed else end_pos
            results.append((idx, source[m_struct.end() : expr_end].strip()))
        i = end_pos
    return results


def _parse_tag_attributes(
    attr_slice: str,
    base_offset: int,
) -> tuple[list[tuple[str, str, int, int]], bool]:
    """Parse tag attributes into ``(name_lower, raw_val, attr_pos, val_pos)`` tuples."""
    attrs: list[tuple[str, str, int, int]] = []
    k = 0
    m = len(attr_slice)
    saw_trailing_slash = False
    while k < m:
        while k < m and attr_slice[k].isspace():
            k += 1
        if k >= m:
            break
        if attr_slice[k] == "/":
            saw_trailing_slash = True
            k += 1
            continue
        saw_trailing_slash = False
        m_attr = _ATTR_NAME_RE.match(attr_slice, k)
        if not m_attr:
            k += 1
            continue
        attr_start = base_offset + k
        attr_name = m_attr.group(0).lower()
        k = m_attr.end()
        ws = k
        while ws < m and attr_slice[ws].isspace():
            ws += 1
        if ws < m and attr_slice[ws] == "=":
            k = ws + 1
            while k < m and attr_slice[k].isspace():
                k += 1
            if k < m and attr_slice[k] in ('"', "'"):
                q = attr_slice[k]
                k += 1
                val_start = base_offset + k
                q_end = attr_slice.find(q, k)
                if q_end == -1:
                    raw_val = attr_slice[k:]
                    k = m
                else:
                    raw_val = attr_slice[k:q_end]
                    k = q_end + 1
                attrs.append((attr_name, raw_val, attr_start, val_start))
            else:
                val_rel = k
                val_start = base_offset + k
                while k < m and not attr_slice[k].isspace():
                    k += 1
                attrs.append((attr_name, attr_slice[val_rel:k], attr_start, val_start))
        else:
            attrs.append((attr_name, "", attr_start, base_offset + k))
    return attrs, saw_trailing_slash


def _current_safe_vars(
    scope_stack: list[tuple[str, dict[str, bool]]],
    global_safe: dict[str, bool],
) -> set[str]:
    """Resolve currently safe ZPT variable names from global and lexical tag scopes."""
    effective = dict(global_safe)
    for _, frame in scope_stack:
        effective.update(frame)
    return {name for name, is_safe in effective.items() if is_safe}


def _make_unsafe_structure_finding(
    source: str,
    template_name: str,
    offset: int,
    expr: str,
    display_expr: str,
) -> TemplateFinding:
    return TemplateFinding(
        template_name=template_name,
        line_number=source.count("\n", 0, offset) + 1,
        expression=display_expr,
        severity="warning",
        message=(
            "Suspicious 'structure' directive on unvetted expression "
            f"'{expr}'. 'structure' disables HTML escaping and should "
            "only be used for 'renderer.render(...)' or validated "
            "markup generators."
        ),
        code="unsafe-structure",
    )


def _is_safe_structure_expr(
    expr: str,
    safe_vars: set[str] | None = None,
    allowed_names: tuple[str, ...] = SAFE_EXPRESSIONS,
) -> bool:
    """Return True iff the entire expression is a trusted call or safe variable binding."""
    normalized = re.sub(r"^python:\s*", "", expr.strip())
    if not normalized:
        return False
    try:
        parsed = ast.parse(normalized, mode="eval")
    except SyntaxError:
        return False

    body = parsed.body
    if isinstance(body, ast.Name):
        return bool(safe_vars and body.id in safe_vars)
    if isinstance(body, ast.Call):
        func = body.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "renderer"
            and func.attr in allowed_names
        ):
            return True
    return False


_AuditFingerprint = tuple[tuple[str, int, int], ...]
_AUDIT_CACHE_LOCK = threading.Lock()
_audit_cache: dict[
    tuple[str, ...],
    tuple[_AuditFingerprint, tuple[str, ...], list[TemplateFinding]],
] = {}


def clear_audit_cache() -> None:
    """Clear the in-memory template audit cache."""
    with _AUDIT_CACHE_LOCK:
        _audit_cache.clear()


@dataclass(frozen=True, slots=True)
class TemplateFinding:
    """Represents a diagnostic finding discovered during template static analysis.

    [attributes]
    `template_name` (str):: Filename or identifier of the audited template.
    `line_number` (int):: Line number where the pattern was detected.
    `expression` (str):: The extracted expression argument.
    `severity` (Literal["warning", "error"]):: Severity classification (`"warning"`, `"error"`).
    `message` (str):: Human-readable explanation and remediation guidance.
    `code` (str):: Stable diagnostic code (e.g. `"unsafe-structure"`, `"syntax-error"`).
    """

    template_name: str
    line_number: int
    expression: str
    severity: Literal["warning", "error"]
    message: str
    code: str = "unsafe-structure"


def lint_template_source(
    source: str,
    template_name: str = "template.html",
    *,
    trusted_methods: Collection[str] | None = None,
    trusted_vars: Collection[str] | None = None,
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Analyze template source code for compilation errors and suspicious directives.

    [parameters]
    `source` (str):: Raw HTML/ZPT template markup string.
    `template_name` (str, optional):: Name of the template being analyzed. Defaults to
                                      `"template.html"`.
    `trusted_methods` (Collection[str] | None, optional):: Explicit trusted renderer method names.
    `trusted_vars` (Collection[str] | None, optional):: Pre-escaped top-level template variables
                                                        permitted in `structure` directives.
    `renderer_cls` (type[AsciiDoctypeRenderer] | None, optional):: Renderer class inspected for
                                                                   `@trusted_markup` methods.

    [returns]
    `list[TemplateFinding]`:: Ordered list of detected diagnostics.
    """
    findings: list[TemplateFinding] = []
    allowed_names = _resolve_trusted_methods(
        trusted_methods=trusted_methods,
        renderer_cls=renderer_cls,
    )

    # 1. Verify Chameleon syntax compilation
    try:
        PageTemplate(source)
    except Exception as err:
        findings.append(
            TemplateFinding(
                template_name=template_name,
                line_number=1,
                expression="",
                severity="error",
                message=f"Chameleon template compilation error: {err!s}",
                code="syntax-error",
            )
        )

    # 2. Walk lexical HTML/XML/ZPT element scopes and validate structure directives
    global_safe: dict[str, bool] = {var: True for var in (trusted_vars or ())}
    scope_stack: list[tuple[str, dict[str, bool]]] = []
    i = 0
    n = len(source)

    while i < n:
        if source.startswith(("<!--", "<![CDATA["), i):
            is_comment = source.startswith("<!--", i)
            end_tok = "-->" if is_comment else "]]>"
            end_pos = source.find(end_tok, i + (4 if is_comment else 9))
            chunk_end = n if end_pos == -1 else end_pos + 3
            cur_safe = _current_safe_vars(scope_stack, global_safe)
            for rel_off, expr in _iter_interpolation_structures(source[i:chunk_end]):
                if not _is_safe_structure_expr(
                    expr, safe_vars=cur_safe, allowed_names=allowed_names
                ):
                    findings.append(
                        _make_unsafe_structure_finding(
                            source, template_name, i + rel_off, expr, f"structure: {expr}"
                        )
                    )
            i = chunk_end
            continue

        if source.startswith(("<?", "<!"), i):
            end_tok = "?>" if source.startswith("<?", i) else ">"
            end_pos = source.find(end_tok, i + 2)
            i = n if end_pos == -1 else end_pos + len(end_tok)
            continue

        if source.startswith("</", i):
            m_close = _CLOSE_TAG_RE.match(source, i)
            if m_close:
                close_tag = m_close.group(1).lower()
                for idx in range(len(scope_stack) - 1, -1, -1):
                    if scope_stack[idx][0] == close_tag:
                        del scope_stack[idx:]
                        break
                i = m_close.end()
                continue

        if source[i] == "<":
            m_open = _OPEN_TAG_START_RE.match(source, i)
            if m_open:
                tag_lower = m_open.group(1).lower()
                is_tal_ns = tag_lower.startswith("tal:")
                j = m_open.end()
                quote: str | None = None
                while j < n:
                    ch = source[j]
                    if quote is not None:
                        if ch == quote:
                            quote = None
                    elif ch in ('"', "'"):
                        quote = ch
                    elif ch == ">":
                        break
                    j += 1
                tag_end = j + 1 if j < n else n
                attrs, has_trailing_slash = _parse_tag_attributes(
                    source[m_open.end() : j], m_open.end()
                )

                frame: dict[str, bool] = {}
                scope_stack.append((tag_lower, frame))

                # ZPT evaluates tal:define first on the element (left-to-right)
                for attr_name, raw_val, _, _ in attrs:
                    if attr_name == "tal:define" or (is_tal_ns and attr_name == "define"):
                        for binding in _split_tal_define_bindings(html.unescape(raw_val)):
                            bm = _DEFINE_BINDING_PATTERN.match(binding)
                            if not bm:
                                continue
                            scope_kw, var_name, rhs = (
                                bm.group(1),
                                bm.group(2),
                                bm.group(3).strip(),
                            )
                            is_safe = _is_safe_structure_expr(
                                rhs,
                                safe_vars=_current_safe_vars(scope_stack, global_safe),
                                allowed_names=allowed_names,
                            )
                            if scope_kw == "global":
                                global_safe[var_name] = is_safe
                            else:
                                frame[var_name] = is_safe

                # ZPT evaluates tal:repeat after tal:define, binding untrusted loop items
                for attr_name, raw_val, _, _ in attrs:
                    if attr_name == "tal:repeat" or (is_tal_ns and attr_name == "repeat"):
                        rm = _REPEAT_BINDING_PATTERN.match(html.unescape(raw_val))
                        if rm:
                            frame[rm.group(1)] = False

                cur_safe = _current_safe_vars(scope_stack, global_safe)
                for attr_name, raw_val, attr_pos, val_pos in attrs:
                    is_replace_or_content = attr_name in ("tal:replace", "tal:content") or (
                        is_tal_ns and attr_name in ("replace", "content")
                    )
                    if is_replace_or_content:
                        m_struct = _STRUCTURE_VALUE_RE.match(raw_val)
                        if m_struct is not None:
                            expr = m_struct.group(1).strip()
                            if not _is_safe_structure_expr(
                                html.unescape(expr),
                                safe_vars=cur_safe,
                                allowed_names=allowed_names,
                            ):
                                findings.append(
                                    _make_unsafe_structure_finding(
                                        source,
                                        template_name,
                                        attr_pos,
                                        expr,
                                        f"structure {expr}",
                                    )
                                )
                            continue
                    for rel_off, expr in _iter_interpolation_structures(raw_val):
                        if not _is_safe_structure_expr(
                            html.unescape(expr),
                            safe_vars=cur_safe,
                            allowed_names=allowed_names,
                        ):
                            findings.append(
                                _make_unsafe_structure_finding(
                                    source,
                                    template_name,
                                    val_pos + rel_off,
                                    expr,
                                    f"structure: {expr}",
                                )
                            )

                if has_trailing_slash or tag_lower in _VOID_HTML_TAGS:
                    scope_stack.pop()
                i = tag_end
                continue

        if source.startswith("${", i) and not _is_escaped_dollar(source, i):
            interp_end, closed = _scan_balanced_interp(source, i)
            m_interp = _INTERP_STRUCTURE_START_RE.match(source, i)
            if m_interp:
                expr_end = interp_end - 1 if closed else interp_end
                expr = source[m_interp.end() : expr_end].strip()
                cur_safe = _current_safe_vars(scope_stack, global_safe)
                if not _is_safe_structure_expr(
                    expr, safe_vars=cur_safe, allowed_names=allowed_names
                ):
                    findings.append(
                        _make_unsafe_structure_finding(
                            source, template_name, i, expr, f"structure: {expr}"
                        )
                    )
            i = interp_end
            continue

        i += 1

    return findings


def lint_template_file(
    template_path: str | os.PathLike[str],
    *,
    trusted_methods: Collection[str] | None = None,
    trusted_vars: Collection[str] | None = None,
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Lint a template file on the filesystem, raising ``FileNotFoundError`` if missing."""
    path = Path(template_path)
    if not path.is_file():
        raise FileNotFoundError(f"Template file not found: {path}")
    source = path.read_text(encoding="utf-8")
    return lint_template_source(
        source,
        template_name=path.name,
        trusted_methods=trusted_methods,
        trusted_vars=trusted_vars,
        renderer_cls=renderer_cls,
    )


def lint_template_directory(
    directory: str | os.PathLike[str],
    *,
    recursive: bool = True,
    trusted_methods: Collection[str] | None = None,
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Lint all ``.html`` templates in *directory*, raising ``NotADirectoryError`` if missing."""
    dir_path = Path(directory)
    if not dir_path.is_dir():
        raise NotADirectoryError(f"Template directory not found: {dir_path}")

    findings: list[TemplateFinding] = []
    pattern = "**/*.html" if recursive else "*.html"
    for template_file in sorted(dir_path.glob(pattern)):
        if template_file.is_file():
            findings.extend(
                lint_template_file(
                    template_file,
                    trusted_methods=trusted_methods,
                    renderer_cls=renderer_cls,
                )
            )
    return findings


def audit_template(
    template_path: str | os.PathLike[str],
    *,
    trusted_methods: Collection[str] | None = None,
    trusted_vars: Collection[str] | None = None,
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Audit a template file on the filesystem, returning ``[]`` if it does not exist."""
    path = Path(template_path)
    if not path.is_file():
        return []
    return lint_template_file(
        path,
        trusted_methods=trusted_methods,
        trusted_vars=trusted_vars,
        renderer_cls=renderer_cls,
    )


def audit_template_directory(
    directory: str | os.PathLike[str],
    *,
    recursive: bool = True,
    trusted_methods: Collection[str] | None = None,
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Audit all ``.html`` templates in *directory*, returning ``[]`` if missing."""
    dir_path = Path(directory)
    if not dir_path.is_dir():
        return []
    return lint_template_directory(
        dir_path,
        recursive=recursive,
        trusted_methods=trusted_methods,
        renderer_cls=renderer_cls,
    )


def audit_search_paths(
    search_paths: Sequence[str | os.PathLike[str]],
    *,
    strict: bool = False,
    trusted_methods: Collection[str] | None = None,
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Audit a list of template search paths, emitting warnings or raising security errors.

    [parameters]
    `search_paths` (Sequence[str | os.PathLike[str]]):: Directories to audit.
    `strict` (bool, optional):: If `True`, raises `AsciiDoctypeSecurityError` on findings.
                                Defaults to `False`.
    `trusted_methods` (Collection[str] | None, optional):: Explicit trusted renderer method names.
    `renderer_cls` (type[AsciiDoctypeRenderer] | None, optional):: Renderer class inspected for
                                                                   `@trusted_markup` methods.

    [returns]
    `list[TemplateFinding]`:: All findings recorded across all search paths.

    [raises]
    `TypeError`:: When `search_paths` is a bare `str`, `bytes`, or `os.PathLike`.
    `AsciiDoctypeSecurityError`:: When `strict=True` and one or more findings are detected.
    """
    paths = normalize_search_paths(search_paths, param_name="search_paths")
    sorted_paths_tuple = tuple(sorted(str(p) for p in paths))
    allowed_names = _resolve_trusted_methods(
        trusted_methods=trusted_methods,
        renderer_cls=renderer_cls,
    )

    per_file_fp: dict[str, tuple[str, int, int]] = {}
    for path in paths:
        if path.is_dir():
            for template_file in sorted(path.glob("**/*.html")):
                if not template_file.is_file():
                    continue
                resolved_file = str(template_file.resolve())
                try:
                    st = template_file.stat()
                    per_file_fp[resolved_file] = (resolved_file, st.st_mtime_ns, st.st_size)
                except OSError:
                    per_file_fp[resolved_file] = (resolved_file, -1, -1)
    fingerprint: _AuditFingerprint = tuple(per_file_fp[k] for k in sorted(per_file_fp))

    cached_findings: list[TemplateFinding] | None = None
    with _AUDIT_CACHE_LOCK:
        if sorted_paths_tuple in _audit_cache:
            cached_fp, cached_methods, findings = _audit_cache[sorted_paths_tuple]
            if cached_fp == fingerprint and cached_methods == allowed_names:
                cached_findings = list(findings)

    if cached_findings is not None:
        all_findings = cached_findings
    else:
        all_findings = []
        for path in paths:
            if path.is_dir():
                if trusted_methods is None and renderer_cls is None:
                    findings = audit_template_directory(path, recursive=True)
                else:
                    findings = audit_template_directory(
                        path,
                        recursive=True,
                        trusted_methods=trusted_methods,
                        renderer_cls=renderer_cls,
                    )
                all_findings.extend(findings)
        with _AUDIT_CACHE_LOCK:
            _audit_cache[sorted_paths_tuple] = (
                fingerprint,
                allowed_names,
                list(all_findings),
            )

    if all_findings and strict:
        summary = "; ".join(
            f"'{f.template_name}:{f.line_number}' ({f.code}): {f.message}" for f in all_findings
        )
        raise AsciiDoctypeSecurityError(
            f"Security check failed ({len(all_findings)} finding(s)): {summary}",
            findings=tuple(all_findings),
        )

    for finding in all_findings:
        warnings.warn(
            f"Template security audit warning in '{finding.template_name}': {finding.message}",
            category=AsciiDoctypeSecurityWarning,
            stacklevel=3,
        )

    return list(all_findings)
