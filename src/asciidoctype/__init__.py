"""AsciiDoctype package.

`asciidoctype` provides headless HTML5 and XHTML rendering pipelines for
AsciiDoc Abstract Semantic Graph (ASG) structures.
"""

from .exceptions import (
    AsciiDoctypeRenderingError,
    AsciiDoctypeSecurityError,
    AsciiDoctypeSecurityWarning,
)
from .linter import (
    TemplateFinding,
    audit_search_paths,
    audit_template,
    clear_audit_cache,
    trusted_markup,
)
from .renderer import (
    AsciiDoctypeRenderer,
    HighlighterCallable,
    TargetFormat,
    ViewProvider,
    clear_loader_cache,
    render,
)

__version__ = "0.1.0a7"


__all__ = [
    "AsciiDoctypeRenderer",
    "AsciiDoctypeRenderingError",
    "AsciiDoctypeSecurityError",
    "AsciiDoctypeSecurityWarning",
    "HighlighterCallable",
    "TargetFormat",
    "TemplateFinding",
    "ViewProvider",
    "audit_search_paths",
    "audit_template",
    "clear_audit_cache",
    "clear_loader_cache",
    "render",
    "trusted_markup",
]
