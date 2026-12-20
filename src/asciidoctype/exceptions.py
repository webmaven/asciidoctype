"""AsciiDoctype custom exceptions and warning definitions.

`asciidoctype.exceptions` defines the standard error hierarchy and warning types
used across rendering, template linting, and security audits.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from asciidoctrine import AsciiDocError, Node, SourceSpan

if TYPE_CHECKING:
    from .linter import TemplateFinding

__all__ = [
    "AsciiDoctypeError",
    "AsciiDoctypeRenderingError",
    "AsciiDoctypeSecurityError",
    "AsciiDoctypeSecurityWarning",
]


def _format_span(span: SourceSpan | None) -> str:
    if span is None:
        return ""
    if span.file:
        return f"{span.file}:{span.start_line}:{span.start_col}"
    return f"{span.start_line}:{span.start_col}"


def _format_node_label(node: Node | None) -> str:
    if node is None:
        return ""
    node_type = type(node).__name__
    node_name = getattr(node, "name", "")
    if node_name and str(node_name).lower() != node_type.lower():
        return f"{node_type} ({node_name})"
    return node_type


def _format_exception_str(
    message: str,
    node: Node | None,
    span: SourceSpan | None,
) -> str:
    node_label = _format_node_label(node)
    loc = _format_span(span)
    if node_label and loc:
        return f"{message} [{node_label} at {loc}]"
    if node_label:
        return f"{message} [{node_label}]"
    if loc:
        return f"{message} [at {loc}]"
    return message


class AsciiDoctypeError(AsciiDocError):
    """Root exception for all AsciiDoctype errors."""


class AsciiDoctypeRenderingError(AsciiDoctypeError):
    """Raised when rendering an ASG node fails or a critical pipeline error occurs.

    [attributes]
    `message` (str):: Detailed explanation of the rendering failure context.
    `node` (Node | None):: Optional ASG node associated with the failure.
    `span` (SourceSpan | None):: Optional source span where the node originated.
    """

    def __init__(
        self,
        message: str = "",
        *,
        node: Node | None = None,
        span: SourceSpan | None = None,
        target_format: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.node = node
        if span is None and node is not None:
            span = getattr(node, "location", None)
        self.span = span
        self.target_format = target_format

    def __str__(self) -> str:
        msg = (
            f"{self.message} (format={self.target_format!r})"
            if self.target_format
            else self.message
        )
        return _format_exception_str(msg, self.node, self.span)


class AsciiDoctypeSecurityError(AsciiDoctypeError):
    """Raised when strict security enforcement detects an unsafe template or dangerous URI.

    [attributes]
    `message` (str):: Description of the security violation detected.
    `node` (Node | None):: Optional ASG node associated with the violation.
    `span` (SourceSpan | None):: Optional source span where the node originated.
    `findings` (tuple[TemplateFinding, ...]):: Structured linter findings associated with the error.
    `uri` (str | None):: Dangerous URI value that triggered the violation, if any.
    """

    def __init__(
        self,
        message: str = "",
        *,
        node: Node | None = None,
        span: SourceSpan | None = None,
        findings: Sequence[TemplateFinding] = (),
        uri: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.node = node
        if span is None and node is not None:
            span = getattr(node, "location", None)
        self.span = span
        self.findings: tuple[TemplateFinding, ...] = tuple(findings)
        self.uri = uri

    def __str__(self) -> str:
        return _format_exception_str(self.message, self.node, self.span)


class AsciiDoctypeSecurityWarning(UserWarning):
    """Emitted when non-strict template auditing discovers suspicious structure directives.

    [attributes]
    `message` (str):: Context of the potentially unsafe template pattern.
    """
