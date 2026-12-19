"""Dual-target (HTML5 and XHTML) matrix parity tests with DOM parsing validation."""

import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

import pytest
from asciidoctrine.nodes import (
    Admonition,
    Audio,
    Break,
    Button,
    Callout,
    CalloutList,
    CalloutListItem,
    Collapsible,
    DescriptionList,
    DescriptionListItem,
    DescriptionListTerm,
    Document,
    Example,
    Icon,
    Image,
    InlineImage,
    Kbd,
    List,
    Listing,
    ListItem,
    Literal,
    Menu,
    Open,
    Paragraph,
    Quote,
    Ref,
    Section,
    Sidebar,
    Span,
    Table,
    TableCell,
    TableRow,
    Text,
    Verse,
    Video,
)

from asciidoctype import AsciiDoctypeRenderer


class StrictHTMLValidator(HTMLParser):
    """Validates that HTML tags are properly balanced and well-formed."""

    VOID_TAGS = {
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

    def __init__(self):
        super().__init__()
        self.stack = []
        self.errors = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() not in self.VOID_TAGS:
            self.stack.append(tag.lower())

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.VOID_TAGS:
            return
        if not self.stack:
            self.errors.append(f"Unexpected closing tag </{tag}> with empty stack")
        elif self.stack[-1] == tag:
            self.stack.pop()
        else:
            self.errors.append(f"Mismatched closing tag </{tag}>, expected </{self.stack[-1]}>")


def validate_markup(output: str, target_format: str) -> None:
    """Validate output well-formedness using XML parser for XHTML and HTMLParser for HTML5."""
    if target_format == "xhtml":
        # If output is a full XHTML document, parse directly or strip prolog
        if "<?xml" in output:
            # Full document
            try:
                # Strip DOCTYPE for standalone ElementTree parse if needed
                clean_xml = re.sub(r"<!DOCTYPE[^>]+>", "", output)
                ET.fromstring(clean_xml)
            except ET.ParseError as err:
                pytest.fail(
                    f"XHTML document failed XML well-formedness: {err}\nOutput was:\n{output}"
                )
        else:
            # Fragment: wrap in XML root
            xml_doc = f'<root xmlns="http://www.w3.org/1999/xhtml">\n{output}\n</root>'
            try:
                ET.fromstring(xml_doc)
            except ET.ParseError as err:
                pytest.fail(
                    f"XHTML fragment failed XML well-formedness: {err}\nOutput was:\n{output}"
                )
    else:
        validator = StrictHTMLValidator()
        validator.feed(output)
        validator.close()
        if validator.errors:
            pytest.fail(f"HTML5 tag balance errors: {validator.errors}\nOutput was:\n{output}")


@pytest.mark.parametrize("target_format", ["html5", "xhtml"])
def test_matrix_document_and_section(target_format: str):
    renderer = AsciiDoctypeRenderer(target_format=target_format)
    node = Document(
        blocks=[
            Section(
                level=1,
                title="Section One",
                blocks=[Paragraph([Text("Paragraph text")])],
            )
        ]
    )
    node.title = "Document Title"
    output = renderer.render(node)
    assert "Document Title" in output
    assert "Section One" in output
    assert "Paragraph text" in output
    validate_markup(output, target_format)


@pytest.mark.parametrize("target_format", ["html5", "xhtml"])
def test_matrix_blocks_core(target_format: str):
    renderer = AsciiDoctypeRenderer(target_format=target_format)

    sidebar = Sidebar(blocks=[Paragraph([Text("Sidebar body")])])
    sidebar.title = "Sidebar Title"

    example = Example(blocks=[Paragraph([Text("Example content")])])
    example.title = "Example Title"

    listing = Listing(
        inlines=[Text("def hello():\n    return 'world'")],
        attributes={"language": "python"},
    )
    listing.title = "Code snippet"

    nodes = [
        Admonition(variant="note", blocks=[Paragraph([Text("Note text")])]),
        sidebar,
        example,
        Quote(blocks=[Paragraph([Text("Quote text")])], attribution="Author Name"),
        Verse(blocks=[Paragraph([Text("Verse line")])], attribution="Poet"),
        Open(blocks=[Paragraph([Text("Open block content")])]),
        Collapsible(title="Click to expand", blocks=[Paragraph([Text("Hidden details")])]),
        listing,
        Literal(inlines=[Text("Literal monospaced block")]),
    ]

    for node in nodes:
        out = renderer.render(node)
        assert len(out) > 0
        validate_markup(out, target_format)


@pytest.mark.parametrize("target_format", ["html5", "xhtml"])
def test_matrix_lists(target_format: str):
    renderer = AsciiDoctypeRenderer(target_format=target_format)

    # Unordered / Ordered list
    list_node = List(
        variant="unordered",
        marker="*",
        items=[
            ListItem(marker="*", principal=[Text("Item 1")]),
            ListItem(marker="*", principal=[Text("Item 2")]),
        ],
    )
    out_list = renderer.render(list_node)
    assert '<ul class="ulist">' in out_list or "<ul>" in out_list
    assert "<li>Item 1</li>" in out_list
    validate_markup(out_list, target_format)

    # Description list
    dlist_node = DescriptionList(
        items=[
            DescriptionListItem(
                terms=[DescriptionListTerm([Text("Term 1")])],
                blocks=[Paragraph([Text("Desc 1")])],
            )
        ]
    )
    out_dlist = renderer.render(dlist_node)
    assert "<dl" in out_dlist
    validate_markup(out_dlist, target_format)

    # Callout list
    colist_node = CalloutList(
        items=[CalloutListItem(number=1, principal=[Text("Callout description 1")])]
    )
    out_colist = renderer.render(colist_node)
    assert '<ol class="colist"' in out_colist or "<ol" in out_colist
    validate_markup(out_colist, target_format)


@pytest.mark.parametrize("target_format", ["html5", "xhtml"])
def test_matrix_table(target_format: str):
    renderer = AsciiDoctypeRenderer(target_format=target_format)
    table_node = Table(
        attributes={"options": "header"},
        rows=[
            TableRow(
                cells=[
                    TableCell(blocks=[Paragraph([Text("Col A")])]),
                    TableCell(blocks=[Paragraph([Text("Col B")])]),
                ]
            ),
            TableRow(
                cells=[
                    TableCell(blocks=[Paragraph([Text("Data 1")])]),
                    TableCell(blocks=[Paragraph([Text("Data 2")])]),
                ]
            ),
        ],
    )
    table_node.title = "Test Table"
    out = renderer.render(table_node)
    assert "<thead>" in out
    assert "<th>Col A</th>" in out
    assert "<tbody>" in out
    validate_markup(out, target_format)


@pytest.mark.parametrize("target_format", ["html5", "xhtml"])
def test_matrix_inlines_and_media(target_format: str):
    renderer = AsciiDoctypeRenderer(target_format=target_format)

    fn_ref = Ref(variant="footnote", target="", inlines=[Text("Note text")])
    fn_ref.index = 1

    inlines = [
        Span(variant="strong", inlines=[Text("Bold")]),
        Span(variant="emphasis", inlines=[Text("Italic")]),
        Span(variant="code", inlines=[Text("monospace")]),
        Span(variant="mark", inlines=[Text("highlighted")]),
        Span(variant="subscript", inlines=[Text("2")]),
        Span(variant="superscript", inlines=[Text("10")]),
        Kbd(["Ctrl", "Alt", "Del"]),
        Button("Submit"),
        Menu(menu="File", items=["Export", "PDF"]),
        Callout(1),
        Ref(variant="link", target="https://example.com", inlines=[Text("Link")]),
        fn_ref,
        InlineImage(target="icon.png", alt="Icon"),
        Icon(target="heart", alt="Heart"),
        Break(),
    ]

    for inline in inlines:
        out = renderer.render(inline)
        assert len(out) > 0
        validate_markup(out, target_format)

    photo = Image(target="photo.jpg")
    photo.title = "Photo"
    sound = Audio(target="audio.mp3")
    sound.title = "Sound"
    clip = Video(target="video.mp4")
    clip.title = "Clip"

    for m in (photo, sound, clip):
        out = renderer.render(m)
        assert len(out) > 0
        validate_markup(out, target_format)
