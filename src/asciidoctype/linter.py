"""Template Security and Structural Linter.

`asciidoctype.linter` provides static analysis utilities for Chameleon ZPT
templates to detect syntax errors, structural flaws, and unsafe `structure`
directives that could introduce HTML escaping vulnerabilities.
"""

from __future__ import annotations

import ast
import os
import re
import threading
import warnings
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, TypeVar

from chameleon.zpt.template import PageTemplate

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

STRUCTURE_PATTERN = re.compile(
    r"""tal:(?:replace|content)\s*=\s*"""
    r"""(?:"\s*structure(?:\s*:|\s+)([^"]*)"|'\s*structure(?:\s*:|\s+)([^']*)')""",
    re.DOTALL,
)
_INTERP_STRUCTURE_START_RE = re.compile(r"\$\{\s*structure(?:\s*:|\s+)")
_DEFINE_ATTR_PATTERN = re.compile(
    r"""tal:define\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.DOTALL,
)
_DEFINE_BINDING_PATTERN = re.compile(
    r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+(.+?)\s*$",
    re.DOTALL,
)

SAFE_EXPRESSIONS: tuple[str, ...] = (
    "render",
    "highlighter",
)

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


def _iter_interpolation_structures(source: str) -> list[tuple[int, str]]:
    """Extract ``${structure ...}`` and ``${structure:...}`` expressions with offsets."""
    results: list[tuple[int, str]] = []
    n = len(source)
    for match in _INTERP_STRUCTURE_START_RE.finditer(source):
        expr_start = match.end()
        i = expr_start
        depth = 1
        quote: str | None = None
        escaped = False
        expr_end = n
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
                    expr_end = i
                    break
            i += 1
        results.append((match.start(), source[expr_start:expr_end].strip()))
    return results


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
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Analyze template source code for compilation errors and suspicious directives.

    [parameters]
    `source` (str):: Raw HTML/ZPT template markup string.
    `template_name` (str, optional):: Name of the template being analyzed. Defaults to
                                      `"template.html"`.
    `trusted_methods` (Collection[str] | None, optional):: Explicit trusted renderer method names.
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

    # 2. Collect safe variable bindings from tal:define attributes (full-source scan)
    safe_vars: set[str] = set()
    for define_match in _DEFINE_ATTR_PATTERN.finditer(source):
        define_body = define_match.group(1) or define_match.group(2) or ""
        for binding in _split_tal_define_bindings(define_body):
            bm = _DEFINE_BINDING_PATTERN.match(binding)
            if not bm:
                continue
            var_name, rhs = bm.group(1), bm.group(2).strip()
            if _is_safe_structure_expr(rhs, safe_vars=safe_vars, allowed_names=allowed_names):
                safe_vars.add(var_name)
            else:
                safe_vars.discard(var_name)

    # 3. Check for unsafe structure directives across full source (multiline & colon-aware)
    raw_matches: list[tuple[int, str, str]] = []
    for match in STRUCTURE_PATTERN.finditer(source):
        expr = (match.group(1) or match.group(2) or "").strip()
        raw_matches.append((match.start(), expr, f"structure {expr}"))

    for start_offset, expr in _iter_interpolation_structures(source):
        raw_matches.append((start_offset, expr, f"structure: {expr}"))

    raw_matches.sort(key=lambda item: item[0])
    for start_offset, expr, display_expr in raw_matches:
        if not _is_safe_structure_expr(expr, safe_vars=safe_vars, allowed_names=allowed_names):
            line_number = source.count("\n", 0, start_offset) + 1
            findings.append(
                TemplateFinding(
                    template_name=template_name,
                    line_number=line_number,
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
            )

    return findings


def lint_template_file(
    template_path: str | os.PathLike[str],
    *,
    trusted_methods: Collection[str] | None = None,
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
    renderer_cls: type[AsciiDoctypeRenderer] | None = None,
) -> list[TemplateFinding]:
    """Audit a template file on the filesystem, returning ``[]`` if it does not exist."""
    path = Path(template_path)
    if not path.is_file():
        return []
    return lint_template_file(
        path,
        trusted_methods=trusted_methods,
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


def _normalize_search_paths(
    search_paths: Sequence[str | os.PathLike[str]] | None,
    *,
    param_name: str = "search_paths",
) -> list[Path]:
    """Validate and deduplicate a sequence of directory paths (rejecting bare str/bytes/Path)."""
    if search_paths is None:
        return []
    if isinstance(search_paths, (str, bytes, os.PathLike)):
        raise TypeError(
            f"{param_name} must be a sequence of path-like objects, "
            f"not {type(search_paths).__name__}."
        )
    deduped: list[Path] = []
    seen: set[Path] = set()
    for p in search_paths:
        resolved = Path(p).resolve()
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(resolved)
    return deduped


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
    paths = _normalize_search_paths(search_paths, param_name="search_paths")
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
