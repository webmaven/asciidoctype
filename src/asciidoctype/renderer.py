"""AsciiDoctype Document Rendering Engine.

`asciidoctype.renderer` provides the primary rendering orchestrator
`AsciiDoctypeRenderer` for converting Abstract Semantic Graph (ASG) node trees
into HTML5 or XHTML representations via Chameleon ZPT templates.

*Features:*

* Support for multiple target formats (`html5`, `xhtml`).
* Layered template overrides with fallback chains.
* Polymorphic node dispatching for inline images and footnote references.
"""

import copy
import functools
import hashlib
import html
import importlib.resources
import os
import re
import threading
import warnings
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any, Literal, Protocol, TypedDict, Unpack, cast

from asciidoctrine import (
    FullParseOptions,
    extract_outline,
    parse,
    parse_cols,
    parse_file,
)
from asciidoctrine.nodes import (
    Admonition,
    AttributeEntry,
    Audio,
    Author,
    Button,
    Callout,
    CalloutListItem,
    Comment,
    DescriptionListTerm,
    ExtensionBlock,
    ExtensionInline,
    Icon,
    Image,
    IndexTerm,
    InlineImage,
    InlinePassthrough,
    InlineStem,
    Kbd,
    List,
    Listing,
    Node,
    Paragraph,
    Passthrough,
    Ref,
    Revision,
    Span,
    Stem,
    Table,
    Text,
    Title,
    Toc,
    Video,
)
from asciidoctrine.nodes import Literal as AdocLiteral
from chameleon import PageTemplate, PageTemplateLoader

from ._paths import normalize_search_paths
from .exceptions import (
    AsciiDoctypeRenderingError,
    AsciiDoctypeSecurityError,
    AsciiDoctypeSecurityWarning,
)
from .linter import (
    TemplateFinding,
    audit_search_paths,
    clear_audit_cache,
    lint_template_source,
    trusted_markup,
)

DANGEROUS_URI_SCHEMES = (
    "javascript:",
    "vbscript:",
    "data:text/html",
    "data:image/svg+xml",
    "data:application/xhtml+xml",
)

_CONTROL_WS_RE = re.compile(r"[\x00-\x20]+")
_SAFE_TEMPLATE_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")

TargetFormat = Literal["html5", "xhtml"]


def _is_dangerous_uri(uri: str) -> bool:
    """Return True if *uri* (after stripping ASCII control/whitespace) uses a dangerous scheme."""
    clean_uri = _CONTROL_WS_RE.sub("", uri).lower()
    return any(clean_uri.startswith(scheme) for scheme in DANGEROUS_URI_SCHEMES)


@dataclass(frozen=True, slots=True)
class ViewSpec:
    """Typed derived-view descriptor returned by `ViewProvider` callables.

    [attributes]
    `id` (str):: Unique identifier for the derived view tab or panel.
    `label` (str):: Human-readable display label for the derived view.
    `content` (str):: Rendered content or source payload for the derived view.
    `language` (str):: Optional syntax language identifier. Defaults to `""`.
    `content_type` (Literal["html", "text", "code"]):: Payload content classification.
                                                       Defaults to `"text"`.
    """

    id: str
    label: str
    content: str
    language: str = ""
    content_type: Literal["html", "text", "code"] = "text"


HighlighterCallable = Callable[[str, str], str | None]
ViewProvider = Callable[[Node, Mapping[str, Any]], Sequence[ViewSpec] | None]


class RenderOptions(TypedDict, total=False):
    """Keyword options forwarded to `AsciiDoctypeRenderer` by convenience wrappers."""

    target_format: TargetFormat
    embedded: bool
    search_paths: Sequence[str | os.PathLike[str]] | None
    strict_security: bool
    strict_nodes: bool
    allow_passthrough: bool
    validate_templates: bool
    max_depth: int
    highlighter: HighlighterCallable | None
    plugin_search_paths: Sequence[str | os.PathLike[str]] | None
    view_providers: Sequence[ViewProvider] | None


class RenderSourceOptions(FullParseOptions, RenderOptions, total=False):
    """Combined parse, resolve, and render options for `render_source()` and `render_file()`."""


class TocRenderOptions(TypedDict, total=False):
    """Keyword options forwarded to `AsciiDoctypeRenderer` by `render_toc()`."""

    target_format: TargetFormat
    search_paths: Sequence[str | os.PathLike[str]] | None
    strict_security: bool
    validate_templates: bool
    plugin_search_paths: Sequence[str | os.PathLike[str]] | None


_PARSE_OPTION_KEYS: frozenset[str] = frozenset(
    FullParseOptions.__required_keys__ | FullParseOptions.__optional_keys__
)
_RENDER_OPTION_KEYS: frozenset[str] = frozenset(
    RenderOptions.__required_keys__ | RenderOptions.__optional_keys__
)


__all__ = [
    "AsciiDoctypeRenderer",
    "CompiledTemplate",
    "HighlighterCallable",
    "RenderOptions",
    "RenderSourceOptions",
    "TargetFormat",
    "ViewProvider",
    "ViewSpec",
    "clear_caches",
    "compile_template",
    "get_engine_digest",
    "render",
    "render_file",
    "render_source",
]


class _TemplateMacros(Protocol):
    @property
    def names(self) -> Sequence[str]: ...

    def __getitem__(self, name: str) -> Any: ...


class CompiledTemplate(Protocol):
    """Callable compiled layout template exposing METAL ``macros``."""

    @property
    def macros(self) -> _TemplateMacros: ...

    def __call__(self, *args: Any, **kwargs: Any) -> str: ...


@functools.lru_cache(maxsize=1)
def get_engine_digest() -> str:
    """Return a cached SHA-256 hex digest over package version and packaged core templates."""
    from . import __version__

    hasher = hashlib.sha256()
    hasher.update(f"version:{__version__}\n".encode())
    root = importlib.resources.files("asciidoctype").joinpath("core_templates")
    entries: list[tuple[str, bytes]] = []

    def _walk(traversable: Traversable, prefix: str) -> None:
        for child in sorted(traversable.iterdir(), key=lambda p: p.name):
            rel = f"{prefix}/{child.name}" if prefix else child.name
            if child.is_dir():
                _walk(child, rel)
            elif child.is_file() and child.name.endswith(".html"):
                entries.append((rel, child.read_bytes()))

    _walk(root, "")
    for rel, data in sorted(entries):
        hasher.update(f"file:{rel}\n".encode())
        hasher.update(data)
        hasher.update(b"\n")
    return hasher.hexdigest()


_LOADER_CACHE: dict[tuple[str, ...], PageTemplateLoader] = {}
_TEMPLATE_FILE_CACHE: dict[Path, tuple[int, int, PageTemplate]] = {}
_TEMPLATE_FILE_AUDIT_CACHE: dict[
    tuple[Path, frozenset[str]], tuple[int, int, tuple[TemplateFinding, ...]]
] = {}
_LOADER_CACHE_LOCK = threading.Lock()


def clear_loader_cache() -> None:
    """Clear the shared compiled PageTemplateLoader and standalone template caches."""
    with _LOADER_CACHE_LOCK:
        _LOADER_CACHE.clear()
        _TEMPLATE_FILE_CACHE.clear()
        _TEMPLATE_FILE_AUDIT_CACHE.clear()


def compile_template(
    path: str | os.PathLike[str],
    *,
    audit: bool = True,
    strict_security: bool = False,
    trusted_vars: Collection[str] = (),
) -> CompiledTemplate:
    """Load, optionally audit, and cache a standalone Chameleon template file.

    Templates are cached by ``(resolved_path, st_mtime_ns, st_size)``. Security
    audit findings are cached separately per ``(resolved_path, trusted_vars)`` so
    switching ``strict_security`` or ``trusted_vars`` never bypasses checks.
    """
    resolved = Path(path).resolve()
    st = resolved.stat()
    fingerprint = (st.st_mtime_ns, st.st_size)
    source: str | None = None

    def _read_source_and_fp() -> tuple[str, tuple[int, int]]:
        with resolved.open("r", encoding="utf-8") as fh:
            fst = os.fstat(fh.fileno())
            return fh.read(), (fst.st_mtime_ns, fst.st_size)

    if audit:
        trusted_key = frozenset(trusted_vars)
        audit_cache_key = (resolved, trusted_key)
        with _LOADER_CACHE_LOCK:
            cached_audit = _TEMPLATE_FILE_AUDIT_CACHE.get(audit_cache_key)
        if cached_audit is not None and cached_audit[:2] == fingerprint:
            findings = list(cached_audit[2])
        else:
            source, fingerprint = _read_source_and_fp()
            findings = lint_template_source(
                source,
                template_name=resolved.name,
                trusted_vars=trusted_key,
            )
            with _LOADER_CACHE_LOCK:
                _TEMPLATE_FILE_AUDIT_CACHE[audit_cache_key] = (
                    fingerprint[0],
                    fingerprint[1],
                    tuple(findings),
                )
        if findings:
            if strict_security:
                summary = "; ".join(
                    f"'{f.template_name}:{f.line_number}' ({f.code}): {f.message}" for f in findings
                )
                raise AsciiDoctypeSecurityError(
                    f"Security check failed ({len(findings)} finding(s)): {summary}",
                    findings=tuple(findings),
                )
            for finding in findings:
                warnings.warn(
                    f"Template security audit warning in '{finding.template_name}': "
                    f"{finding.message}",
                    category=AsciiDoctypeSecurityWarning,
                    stacklevel=2,
                )

    with _LOADER_CACHE_LOCK:
        cached_tpl = _TEMPLATE_FILE_CACHE.get(resolved)
        if cached_tpl is not None and cached_tpl[:2] == fingerprint:
            return cached_tpl[2]

    if source is None:
        source, fingerprint = _read_source_and_fp()
    compiled = PageTemplate(source)
    with _LOADER_CACHE_LOCK:
        existing = _TEMPLATE_FILE_CACHE.get(resolved)
        if existing is not None and existing[:2] == fingerprint:
            return existing[2]
        _TEMPLATE_FILE_CACHE[resolved] = (fingerprint[0], fingerprint[1], compiled)
    return compiled


def clear_caches() -> None:
    """Clear the template loader cache, template audit cache, and engine digest cache."""
    clear_loader_cache()
    clear_audit_cache()
    get_engine_digest.cache_clear()


def _get_inlines(node: Node) -> list[Node] | None:
    if isinstance(
        node,
        (
            Author,
            DescriptionListTerm,
            ExtensionBlock,
            ExtensionInline,
            IndexTerm,
            InlinePassthrough,
            Listing,
            AdocLiteral,
            Paragraph,
            Passthrough,
            Ref,
            Revision,
            Span,
            Stem,
            Title,
        ),
    ):
        return node.inlines
    raw_inlines = vars(node).get("inlines")
    if isinstance(raw_inlines, list):
        return [item for item in raw_inlines if isinstance(item, Node)]
    return None


def _has_declared_attr(node: Node, attr_name: str) -> bool:
    return attr_name in vars(node) or hasattr(type(node), attr_name)


def _extract_passthrough_content(node: Node) -> tuple[list[Node], str]:
    inlines = _get_inlines(node) or []
    if isinstance(
        node,
        (AttributeEntry, Button, Comment, InlinePassthrough, InlineStem, Revision, Text),
    ):
        return inlines, node.value
    if isinstance(node, (Callout, CalloutListItem, Kbd)):
        return inlines, str(node.value)
    if "value" in vars(node):
        raw_value = vars(node)["value"]
        return inlines, str(raw_value) if raw_value is not None else ""
    return inlines, ""


def _check_uri_attr(
    orig_node: Node,
    effective_node: Node,
    attr_name: str,
    attr_val: object,
    *,
    strict_security: bool,
) -> Node:
    if isinstance(attr_val, str) and _is_dangerous_uri(attr_val):
        if strict_security:
            raise AsciiDoctypeSecurityError(
                f"Strict security violation: dangerous URI scheme detected: '{attr_val}'",
                node=orig_node,
                uri=attr_val,
            )
        if effective_node is orig_node:
            effective_node = copy.copy(orig_node)
        setattr(effective_node, attr_name, "")
    return effective_node


_PRE_CODE_RE = re.compile(r"(<pre\b[^>]*><code\b[^>]*>)(.*?)(</code></pre>)", re.DOTALL)


def _inject_callout_badges(highlighted: str, callouts_by_line: dict[int, list[str]]) -> str:
    """Append ``<i class="conum">`` badges onto their corresponding highlighted lines."""

    def _append_to_lines(text: str) -> str:
        has_trailing_nl = text.endswith("\n")
        lines = text.splitlines()
        for line_idx, nums in callouts_by_line.items():
            if 0 <= line_idx < len(lines):
                badges = "".join(
                    f'<i class="conum" data-value="{html.escape(n, quote=True)}">'
                    f"<b>{html.escape(n, quote=True)}</b></i>"
                    for n in nums
                )
                lines[line_idx] = lines[line_idx] + badges
        joined = "\n".join(lines)
        return f"{joined}\n" if has_trailing_nl and not joined.endswith("\n") else joined

    match = _PRE_CODE_RE.search(highlighted)
    if match:
        prefix, inner, suffix = match.groups()
        return (
            highlighted[: match.start()]
            + prefix
            + _append_to_lines(inner)
            + suffix
            + highlighted[match.end() :]
        )
    return _append_to_lines(highlighted)


class AsciiDoctypeRenderer:
    """Renders AsciiDoc ASG nodes into HTML5 or XHTML string fragments.

    `AsciiDoctypeRenderer` manages template loading, format resolution, security audits,
    and recursive template dispatching for node structures generated by AsciiDoctrine.

    [attributes]
    `target_format` (str):: Target output format specification (`"html5"` or `"xhtml"`).
    `search_paths` (list[Path]):: Ordered list of template search directories.
    `strict_security` (bool):: Whether strict template auditing, safe template names,
                               passthrough enforcement, and URI validation are enforced.
    `strict_nodes` (bool):: Whether unknown node types without templates raise
                            `AsciiDoctypeRenderingError` instead of falling back.
    `allow_passthrough` (bool):: Whether raw passthrough markup is emitted unescaped.
    `loader` (PageTemplateLoader):: Chameleon template loader initialized with search paths.
    `highlighter` (HighlighterCallable, optional):: Syntax highlighting callable.
    `view_providers` (list[ViewProvider]):: Callables producing derived block views via
                                            `get_derived_views(node, ctx)`.

    [source,python]
    ----
    from asciidoctrine import parse

    renderer = AsciiDoctypeRenderer(target_format="html5", strict_security=True)
    doc = parse("Hello, *world*!")
    html_output = renderer.render(doc)
    ----
    """

    def __init__(
        self,
        *,
        target_format: TargetFormat = "html5",
        embedded: bool = False,
        search_paths: Sequence[str | os.PathLike[str]] | None = None,
        strict_security: bool = False,
        strict_nodes: bool = False,
        allow_passthrough: bool = True,
        validate_templates: bool = True,
        max_depth: int = 500,
        highlighter: HighlighterCallable | None = None,
        plugin_search_paths: Sequence[str | os.PathLike[str]] | None = None,
        view_providers: Sequence[ViewProvider] | None = None,
    ) -> None:
        """Initialize the rendering engine with format choices and template search paths."""

        self.target_format = target_format.lower()
        if self.target_format not in ("html5", "xhtml"):
            raise ValueError("target_format must be 'html5' or 'xhtml'")

        self.embedded = embedded
        self.strict_security = strict_security
        self.strict_nodes = strict_nodes
        self.allow_passthrough = allow_passthrough
        self.max_depth = max_depth
        self.highlighter = highlighter
        self.view_providers: list[ViewProvider] = list(view_providers) if view_providers else []

        base_dir = Path(__file__).parent.resolve()
        core_fallbacks = [(base_dir / "core_templates" / self.target_format).resolve()]
        if self.target_format == "xhtml":
            core_fallbacks.append((base_dir / "core_templates" / "html5").resolve())

        user_paths = normalize_search_paths(search_paths, param_name="search_paths")
        plugin_paths = normalize_search_paths(plugin_search_paths, param_name="plugin_search_paths")

        combined_paths: list[Path] = []
        seen: set[Path] = set()
        for p in (*user_paths, *plugin_paths):
            if p not in seen:
                seen.add(p)
                combined_paths.append(p)

        if validate_templates and combined_paths:
            audit_search_paths(
                combined_paths,
                strict=self.strict_security,
                renderer_cls=type(self),
            )

        self.search_paths: list[Path] = combined_paths + core_fallbacks

        cache_key = tuple(str(p) for p in self.search_paths)
        with _LOADER_CACHE_LOCK:
            if cache_key in _LOADER_CACHE:
                self.loader = _LOADER_CACHE[cache_key]
            else:
                self.loader = PageTemplateLoader(
                    [str(p) for p in self.search_paths],
                    default_extension=".html",
                )
                _LOADER_CACHE[cache_key] = self.loader
        self._template_cache_lock = threading.Lock()
        self._template_cache: dict[
            tuple[type[Node], str, str | None, str | None, str | None], PageTemplate
        ] = {}

    def get_listing_uid(self, node: Node, ctx: dict[str, Any] | None = None) -> str:
        """Return a deterministic per-render listing ID cached in *ctx* without mutating *node*."""
        explicit_id = node.id
        if explicit_id:
            return explicit_id

        state: dict[str, Any] = (
            ctx.setdefault("_listing_uid_state", {"map": {}, "seq": 0})
            if ctx is not None
            else {"map": {}, "seq": 0}
        )
        uid_map: dict[int, str] = state["map"]
        key = id(node)
        if key not in uid_map:
            state["seq"] += 1
            seq = state["seq"]
            title_text = (node.title_text or "").strip()
            slug = re.sub(r"[^a-z0-9]+", "-", title_text.lower()).strip("-")
            prefix = slug or "listing"
            uid_map[key] = f"{prefix}-{seq}"
        return uid_map[key]

    def get_derived_views(self, node: Node, ctx: Mapping[str, Any] | None = None) -> list[ViewSpec]:
        """Collect derived view descriptors for *node* from configured ``view_providers``."""
        effective_ctx: Mapping[str, Any] = ctx if ctx is not None else {}
        derived: list[ViewSpec] = []
        for provider in self.view_providers:
            result = provider(node, effective_ctx)
            if result is None:
                continue
            if isinstance(result, (str, bytes)) or not isinstance(result, Sequence):
                raise TypeError(
                    "ViewProvider must return a sequence of ViewSpec or None, "
                    f"got {type(result).__name__}."
                )
            for item in result:
                if not isinstance(item, ViewSpec):
                    raise TypeError(
                        f"ViewProvider items must be ViewSpec instances, got {type(item).__name__}."
                    )
                derived.append(item)
        return derived

    @trusted_markup
    def render_math(
        self,
        formula: str,
        variant: str = "asciimath",
        display: Literal["inline", "block"] = "inline",
    ) -> str:
        """Convert an AsciiMath or LaTeXmath *formula* into MathML markup."""
        v = (variant or "asciimath").strip().lower()
        if v == "asciimath":
            import asciimath2mathml

            return str(asciimath2mathml.convert(formula, display=display))
        if v in ("latexmath", "latex", "stem"):
            import latex2mathml.converter

            return str(latex2mathml.converter.convert(formula, display=display))
        return html.escape(formula)

    @trusted_markup
    def render_passthrough(self, node: Node, ctx: dict[str, Any] | None = None) -> str:
        """Emit raw passthrough content, or escape/reject when ``allow_passthrough=False``."""
        if not self.allow_passthrough and self.strict_security:
            raise AsciiDoctypeSecurityError(
                "Strict security violation: raw passthrough markup is disallowed.",
                node=node,
            )

        inlines, raw_value = _extract_passthrough_content(node)
        if inlines:
            parts: list[str] = []
            for inline in inlines:
                if isinstance(inline, Text):
                    parts.append(
                        inline.value if self.allow_passthrough else html.escape(inline.value)
                    )
                else:
                    parts.append(self.render(inline, ctx))
            return "".join(parts)
        return raw_value if self.allow_passthrough else html.escape(raw_value)

    def extract_col_widths(self, node: Table) -> list[str]:
        """Extract and calculate proportional column widths from table columns or cols attribute.

        [parameters]
        `node` (Table):: `Table` node representing a table block.

        [returns]
        `list[str]`:: A list of percentage strings (e.g. `["20%", "60%", "20%"]`),
                      or empty list if no valid column specifications are found.
        """
        if not isinstance(node, Table):
            return []

        # 1. Check for structured columns collection (typed ColumnSpec instances)
        columns = node.columns
        if isinstance(columns, list) and columns:
            raw_widths: list[float] = []
            has_raw = False
            for col in columns:
                w: Any = col.width
                if isinstance(w, str) and w.endswith("%"):
                    try:
                        raw_widths.append(float(w[:-1].strip()))
                        has_raw = True
                        continue
                    except ValueError:
                        pass
                elif isinstance(w, (int, float)):
                    raw_widths.append(float(w))
                    has_raw = True
                    continue
                raw_widths.append(1.0)
            if has_raw and sum(raw_widths) > 0:
                total = sum(raw_widths)
                return [f"{round((w / total) * 100, 4):g}%" for w in raw_widths]

        # 2. Fallback: Parse attributes.cols string
        cols_str = str(node.attributes.get("cols") or "").strip()
        if not cols_str:
            return []

        parsed = parse_cols(cols_str)
        return [col.width for col in parsed if col.width]

    @trusted_markup
    def highlight_code(self, node: Node) -> str | None:
        """Highlight code content within a `Node`, preserving callout ``conum`` badges."""
        if self.highlighter is None:
            return None

        inlines = _get_inlines(node)
        callouts_by_line: dict[int, list[str]] = {}
        if inlines is not None and any(isinstance(i, Callout) for i in inlines):
            parts: list[str] = []
            for inline in inlines:
                if isinstance(inline, Callout):
                    num = str(inline.value)
                    line_idx = "".join(parts).count("\n")
                    callouts_by_line.setdefault(line_idx, []).append(num)
                else:
                    parts.append(inline.plain_text)
            code = (
                node.stripped_code if isinstance(node, (Listing, AdocLiteral)) else "".join(parts)
            )
        elif isinstance(node, (Listing, AdocLiteral)):
            code = node.stripped_code
            if node.callouts:
                callouts_by_line = {
                    line_num - 1: [str(n) for n in nums] for line_num, nums in node.callouts.items()
                }
        else:
            code = node.plain_text

        lang = (
            (node.language if isinstance(node, Listing) else None)
            or node.attributes.get("language")
            or node.attributes.get("lang")
            or ""
        )
        try:
            highlighted = self.highlighter(code, str(lang))
        except Exception:
            return None

        if highlighted is not None and callouts_by_line:
            highlighted = _inject_callout_badges(highlighted, callouts_by_line)
        return highlighted

    @trusted_markup
    def render(self, node: Node, context: dict[str, Any] | None = None) -> str:
        """Central dispatch router for resolving and rendering AST nodes recursively.

        Evaluates polymorphic node characteristics to determine appropriate template
        candidates and executes the matching Chameleon template.

        [parameters]
        `node` (Node):: The `asciidoctrine.Node` instance to render.
        `context` (dict[str, Any], optional):: Contextual variables passed down the rendering
                                               pipeline. Defaults to `None`.

        [returns]
        `str`:: Rendered HTML5 or XHTML string output.

        [raises]
        `TypeError`:: If `node` is not an `asciidoctrine.Node` instance.
        `AsciiDoctypeRenderingError`:: If template lookup or template execution fails
                                       (including unknown nodes under `strict_nodes=True`).
        `AsciiDoctypeSecurityError`:: If dangerous URI schemes, unsafe template names, or
                                      disallowed passthroughs occur under `strict_security=True`.
        """
        if not isinstance(node, Node):
            raise TypeError(
                "Invalid node passed to rendering processor: "
                f"expected Node, got {type(node).__name__}."
            )

        ctx = dict(context) if context else {}
        ctx.setdefault("_listing_uid_state", {"map": {}, "seq": 0})

        # Recursion depth and cycle protection
        depth: int = ctx.get("_depth", 0) + 1
        visited: set[int] = set(ctx.get("_visited", ()))

        if depth > self.max_depth or id(node) in visited:
            raise AsciiDoctypeRenderingError(
                "Recursion depth limit exceeded / Cycle detected in ASG structure.",
                node=node,
            )

        visited.add(id(node))
        ctx["_depth"] = depth
        ctx["_visited"] = visited

        # Security check: independent URI scheme validation for target and src
        effective_node = node
        if isinstance(effective_node, (Ref, Image, InlineImage, Icon, Audio, Video, Toc)):
            effective_node = _check_uri_attr(
                node,
                effective_node,
                "target",
                effective_node.target,
                strict_security=self.strict_security,
            )
        elif _has_declared_attr(effective_node, "target"):
            effective_node = _check_uri_attr(
                node,
                effective_node,
                "target",
                getattr(effective_node, "target", None),
                strict_security=self.strict_security,
            )

        if _has_declared_attr(effective_node, "src"):
            effective_node = _check_uri_attr(
                node,
                effective_node,
                "src",
                getattr(effective_node, "src", None),
                strict_security=self.strict_security,
            )

        node_name = effective_node.name
        node_type = effective_node.type
        if isinstance(effective_node, (Admonition, IndexTerm, InlineStem, List, Ref, Span, Stem)):
            node_variant: str | None = effective_node.variant
        elif _has_declared_attr(effective_node, "variant"):
            raw_variant = getattr(effective_node, "variant", None)
            node_variant = str(raw_variant) if raw_variant is not None else None
        else:
            node_variant = None

        if isinstance(effective_node, (ExtensionBlock, ExtensionInline)):
            node_kind: str | None = effective_node.kind
        elif _has_declared_attr(effective_node, "kind"):
            raw_kind = getattr(effective_node, "kind", None)
            node_kind = str(raw_kind) if raw_kind is not None else None
        else:
            node_kind = None
        cache_key = (
            type(effective_node),
            str(node_name),
            str(node_type) if node_type is not None else None,
            str(node_variant) if node_variant is not None else None,
            str(node_kind) if node_kind is not None else None,
        )

        try:
            with self._template_cache_lock:
                template = self._template_cache.get(cache_key)
            if template is None:
                candidates: list[str]
                if node_name == "document" and self.embedded:
                    candidates = ["document_embedded.html", "document.html"]
                elif isinstance(effective_node, InlineImage):
                    candidates = ["image_inline.html", "image.html"]
                elif node_name == "ref" and node_variant == "footnote":
                    candidates = ["footnote.html", "ref.html"]
                elif node_name == "heading":
                    # Per the ASG spec, `heading` only appears in block
                    # position, where it denotes a discrete (floating)
                    # heading; structural sections are named "section".
                    candidates = ["floatingTitle.html", "heading.html"]
                elif node_name == "source":
                    candidates = ["source.html", "listing.html"]
                elif node_name == "extension":
                    if not isinstance(node_kind, str) or not _SAFE_TEMPLATE_NAME_RE.match(
                        node_kind
                    ):
                        if self.strict_security:
                            raise AsciiDoctypeSecurityError(
                                f"Strict security violation: invalid extension kind {node_kind!r}.",
                                node=effective_node,
                            )
                        if isinstance(effective_node, ExtensionInline) or node_type == "inline":
                            candidates = ["extension_inline.html", "extension.html"]
                        else:
                            candidates = ["extension.html"]
                    elif isinstance(effective_node, ExtensionInline) or node_type == "inline":
                        candidates = [
                            f"{node_kind}_inline.html",
                            f"{node_kind}.html",
                            "extension_inline.html",
                            "extension.html",
                        ]
                    else:
                        candidates = [f"{node_kind}.html", "extension.html"]
                else:
                    if not isinstance(node_name, str) or not _SAFE_TEMPLATE_NAME_RE.match(
                        node_name
                    ):
                        if self.strict_security:
                            raise AsciiDoctypeSecurityError(
                                f"Strict security violation: invalid node name {node_name!r}.",
                                node=effective_node,
                            )
                        candidates = []
                    else:
                        candidates = [f"{node_name}.html"]

                for candidate in candidates:
                    template = self._get_template(candidate)
                    if template is not None:
                        break

                if template is None:
                    if self.strict_nodes:
                        raise AsciiDoctypeRenderingError(
                            f"Strict node violation: unknown ASG node type '{node_name}' "
                            "has no registered template.",
                            node=effective_node,
                        )
                    if node_type == "inline":
                        template = self._get_template("fallback_inline.html")
                        if template is None:
                            template = self.loader["fallback_container.html"]
                    else:
                        template = self.loader["fallback_container.html"]

                with self._template_cache_lock:
                    existing = self._template_cache.get(cache_key)
                    if existing is None:
                        self._template_cache[cache_key] = template
                    else:
                        template = existing

            res: str = template(node=effective_node, renderer=self, ctx=ctx)
            return res
        except (AsciiDoctypeRenderingError, AsciiDoctypeSecurityError):
            raise
        except Exception as err:
            span = effective_node.location
            raise AsciiDoctypeRenderingError(
                str(err),
                node=effective_node,
                span=span,
                target_format=self.target_format,
            ) from err

    def _get_template(self, name: str) -> PageTemplate | None:
        """Return compiled template *name* from ``self.loader``, or ``None`` if absent."""
        if isinstance(self.loader, PageTemplateLoader):
            if not any((Path(base) / name).is_file() for base in self.loader.search_path):
                return None
        return self.loader[name]

    @trusted_markup
    def render_toc(
        self,
        node: Node,
        *,
        max_depth: int | None = None,
        context: dict[str, Any] | None = None,
    ) -> str:
        """Render an auto-escaped Table of Contents ``<nav class="toc">`` for *node*."""
        if not isinstance(node, Node):
            raise TypeError(f"Expected Node, got {type(node).__name__}")

        entries = extract_outline(node, max_depth=max_depth)
        if not entries:
            return ""

        ctx: dict[str, Any] = dict(context) if context is not None else {}
        try:
            template = self.loader["toc.html"]
            res: str = template(
                node=node,
                entries=entries,
                renderer=self,
                ctx=ctx,
                template=template,
            )
            return res
        except (AsciiDoctypeRenderingError, AsciiDoctypeSecurityError):
            raise
        except Exception as err:
            raise AsciiDoctypeRenderingError(
                str(err),
                node=node,
                span=node.location,
                target_format=self.target_format,
            ) from err


def render(
    node: Node,
    *,
    context: dict[str, Any] | None = None,
    **options: Unpack[RenderOptions],
) -> str:
    """Convenience function to render an AST `Node` into HTML5 or XHTML."""
    renderer = AsciiDoctypeRenderer(**options)
    return renderer.render(node, context=context)


def render_toc(
    node: Node,
    *,
    max_depth: int | None = None,
    context: dict[str, Any] | None = None,
    **options: Unpack[TocRenderOptions],
) -> str:
    """Render an auto-escaped Table of Contents HTML fragment for *node*."""
    renderer = AsciiDoctypeRenderer(**options)
    return renderer.render_toc(node, max_depth=max_depth, context=context)


def _split_source_options(
    options: Mapping[str, Any], *, caller: str
) -> tuple[FullParseOptions, RenderOptions]:
    unknown = set(options) - _PARSE_OPTION_KEYS - _RENDER_OPTION_KEYS
    if unknown:
        names = ", ".join(sorted(unknown))
        raise TypeError(f"{caller}() got unexpected keyword argument(s): {names}")
    parse_opts = cast(
        FullParseOptions,
        {k: v for k, v in options.items() if k in _PARSE_OPTION_KEYS},
    )
    render_opts = cast(
        RenderOptions,
        {k: v for k, v in options.items() if k in _RENDER_OPTION_KEYS},
    )
    return parse_opts, render_opts


def render_source(
    source: str,
    *,
    context: dict[str, Any] | None = None,
    **options: Unpack[RenderSourceOptions],
) -> str:
    """Parse AsciiDoc *source* and render the resulting `Document` into HTML5 or XHTML."""
    parse_opts, render_opts = _split_source_options(options, caller="render_source")
    doc = parse(source, **parse_opts)
    return render(doc, context=context, **render_opts)


def render_file(
    path: str | os.PathLike[str],
    *,
    context: dict[str, Any] | None = None,
    **options: Unpack[RenderSourceOptions],
) -> str:
    """Read and parse an AsciiDoc file at *path* and render it into HTML5 or XHTML."""
    parse_opts, render_opts = _split_source_options(options, caller="render_file")
    doc = parse_file(path, **parse_opts)
    return render(doc, context=context, **render_opts)
