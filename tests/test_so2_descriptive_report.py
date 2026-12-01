"""Tests for the self-contained SO2 descriptive-workbook reader."""

from copy import deepcopy
from dataclasses import replace
import importlib
from datetime import datetime
from hashlib import sha256
import json
import inspect
from pathlib import Path
import shutil
from types import SimpleNamespace

import openpyxl
import pandas as pd
import pytest


module = importlib.import_module("so2_descriptive_report")
WORKTREE = Path(__file__).resolve().parents[1]
PRODUCTION_SCHEMA = WORKTREE / "survey-mappings" / "so2_2025_descriptive_report.json"
ASSOCIATION_REGISTRY = WORKTREE / "survey-mappings" / "so2_2025_association_heatmaps.json"
PRODUCTION_WORKBOOK = Path("/storage/emulated/0/BBMRI-ERIC/directory-scripts/Content_Export_SO2_2025_20260313.xlsx")
LEGAL_GDPR = "What types of legal barriers have you faced?: Data protection regulations (e.g., GDPR)"
LEGAL_LICENSING = "What types of legal barriers have you faced?: Licensing restrictions"
LEGAL_OWNERSHIP = "What types of legal barriers have you faced?: Lack of clarity on data ownership"
LEGAL_CROSS_BORDER = "What types of legal barriers have you faced?: Cross-border data sharing restrictions"
OTHER_LEGAL = "If there are other legal barriers, please specify:"
OTHER_ORGANISATIONAL = "If there are other organisational barriers, please specify:"
RETURNED_DATA_STORAGE = "How much disk space do you currently require storing returned data overall (for all returned data altogether)?"
ORDINAL_BARRIER_CATEGORIES = ["never", "rarely", "occasionally", "frequently"]
TRACEABILITY_READINESS = (
    "How would you rate your repository’s technical readiness for integrating full digital "
    "traceability? Please choose what corresponds the most to your current situation. By “digital "
    "traceability,” we mean the structured, automated, and system-supported capture and linkage of "
    "associated data (e.g. preanalytical, clinical, research-derived), enabling traceability of a "
    "sample across its full lifecycle, from collection through processing, storage, use, and data "
    "generation. This includes the use of dedicated software (e.g. BIMS/LIMS), digital metadata "
    "standards, audit trails, and secure linkage to clinical data or research data."
)


HEADERS = [
    "Name of Institution",
    "Country",
    "Creation date",
    "Last update",
    "Digital maturity",
]


def minimal_schema():
    """Return a complete schema for the controlled workbook fixture.

    Returns:
        The complete controlled schema consumed by descriptive-report tests.
    """
    return {
        "schema_version": "1",
        "input": {
            "worksheet": "Survey responses",
            "alias": "SO2_2025",
            "header_row": 4,
        },
        "columns": {
            "respondent_context": ["Name of Institution", "Country"],
            "institution_column": "Name of Institution",
            "country_column": "Country",
            "administrative_exclusions": ["Creation date", "Last update"],
            "administrative_exclusion_reasons": {
                "Creation date": "Administrative export metadata.",
                "Last update": "Administrative export metadata.",
            },
        },
        "questions": [
            {
                "question_id": "digital_maturity",
                "column": "Digital maturity",
                "question_type": "ordinal",
                "label": "Digital maturity",
                "categories": ["Low", "High"],
            }
        ],
        "output": {"source_row_column": "source_row"},
    }


def write_descriptive_workbook(tmp_path, rows=(), mutator=None):
    """Write a workbook matching the survey service envelope.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        rows: Synthetic survey response rows written into the workbook fixture.
        mutator: Callback that applies the targeted malformed-workbook mutation.

    Returns:
        Path to the saved descriptive.xlsx containing service rows, headers, and the supplied responses.
    """
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Survey responses"
    sheet.cell(1, 1, "Alias")
    sheet.cell(1, 2, "SO2_2025")
    sheet.cell(2, 1, "Export Date")
    sheet.cell(2, 2, datetime(2026, 3, 13, 7, 22, 45))
    for column_number, header in enumerate(HEADERS, start=1):
        sheet.cell(4, column_number, header)
    for row_number, row in enumerate(rows, start=5):
        for column_number, header in enumerate(HEADERS, start=1):
            sheet.cell(row_number, column_number, row.get(header))
    if mutator is not None:
        mutator(sheet)
    path = tmp_path / "descriptive.xlsx"
    workbook.save(path)
    return path


def descriptive_workbook(rows, source_rows=None):
    """Build a validated in-memory survey workbook for payload behavior tests.

    Args:
        rows: Synthetic survey response rows written into the workbook fixture.
        source_rows: Optional source-row numbers retained with synthetic workbook rows.

    Returns:
        The validated in-memory workbook used to build descriptive payloads.
    """
    source_rows = source_rows or range(5, 5 + len(rows))
    return module.SurveyWorkbook(
        source_path="controlled.xlsx",
        source_sha256="a" * 64,
        worksheet="Survey responses",
        alias="SO2_2025",
        export_date="2026-03-13T07:22:45",
        header_row=4,
        responses=pd.DataFrame(
            [{**row, "source_row": source_row} for row, source_row in zip(rows, source_rows, strict=True)]
        ),
        total_data_rows=len(rows),
        excluded_blank_rows=0,
    )


def descriptive_schema(question):
    """Build the schema required for a controlled descriptive question.

    Args:
        question: Question definition used to construct the controlled schema.

    Returns:
        The controlled schema containing the supplied question.
    """
    return {
        "schema_version": "1",
        "input": {"worksheet": "Survey responses", "alias": "SO2_2025", "header_row": 4},
        "columns": {
            "respondent_context": ["Name of Institution", "Country"],
            "institution_column": "Name of Institution",
            "country_column": "Country",
            "administrative_exclusions": [],
            "administrative_exclusion_reasons": {},
        },
        "questions": [
            *[
                {
                    "question_id": f"parent_{index}", "column": column,
                    "question_type": "ordinal", "label": column,
                    "categories": list(dict.fromkeys([
                        "frequently",
                        *(
                            question.get("applicability", {}).get("values", [])
                            if question.get("applicability", {}).get("column") == column
                            else []
                        ),
                    ])),
                }
                for index, column in enumerate(question.get("parent_columns", []))
            ],
            question,
        ],
        "output": {"source_row_column": "source_row"},
    }


def payload_question(workbook, schema):
    """Return the one question in a controlled descriptive payload.

    Args:
        workbook: Synthetic workbook used to construct the descriptive payload.
        schema: Descriptive-report schema dictionary with question definitions and workbook-column mappings.

    Returns:
        The sole question extracted from the controlled payload.
    """
    return next(
        item for item in module.build_descriptive_payload(workbook, schema)["questions"]
        if item["question_id"] == schema["questions"][-1]["question_id"]
    )


def test_so2_modules_document_each_parameter_and_return_value():
    """SO2 helpers expose parameter and return semantics, including variadic inputs.

    Returns:
        None. SO2 helpers expose parameter and return semantics, including variadic inputs.
    """
    import ast
    import re

    for source_path in (WORKTREE / "so2_descriptive_report.py", WORKTREE / "survey-so2-directory.py"):
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        for function in (node for node in tree.body if isinstance(node, ast.FunctionDef)):
            docstring = ast.get_docstring(function, clean=False) or ""
            parameters = [
                argument.arg
                for argument in [*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs]
                if argument.arg not in {"self", "cls"}
            ]
            if function.args.vararg is not None:
                parameters.append(function.args.vararg.arg)
            if function.args.kwarg is not None:
                parameters.append(function.args.kwarg.arg)
            if parameters:
                assert "Args:" in docstring, (source_path.name, function.name)
                args_section = docstring.split("Args:", 1)[1].split("Returns:", 1)[0]
                for parameter in parameters:
                    assert re.search(rf"^        {re.escape(parameter)}:", args_section, re.MULTILINE), (
                        source_path.name,
                        function.name,
                        parameter,
                    )
            assert "Returns:" in docstring, (source_path.name, function.name)



def test_multi_choice_has_answered_selection_percentages_and_all_row_missing_percent():
    """Selections use answered rows while Missing always uses every response row.

    Returns:
        None. Selections use answered rows while Missing always uses every response row.
    """
    question = {
        "question_id": "systems",
        "column": "Systems",
        "question_type": "multi_choice",
        "label": "Systems",
        "categories": ["LIMS", "PACS"],
        "delimiter": ";",
    }
    workbook = descriptive_workbook([
        {"Name of Institution": "Alpha", "Country": "Austria", "Systems": "LIMS;PACS"},
        {"Name of Institution": "Beta", "Country": "Belgium", "Systems": "PACS"},
        {"Name of Institution": "Gamma", "Country": "Czech Republic", "Systems": ""},
    ])

    result = payload_question(workbook, descriptive_schema(question))

    assert result["population"] == {"N": 3, "A": 2, "M": 1, "blank_rows": 1}
    assert result["categories"] == [
        {"value": "LIMS", "count": 1, "percent_base": 2, "percent": 50.0},
        {"value": "PACS", "count": 2, "percent_base": 2, "percent": 100.0},
        {"value": "Missing", "count": 1, "percent_base": 3, "percent": pytest.approx(33.3333)},
    ]


def test_literal_duplicate_contributions_are_preserved_and_marked():
    """Repeated normalized respondents retain both literal source contributions.

    Returns:
        None. Repeated normalized respondents retain both literal source contributions.
    """
    question = {
        "question_id": "answer",
        "column": "Answer",
        "question_type": "single_choice",
        "label": "Answer",
        "categories": ["Yes", "No"],
    }
    workbook = descriptive_workbook([
        {"Name of Institution": " Alpha ", "Country": "Austria", "Answer": "Yes"},
        {"Name of Institution": "alpha", "Country": "austria", "Answer": "Yes"},
    ], source_rows=[5, 6])

    contributions = payload_question(workbook, descriptive_schema(question))["contributions"]

    assert [(row["source_row"], row["repeated_response"]) for row in contributions] == [
        (5, True), (6, True)
    ]
    assert contributions[0]["institution"] == " Alpha "


def test_free_text_preserves_missing_parent_and_parent_group():
    """Narrative rows preserve literal text and normalized missing parent values.

    Returns:
        None. Narrative rows preserve literal text and normalized missing parent values.
    """
    question = {
        "question_id": "other_barrier",
        "column": "Other barrier",
        "question_type": "free_text",
        "label": "Other barrier",
        "categories": [],
        "parent_columns": ["Barrier A", "Barrier B"],
    }
    workbook = descriptive_workbook([
        {
            "Name of Institution": "Alpha",
            "Country": "Austria",
            "Barrier A": "frequently",
            "Barrier B": "",
            "Other barrier": "Need legal support",
        }
    ])

    row = payload_question(workbook, descriptive_schema(question))["free_text_rows"][0]

    assert row["parent_answers"] == [
        {"column": "Barrier A", "value": "frequently"},
        {"column": "Barrier B", "value": "Missing"},
    ]
    assert row["text"] == "Need legal support"



def test_free_text_context_keeps_only_its_configured_parent_selection():
    """A follow-up does not repeat unrelated multi-choice parent selections.

    Returns:
        None. A follow-up does not repeat unrelated multi-choice parent selections.
    """
    question = {
        "question_id": "standards_other",
        "column": "Standards",
        "question_type": "free_text",
        "label": "Standards",
        "categories": [],
        "parent_columns": ["Terminologies"],
        "parent_context_values": {
            "Terminologies": ["Other standards (please specify):"],
        },
    }
    workbook = descriptive_workbook([{
        "Name of Institution": "Alpha",
        "Country": "Austria",
        "Terminologies": "ICD-9 with national modifications;HPO;Other standards (please specify):",
        "Standards": "ATC, mzML",
    }])
    schema = descriptive_schema(question)
    schema["questions"][0].update({
        "question_type": "multi_choice",
        "categories": [
            "ICD-9 with national modifications", "HPO", "Other standards (please specify):",
        ],
        "delimiter": ";",
    })

    result = payload_question(workbook, schema)

    assert result["free_text_rows"][0]["parent_answers"] == [{
        "column": "Terminologies", "value": "Other standards (please specify):",
    }]
    assert result["free_text_rows"][0]["raw_parent_answers"] == [{
        "column": "Terminologies",
        "value": "ICD-9 with national modifications;HPO;Other standards (please specify):",
    }]
    assert result["diagnostics"]["unmatched_parent_context"] == []


def test_free_text_context_retains_unmatched_text_as_a_diagnostic():
    """A child response is retained when its configured parent trigger is absent.

    Returns:
        None. A child response is retained when its configured parent trigger is absent.
    """
    question = {
        "question_id": "other_system",
        "column": "Other system",
        "question_type": "free_text",
        "label": "Other system",
        "categories": [],
        "parent_columns": ["Systems"],
        "parent_context_values": {"Systems": ["Other (please specify):"]},
    }
    workbook = descriptive_workbook([{
        "Name of Institution": "Alpha", "Country": "Austria",
        "Systems": "Named system", "Other system": "Unexpected narrative",
    }])
    schema = descriptive_schema(question)
    schema["questions"][0].update({
        "question_type": "multi_choice",
        "categories": ["Named system", "Other (please specify):"],
        "delimiter": ";",
    })

    result = payload_question(workbook, schema)

    assert result["free_text_rows"][0]["text"] == "Unexpected narrative"
    assert result["free_text_rows"][0]["parent_answers"] == [
        {"column": "Systems", "value": "Not selected"},
    ]
    assert result["free_text_rows"][0]["raw_parent_answers"] == [
        {"column": "Systems", "value": "Named system"},
    ]
    assert result["diagnostics"]["unmatched_parent_context"] == [
        {"source_row": 5, "columns": ["Systems"]},
    ]


def test_schema_rejects_unknown_free_text_parent_context_values():
    """Context filters may reference only declared parent columns and values.

    Returns:
        None. Context filters may reference only declared parent columns and values.
    """
    question = {
        "question_id": "other_system",
        "column": "Other system",
        "question_type": "free_text",
        "label": "Other system",
        "categories": [],
        "parent_columns": ["Systems"],
        "parent_context_values": {"Systems": ["Not a category"]},
    }
    schema = descriptive_schema(question)
    schema["questions"][0].update({
        "question_type": "multi_choice", "categories": ["Named system"], "delimiter": ";",
    })

    with pytest.raises(module.InputError, match="parent_context_values value.*Not a category"):
        module.validate_descriptive_schema(
            schema, ["Name of Institution", "Country", "Systems", "Other system"]
        )


def test_schema_rejects_empty_or_non_free_text_parent_context_filters():
    """Semantic context filters are nonempty metadata exclusive to free-text follow-ups.

    Returns:
        None. Semantic context filters are nonempty metadata exclusive to free-text follow-ups.
    """
    structured = {
        "question_id": "systems",
        "column": "Systems",
        "question_type": "single_choice",
        "label": "Systems",
        "categories": ["Yes"],
        "parent_context_values": {"Systems": ["Yes"]},
    }
    with pytest.raises(module.InputError, match="only for free-text"):
        module.validate_descriptive_schema(
            descriptive_schema(structured), ["Name of Institution", "Country", "Systems"]
        )

    child = {
        "question_id": "other", "column": "Other", "question_type": "free_text",
        "label": "Other", "categories": [], "parent_columns": ["Gate"],
        "parent_context_values": {"Gate": []},
    }
    with pytest.raises(module.InputError, match="must not be empty"):
        module.validate_descriptive_schema(
            descriptive_schema(child), ["Name of Institution", "Country", "Gate", "Other"]
        )

def test_blank_conditional_answer_stays_blank_when_applicability_is_unknown():
    """A blank answer is not inferred as inapplicable without explicit routing metadata.

    Returns:
        None. A blank answer is not inferred as inapplicable without explicit routing metadata.
    """
    question = {
        "question_id": "conditional",
        "column": "Conditional",
        "question_type": "single_choice",
        "label": "Conditional",
        "categories": ["Yes", "No"],
    }
    workbook = descriptive_workbook([
        {"Name of Institution": "Alpha", "Country": "Austria", "Conditional": ""}
    ])

    result = payload_question(workbook, descriptive_schema(question))

    assert result["applicability"] == {"status": "unknown"}
    assert result["population"]["blank_rows"] == 1


def test_multi_choice_preserves_unexpected_literals_and_sorts_all_contributions():
    """Multi-select evidence remains literal, deduplicated, diagnosed, and ordered.

    Returns:
        None. Multi-select evidence remains literal, deduplicated, diagnosed, and ordered.
    """
    question = {
        "question_id": "systems",
        "column": "Systems",
        "question_type": "multi_choice",
        "label": "Systems",
        "categories": ["LIMS", "PACS"],
        "delimiter": ";",
    }
    workbook = descriptive_workbook(
        [
            {"Name of Institution": "Zeta", "Country": "Sweden", "Systems": "PACS;LIMS;PACS;Odd"},
            {"Name of Institution": "Beta", "Country": "Austria", "Systems": "Odd"},
            {"Name of Institution": "Alpha", "Country": "Belgium", "Systems": ""},
            {"Name of Institution": "Alpha", "Country": "Austria", "Systems": "LIMS"},
        ],
        source_rows=[8, 5, 6, 7],
    )

    result = payload_question(workbook, descriptive_schema(question))

    assert result["population"] == {"N": 4, "A": 3, "M": 1, "blank_rows": 1}
    assert result["categories"] == [
        {"value": "LIMS", "count": 2, "percent_base": 3, "percent": pytest.approx(66.6667)},
        {"value": "PACS", "count": 1, "percent_base": 3, "percent": pytest.approx(33.3333)},
        {"value": "Odd", "count": 2, "percent_base": 3, "percent": pytest.approx(66.6667)},
        {"value": "Missing", "count": 1, "percent_base": 4, "percent": 25.0},
    ]
    assert [row["value"] for row in result["contributions"]] == [
        "LIMS", "LIMS", "PACS", "Odd", "Odd", "Missing"
    ]
    assert [row["source_row"] for row in result["contributions"]] == [7, 8, 8, 5, 8, 6]
    assert result["diagnostics"] == {
        "duplicate_selections": [{"source_row": 8, "values": ["PACS"]}],
        "unexpected_selections": [
            {"source_row": 5, "values": ["Odd"]},
            {"source_row": 8, "values": ["Odd"]},
        ],
        "contradictory_selections": [],
    }
    assert result["pie_categories"][-1]["excluded_from_chart"] is True


def test_declared_applicability_separates_skips_unanswered_and_out_of_route_answers():
    """Declared routing exposes row states without discarding any submitted answer.

    Returns:
        None. Declared routing exposes row states without discarding any submitted answer.
    """
    question = {
        "question_id": "conditional",
        "column": "Conditional",
        "question_type": "single_choice",
        "label": "Conditional",
        "categories": ["Yes", "No"],
        "parent_columns": ["Gate"],
        "applicability": {"column": "Gate", "values": ["Yes"]},
    }
    workbook = descriptive_workbook(
        [
            {"Name of Institution": "Alpha", "Country": "Austria", "Gate": "Yes", "Conditional": ""},
            {"Name of Institution": "Beta", "Country": "Belgium", "Gate": "No", "Conditional": ""},
            {"Name of Institution": "Gamma", "Country": "Czech Republic", "Gate": "No", "Conditional": "No"},
            {"Name of Institution": "Delta", "Country": "Denmark", "Gate": "Yes", "Conditional": "Yes"},
        ]
    )

    result = payload_question(workbook, descriptive_schema(question))

    assert result["applicability"] == {
        "status": "evaluated",
        "column": "Gate",
        "values": ["Yes"],
        "applicable_rows": 2,
        "inapplicable_rows": 2,
        "eligible_unanswered_rows": 1,
        "structurally_skipped_rows": 1,
        "eligibility_unknown_rows": 0,
        "out_of_route_answered_rows": 1,
    }
    assert result["population"] == {"N": 4, "A": 2, "M": 2, "blank_rows": 2}
    assert [(row["value"], row["source_row"]) for row in result["contributions"]] == [
        ("Yes", 8), ("No", 7), ("Missing", 5), ("Missing", 6)
    ]


def test_blank_declared_applicability_value_is_unknown_not_inapplicable():
    """Blank routing metadata is reported as unknown rather than a structural skip.

    Returns:
        None. Blank routing metadata is reported as unknown rather than a structural skip.
    """
    question = {
        "question_id": "conditional",
        "column": "Conditional",
        "question_type": "single_choice",
        "label": "Conditional",
        "categories": ["Yes", "No"],
        "parent_columns": ["Gate"],
        "applicability": {"column": "Gate", "values": ["Yes"]},
    }
    workbook = descriptive_workbook([
        {"Name of Institution": "Alpha", "Country": "Austria", "Gate": "  ", "Conditional": ""}
    ])

    result = payload_question(workbook, descriptive_schema(question))

    assert result["applicability"] == {
        "status": "evaluated",
        "column": "Gate",
        "values": ["Yes"],
        "applicable_rows": 0,
        "inapplicable_rows": 0,
        "eligible_unanswered_rows": 0,
        "structurally_skipped_rows": 0,
        "eligibility_unknown_rows": 1,
        "out_of_route_answered_rows": 0,
    }


def test_applicability_matches_a_selection_inside_multi_choice_parent():
    """A routing value may be one selection in a delimiter-separated parent answer.

    Returns:
        None. A routing value may be one selection in a delimiter-separated parent answer.
    """
    question = {
        "question_id": "q_020_exchange",
        "column": "Exchange",
        "question_type": "multi_choice",
        "label": "Exchange",
        "categories": ["No", "Yes"],
        "delimiter": ";",
        "parent_columns": ["Standards"],
        "applicability": {"column": "Standards", "values": ["HL7 FHIR"]},
    }
    workbook = descriptive_workbook([{
        "Name of Institution": "Alpha",
        "Country": "Austria",
        "Standards": "MIABIS;HL7 FHIR",
        "Exchange": "Yes",
    }])
    schema = descriptive_schema(question)
    schema["questions"][0].update({
        "question_type": "multi_choice",
        "categories": ["MIABIS", "HL7 FHIR"],
        "delimiter": ";",
    })

    result = payload_question(workbook, schema)

    assert result["applicability"]["applicable_rows"] == 1
    assert result["applicability"]["inapplicable_rows"] == 0
    assert result["applicability"]["out_of_route_answered_rows"] == 0


def test_schema_rejects_invalid_applicability_references_and_values():
    """Routing rules must reference declared questions and canonical parent values.

    Returns:
        None. Routing rules must reference declared questions and canonical parent values.
    """
    question = {
        "question_id": "conditional",
        "column": "Conditional",
        "question_type": "single_choice",
        "label": "Conditional",
        "categories": ["Yes", "No"],
        "parent_columns": ["Gate"],
        "applicability": {"column": "Missing gate", "values": ["Yes"]},
    }
    schema = descriptive_schema(question)
    columns = ["Name of Institution", "Country", "Gate", "Conditional"]

    with pytest.raises(module.InputError, match="applicability column.*declared question"):
        module.validate_descriptive_schema(schema, columns)

    question["applicability"] = {"column": "Gate", "values": ["Maybe"]}
    schema = descriptive_schema(question)
    schema["questions"][0]["categories"] = ["Yes", "No"]

    with pytest.raises(module.InputError, match="applicability value.*Maybe.*Gate"):
        module.validate_descriptive_schema(schema, columns)


def test_multi_choice_exclusive_category_combination_is_diagnosed():
    """Mutually exclusive selections remain counted and are traceable as contradictions.

    Returns:
        None. Mutually exclusive selections remain counted and are traceable as contradictions.
    """
    question = {
        "question_id": "q_020_exchange",
        "column": "Exchange",
        "question_type": "multi_choice",
        "label": "Exchange",
        "categories": ["No", "Yes - national", "Yes - international"],
        "delimiter": ";",
        "exclusive_categories": ["No"],
    }
    workbook = descriptive_workbook([
        {
            "Name of Institution": "Alpha",
            "Country": "Austria",
            "Exchange": "No;Yes - national",
        }
    ])

    result = payload_question(workbook, descriptive_schema(question))

    assert result["diagnostics"]["contradictory_selections"] == [{
        "source_row": 5,
        "exclusive_values": ["No"],
        "values": ["No", "Yes - national"],
    }]
    assert [(item["value"], item["count"]) for item in result["categories"]] == [
        ("No", 1), ("Yes - national", 1), ("Yes - international", 0), ("Missing", 0)
    ]


def test_schema_rejects_invalid_exclusive_categories():
    """Only multi-choice questions may declare canonical mutually exclusive values.

    Returns:
        None. Only multi-choice questions may declare canonical mutually exclusive values.
    """
    question = {
        "question_id": "q_020_exchange",
        "column": "Exchange",
        "question_type": "multi_choice",
        "label": "Exchange",
        "categories": ["No", "Yes"],
        "delimiter": ";",
        "exclusive_categories": ["Unknown"],
    }
    schema = descriptive_schema(question)

    with pytest.raises(module.InputError, match="exclusive categor.*Unknown"):
        module.validate_descriptive_schema(
            schema, ["Name of Institution", "Country", "Exchange"]
        )


def test_payload_records_schema_provenance_and_free_text_parent_inconsistencies():
    """Payload provenance and narrative diagnostics make later rendering self-contained.

    Returns:
        None. Payload provenance and narrative diagnostics make later rendering self-contained.
    """
    question = {
        "question_id": "other_barrier",
        "column": "Other barrier",
        "question_type": "free_text",
        "label": "Other barrier",
        "categories": [],
        "parent_columns": ["Barrier A"],
    }
    workbook = descriptive_workbook(
        [
            {"Name of Institution": "Alpha", "Country": "Austria", "Barrier A": "unexpected", "Other barrier": "Text A"},
            {"Name of Institution": "Beta", "Country": "Belgium", "Barrier A": "", "Other barrier": "Text B"},
        ]
    )
    schema = descriptive_schema(question)

    payload = module.build_descriptive_payload(workbook, schema)
    result = payload_question(workbook, schema)

    assert payload["payload_type"] == "so2_descriptive_statistics"
    assert payload["payload_version"] == "1"
    assert payload["provenance"] == {
        "source_path": "controlled.xlsx",
        "source_sha256": "a" * 64,
        "worksheet": "Survey responses",
        "alias": "SO2_2025",
        "export_date": "2026-03-13T07:22:45",
        "header_row": 4,
        "total_data_rows": 2,
        "excluded_blank_rows": 0,
        "included_response_rows": 2,
        "schema_version": "1",
    }
    assert result["diagnostics"] == {
        "duplicate_selections": [],
        "unexpected_selections": [],
        "contradictory_selections": [],
        "missing_parent_answers": [{"source_row": 6, "columns": ["Barrier A"]}],
        "unmatched_parent_context": [],
        "unexpected_parent_answers": [{
            "source_row": 5,
            "values": [{"column": "Barrier A", "value": "unexpected"}],
        }],
    }


def test_free_text_parent_diagnostics_parse_multi_choice_parent_answers():
    """A declared multi-choice parent accepts its delimiter-separated selections.

    Returns:
        None. A declared multi-choice parent accepts its delimiter-separated selections.
    """
    question = {
        "question_id": "other_system",
        "column": "Other system",
        "question_type": "free_text",
        "label": "Other system",
        "categories": [],
        "parent_columns": ["Systems"],
    }
    workbook = descriptive_workbook([
        {
            "Name of Institution": "Alpha",
            "Country": "Austria",
            "Systems": "A;B",
            "Other system": "Custom system",
        }
    ])
    schema = descriptive_schema(question)
    schema["questions"][0].update({
        "question_type": "multi_choice",
        "categories": ["A", "B"],
        "delimiter": ";",
    })

    result = payload_question(workbook, schema)

    assert result["diagnostics"]["unexpected_parent_answers"] == []


def wrong_alias_row(sheet):
    """Break the row-1 alias envelope field.

    Args:
        sheet: OpenPyXL worksheet mutated to simulate the service-envelope defect.

    Returns:
        None. Break the row-1 alias envelope field.
    """
    sheet.cell(1, 1, "Wrong label")


def missing_export_date(sheet):
    """Break the row-2 export-date envelope field.

    Args:
        sheet: OpenPyXL worksheet mutated to simulate the service-envelope defect.

    Returns:
        None. Break the row-2 export-date envelope field.
    """
    sheet.cell(2, 2).value = None


def invalid_export_date(sheet):
    """Break the datetime row-2 export-date envelope field.

    Args:
        sheet: OpenPyXL worksheet mutated to simulate the service-envelope defect.

    Returns:
        None. Break the datetime row-2 export-date envelope field.
    """
    sheet.cell(2, 2, "not-a-date")


def nonblank_separator(sheet):
    """Break the required blank separator row.

    Args:
        sheet: OpenPyXL worksheet mutated to simulate the service-envelope defect.

    Returns:
        None. Break the required blank separator row.
    """
    sheet.cell(3, 1, "not blank")


def wrong_header(sheet):
    """Break the first cell of the row-4 header row.

    Args:
        sheet: OpenPyXL worksheet mutated to simulate the service-envelope defect.

    Returns:
        None. Break the first cell of the row-4 header row.
    """
    sheet.cell(4, 1, "Institution")


def test_reader_preserves_service_metadata_and_only_response_rows(tmp_path):
    """Reader preserves service provenance and excludes blank data records.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Reader preserves service provenance and excludes blank data records.
    """
    workbook = write_descriptive_workbook(
        tmp_path,
        rows=[
            {"Name of Institution": "Alpha", "Country": "Austria"},
            {"Creation date": "2026-01-01", "Last update": "2026-01-02"},
            {},
        ],
    )

    result = module.read_descriptive_workbook(workbook, minimal_schema())

    assert result.alias == "SO2_2025"
    assert result.export_date == "2026-03-13T07:22:45"
    assert result.header_row == 4
    assert result.worksheet == "Survey responses"
    assert result.responses["Name of Institution"].tolist() == ["Alpha"]
    assert result.responses["source_row"].tolist() == [5]
    assert result.total_data_rows == 3
    assert result.excluded_blank_rows == 2
    assert len(result.source_sha256) == 64



@pytest.mark.skipif(
    not PRODUCTION_WORKBOOK.exists(),
    reason=f"Production SO2 workbook is unavailable at {PRODUCTION_WORKBOOK}",
)
def test_reader_reads_actual_production_workbook_envelope():
    """Reader accepts the service's labeled production envelope without Directory access.

    Returns:
        None. Reader accepts the service's labeled production envelope without Directory access.
    """
    result = module.read_descriptive_workbook(
        PRODUCTION_WORKBOOK, module.load_descriptive_schema(PRODUCTION_SCHEMA)
    )

    assert result.alias == "SO2_2025"
    assert result.export_date == "2026-03-13T07:22:45"
    assert result.header_row == 4
    assert result.worksheet == "Content"
@pytest.mark.parametrize(
    ("mutator", "message"),
    [
        (wrong_alias_row, "row 1"),
        (missing_export_date, "row 2"),
        (invalid_export_date, "row 2"),
        (nonblank_separator, "row 3"),
        (wrong_header, "header row 4"),
    ],
)
def test_reader_rejects_invalid_service_envelope(tmp_path, mutator, message):
    """Reader rejects each service-envelope row when it is malformed.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        mutator: Callback that applies the targeted malformed-workbook mutation.
        message: Expected diagnostic substring asserted for the invalid input.

    Returns:
        None. Reader rejects each service-envelope row when it is malformed.
    """
    with pytest.raises(module.InputError, match=message):
        module.read_descriptive_workbook(
            write_descriptive_workbook(tmp_path, mutator=mutator), minimal_schema()
        )


def test_reader_converts_corrupt_xlsx_to_input_error(tmp_path):
    """Reader reports a non-ZIP XLSX file as a user-facing input error.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Reader reports a non-ZIP XLSX file as a user-facing input error.
    """
    workbook = tmp_path / "corrupt.xlsx"
    workbook.write_bytes(b"not a ZIP workbook")

    with pytest.raises(module.InputError, match="Could not open descriptive workbook"):
        module.read_descriptive_workbook(workbook, minimal_schema())


def test_reader_rejects_missing_schema_fields(tmp_path):
    """Reader reports incomplete schemas as actionable input errors.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Reader reports incomplete schemas as actionable input errors.
    """
    schema = minimal_schema()
    del schema["input"]

    with pytest.raises(module.InputError, match="input"):
        module.read_descriptive_workbook(write_descriptive_workbook(tmp_path), schema)


def test_schema_rejects_missing_or_unclassified_columns():
    """Schema cannot omit a source column or declare one that is absent.

    Returns:
        None. Schema cannot omit a source column or declare one that is absent.
    """
    with pytest.raises(module.InputError, match="unclassified source column"):
        module.validate_descriptive_schema(
            minimal_schema(), HEADERS + ["Extra"]
        )
    with pytest.raises(module.InputError, match="declared column is absent"):
        module.validate_descriptive_schema(
            minimal_schema(), ["Name of Institution", "Country"]
        )


def test_schema_rejects_duplicate_classification_and_invalid_question_values():
    """Schema requires one classification per column and valid question fields.

    Returns:
        None. Schema requires one classification per column and valid question fields.
    """
    schema = minimal_schema()
    schema["columns"]["respondent_context"].append("Digital maturity")
    with pytest.raises(module.InputError, match="classified more than once"):
        module.validate_descriptive_schema(schema, HEADERS)

    schema = minimal_schema()
    schema["questions"][0]["question_type"] = "numeric"
    with pytest.raises(module.InputError, match="question_type"):
        module.validate_descriptive_schema(schema, HEADERS)



@pytest.mark.parametrize(
    "field",
    ["institution_column", "country_column", "administrative_exclusion_reasons"],
)
def test_schema_requires_shared_context_and_named_administrative_reasons(field):
    """Schema names report-wide context columns and every administrative exclusion reason.

    Args:
        field: Schema field selected for the parameterized validation case.

    Returns:
        None. Schema names report-wide context columns and every administrative exclusion reason.
    """
    schema = minimal_schema()
    del schema["columns"][field]

    with pytest.raises(module.InputError, match=field):
        module.validate_descriptive_schema(schema, HEADERS)

    schema = minimal_schema()
    del schema["columns"]["administrative_exclusion_reasons"]["Last update"]
    with pytest.raises(module.InputError, match="Last update"):
        module.validate_descriptive_schema(schema, HEADERS)


def test_schema_rejects_free_text_parent_that_is_not_a_question_column():
    """Free-text parents must resolve to declared question columns.

    Returns:
        None. Free-text parents must resolve to declared question columns.
    """
    schema = minimal_schema()
    schema["questions"][0].update({
        "question_type": "free_text",
        "categories": [],
        "parent_columns": ["Name of Institution"],
    })

    with pytest.raises(module.InputError, match="free_text parent.*question column"):
        module.validate_descriptive_schema(schema, HEADERS)

def test_schema_rejects_absent_parent_column():
    """Question parent references must name an existing source column.

    Returns:
        None. Question parent references must name an existing source column.
    """
    schema = minimal_schema()
    schema["questions"][0]["parent_columns"] = ["Missing parent"]

    with pytest.raises(module.InputError, match="declared column is absent"):
        module.validate_descriptive_schema(schema, HEADERS)


def test_load_schema_rejects_duplicate_json_keys_and_invalid_output(tmp_path):
    """Schema loading rejects ambiguous JSON and unusable output provenance.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Schema loading rejects ambiguous JSON and unusable output provenance.
    """
    duplicate_keys = tmp_path / "duplicate-keys.json"
    duplicate_keys.write_text('{"schema_version": "1", "schema_version": "1"}')
    with pytest.raises(module.InputError, match="duplicate JSON key"):
        module.load_descriptive_schema(duplicate_keys)

    schema = minimal_schema()
    schema["output"] = {"source_row_column": "Name of Institution"}
    with pytest.raises(module.InputError, match="output.source_row_column"):
        module.validate_descriptive_schema(schema, HEADERS)


def test_schema_returns_frozen_question_definitions():
    """Validated questions expose the stable immutable public data class.

    Returns:
        None. Validated questions expose the stable immutable public data class.
    """
    questions = module.validate_descriptive_schema(minimal_schema(), HEADERS)

    assert questions[0] == module.QuestionDefinition(
        question_id="digital_maturity",
        column="Digital maturity",
        question_type="ordinal",
        label="Digital maturity",
        categories=("Low", "High"),
        delimiter=None,
        parent_columns=(),
        applicability=None,
    )
    with pytest.raises(AttributeError):
        questions[0].label = "Changed"


def test_nonblank_response_row_ignores_administrative_values():
    """Creation and update timestamps alone never create a response record.

    Returns:
        None. Creation and update timestamps alone never create a response record.
    """
    pandas = pytest.importorskip("pandas")
    row = pandas.Series(
        {
            "Name of Institution": " ",
            "Country": None,
            "Creation date": "2026-01-01",
            "Last update": "2026-01-02",
            "Digital maturity": "\t",
        }
    )

    assert not module.is_nonblank_response_row(
        row, ["Name of Institution", "Country", "Digital maturity"]
    )


def read_row_four_headers(workbook_path):
    """Return the exact production workbook row-4 headers.

    Args:
        workbook_path: Existing XLSX opened read-only; the active sheet's fourth row supplies the headers.

    Returns:
        Cell values in worksheet column order, including blank header cells.
    """
    workbook = openpyxl.load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        return [cell.value for cell in workbook.active[4]]
    finally:
        workbook.close()


def questions_by_column(schema):
    """Index raw schema questions by their explicit source header.

    Args:
        schema: Descriptive-report schema dictionary with question definitions and workbook-column mappings.

    Returns:
        Worksheet-column-label-to-question-definition dictionary from schema["questions"].
    """
    return {question["column"]: question for question in schema["questions"]}


def write_association_registry(tmp_path, definitions):
    """Write one controlled association registry for loader validation tests.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        definitions: Association definitions supplied to the registry validation case.

    Returns:
        Path to association-registry.json with schema version 1 and the supplied definitions.
    """
    path = tmp_path / "association-registry.json"
    path.write_text(json.dumps({"schema_version": "1", "definitions": definitions}), encoding="utf-8")
    return path


def association_definition(**overrides):
    """Return a syntactically valid association definition fixture.

    Args:
        **overrides: Field overrides merged into the synthetic descriptive-report fixture.

    Returns:
        The controlled association definition fixture used by association-rendering tests.
    """
    definition = {
        "definition_id": "returned_data_policy",
        "row_question_id": "q_094",
        "column_question_id": "q_097",
        "row_form_uid": "row-uid",
        "column_form_uid": "column-uid",
        "row_categories": ["No", "Yes"],
        "column_categories": ["No", "Yes"],
        "mode": "default",
        "title": "Returned-data experience versus policy/workflow",
        "interpretation": "Describes submitted response rows without implying causation.",
        "conditional_summary": True,
    }
    definition.update(overrides)
    return definition


def production_questions_by_id():
    """Return validated production questions indexed by their stable schema identifiers.

    Returns:
        Question-ID-to-definition dictionary from the committed production descriptive schema.
    """
    schema = module.load_descriptive_schema(PRODUCTION_SCHEMA)
    headers = [
        *schema["columns"]["respondent_context"],
        *schema["columns"]["administrative_exclusions"],
        *(question["column"] for question in schema["questions"]),
    ]
    questions = module.validate_descriptive_schema(schema, headers)
    return {question.question_id: question for question in questions}


def test_production_association_registry_has_exact_default_and_exploratory_pairs():
    """The checked-in registry contains only the approved association pairs.

    Returns:
        None. The checked-in registry contains only the approved association pairs.
    """
    definitions = module.load_association_heatmap_registry(ASSOCIATION_REGISTRY)
    module.validate_association_definitions(definitions, production_questions_by_id())

    assert [(item.row_question_id, item.column_question_id, item.mode) for item in definitions] == [
        (
            "q_058_how_would_you_rate_your_repository_s_technical_readiness_for_integrating",
            "q_061_how_would_you_rate_your_biobank_s_quality_management_system_qms_readines",
            "default",
        ),
        (
            "q_085_do_you_currently_have_sufficient_it_personnel_e_g_0_2_fte_of_a_data_expe",
            "q_086_does_your_organisation_have_the_necessary_infrastructure_to_host_and_mai",
            "default",
        ),
        (
            "q_053_are_sample_related_data_collected_in_an_automated_way_e_g_directly_from_",
            "q_057_does_your_system_automatically_track_changes_made_to_traceability_or_pro",
            "default",
        ),
        (
            "q_094_have_data_been_previously_returned_to_you",
            "q_097_do_you_have_a_policy_or_workflow_for_returned_data_from_researchers_usin",
            "default",
        ),
        (
            "q_063_what_types_of_legal_barriers_have_you_faced_data_protection_regulations_",
            "q_066_what_types_of_legal_barriers_have_you_faced_cross_border_data_sharing_re",
            "exploratory",
        ),
    ]


@pytest.mark.parametrize(
    ("definitions", "message"),
    [
        ([association_definition(), association_definition(definition_id="second")], "duplicate unordered question pair"),
        ([association_definition(mode="unsupported")], "unknown mode"),
        ([association_definition(title=" ")], "nonblank string"),
        ([association_definition(row_categories=["No|maybe", "Yes"])], "must not contain"),
    ],
)
def test_association_registry_loader_rejects_invalid_syntactic_definitions(
    tmp_path, definitions, message
):
    """Registry loading validates only the JSON contract available without a schema.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        definitions: Association definitions supplied to the registry validation case.
        message: Expected diagnostic substring asserted for the invalid input.

    Returns:
        None. Registry loading validates only the JSON contract available without a schema.
    """
    registry = write_association_registry(tmp_path, definitions)

    with pytest.raises(module.InputError, match=message):
        module.load_association_heatmap_registry(registry)


def test_association_registry_validation_rejects_contact_question_uid_and_category_drift(tmp_path):
    """Schema-aware validation rejects semantically unsafe or stale pair definitions.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Schema-aware validation rejects semantically unsafe or stale pair definitions.
    """
    questions = production_questions_by_id()
    registry = write_association_registry(
        tmp_path,
        [association_definition(
            row_question_id="q_094_have_data_been_previously_returned_to_you",
            column_question_id=(
                "q_111_we_may_wish_to_follow_up_with_some_participants_to_learn_more_about_spec"
            ),
            row_form_uid="e06ab430-eccd-b2f5-b971-084cfba02604",
            column_form_uid="bea118d8-b922-84c9-ceb1-9d3ec6ec9c5b",
        )],
    )
    with pytest.raises(module.InputError, match="single_choice or ordinal"):
        module.validate_association_definitions(
            module.load_association_heatmap_registry(registry), questions
        )

    registry = write_association_registry(
        tmp_path,
        [association_definition(
            row_question_id="q_094_have_data_been_previously_returned_to_you",
            column_question_id=(
                "q_097_do_you_have_a_policy_or_workflow_for_returned_data_from_researchers_usin"
            ),
            row_form_uid="stale-uid",
            column_form_uid="dabf1c1e-bc95-b216-5d2a-90f5df380b63",
        )],
    )
    with pytest.raises(module.InputError, match="form UID"):
        module.validate_association_definitions(
            module.load_association_heatmap_registry(registry), questions
        )

    registry = write_association_registry(
        tmp_path,
        [association_definition(
            row_question_id="q_094_have_data_been_previously_returned_to_you",
            column_question_id=(
                "q_097_do_you_have_a_policy_or_workflow_for_returned_data_from_researchers_usin"
            ),
            row_form_uid="e06ab430-eccd-b2f5-b971-084cfba02604",
            column_form_uid="dabf1c1e-bc95-b216-5d2a-90f5df380b63",
            row_categories=["Yes", "No"],
        )],
    )
    with pytest.raises(module.InputError, match="category sequence"):
        module.validate_association_definitions(
            module.load_association_heatmap_registry(registry), questions
        )


def association_question(question_id, column, categories, applicability=None, form_uid=""):
    """Return one controlled structured question for association-pair tests.

    Args:
        question_id: Question identifier assigned to the synthetic association question.
        column: Workbook column associated with the controlled survey question.
        categories: Allowed response categories assigned to the controlled question.
        applicability: Applicability rule assigned to the controlled question.
        form_uid: Stable form identifier assigned to the controlled survey question.

    Returns:
        The controlled association question fixture used by association-rendering tests.
    """
    return module.QuestionDefinition(
        question_id=question_id,
        column=column,
        question_type="single_choice",
        label=column,
        categories=tuple(categories),
        delimiter=None,
        parent_columns=(),
        applicability=applicability,
        form_uid=form_uid,
    )


def controlled_association_definitions():
    """Return approved controlled pairs with stable category order.

    Returns:
        Tuple of returned-data/policy and routed-row/column heatmap definitions,
        both ordered No then Yes; only the first enables a conditional summary.
    """
    return (
        module.AssociationHeatmapDefinition(
            definition_id="returned_data_policy",
            row_question_id="returned_data",
            column_question_id="policy",
            row_form_uid="returned-data-uid",
            column_form_uid="policy-uid",
            row_categories=("No", "Yes"),
            column_categories=("No", "Yes"),
            mode="default",
            title="Returned data versus policy",
            interpretation="Describes submitted responses.",
            conditional_summary=True,
        ),
        module.AssociationHeatmapDefinition(
            definition_id="routed_pair",
            row_question_id="routed_row",
            column_question_id="routed_column",
            row_form_uid="routed-row-uid",
            column_form_uid="routed-column-uid",
            row_categories=("No", "Yes"),
            column_categories=("No", "Yes"),
            mode="default",
            title="Routed pair",
            interpretation="Describes submitted responses.",
            conditional_summary=False,
        ),
    )


def controlled_association_questions():
    """Return controlled pair questions including one independently routed axis.

    Returns:
        Question-ID-to-QuestionSpec lookup for the synthetic association test fields.
    """
    return {
        "returned_data": association_question("returned_data", "Returned data", ["No", "Yes"], form_uid="returned-data-uid"),
        "policy": association_question("policy", "Policy", ["No", "Yes"], form_uid="policy-uid"),
        "routing": association_question("routing", "Routing", ["No", "Yes"]),
        "routed_row": association_question(
            "routed_row", "Routed row", ["No", "Yes"],
            {"column": "Routing", "values": ["Yes"]}, "routed-row-uid",
        ),
        "routed_column": association_question("routed_column", "Routed column", ["No", "Yes"], form_uid="routed-column-uid"),
    }


def canonical_association_definitions_sha256(definitions):
    """Return the canonical association-definition digest expected by the renderer.

    Args:
        definitions: Association definitions supplied to the registry validation case.

    Returns:
        The SHA-256 digest of the canonical serialized association definitions.
    """
    serialized = [module._association_definition_payload(definition) for definition in definitions]
    return sha256(
        json.dumps(serialized, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ).hexdigest()


def test_pairing_uses_original_source_row_and_preserves_missing_states():
    """Association vectors retain only source rows and do not pair by respondent context.

    Returns:
        None. Association vectors retain only source rows and do not pair by respondent context.
    """
    responses = pd.DataFrame([
        {"source_row": 8, "Returned data": "Yes", "Policy": "Yes", "Country": "Austria", "Institution": "Alpha", "Free text": "private"},
        {"source_row": 5, "Returned data": "No", "Policy": "Yes", "Country": "Belgium", "Institution": "Beta", "Free text": "private"},
        {"source_row": 7, "Returned data": "Yes", "Policy": "", "Country": "Croatia", "Institution": "Gamma", "Free text": "private"},
    ])

    pair = module.build_association_heatmap_payload(
        controlled_association_definitions()[:1], responses, controlled_association_questions(), "source_row"
    )["returned_data_policy"]

    assert pair["paired_denominator"] == 2
    assert pair["cells"] == {"No|No": 0, "No|Yes": 1, "Yes|No": 0, "Yes|Yes": 1}
    assert pair["diagnostics"]["eligible_missing_rows"] == [7]
    assert pair["vectors"] == [
        {"source_row": 8, "row_state": "answered", "row_value": "Yes", "column_state": "answered", "column_value": "Yes"},
        {"source_row": 5, "row_state": "answered", "row_value": "No", "column_state": "answered", "column_value": "Yes"},
        {"source_row": 7, "row_state": "answered", "row_value": "Yes", "column_state": "missing", "column_value": None},
    ]


def test_inapplicable_and_out_of_route_answers_are_not_complete_case_observations():
    """A routed blank and routed answer remain distinct and are excluded from cells.

    Returns:
        None. A routed blank and routed answer remain distinct and are excluded from cells.
    """
    responses = pd.DataFrame([
        {"source_row": 2, "Routing": "Yes", "Routed row": "Yes", "Routed column": "No"},
        {"source_row": 3, "Routing": "No", "Routed row": "", "Routed column": "Yes"},
        {"source_row": 4, "Routing": "No", "Routed row": "Yes", "Routed column": "Yes"},
    ])

    pair = module.build_association_heatmap_payload(
        controlled_association_definitions()[1:], responses, controlled_association_questions(), "source_row"
    )["routed_pair"]

    assert pair["paired_denominator"] == 1
    assert pair["diagnostics"]["inapplicable_rows"] == [3]
    assert pair["diagnostics"]["out_of_route_rows"] == [4]
    assert pair["vectors"][1]["row_state"] == "inapplicable"
    assert pair["vectors"][2]["row_state"] == "out_of_route"


def test_renderer_rejects_unknown_association_category_and_mismatched_cell_total():
    """Serialized association data cannot drift from declared categories or vectors.

    Returns:
        None. Serialized association data cannot drift from declared categories or vectors.
    """
    definitions = controlled_association_definitions()[:1]
    definitions_sha256 = canonical_association_definitions_sha256(definitions)
    payload = report_payload()
    payload["association_heatmap_definitions"] = {
        "registry_sha256": "b" * 64,
        "definitions_sha256": definitions_sha256,
        "definitions": [module._association_definition_payload(definitions[0])],
    }
    payload["association_heatmaps"] = module.build_association_heatmap_payload(
        definitions,
        pd.DataFrame([{"source_row": 5, "Returned data": "Yes", "Policy": "No"}]),
        controlled_association_questions(),
        "source_row",
    )
    unknown_category = deepcopy(payload)
    unknown_category["association_heatmaps"]["returned_data_policy"]["cells"]["Yes|Maybe"] = 1

    with pytest.raises(module.InputError, match="undeclared association category"):
        module.render_descriptive_tex(unknown_category, None)

    mismatched_total = deepcopy(payload)
    mismatched_total["association_heatmaps"]["returned_data_policy"]["cells"]["Yes|No"] = 2

    with pytest.raises(module.InputError, match="mismatched association cell total"):
        module.render_descriptive_tex(mismatched_total, None)


def test_renderer_rejects_forged_association_definitions_with_stale_registry_digest():
    """Internally consistent forged association data cannot replace recorded provenance.

    Returns:
        None. Internally consistent forged association data cannot replace recorded provenance.
    """
    definitions = controlled_association_definitions()[:1]
    definitions_sha256 = canonical_association_definitions_sha256(definitions)
    payload = report_payload()
    payload["association_heatmap_definitions"] = {
        "registry_sha256": "b" * 64,
        "definitions_sha256": definitions_sha256,
        "definitions": [module._association_definition_payload(definitions[0])],
    }
    payload["association_heatmaps"] = module.build_association_heatmap_payload(
        definitions,
        pd.DataFrame([{"source_row": 5, "Returned data": "Yes", "Policy": "No"}]),
        controlled_association_questions(),
        "source_row",
    )
    forged_definitions = (replace(definitions[0], title="Forged association title"),)
    forged = deepcopy(payload)
    forged["association_heatmap_definitions"]["definitions"] = [
        module._association_definition_payload(forged_definitions[0])
    ]
    forged["association_heatmaps"] = module.build_association_heatmap_payload(
        forged_definitions,
        pd.DataFrame([{"source_row": 5, "Returned data": "Yes", "Policy": "No"}]),
        controlled_association_questions(),
        "source_row",
    )

    with pytest.raises(module.InputError, match="definition digest"):
        module.render_descriptive_tex(forged, None)


def test_renderer_rejects_mismatched_association_definition_digest():
    """Canonical definition provenance must bind exactly to embedded definitions.

    Returns:
        None. Canonical definition provenance must bind exactly to embedded definitions.
    """
    definitions = controlled_association_definitions()[:1]
    payload = report_payload()
    payload["association_heatmap_definitions"] = {
        "registry_sha256": "b" * 64,
        "definitions_sha256": "f" * 64,
        "definitions": [module._association_definition_payload(definitions[0])],
    }
    payload["association_heatmaps"] = module.build_association_heatmap_payload(
        definitions,
        pd.DataFrame([{"source_row": 5, "Returned data": "Yes", "Policy": "No"}]),
        controlled_association_questions(),
        "source_row",
    )

    with pytest.raises(module.InputError, match="definition digest"):
        module.render_descriptive_tex(payload, None)


def test_renderer_rejects_contact_definition_and_pair_identifying_fields():
    """Rerendered association payloads cannot introduce contact axes or extra data.

    Returns:
        None. Rerendered association payloads cannot introduce contact axes or extra data.
    """
    definitions = controlled_association_definitions()[:1]
    payload = report_payload()
    payload["association_heatmap_definitions"] = {
        "registry_sha256": "b" * 64,
        "definitions_sha256": canonical_association_definitions_sha256(
            (replace(definitions[0], column_question_id="q_111_contact"),)
        ),
        "definitions": [module._association_definition_payload(
            replace(definitions[0], column_question_id="q_111_contact")
        )],
    }
    payload["association_heatmaps"] = module.build_association_heatmap_payload(
        definitions,
        pd.DataFrame([{"source_row": 5, "Returned data": "Yes", "Policy": "No"}]),
        controlled_association_questions(),
        "source_row",
    )
    with pytest.raises(module.InputError, match="must not include q_111"):
        module.render_descriptive_tex(payload, None)

    valid = report_payload()
    valid["association_heatmap_definitions"] = {
        "registry_sha256": "b" * 64,
        "definitions_sha256": canonical_association_definitions_sha256(definitions),
        "definitions": [module._association_definition_payload(definitions[0])],
    }
    valid["association_heatmaps"] = module.build_association_heatmap_payload(
        definitions,
        pd.DataFrame([{"source_row": 5, "Returned data": "Yes", "Policy": "No"}]),
        controlled_association_questions(),
        "source_row",
    )
    valid["association_heatmaps"]["returned_data_policy"]["institution"] = "forbidden"
    with pytest.raises(module.InputError, match="missing or unknown fields"):
        module.render_descriptive_tex(valid, None)


def test_descriptive_payload_carries_validated_association_registry_provenance():
    """The renderer receives exact registry metadata with no responder context.

    Returns:
        None. The renderer receives exact registry metadata with no responder context.
    """
    schema = descriptive_schema({
        "question_id": "returned_data",
        "column": "Returned data",
        "question_type": "single_choice",
        "label": "Returned data",
        "categories": ["No", "Yes"],
        "form_uid": "returned-data-uid",
    })
    schema["questions"].append({
        "question_id": "policy",
        "column": "Policy",
        "question_type": "single_choice",
        "label": "Policy",
        "categories": ["No", "Yes"],
        "form_uid": "policy-uid",
    })
    workbook = descriptive_workbook([{
        "Name of Institution": "Alpha", "Country": "Austria",
        "Returned data": "Yes", "Policy": "No",
    }])
    definitions = controlled_association_definitions()[:1]
    registry_sha256 = "c" * 64
    definitions_sha256 = canonical_association_definitions_sha256(definitions)

    payload = module.build_descriptive_payload(
        workbook, schema, association_definitions=definitions, association_registry_sha256=registry_sha256
    )

    assert payload["association_heatmap_definitions"] == {
        "registry_sha256": registry_sha256,
        "definitions_sha256": definitions_sha256,
        "definitions": [module._association_definition_payload(definitions[0])],
    }
    assert payload["association_heatmaps"]["returned_data_policy"]["vectors"] == [{
        "source_row": 5, "row_state": "answered", "row_value": "Yes",
        "column_state": "answered", "column_value": "No",
    }]
    module.validate_association_heatmap_payload(payload)


def returned_data_definition():
    """Return the approved returned-data panel definition for renderer tests.

    Returns:
        The controlled returned data definition fixture used by association-rendering tests.
    """
    return replace(
        controlled_association_definitions()[0],
        title="Returned-data experience versus policy/workflow",
        interpretation="Describes returned-data experience and policy/workflow responses.",
    )


def returned_data_pair():
    """Return a complete 2x2 pair with fixed zero-inclusive cell order.

    Returns:
        The controlled returned data pair fixture used by association-rendering tests.
    """
    return {
        "row_categories": ["No", "Yes"],
        "column_categories": ["No", "Yes"],
        "cells": {"No|No": 8, "No|Yes": 34, "Yes|No": 66, "Yes|Yes": 40},
        "paired_denominator": 148,
        "diagnostics": {
            "eligible_missing_rows": [],
            "inapplicable_rows": [],
            "out_of_route_rows": [],
        },
        "vectors": [],
    }


def association_render_payload():
    """Return a renderer-valid payload containing only the safe pair vector fields.

    Returns:
        The controlled association render payload fixture used by association-rendering tests.
    """
    definition = replace(
        returned_data_definition(),
        definition_id="returned_data_policy",
        row_question_id="q_001_returned_data",
        column_question_id="q_002_policy_workflow",
    )
    payload = report_payload(
        structured_report_question(
            question_id="q_001_returned_data", column="Returned data",
            label="Returned data", question_type="single_choice",
        ),
        structured_report_question(
            question_id="q_002_policy_workflow", column="Policy/workflow",
            label="Policy/workflow", question_type="single_choice",
        ),
    )
    payload["association_heatmap_definitions"] = {
        "registry_sha256": "d" * 64,
        "definitions_sha256": canonical_association_definitions_sha256((definition,)),
        "definitions": [module._association_definition_payload(definition)],
    }
    payload["association_heatmaps"] = {
        "returned_data_policy": {
            "row_categories": ["No", "Yes"],
            "column_categories": ["No", "Yes"],
            "vectors": [{
                "source_row": 5, "row_state": "answered", "row_value": "Yes",
                "column_state": "answered", "column_value": "No",
            }],
            "cells": {"No|No": 0, "No|Yes": 0, "Yes|No": 1, "Yes|Yes": 0},
            "paired_denominator": 1,
            "diagnostics": {
                "eligible_missing_rows": [],
                "inapplicable_rows": [],
                "out_of_route_rows": [],
            },
        },
    }
    return payload


def test_heatmap_has_fixed_axes_zero_cells_counts_and_paired_denominator():
    """Heatmaps retain every declared category cell and their exact denominator.

    Returns:
        None. Heatmaps retain every declared category cell and their exact denominator.
    """
    pair = returned_data_pair()
    pair["cells"]["No|No"] = 0
    tex = module._association_heatmap_fragment(returned_data_definition(), pair)

    assert "Returned-data experience versus policy/workflow" in tex
    assert "Paired answering rows: 148" in tex
    assert r"xticklabels={No,Yes}" in tex
    assert r"\scriptsize 0" in tex
    assert r"\textbf{Key:} R = row response; C = column response." not in tex
    assert (
        r"colorbar style={tick label style={font=\sffamily,/pgf/number format/assume math mode=true}}"
        in tex
    )
    assert "colormap" in tex


def test_binary_heatmap_uses_answer_ticks_and_wrapped_question_axis_titles():
    """Yes/no panels show their answers directly and name both questions on the axes.

    Returns:
        None. Yes/no panels show their answers directly and name both questions on the axes.
    """
    tex = module._association_heatmap_fragment(
        returned_data_definition(),
        returned_data_pair(),
        {
            "returned_data": "Have data been returned to your repository?",
            "policy": "Do you have a policy for returned data?",
        },
    )

    assert r"xticklabels={No,Yes}" in tex
    assert r"yticklabels={No,Yes}" in tex
    assert r"xlabel={\parbox[c]{0.72\linewidth}{\centering Do you have a policy for returned data?}}" in tex
    assert r"ylabel={\parbox[c]{0.36\textheight}{\raggedleft Have data been returned to your repository?}}" in tex
    assert r"R1 & No \\" not in tex
    assert r"C1 & No \\" not in tex


def test_returned_data_pair_adds_conditional_percentages_with_group_sizes():
    """Returned-data conditional rows use their displayed row denominators.

    Returns:
        None. Returned-data conditional rows use their displayed row denominators.
    """
    tex = module._association_conditional_summary_fragment(
        returned_data_definition(), returned_data_pair()
    )

    assert "34 / 42 (81.0\\%)" in tex
    assert "40 / 106 (37.7\\%)" in tex


def test_heatmap_axis_captions_follow_each_definition_not_returned_data_wording():
    """Generic panels must not inherit the returned-data pair's semantic axis labels.

    Returns:
        None. Generic panels must not inherit the returned-data pair's semantic axis labels.
    """
    tex = module._association_heatmap_fragment(
        controlled_association_definitions()[1], returned_data_pair()
    )

    assert r"xlabel={\parbox[c]{0.72\linewidth}{\centering Column response}}" in tex
    assert r"ylabel={\parbox[c]{0.36\textheight}{\raggedleft Row response}}" in tex
    assert "Policy/workflow response" not in tex


def test_contact_field_cannot_appear_in_association_tex_or_chart_paths():
    """Association rendering exposes no contact-field identifier or content.

    Returns:
        None. Association rendering exposes no contact-field identifier or content.
    """
    rendered = module.render_descriptive_tex(association_render_payload(), chart_dir="charts")

    assert "q_111" not in rendered.tex
    assert "follow-up interview" not in rendered.tex
    assert all("q_111" not in key for key in rendered.chart_paths)
    assert "association-returned_data_policy" in rendered.chart_fragments
    assert "association-returned_data_policy" in rendered.chart_documents
    assert "association-returned_data_policy" in rendered.chart_paths
    assert rendered.tex.index("Returned-data experience versus policy/workflow") > rendered.tex.index("Policy/workflow")
    association_chart = rendered.chart_fragments["association-returned_data_policy"]
    assert r"xticklabels={No,Yes}" in association_chart
    assert r"yticklabels={No,Yes}" in association_chart
    assert r"\centering Policy/workflow" in association_chart
    assert r"\raggedleft Returned data" in association_chart


def test_renderer_includes_exploratory_association_heatmaps_only_when_requested():
    """Exploratory association panels require the explicit renderer opt-in.

    Returns:
        None. Exploratory association panels require the explicit renderer opt-in.
    """
    payload = association_render_payload()
    definition = replace(
        module._association_definition_from_payload(
            payload["association_heatmap_definitions"]["definitions"][0], "definition",
        ),
        mode="exploratory",
    )
    payload["association_heatmap_definitions"]["definitions"] = [
        module._association_definition_payload(definition)
    ]
    payload["association_heatmap_definitions"]["definitions_sha256"] = (
        module._association_definitions_sha256((definition,))
    )

    default_tex = module.render_descriptive_tex(payload, chart_dir=None).tex
    exploratory_tex = module.render_descriptive_tex(
        payload, chart_dir=None, include_exploratory_association_heatmaps=True,
    ).tex

    assert exploratory_tex.count(r"\begin{tikzpicture}") == (
        default_tex.count(r"\begin{tikzpicture}") + 1
    )


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="XeLaTeX is not installed")
def test_real_xelatex_renders_minimal_association_chart_document(tmp_path):
    """The registered association chart source is a self-contained XeLaTeX document.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. The registered association chart source is a self-contained XeLaTeX document.
    """
    rendered = module.render_descriptive_tex(association_render_payload(), chart_dir="charts")

    module.render_descriptive_pdf(rendered, tmp_path / "report.tex", None, tmp_path / "charts")

    assert (tmp_path / "charts" / "association-returned_data_policy.pdf").read_bytes().startswith(b"%PDF")


def test_production_schema_accounts_for_every_header():
    """The production registry classifies each current source header exactly once.

    Returns:
        None. The production registry classifies each current source header exactly once.
    """
    schema = module.load_descriptive_schema(PRODUCTION_SCHEMA)
    headers = read_row_four_headers(PRODUCTION_WORKBOOK)
    module.validate_descriptive_schema(schema, headers)
    classified = set(schema["columns"]["respondent_context"])
    classified |= set(schema["columns"]["administrative_exclusions"])
    classified |= {item["column"] for item in schema["questions"]}

    assert classified == set(headers)
    assert len(classified) == len(headers)


def test_production_schema_declares_verified_routing_and_exclusive_answers():
    """Production diagnostics are driven by explicit survey semantics.

    Returns:
        None. Production diagnostics are driven by explicit survey semantics.
    """
    schema = module.load_descriptive_schema(PRODUCTION_SCHEMA)
    questions = {question["question_id"]: question for question in schema["questions"]}

    assert questions[
        "q_020_if_you_support_hl7_fhir_does_your_repository_support_the_national_or_int"
    ]["applicability"] == {
        "column": questions[
            "q_018_does_the_staff_dedicated_or_not_managing_the_repository_have_experience_"
        ]["column"],
        "values": ["HL7 FHIR"],
    }
    expected_exclusive = {
        "q_100_do_you_store_returned_data_select_all_that_apply":
            {"We don’t store returned data."},
    }
    assert {
        question_id: set(questions[question_id]["exclusive_categories"])
        for question_id in expected_exclusive
    } == expected_exclusive


def test_production_schema_narrative_barrier_columns_are_free_text_with_parents():
    """Other-barrier narrative answers remain text while retaining their matrix context.

    Returns:
        None. Other-barrier narrative answers remain text while retaining their matrix context.
    """
    questions = questions_by_column(module.load_descriptive_schema(PRODUCTION_SCHEMA))

    assert questions[LEGAL_GDPR]["question_type"] == "single_choice"
    assert questions[OTHER_LEGAL]["question_type"] == "free_text"
    assert questions[OTHER_LEGAL]["categories"] == []
    assert questions[OTHER_LEGAL]["parent_columns"] == [
        LEGAL_GDPR,
        LEGAL_LICENSING,
        LEGAL_OWNERSHIP,
        LEGAL_CROSS_BORDER,
    ]
    assert questions[OTHER_ORGANISATIONAL]["question_type"] == "free_text"
    assert questions[OTHER_ORGANISATIONAL]["categories"] == []
    assert questions[OTHER_ORGANISATIONAL]["parent_columns"] == [
        "What organizational barriers have you encountered? (Select all that apply): "
        "Lack of data sharing agreements",
        "What organizational barriers have you encountered? (Select all that apply): "
        "Bureaucratic delays",
        "What organizational barriers have you encountered? (Select all that apply): "
        "Lack of contact points or unclear responsibilities",
        "What organizational barriers have you encountered? (Select all that apply): "
        "Institutional reluctance to share data",
    ]


def test_production_schema_preserves_declared_zero_count_ordinal_category_order():
    """Declared ordinal storage bands remain ordered even when no response selects some bands.

    Returns:
        None. Declared ordinal storage bands remain ordered even when no response selects some bands.
    """
    question = questions_by_column(module.load_descriptive_schema(PRODUCTION_SCHEMA))[RETURNED_DATA_STORAGE]

    assert question["question_type"] == "single_choice"
    assert question["categories"] == [
        "I don't know",
        "<1TB",
        "1TB-10TB",
        "10TB-100TB",
        "100TB-1PB",
        ">1PB",
    ]


def test_production_schema_semicolon_inside_declared_ordinal_is_not_split():
    """An ordinal label containing semicolons is not treated as a multi-choice answer.

    Returns:
        None. An ordinal label containing semicolons is not treated as a multi-choice answer.
    """
    question = questions_by_column(module.load_descriptive_schema(PRODUCTION_SCHEMA))[TRACEABILITY_READINESS]

    assert question["question_type"] == "single_choice"
    assert question.get("delimiter") is None


def test_production_schema_declares_every_observed_non_other_structured_value():
    """Ordinary structured responses have an explicit declared category.

    Returns:
        None. Ordinary structured responses have an explicit declared category.
    """
    schema = module.load_descriptive_schema(PRODUCTION_SCHEMA)
    questions = questions_by_column(schema)
    workbook = openpyxl.load_workbook(PRODUCTION_WORKBOOK, read_only=True, data_only=True)
    try:
        rows = workbook.active.iter_rows(min_row=4, values_only=True)
        headers = list(next(rows))
        observed = [set() for _ in headers]
        for row in rows:
            for index, value in enumerate(row):
                if value not in (None, ""):
                    observed[index].add(value)
    finally:
        workbook.close()
    for index, header in enumerate(headers):
        question = questions.get(header)
        if question is None or question["question_type"] == "free_text" or question.get("parent_columns"):
            continue
        values = observed[index]
        if question["question_type"] == "multi_choice":
            values = {choice for value in values for choice in value.split(question["delimiter"])}
        assert values <= set(question["categories"]), header


def report_payload(*questions):
    """Return a minimal accepted payload for renderer contract tests.

    Args:
        *questions: Question payload dictionaries placed in the report's questions list in argument order.

    Returns:
        The controlled report payload used by the renderer test.
    """
    return {
        "payload_type": "so2_descriptive_statistics",
        "payload_version": "1",
        "provenance": {
            "source_path": "survey.xlsx",
            "alias": "SO2_2025",
            "export_date": "2026-03-13T07:22:45",
            "source_sha256": "a" * 64,
            "worksheet": "Survey responses",
            "header_row": 4,
            "total_data_rows": 5,
            "included_response_rows": 3,
            "excluded_blank_rows": 2,
            "schema_version": "2026-09-16",
        },
        "diagnostics": {"duplicate_respondent_groups": []},
        "questions": list(questions),
    }


def structured_report_question(**overrides):
    """Return a small structured question with intentionally different denominators.

    Args:
        **overrides: Field overrides merged into the synthetic descriptive-report fixture.

    Returns:
        New multi-choice question dictionary with three responses, two answered,
        LIMS/PACS counts 1/2, and one Missing; overrides replace top-level fields.
    """
    question = {
        "question_id": "q_009_institution_type",
        "column": "Institution type",
        "label": "Institution type",
        "question_type": "multi_choice",
        "population": {"N": 3, "A": 2, "M": 1, "blank_rows": 1},
        "categories": [
            {"value": "LIMS", "count": 1, "percent_base": 2, "percent": 50.0},
            {"value": "PACS", "count": 2, "percent_base": 2, "percent": 100.0},
            {"value": "Missing", "count": 1, "percent_base": 3, "percent": 33.3333},
        ],
        "pie_categories": [
            {"value": "LIMS", "count": 1, "percent_base": 2, "percent": 50.0,
             "excluded_from_chart": False},
            {"value": "PACS", "count": 2, "percent_base": 2, "percent": 100.0,
             "excluded_from_chart": False},
            {"value": "Missing", "count": 1, "percent_base": 3, "percent": 33.3333,
             "excluded_from_chart": True},
        ],
        "contributions": [],
        "free_text_rows": [],
        "diagnostics": {"duplicate_selections": [], "unexpected_selections": []},
        "applicability": {"status": "unknown"},
    }
    question.update(overrides)
    return question


def multi_choice_payload():
    """Return the count-bar payload used by renderer tests.

    Returns:
        The controlled multi choice payload used by the renderer test.
    """
    return report_payload(structured_report_question())


def single_choice_payload_with_missing():
    """Return a single-choice payload that has missing rows.

    Returns:
        The single-choice payload containing the controlled missing-answer distribution.
    """
    return report_payload(structured_report_question(
        question_id="q_011_hosting_organisation",
        column="Hosting organisation",
        label="Hosting organisation",
        question_type="single_choice",
    ))


def test_single_choice_questions_render_two_denominator_aware_pies_without_metadata():
    """Single-choice charts are pies even though payloads carry no chart hint.

    Returns:
        None. Single-choice charts are pies even though payloads carry no chart hint.
    """
    rendered = module.render_descriptive_tex(single_choice_payload_with_missing(), chart_dir=None)

    assert "including Missing" in rendered.tex
    assert "answered rows only" in rendered.tex
    assert "arc (" in rendered.tex


def test_pie_uses_distinct_nonmissing_colours_before_any_palette_wraparound():
    """Six observed answer categories do not reuse a colour before Missing red.

    Returns:
        None. Six observed answer categories do not reuse a colour before Missing red.
    """
    question = structured_report_question(
        question_type="single_choice",
        population={"N": 7, "A": 6, "M": 1, "blank_rows": 1},
        categories=[
            {"value": f"Choice {index}", "count": 1, "percent_base": 6, "percent": 16.6667}
            for index in range(1, 7)
        ] + [{"value": "Missing", "count": 1, "percent_base": 7, "percent": 14.2857}],
        pie_categories=[
            {"value": f"Choice {index}", "count": 1, "percent_base": 6, "percent": 16.6667, "excluded_from_chart": False}
            for index in range(1, 7)
        ] + [{"value": "Missing", "count": 1, "percent_base": 7, "percent": 14.2857, "excluded_from_chart": False}],
    )
    fragment = module._pie_fragment(question, answered_only=False)
    assert all(f"fill={colour}" in fragment for colour in (
        "bbmriBlue", "bbmriTeal", "bbmriGold", "bbmriGray", "bbmriGreen", "bbmriOrange", "bbmriRed",
    ))


def test_fully_answered_single_choice_pie_omits_the_zero_missing_slice():
    """A complete single-choice response set does not receive a misleading Missing pie.

    Returns:
        None. A complete single-choice response set does not receive a misleading Missing pie.
    """
    question = structured_report_question(
        question_type="single_choice",
        population={"N": 3, "A": 3, "M": 0, "blank_rows": 0},
        categories=[
            {"value": "Yes", "count": 2, "percent_base": 3, "percent": 66.6667},
            {"value": "No", "count": 1, "percent_base": 3, "percent": 33.3333},
            {"value": "Missing", "count": 0, "percent_base": 3, "percent": 0.0},
        ],
        pie_categories=[
            {"value": "Yes", "count": 2, "percent_base": 3, "percent": 66.6667, "excluded_from_chart": False},
            {"value": "No", "count": 1, "percent_base": 3, "percent": 33.3333, "excluded_from_chart": False},
            {"value": "Missing", "count": 0, "percent_base": 3, "percent": 0.0, "excluded_from_chart": True},
        ],
    )

    tex = module.render_descriptive_tex(report_payload(question), chart_dir=None).tex

    assert "answered rows only" in tex
    assert "Missing: 0" not in tex


def test_bar_charts_keep_category_labels_and_skip_empty_ordinal_exceptions():
    """Horizontal bars retain labels and do not emit a degenerate zero-only panel.

    Returns:
        None. Horizontal bars retain labels and do not emit a degenerate zero-only panel.
    """
    question = structured_report_question(
        question_type="ordinal",
        categories=[
            {"value": "1-5 years", "count": 3, "percent_base": 3, "percent": 100.0},
            {"value": "Missing", "count": 0, "percent_base": 3, "percent": 0.0},
        ],
    )

    tex = module.render_descriptive_tex(report_payload(question), chart_dir=None).tex

    assert "axis y line=none" not in tex
    assert "1-5 years" in tex
    assert "Exceptional categories" not in tex


def payload_with_repeated_and_free_text():
    """Return literal contribution and narrative rows for table rendering.

    Returns:
        The controlled payload with repeated and free text used by the renderer test.
    """
    structured = structured_report_question(contributions=[{
        "value": "PACS", "country": "Austria", "institution": "Alpha",
        "source_row": 5, "repeated_response": True,
    }])
    narrative = {
        "question_id": "q_010_other_barrier",
        "column": "Other barrier",
        "label": "Other barrier",
        "question_type": "free_text",
        "population": {"N": 3, "A": 1, "M": 2, "blank_rows": 2},
        "categories": [], "pie_categories": [], "contributions": [],
        "free_text_rows": [{
            "country": "Austria", "institution": "Alpha", "source_row": 5,
            "text": "Need legal support",
            "parent_answers": [{"column": "Barrier A", "value": "frequently"}],
            "raw_parent_answers": [{"column": "Barrier A", "value": "frequently"}],
        }],
        "diagnostics": {
            "duplicate_selections": [], "unexpected_selections": [],
            "missing_parent_answers": [], "unexpected_parent_answers": [],
        },
        "applicability": {"status": "unknown"},
    }
    return report_payload(structured, narrative)


def rendered_payload():
    """Render one bar chart for filesystem publication tests.

    Returns:
        The controlled rendered payload used by the renderer test.
    """
    return module.render_descriptive_tex(multi_choice_payload(), chart_dir="charts")


def test_unsafe_chart_key_is_rejected_before_publication(tmp_path, monkeypatch):
    """Reject non-portable chart names before handing a path to the compiler.

    Args:
        tmp_path: Isolated parent of the requested chart directory and TeX output.
        monkeypatch: Replaces compilation with a sentinel that must not be reached.

    Returns:
        None. The previous report remains untouched on rejection.
    """
    rendered = replace(rendered_payload(), chart_documents={"nested/chart": "unused"})
    target = tmp_path / "report.tex"
    target.write_text("original")
    monkeypatch.setattr(module, "_run_xelatex", lambda *args, **kwargs: pytest.fail("compiler called"))
    with pytest.raises(module.InputError, match="chart filename"):
        module.render_descriptive_pdf(rendered, target, None, tmp_path / "charts", overwrite=True)
    assert target.read_text() == "original"


def test_upsets_are_placed_with_single_questions_and_shared_figures_are_referenced():
    """Single figures are local while combined figures remain in one shared section.

    Returns:
        None. Single figures are local while combined figures remain in one shared section.
    """
    q009 = structured_report_question()
    q042 = structured_report_question(question_id="q_042_national", label="National contribution")
    q044 = structured_report_question(question_id="q_044_international", label="International contribution")
    assets = SimpleNamespace(
        state="complete",
        figures={
            "q_009": SimpleNamespace(upset_pdf="/tmp/q_009-upset.pdf", deviation_pdf="/tmp/q_009-deviation.pdf"),
            "q_042": SimpleNamespace(upset_pdf="/tmp/q_042-upset.pdf", deviation_pdf="/tmp/q_042-deviation.pdf"),
            "q_042_q_044": SimpleNamespace(upset_pdf="/tmp/q_042_q_044-upset.pdf", deviation_pdf="/tmp/q_042_q_044-deviation.pdf"),
            "q_035_q_050": SimpleNamespace(upset_pdf="/tmp/q_035_q_050-upset.pdf", deviation_pdf="/tmp/q_035_q_050-deviation.pdf"),
        },
    )
    tex = module.render_descriptive_tex(report_payload(q009, q042, q044), None, upset_assets=assets).tex

    assert tex.index("q_009-upset.pdf") < tex.index(r"\section{National contribution}")
    assert tex.count(r"\hyperref[upset-q_042_q_044]") == 2
    assert tex.index(r"\section{Shared UpSet charts}") < tex.index("q_042_q_044-upset.pdf")
    assert "q_009-upset.pdf" not in tex[tex.index(r"\section{Shared UpSet charts}"):]
    shared_start = tex.index(r"\subsection{q\_042\_q\_044}")
    assert r"q\_042: National contribution" in tex[shared_start:]
    assert r"q\_044: International contribution" in tex[shared_start:]


def test_multi_choice_tex_is_count_bars_with_missing_and_percentage_labels():
    """Multi-choice charts retain selection counts and separate missing-row bases.

    Returns:
        None. Multi-choice charts retain selection counts and separate missing-row bases.
    """
    tex = module.render_descriptive_tex(multi_choice_payload(), chart_dir="charts").tex

    assert r"\begin{axis}[xbar" in tex
    assert "2 (100.0\\% oAR)" in tex
    assert "1 (33.3\\% oIR)" in tex
    assert "charts/09-institution-type.pdf" in tex



def test_bar_label_width_uses_document_text_width_not_nested_axis_linewidth():
    """Long labels retain their intended physical width inside the PGFPlots axis.

    Returns:
        None. Long labels retain their intended physical width inside the PGFPlots axis.
    """
    question = structured_report_question(categories=[
        {
            "value": "Electronic – standalone biobank system (BIMS or LIMS) managed by the biobank",
            "count": 84, "percent_base": 148, "percent": 56.8,
        },
        {
            "value": "Separate system for storing or linking research data derived from samples (e.g., sequencing database, imaging repository) managed by a third party",
            "count": 8, "percent_base": 148, "percent": 5.4,
        },
    ])

    fragment = module.render_descriptive_tex(report_payload(question), chart_dir=None).chart_fragments[
        "09-institution-type"
    ]

    assert r"width=0.42\textwidth" in fragment
    assert r"xshift=0.46\textwidth" in fragment
    assert r"text width=0.40\textwidth" in fragment
    assert r"\parbox" not in fragment
    assert r"\linewidth" not in fragment

def test_bar_tex_locks_every_bar_to_its_category_row_and_reserves_label_space():
    """Separate colour plots must not be shifted away from their y-axis labels.

    Returns:
        None. Separate colour plots must not be shifted away from their y-axis labels.
    """
    fragment = module.render_descriptive_tex(multi_choice_payload(), chart_dir=None).chart_fragments[
        "09-institution-type"
    ]

    assert "bar shift=0pt" in fragment
    assert "draw=bbmriBlue" in fragment
    assert "ymax=" in fragment
    assert "scale only axis" in fragment
    assert "yticklabel style={text width=" in fragment
    assert "anchor=west,font=\\sffamily\\scriptsize" in fragment


def test_report_tex_is_self_contained_and_displays_required_semantics():
    """Published TeX embeds charts and exposes provenance and question denominators.

    Returns:
        None. Published TeX embeds charts and exposes provenance and question denominators.
    """
    payload = multi_choice_payload()

    tex = module.render_descriptive_tex(payload, chart_dir=None).tex

    assert r"\input{fragments/" not in tex
    assert tex.count(r"\begin{axis}[xbar") == 1
    assert "Source path: survey.xlsx" in tex
    assert "Source SHA-256: " + ("a" * 64) in tex
    assert "Worksheet: Survey responses" in tex
    assert "Header row: 4" in tex
    assert "Total data rows: 5" in tex
    assert "Included response rows: 3" in tex
    assert "Excluded blank rows: 2" in tex
    assert "Descriptive schema version: 2026-09-16" in tex
    assert "N/A/M (included/answered/missing): 3 / 2 / 1" in tex
    assert "oAR: percentage of answering rows" in tex
    assert r"\noindent\smaller[3] Question identifier: \texttt{" in tex
    assert "Applicability:" not in tex
    assert "Response type: unavailable (form structure not supplied); mandatory/optional: unavailable." in tex
    assert r"\documentclass[11pt]{scrartcl}" in tex
    assert r"\KOMAoptions{parskip=half}" in tex
    assert r"\setlength{\parindent}{0pt}" in tex
    assert r"\usepackage{relsize}" in tex
    assert r"\tableofcontents" in tex
    assert "\n\\clearpage\n\\section{" in tex


def test_form_structure_uses_xml_question_types_matrix_rows_and_dependencies(tmp_path):
    """XML form metadata preserves types, matrix headers, and answer routing links.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. XML form metadata preserves types, matrix headers, and answer routing links.
    """
    form_path = tmp_path / "form.xml"
    form_path.write_text(
        '<Results><Survey><Elements>'
        '<Question id="parent" type="Multiple Choice">Parent</Question>'
        '<Answer id="parent-answer" type="Choice Answer" dependentElements="child-a;child-b">Other</Answer>'
        '<Question id="child-a" type="Free Text">Child A</Question>'
        '<Question id="child-b" type="Free Text">Child B</Question>'
        '<MatrixTitle id="matrix" type="Matrix">Matrix title</MatrixTitle>'
        '<MatrixQuestion id="matrix-row" type="Single Choice Matrix Question">Row A</MatrixQuestion>'
        '</Elements></Survey></Results>',
        encoding="utf-8",
    )

    form = module.load_form_structure(form_path)

    parent = form["questions"][module._form_label("Parent")]
    child = form["questions"][module._form_label("Child A")]
    matrix = form["questions"][module._form_label("Matrix title: Row A")]
    assert parent["response_type"] == "Multiple Choice"
    assert child["dependencies"] == [{"parent_question": "Parent", "answer": "Other"}]
    assert matrix["response_type"] == "Single Choice Matrix Question"
    assert matrix["requiredness"] == "not declared by form export"


def test_payload_carries_authoritative_xml_response_metadata(tmp_path):
    """Payload questions retain the form-derived type and non-inferred requiredness.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Payload questions retain the form-derived type and non-inferred requiredness.
    """
    schema = descriptive_schema({
        "question_id": "digital_maturity",
        "column": "Digital maturity",
        "question_type": "ordinal",
        "label": "Digital maturity",
        "categories": ["Low", "High"],
    })
    form_path = tmp_path / "form.xml"
    form_path.write_text(
        '<Results><Survey><Elements><Question id="q1" type="Single Choice">Digital maturity</Question></Elements></Survey></Results>',
        encoding="utf-8",
    )
    workbook = descriptive_workbook([{
        "Name of Institution": "Example", "Country": "Czech Republic", "Digital maturity": "High",
    }])

    payload = module.build_descriptive_payload(workbook, schema, module.load_form_structure(form_path))

    assert payload["questions"][0]["form"] == {
        "id": "q1", "label": "Digital maturity", "response_type": "Single Choice",
        "requiredness": "not declared by form export", "dependencies": [],
    }



def test_free_text_urls_render_as_short_hyperlinks_and_placeholders_are_suppressed():
    """Narrative tables retain usable links while omitting semantically empty responses.

    Returns:
        None. Narrative tables retain usable links while omitting semantically empty responses.
    """
    narrative = payload_with_repeated_and_free_text()["questions"][1]
    narrative["free_text_rows"][0]["text"] = "See https://example.org/a/very/long/path?query=1"

    tex = module.render_descriptive_tex(report_payload(narrative), chart_dir=None).tex

    assert r"\href{\detokenize{https://example.org/a/very/long/path?query=1}}{link}" in tex
    assert module._is_empty_free_text("  None ")
    assert module._is_empty_free_text("N/A")
    assert not module._is_empty_free_text("No external data are available")


def test_empty_free_text_question_is_explicitly_reported():
    """An unanswered narrative question is not rendered as an unexplained empty table.

    Returns:
        None. An unanswered narrative question is not rendered as an unexplained empty table.
    """
    narrative = payload_with_repeated_and_free_text()["questions"][1]
    narrative["population"] = {"N": 3, "A": 0, "M": 3, "blank_rows": 3}
    narrative["free_text_rows"] = []

    tex = module.render_descriptive_tex(report_payload(narrative), chart_dir=None).tex

    assert "No text responses" in tex


def test_pie_legends_have_coloured_connectors_for_each_slice():
    """Pie labels are explicitly connected to their corresponding coloured segment.

    Returns:
        None. Pie labels are explicitly connected to their corresponding coloured segment.
    """
    fragment = module.render_descriptive_tex(single_choice_payload_with_missing(), None).chart_fragments[
        "11-hosting-organisation"
    ]

    assert "dashed" in fragment
    assert "fill=bbmriBlue" in fragment
    assert "LIMS: 1" in fragment


def test_pie_eligible_single_choice_with_missing_has_two_variants():
    """A schema-designated pie exposes both missing-inclusive and answered-only views.

    Returns:
        None. A schema-designated pie exposes both missing-inclusive and answered-only views.
    """
    rendered = module.render_descriptive_tex(single_choice_payload_with_missing(), chart_dir=None)

    assert "including Missing" in rendered.tex
    assert "answered rows only" in rendered.tex
    assert set(rendered.chart_fragments) == {
        "11-hosting-organisation", "11-hosting-organisation-answered-only"
    }


def test_standalone_chart_has_context_and_report_relative_payload_path(tmp_path):
    """Standalone charts retain interpretation context and payload paths are portable.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Standalone charts retain interpretation context and payload paths are portable.
    """
    payload = multi_choice_payload()
    report_path = tmp_path / "publication" / "report.tex"
    chart_dir = tmp_path / "publication" / "charts"

    rendered = module.render_descriptive_tex(
        payload, chart_dir=chart_dir, report_path=report_path,
    )

    key = "09-institution-type"
    assert rendered.chart_paths[key] == "charts/09-institution-type.pdf"
    assert payload["questions"][0]["chart_paths"] == ["charts/09-institution-type.pdf"]
    assert r"\begingroup\raggedright\smaller[3]" in rendered.tex
    assert r"\url{charts/09-institution-type.pdf}\par" in rendered.tex
    assert payload["chart_paths"] == {key: "charts/09-institution-type.pdf"}
    standalone = rendered.chart_documents[key]
    assert r"q\_\hspace{0pt}009\_\hspace{0pt}institution\_\hspace{0pt}type" in standalone
    assert "Institution type" in standalone
    assert "Denominator: 2 answering rows; Missing uses 3 included rows" in standalone
    assert "Unit: submitted response rows selecting each value" in standalone
    assert "Missing: 1 of 3 included rows" in standalone
    assert rendered.chart_fragments[key] in standalone


def test_missing_bar_is_distinct_and_ordinal_exceptions_are_separated():
    """Missing and ordinal exceptions cannot visually masquerade as scale levels.

    Returns:
        None. Missing and ordinal exceptions cannot visually masquerade as scale levels.
    """
    ordinal = structured_report_question(
        question_id="q_012_frequency",
        label="Frequency",
        question_type="ordinal",
        categories=[
            {"value": "Never", "count": 1, "percent_base": 2, "percent": 50.0},
            {"value": "Often", "count": 1, "percent_base": 2, "percent": 50.0},
            {"value": "Not applicable", "count": 0, "percent_base": 2, "percent": 0.0},
            {"value": "I don't know", "count": 0, "percent_base": 2, "percent": 0.0},
            {"value": "Missing", "count": 1, "percent_base": 3, "percent": 33.3333},
        ],
    )

    fragment = module._bar_fragment(ordinal)

    assert "Ordered scale" in fragment
    assert "Exceptional categories" in fragment
    assert "fill=bbmriGray" in fragment
    assert fragment.index("Ordered scale") < fragment.index("Exceptional categories")
    assert fragment.index("Exceptional categories") < fragment.index("I don't know")


def test_chart_key_bounds_long_sanitized_question_labels():
    """Staged TeX fragment filenames remain below filesystem component limits.

    Returns:
        None. Staged TeX fragment filenames remain below filesystem component limits.
    """
    question = {
        "question_id": "q_018_long_question",
        "label": "One " + ("very long descriptive question label " * 20),
    }

    chart_key = module._chart_key(question)

    assert chart_key.startswith("18-")
    assert len(f"{chart_key}.tex".encode("utf-8")) <= 120


def test_parent_context_is_opt_in_and_uses_raw_parent_answers():
    """Narrative tables omit context by default and show unfiltered evidence on request.

    Returns:
        None. Narrative tables omit context by default and show unfiltered evidence on request.
    """
    narrative = payload_with_repeated_and_free_text()["questions"][1]
    narrative["free_text_rows"][0]["parent_answers"] = [
        {"column": "Terminologies", "value": "Other standards (please specify):"},
    ]
    narrative["free_text_rows"][0]["raw_parent_answers"] = [{
        "column": "Terminologies",
        "value": "ICD-9 with national modifications;HPO;Other standards (please specify):",
    }]
    payload = report_payload(narrative)

    default_tex = module.render_descriptive_tex(payload, chart_dir=None).tex
    context_tex = module.render_descriptive_tex(
        payload, chart_dir=None, include_parent_context=True,
    ).tex

    assert "Parent context" not in default_tex
    assert "Other standards (please specify):" not in default_tex
    assert r"Parent context\par\smaller[3]Terminologies" in context_tex
    assert "ICD-9 with national modifications;HPO;Other standards (please specify):" in context_tex


def test_contribution_table_prints_literal_repeated_rows_when_requested():
    """Structured evidence tables retain repeat warnings and omit source-row provenance.

    Returns:
        None. Structured evidence tables retain repeat warnings and omit source-row provenance.
    """
    tex = module.render_descriptive_tex(
        payload_with_repeated_and_free_text(), chart_dir=None, include_contribution_tables=True,
    ).tex

    assert "suspected repeated response" in tex
    assert "Source row" not in tex
    assert "Parent context" not in tex


def test_structured_evidence_table_groups_institutions_and_uses_compact_type():
    """Structured evidence has one row per value/country with literal institution entries.

    Returns:
        None. Structured evidence has one row per value/country with literal institution entries.
    """
def test_short_report_omits_structured_contribution_tables():
    """Short reports retain charts while omitting verbose structured evidence.

    Returns:
        None. Short reports retain charts while omitting verbose structured evidence.
    """
    tex = module.render_descriptive_tex(multi_choice_payload(), chart_dir=None).tex

    assert "Value & Country & Institutions" not in tex

    question = structured_report_question(contributions=[
        {"value": "PACS", "country": "Austria", "institution": "Alpha", "source_row": 5,
         "repeated_response": True},
        {"value": "PACS", "country": "Austria", "institution": "Beta", "source_row": 6,
         "repeated_response": False},
    ])

    tex = module.render_descriptive_tex(report_payload(question), chart_dir=None, include_contribution_tables=True).tex

    assert r"\smaller[3]" in tex
    assert "Value & Country & Institutions" in tex
    assert r"{\raggedright Alpha [suspected repeated response]; Beta\par}" in tex
    assert "Source row" not in tex


def test_free_text_parent_header_lists_fixed_parent_questions_once():
    """Fixed parent columns appear in the header while cells contain values only.

    Returns:
        None. Fixed parent columns appear in the header while cells contain values only.
    """
    narrative = payload_with_repeated_and_free_text()["questions"][1]
    narrative["free_text_rows"][0]["parent_answers"].append(
        {"column": "Barrier B", "value": "Missing"}
    )
    narrative["free_text_rows"][0]["raw_parent_answers"].append(
        {"column": "Barrier B", "value": "Missing"}
    )

    tex = module.render_descriptive_tex(
        report_payload(narrative), chart_dir=None, include_parent_context=True,
    ).tex

    assert r"Parent context\par\smaller[3]Barrier A\par Barrier B\par" in tex
    assert r"frequently\par Missing\par" in tex
    assert "Barrier A =" not in tex
    assert "Barrier B =" not in tex


def test_free_text_table_uses_country_codes_and_omits_uniform_empty_parent_context():
    """Narrative tables reserve their width for institutions and responses, not empty metadata.

    Returns:
        None. Narrative tables reserve their width for institutions and responses, not empty metadata.
    """
    narrative = payload_with_repeated_and_free_text()["questions"][1]
    narrative["free_text_rows"][0]["country"] = "Czech Republic"
    narrative["free_text_rows"][0]["parent_answers"] = []

    tex = module.render_descriptive_tex(report_payload(narrative), chart_dir=None).tex

    assert "CC & Institution & Response" in tex
    assert "Source row" not in tex
    assert "Parent context" not in tex
    assert "CZ & Alpha" in tex
    assert "CC: ISO 3166-1 alpha-2 country code" in tex


def test_pie_labels_are_distributed_on_both_sides_of_the_chart():
    """Bilateral leader labels keep individual pie connectors short.

    Returns:
        None. Bilateral leader labels keep individual pie connectors short.
    """
    fragment = module.render_descriptive_tex(single_choice_payload_with_missing(), None).chart_fragments[
        "11-hosting-organisation"
    ]

    assert "-- (1.76," in fragment
    assert "-- (-1.76," in fragment
    assert "-- (1.76,1.06);" in fragment


def test_question_identifier_line_uses_compact_type_throughout():
    """The Question identifier label and identifier share the same compact style.

    Returns:
        None. The Question identifier label and identifier share the same compact style.
    """
    tex = module.render_descriptive_tex(single_choice_payload_with_missing(), None).tex

    assert r"\noindent\smaller[3] Question identifier: \texttt{" in tex


def test_question_identifier_has_a_small_following_paragraph_gap():
    """Question metadata is visibly separated from denominator metadata.

    Returns:
        None. Question metadata is visibly separated from denominator metadata.
    """
    tex = module.render_descriptive_tex(single_choice_payload_with_missing(), None).tex

    assert r"\normalsize\par\vspace{0.35\baselineskip}" in tex


def test_long_bar_charts_fill_printable_page_capacity_before_splitting():
    """Continuation charts use the printable page height, not an arbitrary half page.

    Returns:
        None. Continuation charts use the printable page height, not an arbitrary half page.
    """
    categories = [
        {"value": f"Category {index}", "count": index, "percent_base": 60, "percent": index / 60 * 100}
        for index in range(1, 61)
    ]
    chunks = module._bar_chunks(categories)
    question = structured_report_question(categories=categories)

    fragment = module.render_descriptive_tex(report_payload(question), None).chart_fragments[
        "09-institution-type"
    ]

    assert len(chunks) >= 2
    assert sum(module._bar_row_height(category) for category in chunks[0]) > module._BAR_PAGE_MAX_COORDINATE_HEIGHT - 1.35
    assert "\\clearpage" in fragment
    assert fragment.count("xmax=70.80") >= 2



def test_production_free_text_followups_have_validated_parent_contexts():
    """Configured SO2 follow-ups retain their immediately preceding structured context.

    Returns:
        None. Configured SO2 follow-ups retain their immediately preceding structured context.
    """
    schema = json.loads(
        (Path(__file__).parents[1] / "survey-mappings" / "so2_2025_descriptive_report.json").read_text()
    )
    by_number = {question["question_id"].split("_")[1]: question for question in schema["questions"]}
    expected_parents = {
        "010": "009", "013": "012", "017": "016", "019": "018", "022": "021",
        "024": "023", "025": "023", "026": "023", "028": "027",
        "030": "029", "031": "029", "032": "029", "033": "029",
        "036": "035", "037": "035", "038": "035", "039": "035", "040": "035", "041": "035",
        "043": "042", "045": "044", "047": "046", "051": "050", "078": "077",
        "080": "079", "093": "092",
    }

    for child, parent in expected_parents.items():
        assert by_number[child]["parent_columns"] == [by_number[parent]["column"]]

    intentionally_unfiltered = {"028", "054", "059", "062", "067", "072"}
    all_parented = {
        question["question_id"].split("_")[1]
        for question in schema["questions"]
        if question["question_type"] == "free_text" and question.get("parent_columns")
    }
    filtered = {
        question["question_id"].split("_")[1]
        for question in schema["questions"]
        if question.get("parent_context_values")
    }
    assert filtered | intentionally_unfiltered == all_parented
    assert filtered & intentionally_unfiltered == set()
    assert by_number["019"]["parent_context_values"] == {
        by_number["018"]["column"]: [
            "Other standards (any other terminologies, ontologies, common data models, or exchange formats) (please specify):"
        ]
    }

def test_free_text_evidence_table_uses_less_aggressive_compact_type():
    """Narrative evidence remains row-level but has a readable compact table size.

    Returns:
        None. Narrative evidence remains row-level but has a readable compact table size.
    """
    narrative = payload_with_repeated_and_free_text()["questions"][1]

    tex = module.render_descriptive_tex(report_payload(narrative), chart_dir=None).tex

    assert r"\smaller[1]" in tex
    assert "Source row" not in tex


def test_chart_dir_must_be_new_or_empty(tmp_path):
    """Renderer refuses to mix generated chart PDFs with pre-existing files.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. Renderer refuses to mix generated chart PDFs with pre-existing files.
    """
    target = tmp_path / "charts"
    target.mkdir()
    (target / "old.pdf").write_bytes(b"old")

    with pytest.raises(module.InputError, match="new or empty"):
        module.render_descriptive_pdf(rendered_payload(), tmp_path / "report.tex", None, target)


def test_pdf_render_overwrite_replaces_a_nonempty_chart_directory(tmp_path, monkeypatch):
    """Explicit overwrite replaces chart artifacts rather than mixing generations.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. Explicit overwrite replaces chart artifacts rather than mixing generations.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    chart_dir = tmp_path / "charts"
    chart_dir.mkdir()
    (chart_dir / "obsolete.pdf").write_bytes(b"old")

    module.render_descriptive_pdf(
        rendered_payload(), tmp_path / "report.tex", tmp_path / "report.pdf", chart_dir, overwrite=True,
    )

    assert not (chart_dir / "obsolete.pdf").exists()
    assert (chart_dir / "09-institution-type.pdf").read_bytes().startswith(b"%PDF")


def test_tex_only_render_does_not_require_a_compiler_or_render_chart_pdfs(tmp_path, monkeypatch):
    """Publishing TeX alone leaves PDF and standalone-chart compilation to explicit requests.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. Publishing TeX alone leaves PDF and standalone-chart compilation to explicit requests.
    """
    monkeypatch.setattr(
        module,
        "_run_xelatex",
        lambda *_args, **_kwargs: pytest.fail("TeX-only rendering must not invoke XeLaTeX"),
    )
    rendered = rendered_payload()
    report_tex = tmp_path / "report.tex"

    module.render_descriptive_pdf(rendered, report_tex, None, None)

    assert report_tex.read_text(encoding="utf-8") == rendered.tex


def test_pdf_render_stages_and_publishes_only_completed_outputs(tmp_path, monkeypatch):
    """Successful staged compiler outputs are atomically published to requested targets.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. Successful staged compiler outputs are atomically published to requested targets.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    rendered = rendered_payload()
    report_tex = tmp_path / "report.tex"
    report_pdf = tmp_path / "report.pdf"
    chart_dir = tmp_path / "charts"

    module.render_descriptive_pdf(rendered, report_tex, report_pdf, chart_dir)

    assert report_tex.read_text(encoding="utf-8") == rendered.tex
    assert report_pdf.read_bytes().startswith(b"%PDF")
    assert (chart_dir / "09-institution-type.pdf").read_bytes().startswith(b"%PDF")


def test_report_pdf_runs_xelatex_twice_to_resolve_the_table_of_contents(tmp_path, monkeypatch):
    """The report receives two passes while standalone chart files receive one.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. The report receives two passes while standalone chart files receive one.
    """
    calls = []

    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        assert "-no-shell-escape" in command
        calls.append(Path(command[-1]).name)
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    module.render_descriptive_pdf(rendered_payload(), tmp_path / "report.tex", tmp_path / "report.pdf", None)

    assert calls == ["report.tex", "report.tex"]


def test_pdf_publication_never_replaces_across_filesystems(tmp_path, monkeypatch):
    """Every promoted artifact is first staged beside its destination.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. Every promoted artifact is first staged beside its destination.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    real_replace = module.os.replace

    def reject_cross_device_replace(source, destination):
        """Raise a cross-device error for atomic-publication tests.

        Args:
            source: Source file or directory passed to the real filesystem operation unless failure is injected.
            destination: Publication target passed to the injected filesystem failure.

        Returns:
            The original path-replacement result when publication failure injection is inactive.
        """
        source_path = Path(source)
        destination_path = Path(destination)
        if source_path.parent.resolve() != destination_path.parent.resolve():
            raise OSError(__import__("errno").EXDEV, "simulated cross-device replace")
        return real_replace(source, destination)

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    monkeypatch.setattr(module.os, "replace", reject_cross_device_replace)

    module.render_descriptive_pdf(
        rendered_payload(), tmp_path / "report.tex", tmp_path / "report.pdf", tmp_path / "charts",
    )

    assert (tmp_path / "report.tex").is_file()
    assert (tmp_path / "report.pdf").is_file()
    assert (tmp_path / "charts" / "09-institution-type.pdf").is_file()


def test_chart_staging_failure_removes_target_filesystem_stages(tmp_path, monkeypatch):
    """A chart-copy failure removes every hidden target-side staging artifact.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. A chart-copy failure removes every hidden target-side staging artifact.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    real_copy2 = module.shutil.copy2

    def fail_chart_stage_copy(source, destination):
        """Inject the fail chart stage copy fixture.

        Args:
            source: Source file or directory passed to the real filesystem operation unless failure is injected.
            destination: Publication target passed to the injected filesystem failure.

        Returns:
            The original file-copy result when chart-staging failure injection is inactive.
        """
        if Path(destination).parent.name.startswith(".so2-charts-"):
            raise OSError("simulated chart staging failure")
        return real_copy2(source, destination)

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    monkeypatch.setattr(module.shutil, "copy2", fail_chart_stage_copy)
    report_tex = tmp_path / "report.tex"
    chart_dir = tmp_path / "charts"

    with pytest.raises(module.InputError, match="stage chart PDFs"):
        module.render_descriptive_pdf(rendered_payload(), report_tex, None, chart_dir)

    assert not report_tex.exists()
    assert not chart_dir.exists()
    assert list(tmp_path.iterdir()) == []


def test_pdf_render_keeps_final_outputs_absent_when_report_compilation_fails(
    tmp_path, monkeypatch,
):
    """A report compiler failure leaves no report or chart publication behind.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. A report compiler failure leaves no report or chart publication behind.
    """
    compilation_dirs = []

    def fake_xelatex(command, **_kwargs):
        """Fail report compilation but write sentinel PDFs for individual charts.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            CompletedProcess with exit status 1 for report.tex and 0 for chart sources.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        compilation_dirs.append(output_dir)
        if source.stem == "report":
            return __import__("subprocess").CompletedProcess(command, 1, "report failed", "")
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    report_tex = tmp_path / "report.tex"
    report_pdf = tmp_path / "report.pdf"
    chart_dir = tmp_path / "charts"

    with pytest.raises(module.InputError, match="report.tex"):
        module.render_descriptive_pdf(rendered_payload(), report_tex, report_pdf, chart_dir)

    assert not report_tex.exists()
    assert not report_pdf.exists()
    assert not chart_dir.exists()
    assert len(set(compilation_dirs)) == 2


def test_pdf_render_rolls_back_all_outputs_when_publication_fails(tmp_path, monkeypatch):
    """A publication error removes every final artifact already promoted.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. A publication error removes every final artifact already promoted.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    real_replace = module.os.replace

    fail_once = True

    def fail_report_pdf_publication(source, destination):
        """Inject the fail report pdf publication fixture.

        Args:
            source: Source file or directory passed to the real filesystem operation unless failure is injected.
            destination: Publication target passed to the injected filesystem failure.

        Returns:
            The original path-replacement result when publication failure injection is inactive.
        """
        nonlocal fail_once
        if Path(destination).name == "report.pdf" and fail_once:
            fail_once = False
            raise OSError("simulated publication failure")
        return real_replace(source, destination)

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    monkeypatch.setattr(module.os, "replace", fail_report_pdf_publication)
    report_tex = tmp_path / "report.tex"
    report_pdf = tmp_path / "report.pdf"
    chart_dir = tmp_path / "charts"

    with pytest.raises(module.InputError, match="publish"):
        module.render_descriptive_pdf(rendered_payload(), report_tex, report_pdf, chart_dir)

    assert not report_tex.exists()
    assert not report_pdf.exists()
    assert not chart_dir.exists()


def test_pdf_render_restores_existing_report_outputs_when_publication_fails(
    tmp_path, monkeypatch,
):
    """Rollback preserves report files that existed before publication began.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. Rollback preserves report files that existed before publication began.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    real_replace = module.os.replace

    fail_once = True

    def fail_report_pdf_publication(source, destination):
        """Inject the fail report pdf publication fixture.

        Args:
            source: Source file or directory passed to the real filesystem operation unless failure is injected.
            destination: Publication target passed to the injected filesystem failure.

        Returns:
            The original path-replacement result when publication failure injection is inactive.
        """
        nonlocal fail_once
        if Path(destination).name == "report.pdf" and fail_once:
            fail_once = False
            raise OSError("simulated publication failure")
        return real_replace(source, destination)

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    monkeypatch.setattr(module.os, "replace", fail_report_pdf_publication)
    report_tex = tmp_path / "report.tex"
    report_pdf = tmp_path / "report.pdf"
    report_tex.write_text("previous report", encoding="utf-8")
    report_pdf.write_bytes(b"previous PDF")

    with pytest.raises(module.InputError, match="publish"):
        module.render_descriptive_pdf(rendered_payload(), report_tex, report_pdf, None)

    assert report_tex.read_text(encoding="utf-8") == "previous report"
    assert report_pdf.read_bytes() == b"previous PDF"


def test_pdf_render_restores_existing_additional_text_output_when_publication_fails(
    tmp_path, monkeypatch,
):
    """One transaction restores a prior payload when its final promotion fails.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. One transaction restores a prior payload when its final promotion fails.
    """
    real_replace = module.os.replace
    fail_once = True

    def fail_payload_publication(source, destination):
        """Inject the fail payload publication fixture.

        Args:
            source: Source file or directory passed to the real filesystem operation unless failure is injected.
            destination: Publication target passed to the injected filesystem failure.

        Returns:
            The original path-replacement result when publication failure injection is inactive.
        """
        nonlocal fail_once
        if Path(destination).name == "descriptive.json" and fail_once:
            fail_once = False
            raise OSError("simulated payload publication failure")
        return real_replace(source, destination)

    monkeypatch.setattr(module.os, "replace", fail_payload_publication)
    report_tex = tmp_path / "report.tex"
    output_json = tmp_path / "descriptive.json"
    report_tex.write_text("previous report", encoding="utf-8")
    output_json.write_text('{"previous": true}\n', encoding="utf-8")

    with pytest.raises(module.InputError, match="simulated payload publication failure"):
        module.render_descriptive_pdf(
            rendered_payload(),
            report_tex,
            None,
            None,
            overwrite=True,
            additional_text_outputs={output_json: '{"current": true}\n'},
        )

    assert report_tex.read_text(encoding="utf-8") == "previous report"
    assert output_json.read_text(encoding="utf-8") == '{"previous": true}\n'


def test_pdf_render_reports_chart_publication_and_restoration_failures(
    tmp_path, monkeypatch,
):
    """A failed chart rollback keeps the publication failure visible and actionable.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. A failed chart rollback keeps the publication failure visible and actionable.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    real_replace = module.os.replace
    real_mkdir = Path.mkdir

    def fail_chart_publication(source, destination):
        """Inject the fail chart publication fixture.

        Args:
            source: Source file or directory passed to the real filesystem operation unless failure is injected.
            destination: Publication target passed to the injected filesystem failure.

        Returns:
            The original path-replacement result when publication failure injection is inactive.
        """
        if Path(destination).name == "charts" and Path(source).name.startswith(".so2-charts-"):
            raise OSError("simulated chart publication failure")
        return real_replace(source, destination)

    def fail_chart_directory_restoration(path, *args, **kwargs):
        """Inject the fail chart directory restoration fixture.

        Args:
            path: Directory to create; creating the final chart_dir is made to fail during rollback.
            *args: Path.mkdir positional mode/options forwarded unless rollback failure is injected.
            **kwargs: Path.mkdir keyword options, such as parents/exist_ok, forwarded unchanged.

        Returns:
            The original directory-creation result when restoration failure injection is inactive.
        """
        if path == chart_dir:
            raise OSError("simulated chart restoration failure")
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)
    monkeypatch.setattr(module.os, "replace", fail_chart_publication)
    report_tex = tmp_path / "report.tex"
    chart_dir = tmp_path / "charts"
    chart_dir.mkdir()
    monkeypatch.setattr(Path, "mkdir", fail_chart_directory_restoration)

    with pytest.raises(
        module.InputError,
        match="simulated chart publication failure.*rollback could not establish a clean state.*simulated chart restoration failure",
    ):
        module.render_descriptive_pdf(rendered_payload(), report_tex, None, chart_dir)


def test_pdf_render_rejects_empty_symlink_chart_output_directory(tmp_path, monkeypatch):
    """An empty symlink must not redirect chart publication outside the requested path.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. An empty symlink must not redirect chart publication outside the requested path.
    """
    def fake_xelatex(command, **_kwargs):
        """Write a sentinel PDF instead of invoking XeLaTeX.

        Args:
            command: Command vector captured by the fake XeLaTeX invocation.
            **_kwargs: Additional keyword arguments accepted to preserve the patched helper signature.

        Returns:
            A successful completed-process result that simulates a XeLaTeX invocation.
        """
        output_dir = Path(command[command.index("-output-directory") + 1])
        source = Path(command[-1])
        (output_dir / f"{source.stem}.pdf").write_bytes(b"%PDF-1.4\nmock")
        return __import__("subprocess").CompletedProcess(command, 0, "", "")

    charts_target = tmp_path / "actual-charts"
    charts_target.mkdir()
    chart_link = tmp_path / "charts"
    chart_link.symlink_to(charts_target, target_is_directory=True)
    monkeypatch.setattr(module.subprocess, "run", fake_xelatex)

    with pytest.raises(module.InputError, match="must not be a symbolic link"):
        module.render_descriptive_pdf(rendered_payload(), tmp_path / "report.tex", None, chart_link)


@pytest.mark.skipif(shutil.which("xelatex") is None, reason="XeLaTeX is not installed")
def test_real_xelatex_renders_minimal_descriptive_report(tmp_path):
    """A minimal real report compiles to a vector PDF when XeLaTeX is available.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.

    Returns:
        None. A minimal real report compiles to a vector PDF when XeLaTeX is available.
    """
    rendered = module.render_descriptive_tex(multi_choice_payload(), chart_dir=None)

    module.render_descriptive_pdf(rendered, tmp_path / "report.tex", tmp_path / "report.pdf", None)

    assert (tmp_path / "report.pdf").read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize(
    "mutate, message",
    [
        (lambda payload: payload.pop("provenance"), "provenance"),
        (
            lambda payload: payload["questions"][0].update(
                {"population": {"N": 3, "A": "2", "M": 1}}
            ),
            "population",
        ),
        (
            lambda payload: payload["questions"][0].update(
                {"question_type": "invented"}
            ),
            "question_type",
        ),
        (
            lambda payload: payload["questions"][0].update(
                {"categories": [{"value": "LIMS", "count": -1}]}
            ),
            "categories",
        ),
        (
            lambda payload: payload["questions"][0].update(
                {"contributions": [{"value": "PACS"}]}
            ),
            "contributions",
        ),
        (
            lambda payload: payload["questions"][0]["pie_categories"][0].pop("count"),
            "pie_categories",
        ),
    ],
)
def test_renderer_rejects_malformed_nested_payload_as_input_error(mutate, message):
    """Malformed external payloads never escape as incidental Python exceptions.

    Args:
        mutate: Payload mutation applied before renderer input validation.
        message: Expected diagnostic substring asserted for the invalid input.

    Returns:
        None. Malformed external payloads never escape as incidental Python exceptions.
    """
    payload = deepcopy(multi_choice_payload())
    mutate(payload)

    with pytest.raises(module.InputError, match=message):
        module.render_descriptive_tex(payload, chart_dir=None)


def test_public_descriptive_apis_document_contracts():
    """Public APIs state their inputs, results, and user-facing failure modes.

    Returns:
        None. Public APIs state their inputs, results, and user-facing failure modes.
    """
    public_functions = [
        module.load_descriptive_schema,
        module.is_nonblank_response_row,
        module.validate_descriptive_schema,
        module.read_descriptive_workbook,
        module.build_descriptive_payload,
        module.render_descriptive_tex,
        module.render_descriptive_pdf,
    ]

    for function in public_functions:
        docstring = inspect.getdoc(function) or ""
        assert "Args:" in docstring, function.__name__
        assert "Returns:" in docstring, function.__name__
        if function is not module.is_nonblank_response_row:
            assert "Raises:" in docstring, function.__name__


def test_target_filesystem_staging_write_failure_is_input_error_without_output(
    tmp_path, monkeypatch,
):
    """A target-side write error is actionable and leaves no published file.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. A target-side write error is actionable and leaves no published file.
    """
    rendered = rendered_payload()
    report_tex = tmp_path / "report.tex"
    real_write_text = Path.write_text

    def fail_publication_stage(path, *args, **kwargs):
        """Inject the fail publication stage fixture.

        Args:
            path: Text-write destination; sibling .so2-stage- files trigger the injected OSError.
            *args: Path.write_text content/options forwarded when this destination is not rejected.
            **kwargs: Path.write_text keyword options, including encoding, forwarded unchanged.

        Returns:
            The original text-write result when output-publication failure injection is inactive.
        """
        if path.parent == tmp_path and ".so2-stage-" in path.name:
            raise OSError("simulated target write failure")
        return real_write_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_publication_stage)

    with pytest.raises(module.InputError, match="stage.*simulated target write failure"):
        module.render_descriptive_pdf(rendered, report_tex, None, None)

    assert not report_tex.exists()
    assert not list(tmp_path.glob(".*.so2-stage-*"))


def test_chart_source_write_failure_is_input_error_without_output(tmp_path, monkeypatch):
    """Temporary chart-source write failures use the public error boundary.

    Args:
        tmp_path: Pytest-managed temporary filesystem directory for this test case.
        monkeypatch: Pytest monkeypatch fixture; temporary dependency and environment overrides are undone after the test.

    Returns:
        None. Temporary chart-source write failures use the public error boundary.
    """
    rendered = rendered_payload()
    report_tex = tmp_path / "report.tex"
    chart_dir = tmp_path / "charts"
    real_write_text = Path.write_text

    def fail_chart_source(path, *args, **kwargs):
        """Inject the fail chart source fixture.

        Args:
            path: Text-write destination; the standalone chart TeX source triggers the injected OSError.
            *args: Path.write_text content/options forwarded when this destination is not rejected.
            **kwargs: Path.write_text keyword options, including encoding, forwarded unchanged.

        Returns:
            The original text-write result when output-publication failure injection is inactive.
        """
        if path.parent.name.startswith("so2-charts-"):
            raise OSError("simulated chart source write failure")
        return real_write_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_chart_source)

    with pytest.raises(module.InputError, match="chart source.*simulated chart source write"):
        module.render_descriptive_pdf(rendered, report_tex, None, chart_dir)

    assert not report_tex.exists()
    assert not chart_dir.exists()


def test_form_manifest_structure_exposes_matrix_rows_and_requiredness():
    """Runtime form metadata is derived from JSON rather than XML serialization.

    Returns:
        None. Runtime form metadata is derived from JSON rather than XML serialization.
    """
    manifest = Path(__file__).parents[1] / "survey-mappings" / "so2_2025_form.json"

    structure = module.load_form_manifest_structure(manifest)

    question = structure["questions"][module._form_label("How many years of experience do you have in the field?")]
    assert question["response_type"] == "Single Choice"
    assert question["requiredness"] == "mandatory"
    assert any(item["response_type"] == "Single Choice Matrix Question" for item in structure["questions"].values())


def test_pie_leader_lines_use_radial_pie_arc_intersections():
    """Pie leaders start at the arc point nearest the positioned swatch.

    Returns:
        None. Pie leaders start at the arc point nearest the positioned swatch.
    """
    fragment = module._pie_fragment({
        "pie_categories": [
            {"value": "Alpha", "count": 3, "percent": 75, "excluded_from_chart": False},
            {"value": "Beta", "count": 1, "percent": 25, "excluded_from_chart": False},
        ],
    }, answered_only=False)

    assert "dashed,thin] (" in fragment
    assert "-- (1.76," in fragment or "-- (-1.76," in fragment
    assert ":1.5) -- (1.72," not in fragment
    assert ":1.5) -- (-1.72," not in fragment


def test_report_preamble_uses_libertine_typeface():
    """Reports select Libertine consistently for XeLaTeX rendering.

    Returns:
        None. Reports select Libertine consistently for XeLaTeX rendering.
    """
    preamble = module._preamble()
    assert r"\usepackage{libertine}" in preamble
    assert r"\tikzset{every picture/.append style={font=\sffamily}}" in preamble
    assert r"\pgfplotsset{every axis/.append style={font=\sffamily}}" in preamble


def test_tikz_annotations_keep_sans_serif_when_using_small_fonts():
    """Explicit TikZ font-size styles must not discard the chart sans-serif family.

    Returns:
        None. Explicit TikZ font-size styles must not discard the chart sans-serif family.
    """
    pie = module._pie_fragment({"pie_categories": [{"value": "Yes", "count": 1, "percent": 100, "excluded_from_chart": False}]}, False, 4 / 3)
    bar = module._bar_fragment(structured_report_question())
    heatmap = module._association_heatmap_fragment(returned_data_definition(), returned_data_pair())

    assert r"font=\sffamily\scriptsize" in pie
    assert r"font=\sffamily\scriptsize" in bar
    assert r"{\sffamily\scriptsize 8}" in heatmap


def test_response_structure_prints_concise_status_and_dependencies():
    """Report metadata shows a plain status plus readable routing evidence.

    Returns:
        None. Report metadata shows a plain status plus readable routing evidence.
    """
    text = module._response_structure_text({"form": {
        "response_type": "Free Text", "requiredness": "optional",
        "dependencies": [{"parent_question": "Institution type", "answer": "Other"}],
    }})

    assert "Response type: free text; Optional." in text
    assert "Shown when: Institution type = Other." in text
    assert "mandatory/optional" not in text


def test_manifest_structure_resolves_dependency_to_human_labels():
    """Manifest routing is readable in the descriptive report metadata.

    Returns:
        None. Manifest routing is readable in the descriptive report metadata.
    """
    manifest = Path(__file__).parents[1] / "survey-mappings" / "so2_2025_form.json"
    structure = module.load_form_manifest_structure(manifest)
    form = structure["questions"][module._form_label("Type of Institution")]

    assert form["dependencies"] == [{
        "parent_question": "What type of institution do you work for? (Select all that apply)",
        "answer": "Other (please specify):",
    }]


def test_render_rejects_non_positive_piechart_ratio():
    """The renderer rejects invalid direct API ratios before layout arithmetic.

    Returns:
        None. The renderer rejects invalid direct API ratios before layout arithmetic.
    """
    with pytest.raises(module.InputError, match="max_piechart_ratio must be positive"):
        module.render_descriptive_tex(single_choice_payload_with_missing(), None, max_piechart_ratio=0)


def test_matrix_rows_render_as_subsections_under_one_parent_section():
    """Single-choice matrix rows share their manifest parent section.

    Returns:
        None. Single-choice matrix rows share their manifest parent section.
    """
    payload = single_choice_payload_with_missing()
    row = payload["questions"][0]
    row["form"] = {"response_type": "Single Choice Matrix Question", "requiredness": "mandatory", "dependencies": [], "matrix_parent": "Barrier matrix", "matrix_row": "GDPR"}
    tex = module.render_descriptive_tex(payload, None).tex
    assert r"\section{Barrier matrix}" in tex
    assert r"\subsection{GDPR}" in tex


def test_matrix_rows_repeat_parent_metadata_only_once():
    """Matrix parent metadata is printed once before its child pie sections.

    Returns:
        None. Matrix parent metadata is printed once before its child pie sections.
    """
    payload = single_choice_payload_with_missing()
    first = payload["questions"][0]
    first["form"] = {"response_type": "Single Choice Matrix Question", "requiredness": "mandatory", "dependencies": [], "matrix_parent": "Barrier matrix", "matrix_row": "GDPR"}
    second = deepcopy(first)
    second["question_id"] = "q_012_licensing"
    second["label"] = "Barrier matrix: Licensing"
    second["form"] = {**first["form"], "matrix_row": "Licensing"}
    payload["questions"].append(second)

    tex = module.render_descriptive_tex(payload, None).tex

    assert tex.count(r"\section{Barrier matrix}") == 1
    assert tex.count(r"Response type: single-choice matrix; Mandatory.") == 1
    assert r"\subsection{GDPR}" in tex
    assert r"\subsection{Licensing}" in tex


def test_pie_overflow_uses_keyed_labels_and_full_legend():
    """Unfit full pie labels fall back to escaped keys with complete evidence.

    Returns:
        None. Unfit full pie labels fall back to escaped keys with complete evidence.
    """
    q={"pie_categories":[{"value":"A very long category label "*8+str(i),"count":1,"excluded_from_chart":False} for i in range(8)]}
    tex=module._pie_fragment(q,False)
    assert r"\#1" in tex
    assert r"\textit{Legend}" in tex
