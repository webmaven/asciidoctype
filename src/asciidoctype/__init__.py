"""AsciiDoctype package.

`asciidoctype` provides headless HTML5 and XHTML rendering pipelines for
AsciiDoc Abstract Semantic Graph (ASG) structures.
"""

from .exceptions import (
    AsciiDoctypeRenderingError,
    AsciiDoctypeSecurityError,
    AsciiDoctypeSecurityWarning,
)
from .linter import TemplateFinding, audit_search_paths, audit_template, clear_audit_cache
from .renderer import (
    AsciiDoctypeRenderer,
    HighlighterCallable,
    TargetFormat,
    clear_loader_cache,
    extract_plain_text,
    get_document_title,
    partition_table_rows,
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
    "audit_search_paths",
    "audit_template",
    "clear_audit_cache",
    "clear_loader_cache",
    "extract_plain_text",
    "get_document_title",
    "partition_table_rows",
    "render",
]
