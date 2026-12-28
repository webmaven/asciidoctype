"""AsciiDoctype package.

`asciidoctype` provides headless HTML5 and XHTML rendering pipelines for
AsciiDoc Abstract Semantic Graph (ASG) structures.
"""

from .exceptions import (
    AsciiDoctypeError,
    AsciiDoctypeRenderingError,
    AsciiDoctypeSecurityError,
    AsciiDoctypeSecurityWarning,
)
from .linter import (
    TemplateFinding,
    audit_search_paths,
    audit_template,
    audit_template_directory,
    lint_template_directory,
    lint_template_file,
    lint_template_source,
    trusted_markup,
)
from .renderer import (
    AsciiDoctypeRenderer,
    CompiledTemplate,
    HighlighterCallable,
    RenderOptions,
    RenderSourceOptions,
    TargetFormat,
    TocRenderOptions,
    ViewProvider,
    ViewSpec,
    clear_caches,
    compile_template,
    get_engine_digest,
    render,
    render_file,
    render_source,
    render_toc,
)

__version__ = "0.2.0a1"


__all__ = [
    "__version__",
    "AsciiDoctypeError",
    "AsciiDoctypeRenderer",
    "AsciiDoctypeRenderingError",
    "AsciiDoctypeSecurityError",
    "AsciiDoctypeSecurityWarning",
    "CompiledTemplate",
    "HighlighterCallable",
    "RenderOptions",
    "RenderSourceOptions",
    "TargetFormat",
    "TemplateFinding",
    "TocRenderOptions",
    "ViewProvider",
    "ViewSpec",
    "audit_search_paths",
    "audit_template",
    "audit_template_directory",
    "clear_caches",
    "compile_template",
    "get_engine_digest",
    "lint_template_directory",
    "lint_template_file",
    "lint_template_source",
    "render",
    "render_file",
    "render_source",
    "render_toc",
    "trusted_markup",
]
