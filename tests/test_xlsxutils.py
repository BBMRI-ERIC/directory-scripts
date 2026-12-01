"""Test xlsxutils behavior."""

import logging

from openpyxl import load_workbook
import pandas as pd
import pytest

from xlsxutils import (
    EXCEL_MAX_CELL_CHARS,
    EXCEL_TRUNCATION_MARKER,
    write_xlsx_tables,
)


def test_export_writes_untrusted_text_literally(tmp_path):
    """Keep formula-looking headers, data and local links inert.

    Args:
        tmp_path: Isolated directory containing the test workbook.

    Returns:
        None. Verifies cell types and unchanged text with an independent reader.
    """
    path = tmp_path / "literal.xlsx"
    frame = pd.DataFrame({"=heading": ["=1", "{=1}"], "url": ["file:///example", ""]})
    write_xlsx_tables(path, [(frame, "Data", False, {"hyperlink_columns": [("=heading", "url")]})])
    workbook = load_workbook(path)
    try:
        cells = list(workbook.active["A"])
        assert [(c.value, c.data_type) for c in cells] == [
            ("=heading", "s"), ("=1", "s"), ("{=1}", "s")]
    finally:
        workbook.close()


def test_write_xlsx_tables_supports_multiple_sheets(tmp_path):
    """Verify write xlsx tables supports multiple sheets.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Verifies write xlsx tables supports multiple sheets.
    """
    output_file = tmp_path / "export.xlsx"

    write_xlsx_tables(
        str(output_file),
        [
            (pd.DataFrame([{"id": "bb1"}]), "Biobanks", False),
            (pd.DataFrame([{"id": "col1"}]), "Collections", False),
        ],
    )

    workbook = load_workbook(output_file)
    assert workbook.sheetnames == ["Biobanks", "Collections"]
    assert workbook["Biobanks"]["A2"].value == "bb1"
    assert workbook["Collections"]["A2"].value == "col1"


def test_write_xlsx_tables_rejects_invalid_sheet_specs(tmp_path):
    """Verify write xlsx tables rejects invalid sheet specs.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Verifies write xlsx tables rejects invalid sheet specs.
    """
    output_file = tmp_path / "broken.xlsx"

    with pytest.raises(ValueError):
        write_xlsx_tables(str(output_file), [(pd.DataFrame(),)])


def test_write_xlsx_tables_truncates_long_text_without_mutating_input(
    tmp_path, caplog
):
    """Verify write xlsx tables truncates long text without mutating input.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        caplog: Pytest log-capture fixture used to inspect emitted log records.

    Returns:
        None. Verifies write xlsx tables truncates long text without mutating input.
    """
    output_file = tmp_path / "long.xlsx"
    long_text = "x" * (EXCEL_MAX_CELL_CHARS + 100)
    dataframe = pd.DataFrame([{"id": "row1", "description": long_text}])
    expected_truncated_text = (
        long_text[: EXCEL_MAX_CELL_CHARS - len(EXCEL_TRUNCATION_MARKER)]
        + EXCEL_TRUNCATION_MARKER
    )

    with caplog.at_level(logging.DEBUG):
        write_xlsx_tables(str(output_file), [(dataframe, "LongText", False)])

    workbook = load_workbook(output_file, read_only=True)
    written_value = workbook["LongText"]["B2"].value
    assert len(written_value) == EXCEL_MAX_CELL_CHARS
    assert written_value.endswith(EXCEL_TRUNCATION_MARKER)
    assert dataframe.loc[0, "description"] == long_text
    assert "Truncated XLSX cells exceeding Excel's" in caplog.text
    assert "description=1" in caplog.text
    assert "Truncated XLSX cell detail: sheet=LongText" in caplog.text
    assert "entity_id=row1" in caplog.text
    assert f"original_length={len(long_text)}" in caplog.text
    assert f"original_value='{long_text}'" in caplog.text
    assert f"truncated_value='{expected_truncated_text}'" in caplog.text


def test_write_xlsx_tables_truncates_long_object_values(tmp_path, caplog):
    """Verify write xlsx tables truncates long object values.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        caplog: Pytest log-capture fixture used to inspect emitted log records.

    Returns:
        None. Verifies write xlsx tables truncates long object values.
    """
    output_file = tmp_path / "long-object.xlsx"
    long_values = ["x" * 1000] * 40
    dataframe = pd.DataFrame([{"id": "row1", "collections": long_values}])

    with caplog.at_level(logging.INFO):
        write_xlsx_tables(str(output_file), [(dataframe, "LongObject", False)])

    workbook = load_workbook(output_file, read_only=True)
    written_value = workbook["LongObject"]["B2"].value
    assert len(written_value) == EXCEL_MAX_CELL_CHARS
    assert written_value.endswith(EXCEL_TRUNCATION_MARKER)
    assert dataframe.loc[0, "collections"] == long_values
    assert "collections=1" in caplog.text
    assert "Truncated XLSX cell detail: sheet=LongObject" in caplog.text


def test_write_xlsx_tables_caps_hyperlinks_with_plain_text_fallback(
    monkeypatch,
    tmp_path,
    caplog,
):
    """Verify write xlsx tables caps hyperlinks with plain text fallback.

    Args:
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        caplog: Pytest log-capture fixture used to inspect emitted log records.

    Returns:
        None. Verifies write xlsx tables caps hyperlinks with plain text fallback.
    """
    monkeypatch.setattr("xlsxutils.EXCEL_MAX_HYPERLINKS_PER_SHEET", 2)
    dataframe = pd.DataFrame(
        {
            "id": ["first", "second", "third"],
            "url": [
                "https://example.test/first",
                "https://example.test/second",
                "https://example.test/third",
            ],
        }
    )
    output_file = tmp_path / "hyperlinks.xlsx"

    write_xlsx_tables(
        str(output_file),
        [
            (
                dataframe,
                "Entities",
                False,
                {
                    "hyperlink_columns": [("id", "url")],
                    "hide_columns": ["url"],
                },
            )
        ],
    )

    worksheet = load_workbook(output_file, data_only=False)["Entities"]
    assert worksheet["A2"].value.startswith('=HYPERLINK("https://example.test/first"')
    assert worksheet["A3"].value.startswith('=HYPERLINK("https://example.test/second"')
    assert worksheet["A4"].value == "third"
    assert worksheet["B2"].hyperlink is None
    assert "omitted 1 additional hyperlink" in caplog.text
