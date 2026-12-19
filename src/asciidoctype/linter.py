"""Template Security and Structural Linter.

`asciidoctype.linter` provides static analysis utilities for Chameleon ZPT
templates to detect syntax errors, structural flaws, and unsafe `structure`
directives that could introduce HTML escaping vulnerabilities.
"""

import os
import re
import threading
import warnings
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypeVar

from chameleon.zpt.template import PageTemplate

from .exceptions import AsciiDoctypeSecurityError, AsciiDoctypeSecurityWarning

STRUCTURE_PATTERN = re.compile(
    r'(?:tal:(?:replace|content))\s*=\s*(?:"\s*structure\s+([^"]+)"|\'\s*structure\s+([^\']+)\')'
)

SAFE_EXPRESSIONS = (
    "render",
    "highlighter",
)

_F = TypeVar("_F", bound=Callable[..., object])
_TRUSTED_MARKUP_NAMES: set[str] = set()
_TRUSTED_MARKUP_LOCK = threading.Lock()


def trusted_markup(fn: _F) -> _F:
    """Mark a renderer method as emitting trusted, pre-escaped HTML/MathML markup."""
    fn._trusted_markup = True  # type: ignore[attr-defined]
    with _TRUSTED_MARKUP_LOCK:
        _TRUSTED_MARKUP_NAMES.add(fn.__name__)
    return fn


DEFINE_VAR_PATTERN = re.compile(r"([a-zA-Z_][a-zA-Z0-9_]*)\s+(?:python:)?([^;\"]+)")


def _is_safe_structure_expr(expr: str, safe_vars: set[str] | None = None) -> bool:
    normalized = re.sub(r"^python:\s*", "", expr.strip())
    if safe_vars and normalized in safe_vars:
        return True
    with _TRUSTED_MARKUP_LOCK:
        allowed_names = (*SAFE_EXPRESSIONS, *_TRUSTED_MARKUP_NAMES)
    if not allowed_names:
        return False
    names_alt = "|".join(re.escape(name) for name in allowed_names)
    return bool(re.search(rf"\brenderer\.(?:{names_alt})\s*\(", normalized))


_AUDIT_CACHE_LOCK = threading.Lock()
_audit_cache: dict[tuple[str, ...], tuple[int, int, int, list["TemplateFinding"]]] = {}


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
    """

    template_name: str
    line_number: int
    expression: str
    severity: Literal["warning", "error"]
    message: str


def lint_template_source(
    source: str, template_name: str = "template.html"
) -> list[TemplateFinding]:
    """Analyze template source code for compilation errors and suspicious directives.

    [parameters]
    `source` (str):: Raw HTML/ZPT template markup string.
    `template_name` (str, optional):: Name of the template being analyzed. Defaults to
                                      `"template.html"`.

    [returns]
    `list[TemplateFinding]`:: Ordered list of detected diagnostics.
    """
    findings: list[TemplateFinding] = []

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
            )
        )

    # 2. Check for unsafe structure directives
    safe_vars: set[str] = set()
    for var_name, rhs in DEFINE_VAR_PATTERN.findall(source):
        if _is_safe_structure_expr(rhs.strip()):
            safe_vars.add(var_name)

    for line_idx, line in enumerate(source.splitlines(), start=1):
        for match in STRUCTURE_PATTERN.finditer(line):
            expr = (match.group(1) or match.group(2) or "").strip()
            if not _is_safe_structure_expr(expr, safe_vars):
                findings.append(
                    TemplateFinding(
                        template_name=template_name,
                        line_number=line_idx,
                        expression=f"structure {expr}",
                        severity="warning",
                        message=(
                            "Suspicious 'structure' directive on unvetted expression "
                            f"'{expr}'. 'structure' disables HTML escaping and should "
                            "only be used for 'renderer.render(...)' or validated "
                            "markup generators."
                        ),
                    )
                )

    return findings


def audit_template(template_path: str | os.PathLike[str]) -> list[TemplateFinding]:
    """Audit a template file on the filesystem.

    [parameters]
    `template_path` (str | os.PathLike[str]):: Path to the `.html` template file.

    [returns]
    `list[TemplateFinding]`:: Diagnostics found in the template.
    """
    path = Path(template_path)
    if not path.is_file():
        return []
    source = path.read_text(encoding="utf-8")
    return lint_template_source(source, template_name=path.name)


def audit_template_directory(
    directory: str | os.PathLike[str], *, recursive: bool = True
) -> list[TemplateFinding]:
    """Audit all `.html` templates within a given directory.

    [parameters]
    `directory` (str | os.PathLike[str]):: Directory containing template files.
    `recursive` (bool, optional):: Whether to search child subdirectories. Defaults to `True`.

    [returns]
    `list[TemplateFinding]`:: Aggregated diagnostics across all discovered templates.
    """
    findings: list[TemplateFinding] = []
    dir_path = Path(directory)
    if not dir_path.is_dir():
        return findings

    pattern = "**/*.html" if recursive else "*.html"
    for template_file in sorted(dir_path.glob(pattern)):
        findings.extend(audit_template(template_file))
    return findings


def audit_search_paths(
    search_paths: Sequence[str | os.PathLike[str]], *, strict: bool = False
) -> list[TemplateFinding]:
    """Audit a list of template search paths, emitting warnings or raising security errors.

    [parameters]
    `search_paths` (Sequence[str | os.PathLike[str]]):: Directories to audit.
    `strict` (bool, optional):: If `True`, raises `AsciiDoctypeSecurityError` on warnings.
                                Defaults to `False`.

    [returns]
    `list[TemplateFinding]`:: All findings recorded across all search paths.

    [raises]
    `AsciiDoctypeSecurityError`:: When `strict=True` and one or more findings are detected.
    """
    paths = [Path(p) for p in search_paths]
    sorted_paths_tuple = tuple(sorted(str(p.resolve()) for p in paths))

    max_mtime_ns = 0
    total_size = 0
    file_count = 0
    for path in paths:
        if path.is_dir():
            for template_file in path.glob("**/*.html"):
                file_count += 1
                try:
                    st = template_file.stat()
                    if st.st_mtime_ns > max_mtime_ns:
                        max_mtime_ns = st.st_mtime_ns
                    total_size += st.st_size
                except OSError:
                    continue

    cached_findings: list[TemplateFinding] | None = None
    with _AUDIT_CACHE_LOCK:
        if sorted_paths_tuple in _audit_cache:
            cached_mtime_ns, cached_size, cached_count, findings = _audit_cache[sorted_paths_tuple]
            if (
                cached_mtime_ns == max_mtime_ns
                and cached_size == total_size
                and cached_count == file_count
            ):
                cached_findings = list(findings)

    if cached_findings is not None:
        all_findings = cached_findings
    else:
        all_findings = []
        for path in paths:
            if path.is_dir():
                findings = audit_template_directory(path, recursive=True)
                all_findings.extend(findings)
        with _AUDIT_CACHE_LOCK:
            _audit_cache[sorted_paths_tuple] = (
                max_mtime_ns,
                total_size,
                file_count,
                list(all_findings),
            )

    for finding in all_findings:
        if strict:
            raise AsciiDoctypeSecurityError(
                f"Security check failed in '{finding.template_name}': {finding.message}"
            )
        warnings.warn(
            f"Template security audit warning in '{finding.template_name}': {finding.message}",
            category=AsciiDoctypeSecurityWarning,
            stacklevel=3,
        )

    return list(all_findings)
