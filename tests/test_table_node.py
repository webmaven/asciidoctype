"""Tests for table node rendering in HTML5 and XHTML."""

from asciidoctrine import ColumnSpec, TableSections
from asciidoctrine.nodes import Paragraph, Table, TableCell, TableRow, Text

from asciidoctype import AsciiDoctypeRenderer


def _make_cell(
    text: str,
    *,
    halign: str | None = None,
    valign: str | None = None,
    role: str | None = None,
    wrap_paragraph: bool = False,
) -> TableCell:
    attrs = {"role": role} if role else None
    blocks = [Paragraph([Text(text)])] if wrap_paragraph else [Text(text)]
    cell = TableCell(blocks=blocks, attributes=attrs)
    cell.halign = halign
    cell.valign = valign
    return cell


def test_render_table_html5():
    renderer = AsciiDoctypeRenderer(target_format="html5")
    node = Table(
        attributes={"id": "table-1", "options": "header", "cols": "1,3"},
        rows=[
            TableRow(
                cells=[
                    _make_cell("Col 1", halign="left", valign="top", wrap_paragraph=True),
                    _make_cell("Col 2", halign="right", wrap_paragraph=True),
                ]
            ),
            TableRow(
                cells=[
                    _make_cell("Cell 1", wrap_paragraph=True),
                    _make_cell("Cell 2", halign="center", wrap_paragraph=True),
                ]
            ),
        ],
    )
    node.title = "Data Table"
    output = renderer.render(node)
    assert 'class="tableblock"' in output
    assert 'id="table-1"' in output
    assert "Data Table" in output
    assert "<colgroup>" in output
    assert '<col style="width: 25%;" />' in output or '<col style="width: 25%;">' in output
    assert '<col style="width: 75%;" />' in output or '<col style="width: 75%;">' in output
    assert "<thead>" in output
    assert '<th class="halign-left valign-top">Col 1</th>' in output
    assert '<th class="halign-right">Col 2</th>' in output
    assert "<tbody>" in output
    assert "<td><p>Cell 1</p></td>" in output
    assert '<td class="halign-center"><p>Cell 2</p></td>' in output


def test_render_table_xhtml():
    renderer = AsciiDoctypeRenderer(target_format="xhtml")
    node = Table(
        attributes={"cols": "20%,80%"},
        rows=[
            TableRow(
                cells=[
                    _make_cell("Value 1", halign="center"),
                    _make_cell("Value 2"),
                ]
            )
        ],
    )
    output = renderer.render(node)
    assert 'class="tableblock"' in output
    assert "<colgroup>" in output
    assert '<col style="width: 20%;" />' in output or '<col style="width: 20%;">' in output
    assert '<col style="width: 80%;" />' in output or '<col style="width: 80%;">' in output
    assert '<td class="halign-center">Value 1</td>' in output
    assert "<td>Value 2</td>" in output


def test_render_table_cell_roles_and_alignments():
    for fmt in ("html5", "xhtml"):
        renderer = AsciiDoctypeRenderer(target_format=fmt)
        node = Table(
            attributes={"cols": "1,1"},
            rows=[
                TableRow(
                    cells=[
                        _make_cell(
                            "Special Cell",
                            halign="center",
                            valign="middle",
                            role="custom-cell",
                        ),
                        _make_cell("Normal Cell", role="plain-cell"),
                    ]
                )
            ],
        )
        output = renderer.render(node)
        assert 'class="halign-center valign-middle custom-cell"' in output
        assert 'class="plain-cell"' in output


def test_render_table_no_colgroup():
    for fmt in ("html5", "xhtml"):
        renderer = AsciiDoctypeRenderer(target_format=fmt)
        node = Table(rows=[TableRow(cells=[_make_cell("Simple Cell")])])
        output = renderer.render(node)
        assert "<colgroup>" not in output
        assert "<td>Simple Cell</td>" in output


def test_extract_col_widths():
    renderer = AsciiDoctypeRenderer()

    # Non-Table node
    assert renderer.extract_col_widths("invalid") == []  # type: ignore[arg-type]

    # Structured columns with invalid percentage string and float widths
    assert renderer.extract_col_widths(
        Table(
            columns=[
                ColumnSpec(index=0, width="invalid%"),
                ColumnSpec(index=1, width=2.5),  # type: ignore[arg-type]
            ]
        )
    ) == [
        "28.5714%",
        "71.4286%",
    ]
    assert renderer.extract_col_widths(Table(columns=[ColumnSpec(index=0, width="bad")])) == []
    assert renderer.extract_col_widths(Table(attributes={"cols": ", , "})) == []
    assert renderer.extract_col_widths(Table(attributes={"cols": "0,0"})) == []

    # Proportions: 1 + 3 + 1 = 5
    assert renderer.extract_col_widths(Table(attributes={"cols": "1,3,1"})) == ["20%", "60%", "20%"]

    # Explicit percentages
    assert renderer.extract_col_widths(Table(attributes={"cols": "20%,80%"})) == ["20%", "80%"]

    # Equal columns / repeat multiplier
    assert renderer.extract_col_widths(Table(attributes={"cols": "3*"})) == [
        "33.3333%",
        "33.3333%",
        "33.3333%",
    ]

    # Multiplier with width
    assert renderer.extract_col_widths(Table(attributes={"cols": "2*1,2"})) == [
        "25%",
        "25%",
        "50%",
    ]

    # Alignment and style specifiers
    assert renderer.extract_col_widths(Table(attributes={"cols": ">1s,^3e,<1"})) == [
        "20%",
        "60%",
        "20%",
    ]

    # Structured ColumnSpec list
    assert renderer.extract_col_widths(
        Table(columns=[ColumnSpec(index=0, width="20%"), ColumnSpec(index=1, width="80%")])
    ) == [
        "20%",
        "80%",
    ]
    assert renderer.extract_col_widths(
        Table(
            columns=[
                ColumnSpec(index=0, width=1),  # type: ignore[arg-type]
                ColumnSpec(index=1, width=3),  # type: ignore[arg-type]
                ColumnSpec(index=2, width=1),  # type: ignore[arg-type]
            ]
        )
    ) == [
        "20%",
        "60%",
        "20%",
    ]

    # Empty or missing attributes
    assert renderer.extract_col_widths(Table()) == []
    assert renderer.extract_col_widths(Table(attributes={})) == []
    assert renderer.extract_col_widths(Table(attributes={"cols": ""})) == []


def test_table_partition_rows_method():
    """Verify Table.partition_rows() returns TableSections(header, body, footer)."""
    row1 = TableRow(cells=[_make_cell("A"), _make_cell("B")])
    row2 = TableRow(cells=[_make_cell("1"), _make_cell("2")])
    row3 = TableRow(cells=[_make_cell("3"), _make_cell("4")])

    # Table with header option as string
    tbl_opt_str = Table(attributes={"options": "header"}, rows=[row1, row2, row3])
    sections = tbl_opt_str.partition_rows()
    assert isinstance(sections, TableSections)
    assert sections.header == [row1]
    assert sections.body == [row2, row3]
    assert sections.footer == []

    # Table with header and footer options as list
    tbl_opt_list = Table(
        attributes={"options": ["header", "footer", "autowidth"]}, rows=[row1, row2, row3]
    )
    sections_hf = tbl_opt_list.partition_rows()
    assert sections_hf.header == [row1]
    assert sections_hf.body == [row2]
    assert sections_hf.footer == [row3]

    # Table without header or footer options
    tbl_no_header = Table(attributes={}, rows=[row1, row2])
    sections_plain = tbl_no_header.partition_rows()
    assert sections_plain.header == []
    assert sections_plain.body == [row1, row2]
    assert sections_plain.footer == []

    # Empty table
    tbl_empty = Table()
    assert tbl_empty.partition_rows() == TableSections(header=[], body=[], footer=[])


def test_render_table_with_footer_html5_and_xhtml():
    """Verify table.html renders <tfoot> when TableSections.footer is non-empty."""
    for fmt in ("html5", "xhtml"):
        renderer = AsciiDoctypeRenderer(target_format=fmt)
        node = Table(
            attributes={"options": "header,footer"},
            rows=[
                TableRow(cells=[_make_cell("Header", wrap_paragraph=True)]),
                TableRow(cells=[_make_cell("Body", wrap_paragraph=True)]),
                TableRow(cells=[_make_cell("Footer", halign="right", wrap_paragraph=True)]),
            ],
        )
        output = renderer.render(node)
        assert "<thead>" in output
        assert "<tbody>" in output
        assert "<tfoot>" in output
        assert '<td class="halign-right"><p>Footer</p></td>' in output
        assert "</tfoot>" in output
