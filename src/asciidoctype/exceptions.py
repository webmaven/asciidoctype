"""AsciiDoctype custom exceptions and warning definitions.

`asciidoctype.exceptions` defines the standard error hierarchy and warning types
used across rendering, template linting, and security audits.
"""

from asciidoctrine import AsciiDocError, Node, SourceSpan

__all__ = [
    "AsciiDoctypeError",
    "AsciiDoctypeRenderingError",
    "AsciiDoctypeSecurityError",
    "AsciiDoctypeSecurityWarning",
]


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
    ) -> None:
        super().__init__(message)
        self.message = message
        self.node = node
        if span is None and node is not None:
            span = getattr(node, "location", None)
        self.span = span


class AsciiDoctypeSecurityError(AsciiDoctypeRenderingError):
    """Raised when strict security enforcement detects an unsafe template or dangerous URI.

    [attributes]
    `message` (str):: Description of the security violation detected.
    `node` (Node | None):: Optional ASG node associated with the violation.
    `span` (SourceSpan | None):: Optional source span where the node originated.
    """


class AsciiDoctypeSecurityWarning(UserWarning):
    """Emitted when non-strict template auditing discovers suspicious structure directives.

    [attributes]
    `message` (str):: Context of the potentially unsafe template pattern.
    """
