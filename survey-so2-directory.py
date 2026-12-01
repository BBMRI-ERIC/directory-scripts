#!/usr/bin/python3
# vim:ts=4:sw=4:tw=0:sts=4:et

"""Analyze SO2 survey responses against the BBMRI Directory."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
import logging
import re
import shutil
import subprocess
import tempfile
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import pandas as pd

from cli_common import (
    add_directory_auth_arguments,
    add_directory_schema_argument,
    add_logging_arguments,
    build_parser,
    configure_logging,
)
Directory: Any = None
from duo_terms import normalize_duo_term_ids
from fix_proposals import EntityFixProposal, compute_checksum
from oomutils import estimate_count_from_oom_or_none


DEFAULT_MAPPING_FILE = Path("survey-mappings/so2_2025_directory_mapping.json")
DEFAULT_OBJECTIVES_MAPPING_FILE = Path("survey-mappings/so2_2025_question_to_strategic_objectives.json")
DEFAULT_UPSET_REGISTRY = Path("survey-mappings/so2_2025_upsets.json")
DEFAULT_ASSOCIATION_HEATMAP_REGISTRY = Path(
    "survey-mappings/so2_2025_association_heatmaps.json"
)

EXIT_OK = 0
EXIT_RUNTIME_ERROR = 1
EXIT_INPUT_ERROR = 2

COUNTRY_NAME_TO_ISO2 = {
    "austria": "AT",
    "belgium": "BE",
    "bulgaria": "BG",
    "czech republic": "CZ",
    "denmark": "DK",
    "estonia": "EE",
    "finland": "FI",
    "france": "FR",
    "germany": "DE",
    "lithuania": "LT",
    "malta": "MT",
    "netherlands": "NL",
    "norway": "NO",
    "poland": "PL",
    "slovakia": "SK",
    "spain": "ES",
    "espana": "ES",
    "espana ": "ES",
    "sweden": "SE",
    "swiss": "CH",
    "switzerland": "CH",
}

GENERIC_TEXT_FIELDS = {"description", "access_description", "url", "access_uri", "name"}
BOOLEAN_UPDATE_FIELDS = {
    ("BIOBANK", "collaboration_non_for_profit"),
    ("BIOBANK", "collaboration_commercial"),
    ("COLLECTION", "collaboration_non_for_profit"),
    ("COLLECTION", "collaboration_commercial"),
    ("COLLECTION", "commercial_use"),
}

GENERIC_INSTITUTION_TOKENS = {
    "and",
    "bank",
    "biobank",
    "center",
    "centre",
    "de",
    "der",
    "des",
    "di",
    "faculty",
    "for",
    "hospital",
    "hospitals",
    "hopitaux",
    "infrastructure",
    "institute",
    "inst",
    "la",
    "medical",
    "of",
    "repository",
    "resource",
    "service",
    "services",
    "the",
    "universitaire",
    "universitaires",
    "university",
}
INSTITUTION_ACRONYM_STOPWORDS = {
    "and",
    "de",
    "der",
    "des",
    "di",
    "for",
    "la",
    "of",
    "the",
}

INLINE_BREAK_PATTERN = re.compile(
    r"bbmri-eric:[A-Za-z0-9:._-]+|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
)
WHOLE_IDENTIFIER_PATTERN = re.compile(r"^(?:\([A-Z]{2}\)\s+)?(?:BIOBANK|COLLECTION|CONTACT|NETWORK)\s+bbmri-eric:[A-Za-z0-9:._-]+$|^bbmri-eric:[A-Za-z0-9:._-]+$|^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$|^[A-Z]{2}_[A-Za-z0-9._-]+$")


TECHNOLOGY_DIRECT_ACCESS_FIELD = "Does the repository have a direct access to data from any of the following technologies? (Select all that apply)"
TECHNOLOGY_MODALITIES = [
    {
        "id": "sequencing",
        "label": "NGS",
        "choice": "Next-gen sequencing (if yes, specify technology/vendor)",
        "detail_field": "Next-gen sequencing technology/vendor",
    },
    {
        "id": "genotyping_panels",
        "label": "Genotyping / panels",
        "choice": None,
        "detail_field": "Technologies",
    },
    {
        "id": "radiology",
        "label": "Radiology imaging",
        "choice": "Radiology imaging (if yes, specify technology/vendor)",
        "detail_field": "Radiology imaging technology/vendor",
    },
    {
        "id": "pathology",
        "label": "Pathology imaging",
        "choice": "Pathology imaging (if yes, specify technology/vendor)",
        "detail_field": "Pathology imaging technology/vendor",
    },
    {
        "id": "proteomics",
        "label": "Proteomics",
        "choice": "Proteomics (if yes, specify technology/vendor)",
        "detail_field": "Proteomics technology/vendor",
    },
    {
        "id": "metabolomics",
        "label": "Metabolomics",
        "choice": "Metabolomics (if yes, specify technology/vendor)",
        "detail_field": "Metabolomics technology/vendor",
    },
    {
        "id": "other_technology",
        "label": "Other technology",
        "choice": "Other (please specify):",
        "detail_field": "Technologies",
    },
]
TECHNOLOGY_NEGATIVE_PREFIXES = (
    "no",
    "none",
    "not ",
    "without ",
    "i dont know",
    "no access",
    "no direct access",
    "not applicable",
    "n a",
)
RADIOLOGY_PRESENCE_FIELD = "Does your biobank provide access to radiology datasets?"
PATHOLOGY_PRESENCE_FIELD = (
    "Does your biobank provide access to whole-slide image (WSI) histopathology datasets? "
    "E.g., disease-focused cohorts with clinical and/or molecular annotations or normal-tissue reference histology "
    "across multiple organs from non-diseased donors?"
)
QUESTION_DRIVEN_MODALITIES = {
    "radiology": RADIOLOGY_PRESENCE_FIELD,
    "pathology": PATHOLOGY_PRESENCE_FIELD,
}

FINDING_TYPE_METADATA = {
    "row_resolution": {
        "directory_fields": ["BIOBANK.id", "BIOBANK.name", "BIOBANK.country", "COLLECTION.id"],
        "comparison_description": (
            "Resolve the survey row conservatively: explicit network/biobank ID first, explicit collection IDs second, "
            "then exact respondent-email contact matching, then institution-name matching (certain or approximate). "
            "Approximate name matches remain analysis-only."
        ),
    },
    "geo.country": {
        "directory_fields": ["BIOBANK.country"],
        "comparison_description": "Normalize the survey country to ISO-2 and compare it exactly with the mapped Directory biobank country.",
    },
    "biobank.name": {
        "directory_fields": ["BIOBANK.name"],
        "comparison_description": (
            "Normalize institution names (case, accents, common aliases) and compare them textually. "
            "Differences remain manual-review findings because naming conventions differ."
        ),
    },
    "contact.email": {
        "directory_fields": ["CONTACT.email"],
        "comparison_description": "Compare the respondent email with the mapped Directory contact email case-insensitively.",
    },
    "promotion.partnership_interest": {
        "directory_fields": ["BIOBANK.collaboration_non_for_profit", "BIOBANK.collaboration_commercial"],
        "comparison_description": (
            "Translate the survey partnership-interest answer into expected collaboration flags directionally only. "
            "This is intentionally a plausible/manual mapping, not an exact semantic equivalence."
        ),
    },
    "promotion.partnership_interest.duo": {
        "directory_fields": ["COLLECTION.data_use", "COLLECTION.collaboration_commercial", "BIOBANK.collaboration_commercial"],
        "comparison_description": (
            "For a survey row mapped to exactly one collection, treat an academic-only promotion answer as a plausible "
            "signal for the existing AccessPolicies DUO restriction DUO:0000018 (not-for-profit, non-commercial use only), "
            "but only when the collection is not already commercial."
        ),
    },
    "sample_types.materials": {
        "directory_fields": ["COLLECTION.materials"],
        "comparison_description": (
            "Map structured survey sample-type answers to Directory material terms. Compare at aggregate scope across the "
            "mapped collections; emit collection-level update proposals only when the survey row maps to exactly one collection."
        ),
    },
    "biobank_size.samples": {
        "directory_fields": ["COLLECTION.size", "COLLECTION.order_of_magnitude"],
        "comparison_description": (
            "Compare the survey's approximate sample-size bucket with the mapped collection scope. "
            "Use a scope-local sum of top-level explicit collection sizes, with order-of-magnitude fallback only when an "
            "explicit size is absent for a top-level collection in the mapped scope."
        ),
    },
    "imaging.wsi_presence": {
        "directory_fields": [
            "COLLECTION.type",
            "COLLECTION.data_categories",
            "COLLECTION.imaging_modality",
            "COLLECTION.image_dataset_type",
            "COLLECTION.description",
        ],
        "comparison_description": (
            "The Directory has no dedicated WSI field. Compare the survey WSI answer against generic imaging support "
            "signals plus unstructured text hints only."
        ),
    },
    "imaging.radiology_presence": {
        "directory_fields": [
            "COLLECTION.type",
            "COLLECTION.data_categories",
            "COLLECTION.imaging_modality",
            "COLLECTION.description",
        ],
        "comparison_description": (
            "Compare the survey radiology answer against generic imaging support plus radiology-specific modality/text hints. "
            "When the survey scope maps to exactly one collection and no imaging metadata exists, only the generic IMAGE / "
            "IMAGING_DATA fields are proposed automatically."
        ),
    },
}


class InputError(Exception):
    """Raised for user-facing input/configuration problems."""


def build_cli() -> argparse.ArgumentParser:
    """Build the SO2 analysis and descriptive-report command-line parser.

    Returns:
        Configured top-level argparse parser with all supported subcommands."""
    parser = build_parser(description="Analyze the SO2 Datafication survey against the BBMRI Directory.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    analyze = subparsers.add_parser("analyze", help="Analyze survey responses and write findings JSON.")
    _add_common_cli(analyze)
    analyze.add_argument("-i", "--survey-file", required=True, help="Path to the SO2 survey XLSX export.")
    analyze.add_argument(
        "-m",
        "--mapping-file",
        default=str(DEFAULT_MAPPING_FILE),
        help="Path to the editable survey-to-Directory mapping JSON.",
    )
    analyze.add_argument(
        "--objectives-mapping-file",
        default=str(DEFAULT_OBJECTIVES_MAPPING_FILE),
        help="Path to the survey-question to strategic-objective mapping JSON.",
    )
    analyze.add_argument("-o", "--output-json", required=True, help="Write findings JSON to this path.")
    analyze.add_argument("--output-tex", help="Optional path for the rendered TeX report.")
    analyze.add_argument("--output-pdf", help="Optional path for the rendered PDF report.")
    analyze.add_argument(
        "--output-tech-upset-prefix",
        help=(
            "Optional output prefix; writes a technology-modality CSV matrix plus an R script "
            "that renders UpSet and deviation plots to PDF/PNG."
        ),
    )

    render = subparsers.add_parser("render-report", help="Render TeX/PDF from an existing findings JSON file.")
    add_logging_arguments(render)
    render.add_argument("-i", "--input-json", required=True, help="Findings JSON produced by analyze.")
    render.add_argument("--output-tex", help="Optional path for the rendered TeX report; defaults next to the input JSON when rendering PDF.")
    render.add_argument("--output-pdf", help="Optional path for the rendered PDF report.")
    render.add_argument(
        "--output-tech-upset-prefix",
        help=(
            "Optional output prefix; writes a technology-modality CSV matrix plus an R script "
            "that renders UpSet and deviation plots to PDF/PNG."
        ),
    )

    describe = subparsers.add_parser("describe", help="Build descriptive statistics without Directory access.")
    add_logging_arguments(describe)
    form_export = subparsers.add_parser("export-eus-form-json", help="Generate a JSON form manifest from an EUSurvey archive.")
    add_logging_arguments(form_export)
    form_export.add_argument("--form-eus", required=True, help="Path to the authoritative EUSurvey .eus archive.")
    form_export.add_argument("-o", "--output-json", required=True, help="Write the generated form manifest JSON to this path.")
    describe.add_argument("-i", "--survey-file", required=True, help="Path to the SO2 survey XLSX export.")
    describe.add_argument("--descriptive-schema", required=True, help="Path to the descriptive-workbook schema JSON.")
    describe.add_argument("--form-json", required=True, help="Path to the generated authoritative SO2 form manifest JSON.")
    describe.add_argument("--response-identities", help="Reviewed offline identities and country corrections; defaults to the local private mapping when present, otherwise the empty example template.")
    describe.add_argument(
        "--association-heatmap-registry",
        default=str(DEFAULT_ASSOCIATION_HEATMAP_REGISTRY),
        help="Approved association-heatmap registry JSON.",
    )
    describe.add_argument(
        "--include-exploratory-association-heatmaps",
        action="store_true",
        help="Include registry definitions marked exploratory in the report payload and charts.",
    )
    describe.add_argument("-o", "--output-json", required=True, help="Write descriptive-statistics payload JSON to this path.")
    describe.add_argument("--output-tex", help="Optional path for the rendered TeX report.")
    describe.add_argument("--output-pdf", help="Optional path for the rendered PDF report.")
    describe.add_argument("--output-chart-dir", help="Optional new or empty directory for rendered chart PDFs.")
    describe.add_argument("--long-report", action="store_true", help="Include grouped structured-response contribution tables.")
    describe.add_argument(
        "--include-parent-context", action="store_true",
        help="Include complete raw parent answers in free-text evidence tables.",
    )
    describe.add_argument("--overwrite", action="store_true", help="Replace existing describe outputs after successful regeneration.")
    describe.add_argument("--max-piechart-ratio", default="4:3", help="Maximum pie-chart width:height ratio (for example 4:3 or 16:9).")
    describe.add_argument(
        "--upset-assets-dir",
        help="Optional validated external ComplexUpset asset directory to embed in the report.",
    )

    export_upset = subparsers.add_parser(
        "export-descriptive-upset-r",
        help="Write optional ComplexUpset CSV/R assets from a descriptive payload.",
    )
    add_logging_arguments(export_upset)
    export_upset.add_argument("-i", "--input-json", required=True, help="Descriptive-statistics payload JSON produced by describe.")
    export_upset.add_argument("--output-dir", required=True, help="New output directory for CSV/R UpSet assets.")
    export_upset.add_argument("--upset-registry", default=str(DEFAULT_UPSET_REGISTRY), help="Approved UpSet-definition registry JSON.")
    export_upset.add_argument("--overwrite", action="store_true", help="Replace an existing output bundle after successful regeneration.")

    for map_kind in ("so2", "mucp"):
        export_map = subparsers.add_parser(f"export-{map_kind}-map-r", help="Prepare externally rendered survey participation maps.")
        _add_common_cli(export_map)
        from cli_common import add_withdrawn_scope_arguments, add_purge_cache_arguments
        add_withdrawn_scope_arguments(export_map)
        add_purge_cache_arguments(export_map, ["directory"])
        export_map.add_argument("-i", "--input-json", required=True, help="Descriptive SO2 or combined MuCP JSON.")
        if map_kind == "mucp":
            export_map.add_argument("--so2-json", required=True, help="Full SO2 descriptive JSON from the same workbook.")
        export_map.add_argument("--output-dir", required=True, help="Destination for frozen map inputs.")
        export_map.add_argument("--map-layout", choices=("bbmri-members", "oec", "both"), default="both")
        export_map.add_argument("--directory-inventory", help="Reuse a frozen Directory inventory instead of connecting.")
        export_map.add_argument("--participation-identities", help="Source-bound reviewed map identity groups.")
        export_map.add_argument("--overwrite", action="store_true", help="Replace a prepared map bundle after successful staging.")

    render_descriptive = subparsers.add_parser("render-descriptive-report", help="Render TeX/PDF from a descriptive-statistics payload.")
    add_logging_arguments(render_descriptive)
    render_descriptive.add_argument("-i", "--input-json", required=True, help="Descriptive-statistics payload JSON produced by describe.")
    render_descriptive.add_argument("--output-tex", help="Optional path for the rendered TeX report; defaults next to the input JSON when rendering PDF or charts.")
    render_descriptive.add_argument("--output-pdf", help="Optional path for the rendered PDF report.")
    render_descriptive.add_argument("--output-chart-dir", help="Optional new or empty directory for rendered chart PDFs.")
    render_descriptive.add_argument(
        "--include-exploratory-association-heatmaps", action="store_true",
        help="Include exploratory association panels already present in the payload.",
    )
    render_descriptive.add_argument("--long-report", action="store_true", help="Include grouped structured-response contribution tables.")
    render_descriptive.add_argument(
        "--include-parent-context", action="store_true",
        help="Include complete raw parent answers in free-text evidence tables.",
    )
    render_descriptive.add_argument(
        "--max-piechart-ratio", default="4:3",
        help="Maximum pie-chart width:height ratio (for example 4:3 or 16:9).",
    )
    export = subparsers.add_parser("export-update-plan", help="Export qcheck-updater-compatible JSON from findings.")
    add_logging_arguments(export)
    export.add_argument("-i", "--input-json", required=True, help="Findings JSON produced by analyze.")
    export.add_argument("-o", "--output-json", required=True, help="Write update-plan JSON to this path.")
    export.add_argument(
        "--min-confidence",
        default="uncertain",
        choices=["uncertain", "almost_certain", "certain"],
        help="Minimum confidence to export into the update plan.",
    )
    merge = subparsers.add_parser("merge-mucp", help="Enrich MuCP with SO2 evidence for an explicit unique-biobank cohort.")
    _add_common_cli(merge)
    from cli_common import add_withdrawn_scope_arguments, add_purge_cache_arguments
    add_withdrawn_scope_arguments(merge)
    add_purge_cache_arguments(merge, ["directory"])
    merge.add_argument("-i", "--survey-file", required=True, help="SO2 survey XLSX export.")
    merge.add_argument("--descriptive-schema", required=True, help="SO2 descriptive question schema.")
    merge.add_argument("--form-json", required=True, help="Authoritative generated SO2 form manifest.")
    merge.add_argument("--so2-findings", help="Optional source-bound reviewed SO2 resolution findings.")
    merge.add_argument("--mucp-json", required=True, help="Source-complete MuCP response JSON.")
    merge.add_argument("--mucp-schema", required=True, help="Local MuCP Draft 2020-12 schema.")
    merge.add_argument("--join", choices=["inner", "all-MuCP", "all-SO2", "outer"], default="all-MuCP",
                       help="Select both surveys, all MuCP (default), all SO2, or either survey.")
    mappings = Path(__file__).resolve().parent / "survey-mappings"
    merge.add_argument("--match-overrides", default=str(mappings / "so2_mucp_biobank_overrides.json"), help="Reviewed fingerprint-bound identity decisions.")
    merge.add_argument("--crosswalk", default=str(mappings / "so2_mucp_crosswalk.json"), help="Complementary thematic question links.")
    merge.add_argument("--visualization-registry", default=str(mappings / "so2_mucp_visualizations.json"), help="Approved heatmap and UpSet definitions.")
    merge.add_argument("-o", "--output-json", required=True, help="Canonical combined-evidence JSON output.")
    for option, description in (
        ("--output-tex", "Combined report TeX"), ("--output-pdf", "Combined report PDF"),
        ("--output-chart-dir", "Standalone vector chart PDF directory"),
        ("--output-biobank-pdf-dir", "Individual provenance-labelled biobank dossier PDFs"),
        ("--output-match-review", "Incremental identity review Markdown"),
        ("--output-upset-r-dir", "External ComplexUpset CSV/R bundle output"),
        ("--upset-assets-dir", "Read-only previously rendered combined UpSet assets"),
    ):
        merge.add_argument(option, help=description)
    merge.add_argument("--include-contact-details", action="store_true", help="Include professional contacts in sensitive PDF output.")
    merge.add_argument("--extended-evidence", action="store_true", help="Include technical answer identifiers, source records, locators and evidence references in dossiers.")
    merge.add_argument("--include-dossiers", action="store_true", help="Append individual biobank evidence dossiers to the combined PDF (default: omitted).")
    merge.add_argument("--long-report", action="store_true", help="Include structured-response contribution tables.")
    merge.add_argument("--include-parent-context", action="store_true", help="Include complete raw SO2 parent answers in text tables.")
    merge.add_argument("--include-upset-deviations", action="store_true", help="Include exploratory independence-model UpSet deviation pages; no significance claims.")
    merge.add_argument("--table-biobank-repeated-entries", choices=["empty", "dtto"], default="empty",
                       help="In combined-report tables, leave repeated biobank cells empty (default) or show dtto.")
    merge.add_argument("--max-piechart-ratio", default="4:3", help="Maximum piechart width:height ratio.")
    merge.add_argument("--overwrite", action="store_true", help="Replace outputs only after successful regeneration.")
    for command in ("describe", "render-descriptive-report", "merge-mucp"):
        subparsers.choices[command].add_argument("--map-assets-dir", help="Validated external participation-map bundle to include.")
    return parser


def _add_common_cli(parser: argparse.ArgumentParser) -> None:
    """Add shared Directory connection options to one subcommand parser.

    Args:
        parser: Subcommand parser to extend in place.

    Returns:
        ``None`` after mutating the supplied parser."""
    add_logging_arguments(parser)
    add_directory_auth_arguments(parser)
    add_directory_schema_argument(parser, default="ERIC")
    parser.add_argument(
        "--directory-target",
        default=None,
        help="Optional Directory base URL; defaults to the standard production Directory.",
    )


def load_mapping(path: str | Path) -> dict[str, Any]:
    """Load the editable survey-to-Directory mapping configuration.

    Args:
        path: UTF-8 survey-to-Directory JSON file requiring entity_resolution and field_mappings keys.

    Returns:
        Parsed mapping object used to classify and compare survey fields."""
    mapping_path = Path(path)
    if not mapping_path.exists():
        raise InputError(f"Mapping JSON {mapping_path} does not exist.")
    payload = json.loads(mapping_path.read_text(encoding="utf-8"))
    if "entity_resolution" not in payload or "field_mappings" not in payload:
        raise InputError(f"Mapping JSON {mapping_path} is missing entity_resolution or field_mappings.")
    return payload


def load_objectives_mapping(path: str | Path) -> dict[str, Any]:
    """Load survey-question strategic-objective metadata.

    Args:
        path: UTF-8 JSON file linking survey questions to strategic objectives.

    Returns:
        Parsed objective mapping used to annotate findings."""
    mapping_path = Path(path)
    if not mapping_path.exists():
        raise InputError(f"Strategic-objective mapping JSON {mapping_path} does not exist.")
    payload = json.loads(mapping_path.read_text(encoding="utf-8"))
    if "strategic_objectives" not in payload or "question_mappings" not in payload:
        raise InputError(
            f"Strategic-objective mapping JSON {mapping_path} is missing strategic_objectives or question_mappings."
        )
    return payload


def load_survey(mapping: dict[str, Any], survey_file: str | Path) -> pd.DataFrame:
    """Read and validate the mapped SO2 survey workbook.

    Args:
        mapping: Parsed survey mapping configuration.
        survey_file: Source SO2 XLSX export path.

    Returns:
        Data frame containing validated survey response rows."""
    survey_path = Path(survey_file)
    if not survey_path.exists():
        raise InputError(f"Survey file {survey_path} does not exist.")
    header_row = int(mapping.get("survey", {}).get("header_row", 4)) - 1
    return pd.read_excel(survey_path, sheet_name=mapping["survey"]["sheet"], header=header_row)


def build_directory(args: argparse.Namespace) -> Any:
    """Construct a Directory client from command-line settings.

    Args:
        args: Parsed command-line options for the active subcommand.

    Returns:
        Configured Directory instance for survey analysis."""
    global Directory
    if Directory is None:
        from directory import Directory as directory_class
        Directory = directory_class
    if args.schema != "ERIC" and not args.token and not (args.username and args.password):
        raise InputError(
            "Reading a non-ERIC schema requires -t/--token or -u/--username and -p/--password."
        )
    kwargs: dict[str, Any] = {
        "schema": args.schema,
        "debug": args.debug,
        "directory_url": args.directory_target,
        "include_withdrawn_entities": False,
    }
    if getattr(args, "command", None) in {"merge-mucp", "export-so2-map-r", "export-mucp-map-r"}:
        from cli_common import build_directory_kwargs
        kwargs.update(build_directory_kwargs(args))
    if args.token:
        kwargs["token"] = args.token
    elif args.schema != "ERIC":
        kwargs["username"] = args.username
        kwargs["password"] = args.password
    return Directory(**kwargs)


def normalize_text(value: Any) -> str:
    """Normalize literal text for conservative matching.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Case-folded whitespace-normalized text."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii")
    text = text.strip().casefold()
    text = re.sub(r"[\\.,;:/()\[\]{}_-]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    replacements = {
        "berne": "bern",
        "geneva": "geneve",
        "universitair": "university",
        "universitaire": "university",
        "universitaires": "university",
        "universite": "university",
        "universiteit": "university",
        "universitaet": "university",
        "medical center": "medical centre",
        "umc": "university medical centre",
        "bb ": "biobank ",
    }
    for source, target in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
        text = re.sub(rf"(?<![a-z0-9]){re.escape(source)}(?![a-z0-9])", target, text)
    return re.sub(r"\s+", " ", text).strip()


def normalized_institution_signature(value: Any) -> tuple[str, ...]:
    """Extract a token signature for institution matching.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Ordered normalized institution tokens."""
    tokens = [
        token
        for token in normalize_text(value).split()
        if token and token not in GENERIC_INSTITUTION_TOKENS
    ]
    return tuple(sorted(dict.fromkeys(tokens)))


def normalize_country(value: Any) -> str:
    """Normalize a submitted country to a comparison key.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Canonical country comparison string."""
    if value is None:
        return ""
    text = normalize_text(value)
    if not text:
        return ""
    return COUNTRY_NAME_TO_ISO2.get(text, str(value).strip().upper())


def split_semicolon_values(value: Any) -> list[str]:
    """Split one semicolon-delimited survey response.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Trimmed nonblank selected values."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    parts = [part.strip() for part in str(value).split(";")]
    return [part for part in parts if part]


def cell_text(value: Any) -> str:
    """Convert a survey cell to printable text.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Empty string for blank cells, otherwise literal text."""
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() == "nan" else text


def get_row_value(row: pd.Series, *column_names: str) -> Any:
    """Retrieve the first available value among alternative row columns.

    Args:
        row: One submitted survey response row.
        column_names: Variadic alternative survey column names checked in declared order.

    Returns:
        Matched row value or an empty value when no candidate column is present."""
    for column_name in column_names:
        if column_name in row.index:
            return row.get(column_name)
    normalized_columns = {
        normalize_text(column_name): column_name
        for column_name in row.index
        if isinstance(column_name, str)
    }
    for column_name in column_names:
        matched_column = normalized_columns.get(normalize_text(column_name))
        if matched_column is not None:
            return row.get(matched_column)
    return None


def parse_material_value(value: Any) -> list[str]:
    """Parse a material-type survey response into canonical values.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Normalized material descriptors."""
    if value is None:
        return []
    if isinstance(value, list):
        items = value
    else:
        items = [part.strip() for part in str(value).split(",")]
    return [str(item).strip() for item in items if str(item).strip()]


def parse_sample_size_bucket(value: Any) -> str:
    """Parse a textual sample-size answer into one bucket label.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Recognized sample-size bucket or empty result."""
    text = cell_text(value)
    if not text:
        return ""
    normalized = re.sub(r"\s+", " ", text.replace("–", "-").replace("—", "-")).strip()
    aliases = {
        "<500 aliquots": "< 500 aliquots",
        "< 500": "< 500 aliquots",
        "500-1000 aliquots": "500 - 1000 aliquots",
        "1000-10,000 aliquots": "1000 - 10,000 aliquots",
        "10,000-100,000 aliquots": "10,000 - 100,000 aliquots",
        ">100,000 aliquots": "> 100,000 aliquots",
        "> 100000 aliquots": "> 100,000 aliquots",
    }
    return aliases.get(normalized, normalized)



def classify_sample_size_bucket(count: int | None) -> str:
    """Classify a numeric sample count into a survey size bucket.

    Args:
        count: Optional numeric sample count to classify.

    Returns:
        Bucket label corresponding to the supplied count."""
    if count is None:
        return ""
    if count < 500:
        return "< 500 aliquots"
    if count <= 1000:
        return "500 - 1000 aliquots"
    if count <= 10000:
        return "1000 - 10,000 aliquots"
    if count <= 100000:
        return "10,000 - 100,000 aliquots"
    return "> 100,000 aliquots"


def is_negative_technology_detail(value: Any) -> bool:
    """Detect whether technology free text explicitly denies availability.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Whether the detail is a negative/non-availability response."""
    normalized = normalize_text(value)
    if not normalized:
        return False
    normalized_unquoted = normalized.replace('"', '')
    if any(
        candidate == prefix or candidate.startswith(prefix + " ")
        for candidate in (normalized, normalized_unquoted)
        for prefix in TECHNOLOGY_NEGATIVE_PREFIXES
    ):
        return True
    return any(
        phrase in normalized_unquoted
        for phrase in (
            "the answer is no",
            "no direct access",
            "no direct connection",
            "no direct data access",
            "no other direct technology connections",
        )
    )


def is_genotyping_panel_detail(value: Any) -> bool:
    """Detect genotyping or panel technology detail.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Whether the detail supports the genotyping/panels modality."""
    normalized = normalize_text(value)
    if not normalized or is_negative_technology_detail(value):
        return False
    return any(keyword in normalized for keyword in ("genotyp", "gwas", "array", "panel"))


def classify_modality_question_answer(value: Any) -> str:
    """Classify one direct-access modality response.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Canonical modality response classification."""
    text = cell_text(value)
    if not text:
        return ""
    if text.startswith("Yes"):
        return "yes"
    if text.startswith("No"):
        return "no"
    if text.startswith("In planning"):
        return "planned"
    return normalize_text(text) or "other"


def build_technology_modality_row(row: pd.Series, row_resolution: dict[str, Any]) -> dict[str, Any]:
    """Build one resolved respondent row for technology-modality analysis.

    Args:
        row: One submitted survey response row.
        row_resolution: Resolved Directory context for the same survey row.

    Returns:
        Literal modality evidence linked to its survey resolution."""
    selected_choices = split_semicolon_values(get_row_value(row, TECHNOLOGY_DIRECT_ACCESS_FIELD))
    selected_set = set(selected_choices)
    row_payload = {
        "survey_row": int(row_resolution["survey_row"]),
        "country": normalize_country(row.get("Country")),
        "institution_name": cell_text(row.get("Name of Institution")),
        "resolution_status": str(row_resolution.get("resolution_status", "")),
        "matched_biobank_ids": ";".join(row_resolution.get("matched_biobank_ids", [])),
        "matched_collection_ids": ";".join(row_resolution.get("matched_collection_ids", [])),
        "direct_access_raw": cell_text(get_row_value(row, TECHNOLOGY_DIRECT_ACCESS_FIELD)),
        "selected_choices": ";".join(selected_choices),
        "unknown_selected": int("I don’t know" in selected_set or "I don't know" in selected_set),
    }
    has_any_modality = False
    has_any_detail = False
    inconsistencies: list[str] = []
    for modality in TECHNOLOGY_MODALITIES:
        detail_text = cell_text(get_row_value(row, modality["detail_field"]))
        selected = bool(modality["choice"] and modality["choice"] in selected_set)
        inferred_from_detail = bool(
            detail_text
            and modality["id"] not in {"other_technology", "genotyping_panels"}
            and not is_negative_technology_detail(detail_text)
        )
        if modality["id"] == "genotyping_panels":
            field_present = bool(
                "Other (please specify):" in selected_set
                and detail_text
                and is_genotyping_panel_detail(detail_text)
            )
        elif modality["id"] == "other_technology":
            # The survey required at least one checkbox, so "Other" alone is not positive evidence.
            field_present = bool(
                selected
                and detail_text
                and not is_negative_technology_detail(detail_text)
                and not is_genotyping_panel_detail(detail_text)
            )
        else:
            field_present = bool(selected or inferred_from_detail)
        question_field = QUESTION_DRIVEN_MODALITIES.get(modality["id"])
        question_answer = cell_text(get_row_value(row, question_field)) if question_field else ""
        question_state = classify_modality_question_answer(question_answer) if question_field else ""

        question_present = bool(question_state == "yes")
        if question_field and question_state in {"yes", "no", "planned"}:
            combined_present = question_present
        else:
            combined_present = field_present
        inconsistent = bool(question_state in {"yes", "no"} and field_present != question_present)
        row_payload[modality["id"]] = int(combined_present)
        row_payload[f"{modality['id']}_detail"] = detail_text
        row_payload[f"{modality['id']}_selected"] = int(selected)
        row_payload[f"{modality['id']}_detail_present"] = int(bool(detail_text))
        row_payload[f"{modality['id']}_field_present"] = int(field_present)
        row_payload[f"{modality['id']}_question_answer"] = question_answer
        row_payload[f"{modality['id']}_question_state"] = question_state
        row_payload[f"{modality['id']}_question_present"] = int(question_present)
        row_payload[f"{modality['id']}_inconsistent"] = int(inconsistent)
        if inconsistent:
            inconsistencies.append(modality["id"])
        has_any_modality = has_any_modality or combined_present
        has_any_detail = has_any_detail or bool(detail_text)
    row_payload["has_any_modality"] = int(has_any_modality)
    row_payload["has_any_detail"] = int(has_any_detail)
    row_payload["inconsistency_modalities"] = ";".join(inconsistencies)
    return row_payload


def build_technology_modalities_payload(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate respondent modality rows into an analysis payload.

    Args:
        rows: Resolved survey rows to aggregate.

    Returns:
        JSON-serializable modality counts, evidence, and diagnostics."""
    inconsistencies = []
    for row in rows:
        for modality in ("radiology", "pathology"):
            if int(row.get(f"{modality}_inconsistent", 0)) != 1:
                continue
            inconsistencies.append(
                {
                    "survey_row": int(row.get("survey_row", 0)),
                    "institution_name": str(row.get("institution_name", "")),
                    "modality": modality,
                    "field_present": bool(int(row.get(f"{modality}_field_present", 0))),
                    "field_value": str(row.get("direct_access_raw", "")),
                    "question_answer": str(row.get(f"{modality}_question_answer", "")),
                    "question_state": str(row.get(f"{modality}_question_state", "")),
                }
            )
    inconsistencies.sort(key=lambda item: (item["survey_row"], item["modality"], item["institution_name"]))
    summary = {
        "rows_considered": len(rows),
        "rows_with_any_modality": sum(int(row.get("has_any_modality", 0)) for row in rows),
        "rows_with_any_detail": sum(int(row.get("has_any_detail", 0)) for row in rows),
        "rows_with_unknown_selected": sum(int(row.get("unknown_selected", 0)) for row in rows),
        "modality_counts": {
            modality["id"]: sum(int(row.get(modality["id"], 0)) for row in rows)
            for modality in TECHNOLOGY_MODALITIES
        },
        "field_only_counts": {
            modality["id"]: sum(int(row.get(f"{modality['id']}_field_present", 0)) for row in rows)
            for modality in TECHNOLOGY_MODALITIES
        },
        "detail_counts": {
            modality["id"]: sum(int(row.get(f"{modality['id']}_detail_present", 0)) for row in rows)
            for modality in TECHNOLOGY_MODALITIES
        },
        "question_yes_counts": {
            modality: sum(int(row.get(f"{modality}_question_present", 0)) for row in rows)
            for modality in QUESTION_DRIVEN_MODALITIES
        },
        "inconsistency_counts": {
            modality: sum(int(row.get(f"{modality}_inconsistent", 0)) for row in rows)
            for modality in QUESTION_DRIVEN_MODALITIES
        },
        "inconsistencies": inconsistencies,
    }
    return {
        "question_field": TECHNOLOGY_DIRECT_ACCESS_FIELD,
        "question_driven_modalities": dict(QUESTION_DRIVEN_MODALITIES),
        "modalities": [dict(modality) for modality in TECHNOLOGY_MODALITIES],
        "rows": rows,
        "summary": summary,
    }


def escape_r_string(value: str) -> str:
    """Escape literal text for an R string literal.

    Args:
        value: Raw value processed by this helper.

    Returns:
        R-safe quoted-string content."""
    return value.replace(chr(92), chr(92) * 2).replace('"', chr(92) + '"')


def build_technology_upset_r_script(
    payload: dict[str, Any],
    *,
    csv_filename: str,
    upset_pdf_filename: str,
    upset_png_filename: str,
    deviation_pdf_filename: str,
    deviation_png_filename: str,
    matrix_pdf_filename: str,
    matrix_png_filename: str,
) -> str:
    """Generate the standalone R script for modality UpSet figures.

    Args:
        payload: JSON-serializable report or analysis payload.
        csv_filename: Filename for the generated modality CSV.
        upset_pdf_filename: Filename for the UpSet PDF output.
        upset_png_filename: Filename for the UpSet PNG output.
        deviation_pdf_filename: Filename for the deviation PDF output.
        deviation_png_filename: Filename for the deviation PNG output.
        matrix_pdf_filename: Filename for the modality matrix PDF output.
        matrix_png_filename: Filename for the modality matrix PNG output.

    Returns:
        Complete R source producing requested figures."""
    modality_ids = [modality["id"] for modality in payload.get("modalities", [])]
    modality_labels = {modality["id"]: modality["label"] for modality in payload.get("modalities", [])}
    modality_ids_r = ", ".join(f'"{escape_r_string(modality_id)}"' for modality_id in modality_ids)
    modality_labels_r = ",\n  ".join(
        f'{modality_id} = "{escape_r_string(modality_labels[modality_id])}"'
        for modality_id in modality_ids
    )
    return f'''#!/usr/bin/env Rscript
# Auto-generated by survey-so2-directory.py

required_packages <- c("readr", "dplyr", "ggplot2", "ComplexUpset", "forcats", "tidyr")
missing_packages <- required_packages[!vapply(required_packages, requireNamespace, logical(1), quietly = TRUE)]
if (length(missing_packages) > 0) {{
  stop(paste("Install required R packages before running this script:", paste(missing_packages, collapse = ", ")))
}}

library(readr)
library(dplyr)
library(ggplot2)
library(ComplexUpset)
library(forcats)
library(tidyr)

get_script_dir <- function() {{
  args <- commandArgs(trailingOnly = FALSE)
  file_arg <- grep("^--file=", args, value = TRUE)
  if (length(file_arg) > 0) {{
    return(dirname(normalizePath(sub("^--file=", "", file_arg[[1]]))))
  }}
  return(getwd())
}}

script_dir <- get_script_dir()
data_path <- file.path(script_dir, "{escape_r_string(csv_filename)}")
upset_pdf_path <- file.path(script_dir, "{escape_r_string(upset_pdf_filename)}")
upset_png_path <- file.path(script_dir, "{escape_r_string(upset_png_filename)}")
deviation_pdf_path <- file.path(script_dir, "{escape_r_string(deviation_pdf_filename)}")
deviation_png_path <- file.path(script_dir, "{escape_r_string(deviation_png_filename)}")
matrix_pdf_path <- file.path(script_dir, "{escape_r_string(matrix_pdf_filename)}")
matrix_png_path <- file.path(script_dir, "{escape_r_string(matrix_png_filename)}")

modality_columns <- c({modality_ids_r})
modality_labels <- c(
  {modality_labels_r}
)

data <- readr::read_csv(data_path, show_col_types = FALSE)
missing_columns <- setdiff(modality_columns, names(data))
if (length(missing_columns) > 0) {{
  stop(paste("Missing expected modality columns in CSV:", paste(missing_columns, collapse = ", ")))
}}

for (column_name in modality_columns) {{
  data[[column_name]] <- as.logical(data[[column_name]])
}}
if ("has_any_modality" %in% names(data)) {{
  data$has_any_modality <- as.logical(data$has_any_modality)
}} else {{
  data$has_any_modality <- apply(data[modality_columns], 1, any)
}}

plot_data <- dplyr::filter(data, .data$has_any_modality)
if (nrow(plot_data) == 0) {{
  stop("No survey rows advertise any technology modality; nothing to plot.")
}}

pretty_data <- plot_data
for (column_name in modality_columns) {{
  pretty_data[[modality_labels[[column_name]]]] <- pretty_data[[column_name]]
}}
pretty_columns <- unname(modality_labels)
max_set_count <- max(vapply(pretty_columns, function(column_name) sum(pretty_data[[column_name]]), numeric(1)))
upset_plot <- ComplexUpset::upset(
  pretty_data,
  pretty_columns,
  min_size = 1,
  width_ratio = 0.2,
  set_sizes=(
    upset_set_size()
    + ggplot2::geom_text(ggplot2::aes(label=after_stat(count)), hjust=1.1, stat='count')
    + ggplot2::expand_limits(y = max_set_count * 1.15)
  )
) +
  ggplot2::labs(
    title = "SO2 Survey Data-Generating Technology Modalities",
    subtitle = paste0(nrow(plot_data), " survey rows with at least one modality (technology field for NGS/proteomics/metabolomics, Genotyping/panels from positive Other free text, Other only for remaining positive free-text details; dedicated radiology and WSI questions for radiology/pathology; ", nrow(data), " analyzed rows)")
  ) +
  ggplot2::coord_cartesian(clip = "off") +
  ggplot2::theme(plot.margin = ggplot2::margin(5.5, 5.5, 5.5, 28))

ggplot2::ggsave(upset_pdf_path, upset_plot, width = 11, height = 7)
ggplot2::ggsave(upset_png_path, upset_plot, width = 11, height = 7, dpi = 220)

intersection_key <- apply(plot_data[modality_columns], 1, function(flags) {{
  active <- unname(modality_labels)[as.logical(flags)]
  if (length(active) == 0) {{
    return("<none>")
  }}
  paste(active, collapse = " + ")
}})
observed <- as.data.frame(table(intersection_key), stringsAsFactors = FALSE)
observed <- observed[observed$Freq > 0, , drop = FALSE]
colnames(observed) <- c("intersection", "observed")
marginal_probabilities <- vapply(modality_columns, function(column_name) mean(plot_data[[column_name]]), numeric(1))
expected_count <- function(intersection_label) {{
  active_labels <- strsplit(intersection_label, " + ", fixed = TRUE)[[1]]
  active_columns <- names(modality_labels)[match(active_labels, unname(modality_labels))]
  probabilities <- vapply(
    modality_columns,
    function(column_name) if (column_name %in% active_columns) marginal_probabilities[[column_name]] else (1 - marginal_probabilities[[column_name]]),
    numeric(1)
  )
  nrow(plot_data) * prod(probabilities)
}}
observed$expected <- vapply(observed$intersection, expected_count, numeric(1))
observed$deviation <- observed$observed - observed$expected

deviation_plot <- ggplot2::ggplot(
  observed,
  ggplot2::aes(x = forcats::fct_reorder(.data$intersection, .data$deviation), y = .data$deviation, fill = .data$deviation >= 0)
) +
  ggplot2::geom_col() +
  ggplot2::geom_hline(yintercept = 0, color = "grey40") +
  ggplot2::coord_flip() +
  ggplot2::scale_fill_manual(values = c("TRUE" = "#1F6F3F", "FALSE" = "#9E2A2B"), guide = "none") +
  ggplot2::labs(
    title = "Observed Intersection Deviation From Independence",
    subtitle = "Positive bars mean more survey rows than expected under independent modality selection.",
    x = "Intersection",
    y = "Observed - expected survey rows"
  ) +
  ggplot2::theme_minimal(base_size = 11)

ggplot2::ggsave(deviation_pdf_path, deviation_plot, width = 10, height = 7)
ggplot2::ggsave(deviation_png_path, deviation_plot, width = 10, height = 7, dpi = 220)

plot_data$country_label <- ifelse(is.na(plot_data$country) | plot_data$country == "", "", paste0(" (", plot_data$country, ")"))
plot_data$respondent_label <- paste0(
  plot_data$survey_row,
  plot_data$country_label,
  ": ",
  ifelse(plot_data$institution_name == "", "<unnamed respondent>", plot_data$institution_name)
)
plot_data$modality_count <- rowSums(plot_data[modality_columns])
respondent_levels <- plot_data |>
  dplyr::arrange(.data$country, dplyr::desc(.data$modality_count), .data$institution_name, .data$survey_row) |>
  dplyr::pull(.data$respondent_label)

matrix_data <- plot_data |>
  dplyr::select(.data$respondent_label, dplyr::all_of(modality_columns)) |>
  tidyr::pivot_longer(cols = dplyr::all_of(modality_columns), names_to = "modality", values_to = "present") |>
  dplyr::mutate(
    respondent_label = factor(.data$respondent_label, levels = rev(respondent_levels)),
    modality = factor(modality_labels[.data$modality], levels = unname(modality_labels))
  )

matrix_plot <- ggplot2::ggplot(matrix_data, ggplot2::aes(x = .data$modality, y = .data$respondent_label, fill = .data$present)) +
  ggplot2::geom_tile(color = "white", linewidth = 0.4) +
  ggplot2::scale_fill_manual(values = c("TRUE" = "#1F6F3F", "FALSE" = "#F2EEE6"), guide = "none") +
  ggplot2::labs(
    title = "SO2 Survey Respondent-by-Modality Matrix",
    subtitle = "Rows are grouped by country, then sorted by the number of advertised modalities, highest first.",
    x = "Modality",
    y = "Survey respondent"
  ) +
  ggplot2::theme_minimal(base_size = 11) +
  ggplot2::theme(
    plot.background = ggplot2::element_rect(fill = "white", colour = NA),
    panel.background = ggplot2::element_rect(fill = "white", colour = NA),
    panel.grid = ggplot2::element_blank(),
    axis.text.x = ggplot2::element_text(angle = 25, hjust = 1),
    axis.text.y = ggplot2::element_text(size = 8)
  )

matrix_height <- max(7, 2 + 0.22 * length(respondent_levels))
ggplot2::ggsave(matrix_pdf_path, matrix_plot, width = 10, height = matrix_height)
ggplot2::ggsave(matrix_png_path, matrix_plot, width = 10, height = matrix_height, dpi = 220)
'''




def write_technology_upset_artifacts(report: dict[str, Any], output_prefix: str | Path) -> dict[str, str]:
    """Write modality CSV and R-script artifacts beside an output prefix.

    Args:
        report: Completed SO2 findings report.
        output_prefix: Output artifact prefix.

    Returns:
        Paths of generated modality artifacts."""
    payload = report.get("technology_modalities")
    if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
        raise InputError("Report JSON does not contain technology modality data for UpSet export.")
    base_path = Path(output_prefix)
    if base_path.suffix:
        base_path = base_path.with_suffix("")
    csv_path = Path(str(base_path) + "-technology-upset.csv")
    r_path = Path(str(base_path) + "-technology-upset.R")
    upset_pdf_path = Path(str(base_path) + "-technology-upset.pdf")
    upset_png_path = Path(str(base_path) + "-technology-upset.png")
    deviation_pdf_path = Path(str(base_path) + "-technology-upset-deviation.pdf")
    deviation_png_path = Path(str(base_path) + "-technology-upset-deviation.png")
    matrix_pdf_path = Path(str(base_path) + "-technology-matrix.pdf")
    matrix_png_path = Path(str(base_path) + "-technology-matrix.png")
    rows = payload.get("rows", [])
    if not rows:
        raise InputError("Report JSON contains no technology modality rows for UpSet export.")
    pd.DataFrame(rows).to_csv(csv_path, index=False)
    r_path.write_text(
        build_technology_upset_r_script(
            payload,
            csv_filename=csv_path.name,
            upset_pdf_filename=upset_pdf_path.name,
            upset_png_filename=upset_png_path.name,
            deviation_pdf_filename=deviation_pdf_path.name,
            deviation_png_filename=deviation_png_path.name,
            matrix_pdf_filename=matrix_pdf_path.name,
            matrix_png_filename=matrix_png_path.name,
        ),
        encoding="utf-8",
    )
    return {
        "csv": str(csv_path),
        "r": str(r_path),
        "upset_pdf": str(upset_pdf_path),
        "upset_png": str(upset_png_path),
        "deviation_pdf": str(deviation_pdf_path),
        "deviation_png": str(deviation_png_path),
        "matrix_pdf": str(matrix_pdf_path),
        "matrix_png": str(matrix_png_path),
    }


def escape_latex(value: Any) -> str:
    """Escape literal text for ordinary LaTeX contexts.

    Args:
        value: Raw value processed by this helper.

    Returns:
        LaTeX-safe literal text."""
    text = "" if value is None else str(value)
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_\allowbreak{}",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(char, char) for char in text)


def escape_latex_breakable_identifier(value: Any) -> str:
    """Escape an identifier while permitting safe line breaks.

    Args:
        value: Raw value processed by this helper.

    Returns:
        LaTeX-safe breakable identifier markup."""
    text = "" if value is None else str(value)
    return latex_breakable_token(text)


def escape_latex_breakable_entity(value: Any) -> str:
    """Escape an entity identifier with semantic break points.

    Args:
        value: Raw value processed by this helper.

    Returns:
        LaTeX-safe breakable entity markup."""
    text = "" if value is None else str(value)
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", "-", text)
    return latex_breakable_token(text)


def escape_latex_breakable_email(value: Any) -> str:
    """Escape an email address with safe break points.

    Args:
        value: Raw value processed by this helper.

    Returns:
        LaTeX-safe breakable email markup."""
    text = "" if value is None else str(value)
    return latex_breakable_token(text)


def latex_breakable_token(value: Any) -> str:
    """Escape one token and insert safe inline break opportunities.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Breakable LaTeX token markup."""
    text = "" if value is None else str(value)
    pdf_text = text.replace("{", "").replace("}", "")
    return rf"\texorpdfstring{{\nolinkurl{{{text}}}}}{{{pdf_text}}}"


def escape_latex_with_inline_breaks(value: Any) -> str:
    """Escape text while preserving selected inline break opportunities.

    Args:
        value: Raw value processed by this helper.

    Returns:
        LaTeX-safe text with controlled break markup."""
    text = "" if value is None else str(value)
    fragments: list[str] = []
    last_index = 0
    for match in INLINE_BREAK_PATTERN.finditer(text):
        fragments.append(escape_latex(text[last_index:match.start()]))
        token = match.group(0)
        if "@" in token:
            fragments.append(escape_latex_breakable_email(token))
        else:
            fragments.append(escape_latex_breakable_entity(token))
        last_index = match.end()
    fragments.append(escape_latex(text[last_index:]))
    return "".join(fragments)


STATUS_COLORS = {
    "consistent": "soGreen",
    "inconsistent": "soRed",
    "manual_review": "soOrange",
    "missing_in_directory": "soRed",
    "missing_from_directory": "soOrange",
    "ambiguous": "soOrange",
    "ambiguous_resolution": "soOrange",
    "unresolved_row": "soOrange",
    "not_comparable": "soBlue",
}

STATUS_SECTION_INTROS = {
    "consistent": (
        "These findings indicate that the survey answer is reflected consistently in the mapped Directory entity under the current comparison rule."
    ),
    "inconsistent": (
        "These findings indicate a concrete mismatch between the survey answer and the mapped Directory metadata under the applied comparison rule."
    ),
    "missing_in_directory": (
        "These findings are linked to a concrete Directory entity, but the corresponding survey-reported metadata or "
        "capability is not reflected in the current Directory record."
    ),
    "manual_review": (
        "These findings have a plausible survey-to-Directory relation, but the evidence is not strong enough for an "
        "automatic consistency judgement."
    ),
    "missing_from_directory": (
        "These findings cover survey respondents or identifiers that could not be mapped confidently to a current "
        "Directory entity."
    ),
    "ambiguous": (
        "These findings indicate that the available survey and Directory evidence supports more than one plausible interpretation or mapping."
    ),
    "ambiguous_resolution": (
        "These findings indicate that the survey row could not be resolved to a single confident Directory target because multiple plausible matches remain."
    ),
    "unresolved_row": (
        "These findings indicate that the survey row could not be evaluated meaningfully because no sufficiently reliable mapping or comparison basis was established."
    ),
    "not_comparable": (
        "These findings indicate that the survey answer and the current Directory metadata are related in topic, but not directly comparable under the implemented rules."
    ),
}

STATUS_DISPLAY_ORDER = [
    "consistent",
    "inconsistent",
    "missing_in_directory",
    "manual_review",
    "missing_from_directory",
    "ambiguous",
    "ambiguous_resolution",
    "unresolved_row",
    "not_comparable",
]

STABLE_STATUS_SECTIONS = {
    "missing_in_directory",
    "manual_review",
    "missing_from_directory",
}


def ordered_statuses(statuses: list[str]) -> list[str]:
    """Order finding statuses for stable report presentation.

    Args:
        statuses: Finding statuses to order.

    Returns:
        Statuses in report display order."""
    order = {status: index for index, status in enumerate(STATUS_DISPLAY_ORDER)}
    return sorted(statuses, key=lambda status: (order.get(status, len(order)), status))


def latex_label(value: Any) -> str:
    """Create a stable LaTeX label key from text.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Safe label identifier."""
    text = "" if value is None else str(value)
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower() or "item"


def serialize_report_value(value: Any) -> str:
    """Serialize a report value for JSON or textual output.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Deterministic printable representation."""
    if value is None:
        return "<empty>"
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else "<empty>"
    if isinstance(value, float) and pd.isna(value):
        return "<empty>"
    if isinstance(value, (list, dict, bool, int, float)):
        return json.dumps(value, ensure_ascii=True, sort_keys=True)
    text = str(value).strip()
    return text if text else "<empty>"


def summarize_detail(value: Any, max_len: int = 220) -> str:
    """Shorten detailed report text without losing its literal prefix.

    Args:
        value: Raw value processed by this helper.
        max_len: Maximum retained summary length.

    Returns:
        Bounded summary text."""
    text = serialize_report_value(value)
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def summarize_sequence(value: Any) -> str:
    """Summarize a sequence of report values.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Compact deterministic sequence representation."""
    if isinstance(value, list):
        items = [str(item) for item in value if str(item).strip()]
        return ", ".join(items) if items else "<empty>"
    return serialize_report_value(value)


def format_finding_values(finding: dict[str, Any]) -> tuple[str, str]:
    """Format survey and Directory values for one finding.

    Args:
        finding: One normalized consistency finding.

    Returns:
        Pair of printable survey and Directory values."""
    mapping_id = str(finding.get("mapping_id", ""))
    survey_value = finding.get("survey_value")
    directory_value = finding.get("directory_value")
    if mapping_id == "sample_types.materials":
        survey_expected = set(survey_value.get("expected_materials", []) if isinstance(survey_value, dict) else survey_value or [])
        directory_observed = set(directory_value.get("observed_materials", []) if isinstance(directory_value, dict) else directory_value or [])
        missing = sorted(survey_expected - directory_observed)
        extra = sorted(directory_observed - survey_expected)
        return summarize_sequence(missing), summarize_sequence(extra)
    if mapping_id == "promotion.partnership_interest":
        if isinstance(survey_value, dict):
            survey_text = (
                f"interest={serialize_report_value(survey_value.get('interest'))}, "
                f"expected_non_profit={serialize_report_value(survey_value.get('expected_non_profit'))}, "
                f"expected_commercial={serialize_report_value(survey_value.get('expected_commercial'))}"
            )
        else:
            survey_text = serialize_report_value(survey_value)
        if isinstance(directory_value, dict):
            directory_text = (
                f"collaboration_non_for_profit={serialize_report_value(directory_value.get('collaboration_non_for_profit'))}, "
                f"collaboration_commercial={serialize_report_value(directory_value.get('collaboration_commercial'))}"
            )
        else:
            directory_text = serialize_report_value(directory_value)
        return survey_text, directory_text
    if mapping_id == "promotion.partnership_interest.duo":
        if isinstance(survey_value, dict):
            survey_text = (
                f"interest={serialize_report_value(survey_value.get('interest'))}, "
                f"expected_duo={serialize_report_value(survey_value.get('expected_duo'))}"
            )
        else:
            survey_text = serialize_report_value(survey_value)
        if isinstance(directory_value, dict):
            directory_text = (
                f"data_use={serialize_report_value(directory_value.get('data_use'))}, "
                f"collaboration_commercial={serialize_report_value(directory_value.get('collaboration_commercial'))}"
            )
        else:
            directory_text = serialize_report_value(directory_value)
        return survey_text, directory_text
    if mapping_id == "biobank_size.samples":
        if isinstance(survey_value, dict):
            survey_text = (
                f"bucket={serialize_report_value(survey_value.get('bucket'))}, "
                f"raw_answer={serialize_report_value(survey_value.get('raw_answer'))}"
            )
        else:
            survey_text = serialize_report_value(survey_value)
        if isinstance(directory_value, dict):
            directory_text = (
                f"explicit_total={serialize_report_value(directory_value.get('explicit_total'))}, "
                f"estimated_total={serialize_report_value(directory_value.get('estimated_total'))}, "
                f"bucket={serialize_report_value(directory_value.get('bucket'))}, "
                f"estimate_used={serialize_report_value(directory_value.get('estimate_used'))}"
            )
        else:
            directory_text = serialize_report_value(directory_value)
        return survey_text, directory_text
    if mapping_id == "imaging.wsi_presence":
        if isinstance(survey_value, dict):
            survey_text = f"answer={serialize_report_value(survey_value.get('answer'))}"
        else:
            survey_text = serialize_report_value(survey_value)
        if isinstance(directory_value, dict):
            directory_text = (
                f"has_image_support={serialize_report_value(directory_value.get('has_image_support'))}, "
                f"has_wsi_hint={serialize_report_value(directory_value.get('has_wsi_hint'))}"
            )
        else:
            directory_text = serialize_report_value(directory_value)
        return survey_text, directory_text
    if mapping_id == "imaging.radiology_presence":
        if isinstance(survey_value, dict):
            survey_text = f"answer={serialize_report_value(survey_value.get('answer'))}"
        else:
            survey_text = serialize_report_value(survey_value)
        if isinstance(directory_value, dict):
            directory_text = (
                f"has_image_support={serialize_report_value(directory_value.get('has_image_support'))}, "
                f"has_radiology_hint={serialize_report_value(directory_value.get('has_radiology_hint'))}"
            )
        else:
            directory_text = serialize_report_value(directory_value)
        return survey_text, directory_text
    return summarize_detail(survey_value), summarize_detail(directory_value)


def escape_report_value(value: str) -> str:
    """Escape a report value for its output medium.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Escaped report-safe value."""
    text = "" if value is None else str(value)
    if WHOLE_IDENTIFIER_PATTERN.fullmatch(text):
        if "@" in text:
            return escape_latex_breakable_email(text)
        return escape_latex_breakable_entity(text)
    return escape_latex_with_inline_breaks(text)


def finding_link(mapping_id: str) -> str:
    """Build the LaTeX anchor for one mapping finding.

    Args:
        mapping_id: Stable mapping identifier.

    Returns:
        Internal hyperlink target markup."""
    label = latex_label(f"appendix-{mapping_id}")
    return rf"\hyperref[{label}]{{{escape_latex_breakable_identifier(mapping_id)} {escape_latex('(appendix)')}}}"


STATUS_DISPLAY_LABELS = {
    "missing_in_directory": "Survey Data Missing from the Directory",
    "manual_review": "Data Requiring Manual Review",
    "missing_from_directory": "Entities Not Mapped to the Directory",
}


def colored_status_text(status: str) -> str:
    """Format a finding status with its report color.

    Args:
        status: Finding status classification.

    Returns:
        LaTeX status text with semantic color."""
    color = STATUS_COLORS.get(status, "black")
    label = STATUS_DISPLAY_LABELS.get(status, status.replace('_', ' ').title())
    return rf"\textcolor{{{color}}}{{{escape_latex(label)}}}"


def format_finding_result(finding: dict[str, Any], *, concise_consistent: bool) -> str:
    """Format one finding for the main consistency report.

    Args:
        finding: One normalized consistency finding.
        concise_consistent: Whether consistent findings should be reduced to a terse marker.

    Returns:
        LaTeX result row or concise consistency marker."""
    status = str(finding.get("status", ""))
    explanation = str(finding.get("explanation", "")).strip()
    if concise_consistent and status == "consistent":
        return "Consistent."
    survey_value, directory_value = format_finding_values(finding)
    if str(finding.get("mapping_id", "")) == "sample_types.materials":
        return f"{explanation} Missing in Directory={survey_value}; Extra in Directory={directory_value}."
    return f"{explanation} Survey={survey_value}; Directory={directory_value}."


def build_appendix_entries(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Group report findings into appendix entries.

    Args:
        report: Completed SO2 findings report.

    Returns:
        Appendix entries indexed by deterministic identifiers."""
    entries: dict[str, dict[str, Any]] = {}
    for finding in report.get("findings", []):
        mapping_id = str(finding.get("mapping_id", "")).strip()
        if not mapping_id:
            continue
        current = entries.setdefault(
            mapping_id,
            {
                "mapping_id": mapping_id,
                "why_relevant": str(finding.get("why_relevant", "")).strip(),
                "relation_type": str(finding.get("relation_type", "")).strip(),
                "reliability_levels": set(),
                "survey_fields": set(),
                "directory_fields": set(FINDING_TYPE_METADATA.get(mapping_id, {}).get("directory_fields", [])),
                "comparison_description": str(FINDING_TYPE_METADATA.get(mapping_id, {}).get("comparison_description", "")).strip(),
                "strategic_objectives": set(),
            },
        )
        if finding.get("why_relevant") and not current["why_relevant"]:
            current["why_relevant"] = str(finding.get("why_relevant", "")).strip()
        if finding.get("relation_type") and not current["relation_type"]:
            current["relation_type"] = str(finding.get("relation_type", "")).strip()
        current["reliability_levels"].add(str(finding.get("reliability", "")).strip())
        current["survey_fields"].update(str(item) for item in finding.get("survey_fields", []) if str(item).strip())
        current["directory_fields"].update(
            str(item) for item in finding.get("directory_fields", []) if str(item).strip()
        )
        if finding.get("comparison_description") and not current["comparison_description"]:
            current["comparison_description"] = str(finding.get("comparison_description", "")).strip()
        current["strategic_objectives"].update(
            str(item) for item in finding.get("strategic_objectives", []) if str(item).strip()
        )
    for entry in entries.values():
        entry["reliability_levels"] = sorted(item for item in entry["reliability_levels"] if item)
        entry["survey_fields"] = sorted(entry["survey_fields"])
        entry["directory_fields"] = sorted(entry["directory_fields"])
        entry["strategic_objectives"] = sorted(entry["strategic_objectives"])
    return dict(sorted(entries.items()))


def choose_contact(
    scope: dict[str, Any],
    *,
    biobank_index: dict[str, dict[str, Any]],
    collection_index: dict[str, dict[str, Any]],
    contact_index: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Choose the most relevant contact for a resolved entity scope.

    Args:
        scope: Resolved entity scope under consideration.
        biobank_index: Directory biobanks indexed by identifier.
        collection_index: Collection index.
        contact_index: Contact index.

    Returns:
        Selected contact record or ``None`` when none is available."""
    if scope["collection_ids"]:
        contact_ids = []
        for collection_id in scope["collection_ids"]:
            collection = collection_index.get(collection_id)
            if collection and collection.get("contact"):
                contact_value = collection["contact"]
                contact_ids.append(contact_value["id"] if isinstance(contact_value, dict) else contact_value)
        unique_ids = sorted(set(contact_ids))
        if len(unique_ids) == 1:
            return contact_index.get(unique_ids[0])
    biobank_id = scope.get("biobank_id")
    if biobank_id:
        biobank = biobank_index.get(biobank_id)
        if biobank and biobank.get("contact"):
            contact_value = biobank["contact"]
            contact_id = contact_value["id"] if isinstance(contact_value, dict) else contact_value
            return contact_index.get(contact_id)
    return None


def get_collections_ids_from_biobank(directory: Directory, biobank_id: str) -> list[str]:
    """List collection identifiers belonging to one biobank.

    Args:
        directory: Loaded Directory traversal client.
        biobank_id: Canonical biobank identifier.

    Returns:
        Sorted collection identifiers in the biobank hierarchy."""
    graph = directory.getGraphBiobankCollectionsFromBiobank(biobank_id)
    return sorted(node_id for node_id in graph.nodes() if ":collection:" in str(node_id))


def summarize_collection_scope(
    matched_collection_ids: list[str],
    all_biobank_collection_ids: list[str],
) -> str:
    """Summarize survey-matched collections against the biobank collection set.

    Args:
        matched_collection_ids: Collection identifiers directly matched from the survey.
        all_biobank_collection_ids: Full resolved biobank collection ids.

    Returns:
        Scope classification and explanatory collection identifiers."""
    matched = sorted(dict.fromkeys(matched_collection_ids))
    all_collections = sorted(dict.fromkeys(all_biobank_collection_ids))
    if not matched:
        return "<none>"
    if matched == all_collections:
        return "all collections"
    unmatched = [collection_id for collection_id in all_collections if collection_id not in set(matched)]
    if len(all_collections) > 5 and 0 < len(unmatched) < 5:
        return "All except " + ", ".join(unmatched)
    return ", ".join(matched)


def aggregate_scope(scope: dict[str, Any], collection_index: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Aggregate collection-level resolution into one survey scope.

    Args:
        scope: Resolved entity scope under consideration.
        collection_index: Collection index.

    Returns:
        Derived entity scope and identifiers for comparison."""
    collections = [collection_index.get(collection_id) for collection_id in scope["collection_ids"]]
    collections = [collection for collection in collections if collection]
    scope_collection_ids = {collection["id"] for collection in collections}
    top_level_scope_collections = []
    for collection in collections:
        parent = collection.get("parent_collection")
        parent_id = parent.get("id") if isinstance(parent, dict) else None
        if parent_id and parent_id in scope_collection_ids:
            continue
        top_level_scope_collections.append(collection)
    materials = sorted({item for collection in collections for item in parse_material_value(collection.get("materials")) if item != "NAV"})
    types = sorted({item for collection in collections for item in parse_material_value(collection.get("type"))})
    data_categories = sorted({item for collection in collections for item in parse_material_value(collection.get("data_categories")) if item != "NAV"})
    imaging_modalities = sorted({item for collection in collections for item in parse_material_value(collection.get("imaging_modality"))})
    image_dataset_types = sorted({item for collection in collections for item in parse_material_value(collection.get("image_dataset_type"))})
    descriptions = [str(collection.get("description") or "") for collection in collections]
    explicit_total = 0
    explicit_collection_count = 0
    estimated_total = 0
    estimate_used = False
    for collection in top_level_scope_collections:
        size_value = collection.get("size")
        if size_value not in (None, ""):
            explicit_total += int(size_value)
            estimated_total += int(size_value)
            explicit_collection_count += 1
            continue
        estimate = estimate_count_from_oom_or_none(
            collection.get("order_of_magnitude"),
            collection_id=collection.get("id", ""),
            field_name="order_of_magnitude",
        )
        if estimate is not None:
            estimated_total += estimate
            estimate_used = True
    normalized_descriptions = [normalize_text(description) for description in descriptions]
    radiology_modality_codes = {"MR", "CT", "US", "PT", "PX", "XA", "DX", "MG", "RG", "BMD"}
    radiology_text_hints = (
        "radiology",
        "mri",
        "mr ",
        "magnetic resonance",
        "ct",
        "computed tomography",
        "ultrasound",
        "pet",
        "pacs",
        "dicom",
        "x ray",
        "xray",
        "mammograph",
        "dexa",
    )
    has_radiology_hint = bool(
        radiology_modality_codes.intersection(imaging_modalities)
        or any(hint in description for description in normalized_descriptions for hint in radiology_text_hints)
    )
    return {
        "collections": collections,
        "materials": materials,
        "types": types,
        "data_categories": data_categories,
        "imaging_modalities": imaging_modalities,
        "image_dataset_types": image_dataset_types,
        "has_image_support": bool(
            "IMAGE" in types
            or "IMAGING_DATA" in data_categories
            or imaging_modalities
            or image_dataset_types
        ),
        "has_wsi_hint": bool(
            any(
                hint in description
                for description in normalized_descriptions
                for hint in ("whole slide", "wsi", "histopath", "digital pathology", "slide microscopy")
            )
            or "SM" in imaging_modalities
        ),
        "has_radiology_hint": has_radiology_hint,
        "size_sum": explicit_total if explicit_collection_count else None,
        "size_total_estimated": estimated_total if explicit_collection_count or estimate_used else None,
        "size_estimate_used": estimate_used,
        "size_known_collection_count": explicit_collection_count,
        "collection_count": len(collections),
    }


def normalize_collection_id(value: str) -> str:
    """Normalize a submitted collection identifier.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Canonical collection identifier comparison key."""
    collection_id = cell_text(value)
    if not collection_id:
        return ""
    if collection_id.startswith("bbmri-eric:ID:"):
        return collection_id
    if ":collection:" in collection_id:
        return f"bbmri-eric:ID:{collection_id}"
    return collection_id


def normalize_biobank_id(value: str) -> str:
    """Normalize a submitted biobank identifier.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Canonical biobank identifier comparison key."""
    biobank_id = cell_text(value)
    if not biobank_id:
        return ""
    if biobank_id.startswith("bbmri-eric:ID:"):
        return biobank_id
    if ":collection:" in biobank_id:
        return normalize_collection_id(biobank_id)
    if ":" not in biobank_id:
        return f"bbmri-eric:ID:{biobank_id}"
    return biobank_id


def normalize_network_id(value: str) -> str:
    """Normalize a submitted network identifier.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Canonical network identifier comparison key."""
    network_id = cell_text(value)
    if network_id.startswith("bbmri-eric:networkID:"):
        return network_id
    return ""


def institution_aliases(value: Any) -> set[str]:
    """Generate conservative aliases for one institution name.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Normalized name aliases usable for matching."""
    raw_text = cell_text(value)
    normalized = normalize_text(raw_text)
    aliases = {normalized} if normalized else set()
    normalized_tokens = [token for token in normalized.split() if token and token not in INSTITUTION_ACRONYM_STOPWORDS]
    if len(normalized_tokens) >= 2:
        aliases.add("".join(token[0] for token in normalized_tokens))
    trimmed_tokens = [token for token in normalized_tokens if token not in {"bank", "biobank", "repository", "resource", "service", "services"}]
    if len(trimmed_tokens) >= 2:
        aliases.add("".join(token[0] for token in trimmed_tokens))
    raw_upper_tokens = re.findall(r"\b[A-Z]{2,}\b", raw_text)
    aliases.update(token.casefold() for token in raw_upper_tokens)
    return {alias for alias in aliases if alias}


def biobank_id_aliases(value: Any) -> set[str]:
    """Generate matching aliases from one biobank identifier.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Normalized biobank identifier aliases."""
    normalized_id = normalize_biobank_id(value)
    aliases = {normalized_id.casefold()} if normalized_id else set()
    if normalized_id.startswith("bbmri-eric:ID:"):
        suffix = normalized_id.removeprefix("bbmri-eric:ID:")
        aliases.add(suffix.casefold())
        if "_" in suffix:
            _, local_id = suffix.split("_", 1)
            aliases.add(local_id.casefold())
            if local_id.endswith("BB") and len(local_id) > 2:
                aliases.add(local_id[:-2].casefold())
    return {alias for alias in aliases if alias}


def match_biobank_alias_candidates(
    aliases: set[str],
    biobanks_by_alias: dict[str, list[dict[str, Any]]],
    *,
    country: str,
) -> list[dict[str, Any]]:
    """Find country-compatible biobanks matching supplied aliases.

    Args:
        aliases: Normalized aliases used for lookup.
        biobanks_by_alias: Alias lookup index.
        country: Normalized country filter for candidates.

    Returns:
        Candidate biobank identifiers in deterministic order."""
    candidates_by_id: dict[str, dict[str, Any]] = {}
    for alias in aliases:
        for candidate in biobanks_by_alias.get(alias, []):
            if country and str(candidate.get("country") or "").upper() != country:
                continue
            candidates_by_id[candidate["id"]] = candidate
    return [candidates_by_id[biobank_id] for biobank_id in sorted(candidates_by_id)]


def build_contact_usage_indexes(
    biobank_index: dict[str, dict[str, Any]],
    collection_index: dict[str, dict[str, Any]],
) -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    """Index biobank and collection use of contacts.

    Args:
        biobank_index: Directory biobanks indexed by identifier.
        collection_index: Collection index.

    Returns:
        Indexes mapping contacts to linked biobank and collection identifiers."""
    biobank_ids_by_contact: dict[str, set[str]] = defaultdict(set)
    collection_ids_by_contact: dict[str, set[str]] = defaultdict(set)
    for biobank in biobank_index.values():
        contact_value = biobank.get("contact")
        if not contact_value:
            continue
        contact_id = contact_value["id"] if isinstance(contact_value, dict) else str(contact_value)
        biobank_ids_by_contact[contact_id].add(biobank["id"])
    for collection in collection_index.values():
        contact_value = collection.get("contact")
        if not contact_value:
            continue
        contact_id = contact_value["id"] if isinstance(contact_value, dict) else str(contact_value)
        collection_ids_by_contact[contact_id].add(collection["id"])
    return (
        {contact_id: set(ids) for contact_id, ids in biobank_ids_by_contact.items()},
        {contact_id: set(ids) for contact_id, ids in collection_ids_by_contact.items()},
    )


def extract_email_domain(value: Any) -> str:
    """Extract a normalized domain from one email-like value.

    Args:
        value: Raw value processed by this helper.

    Returns:
        Domain comparison key or empty string."""
    email = cell_text(value).lower()
    if "@" not in email:
        return ""
    return email.split("@", 1)[1]


def build_collection_contact_domain_counts(
    collection_index: dict[str, dict[str, Any]],
    contact_index: dict[str, dict[str, Any]],
) -> dict[str, dict[str, int]]:
    """Count contact email domains for each collection.

    Args:
        collection_index: Collection index.
        contact_index: Contact index.

    Returns:
        Per-collection domain-frequency indexes."""
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for collection in collection_index.values():
        contact_value = collection.get("contact")
        if not contact_value:
            continue
        contact_id = contact_value["id"] if isinstance(contact_value, dict) else str(contact_value)
        contact = contact_index.get(contact_id) or {}
        domain = extract_email_domain(contact.get("email"))
        if not domain:
            continue
        biobank_value = collection.get("biobank")
        biobank_id = biobank_value["id"] if isinstance(biobank_value, dict) else str(biobank_value)
        counts[domain][biobank_id] += 1
    return {domain: dict(per_biobank) for domain, per_biobank in counts.items()}


def infer_collection_scope_from_row(
    row: pd.Series,
    candidate_collection_ids: list[str],
    collection_index: dict[str, dict[str, Any]],
) -> tuple[list[str], str]:
    """Infer collection scope from explicit and candidate collection ids.

    Args:
        row: One submitted survey response row.
        candidate_collection_ids: Candidate collection ids.
        collection_index: Collection index.

    Returns:
        Resolved collection scope, status, and explanatory notes."""
    if len(candidate_collection_ids) <= 1:
        return candidate_collection_ids, ""
    survey_context = " ".join(
        filter(
            None,
            [
                cell_text(row.get("Name of Institution")),
                cell_text(row.get("Research field")),
                cell_text(row.get("What field of research does your biobank or biomolecular resource support? (Select all that apply)")),
                cell_text(row.get("What is the origin of samples in your biobank? (Select all that apply)")),
            ],
        )
    )
    normalized_context = normalize_text(survey_context)
    veterinary_signal = any(keyword in normalized_context for keyword in ("animal", "vetsuisse", "veterinary"))
    human_signal = any(keyword in normalized_context for keyword in ("medical", "public health", "clinical", "patient", "human"))
    pathogen_signal = any(keyword in normalized_context for keyword in ("pathogen", "infectious", "microorganism", "microbiology"))

    collections = [collection_index[collection_id] for collection_id in candidate_collection_ids if collection_id in collection_index]
    if not collections:
        return candidate_collection_ids, ""

    if veterinary_signal:
        narrowed = [
            collection["id"]
            for collection in collections
            if "NON_HUMAN" in parse_material_value(collection.get("type"))
            or "vet" in normalize_text(collection.get("name"))
            or "animal" in normalize_text(collection.get("description"))
        ]
        if len(narrowed) == 1:
            return narrowed, "Survey wording indicates veterinary/animal scope; collection scope was narrowed accordingly."

    if pathogen_signal:
        narrowed = [
            collection["id"]
            for collection in collections
            if "PATHOGEN" in parse_material_value(collection.get("materials"))
            or "pathogen" in normalize_text(collection.get("description"))
            or "infectious" in normalize_text(collection.get("description"))
        ]
        if len(narrowed) == 1:
            return narrowed, "Survey wording indicates pathogen/infectious-disease scope; collection scope was narrowed accordingly."

    if human_signal:
        narrowed = []
        for collection in collections:
            collection_types = set(parse_material_value(collection.get("type")))
            collection_materials = set(parse_material_value(collection.get("materials")))
            if "NON_HUMAN" in collection_types:
                continue
            if "PATHOGEN" in collection_materials:
                continue
            narrowed.append(collection["id"])
        if len(narrowed) == 1:
            return narrowed, "Survey wording indicates human/medical scope; collection scope was narrowed accordingly."

    return candidate_collection_ids, ""


def resolve_row(
    row: pd.Series,
    row_index: int,
    directory: Directory,
    biobank_index: dict[str, dict[str, Any]],
    collection_index: dict[str, dict[str, Any]],
    network_index: dict[str, dict[str, Any]],
    contacts_by_email: dict[str, list[dict[str, Any]]],
    biobank_ids_by_contact: dict[str, set[str]],
    collection_ids_by_contact: dict[str, set[str]],
    biobanks_by_normalized_name: dict[str, list[dict[str, Any]]],
    biobanks_by_alias: dict[str, list[dict[str, Any]]],
    biobanks_by_signature: dict[tuple[str, ...], list[dict[str, Any]]],
    collection_contact_domain_counts: dict[str, dict[str, int]],
) -> dict[str, Any]:
    """Resolve one survey row to Directory entities and contact context.

    Args:
        row: One submitted survey response row.
        row_index: Original row index used for deterministic diagnostics.
        directory: Loaded Directory traversal client.
        biobank_index: Directory biobanks indexed by identifier.
        collection_index: Collection index.
        network_index: Directory networks indexed by identifier.
        contacts_by_email: Email contact index.
        biobank_ids_by_contact: Biobank identifiers indexed by contact identifier.
        collection_ids_by_contact: Collection identifiers indexed by contact identifier.
        biobanks_by_normalized_name: Biobank identifiers indexed by normalized institution name.
        biobanks_by_alias: Alias lookup index.
        biobanks_by_signature: Biobank identifiers indexed by token signatures.
        collection_contact_domain_counts: Per-collection contact-domain frequencies.

    Returns:
        Structured row-resolution record with evidence and confidence."""
    survey_row = row_index + 5
    raw_biobank_id = cell_text(get_row_value(row, "BiobankID in the Directory (if available)"))
    biobank_id = normalize_biobank_id(raw_biobank_id)
    network_id = normalize_network_id(raw_biobank_id)
    collection_ids = [
        normalized_collection_id
        for normalized_collection_id in (
            normalize_collection_id(value)
            for value in split_semicolon_values(
                get_row_value(
                    row,
                    'List of CollectionID in the Directory (if you only represent a part of a biobank; please use ";" as separator in case of more than 1 ID)',
                    "List of CollectionID in the Directory (if you only represent a part of a biobank; please use ';' as separator in case of more than 1 ID)",
                )
            )
        )
        if normalized_collection_id
    ]
    institution_name = cell_text(row.get("Name of Institution"))
    normalized_institution = normalize_text(institution_name)
    institution_signature = normalized_institution_signature(institution_name)
    survey_aliases = institution_aliases(institution_name)
    survey_aliases.update(biobank_id_aliases(raw_biobank_id))
    country = normalize_country(row.get("Country"))
    survey_email = cell_text(row.get("E-Mail address")).lower()
    survey_email_domain = extract_email_domain(row.get("E-Mail address"))
    result = {
        "survey_row": survey_row,
        "institution_name": institution_name,
        "biobank_id_from_survey": raw_biobank_id,
        "collection_ids_from_survey": collection_ids,
        "resolution_status": "missing_from_directory",
        "resolution_reliability": "low",
        "resolution_explanation": "",
        "matched_biobank_ids": [],
        "matched_network_ids": [],
        "matched_collection_ids": [],
        "matched_contact_ids": [],
    }
    explicit_biobank_resolution_note = ""

    if network_id:
        network = network_index.get(network_id)
        if network is not None:
            result["matched_network_ids"] = [network_id]
            result["resolution_status"] = "resolved_by_network_id"
            result["resolution_reliability"] = "high"
            result["resolution_explanation"] = f"Resolved via explicit network ID {network_id}."
            return result
        explicit_biobank_resolution_note = f"Survey network ID {raw_biobank_id} does not exist in schema {directory.getSchema()}."

    if biobank_id:
        if ":collection:" in biobank_id and biobank_id not in collection_ids:
            collection_ids = [normalize_collection_id(biobank_id)] + collection_ids
            biobank_id = ""
        biobank = biobank_index.get(biobank_id) if biobank_id else None
        if biobank is None:
            if raw_biobank_id and not explicit_biobank_resolution_note:
                explicit_biobank_resolution_note = (
                    f"Survey biobank ID {raw_biobank_id} does not exist in schema {directory.getSchema()}."
                )
        else:
            result["matched_biobank_ids"] = [biobank_id]
            result["resolution_status"] = "resolved_by_biobank_id"
            result["resolution_reliability"] = "high"
            if collection_ids:
                existing_collection_ids = []
                missing_collection_ids = []
                for collection_id in collection_ids:
                    collection = collection_index.get(collection_id)
                    if collection is None:
                        missing_collection_ids.append(collection_id)
                        continue
                    existing_collection_ids.append(collection_id)
                result["matched_collection_ids"] = existing_collection_ids
                if missing_collection_ids:
                    result["resolution_explanation"] = (
                        f"Resolved via biobank ID {biobank_id}; some collection IDs are missing in the Directory: {', '.join(missing_collection_ids)}."
                    )
                else:
                    result["resolution_explanation"] = f"Resolved via biobank ID {biobank_id} and explicit collection scope."
            else:
                candidate_collection_ids = get_collections_ids_from_biobank(directory, biobank_id)
                narrowed_collection_ids, narrowing_note = infer_collection_scope_from_row(
                    row,
                    candidate_collection_ids,
                    collection_index,
                )
                result["matched_collection_ids"] = narrowed_collection_ids
                result["resolution_explanation"] = f"Resolved via biobank ID {biobank_id}; collection scope is all collections of the mapped biobank."
                if narrowing_note:
                    result["resolution_explanation"] += " " + narrowing_note
            return result

    if collection_ids:
        existing_collections = []
        parent_biobanks = set()
        for collection_id in collection_ids:
            collection = collection_index.get(collection_id)
            if collection:
                existing_collections.append(collection_id)
                if collection.get("biobank"):
                    biobank_value = collection["biobank"]
                    parent_biobanks.add(biobank_value["id"] if isinstance(biobank_value, dict) else str(biobank_value))
        if existing_collections and len(parent_biobanks) == 1:
            result["matched_collection_ids"] = existing_collections
            result["matched_biobank_ids"] = sorted(parent_biobanks)
            result["resolution_status"] = "resolved_by_collection_ids"
            result["resolution_reliability"] = "high"
            result["resolution_explanation"] = "Resolved via explicit collection IDs."
            return result

    if survey_email:
        exact_contact_matches = contacts_by_email.get(survey_email, [])
        if exact_contact_matches:
            resolved_biobank_ids: set[str] = set()
            resolved_collection_ids: set[str] = set()
            dangling_biobank_ids: set[str] = set()
            result["matched_contact_ids"] = sorted(contact["id"] for contact in exact_contact_matches)
            for contact in exact_contact_matches:
                contact_id = contact["id"]
                for linked_biobank in contact.get("biobanks", []) or []:
                    linked_biobank_id = linked_biobank["id"] if isinstance(linked_biobank, dict) else str(linked_biobank)
                    if linked_biobank_id in biobank_index:
                        resolved_biobank_ids.add(linked_biobank_id)
                    else:
                        dangling_biobank_ids.add(linked_biobank_id)
                for linked_collection in contact.get("collections", []) or []:
                    linked_collection_id = linked_collection["id"] if isinstance(linked_collection, dict) else str(linked_collection)
                    if linked_collection_id in collection_index:
                        resolved_collection_ids.add(linked_collection_id)
                resolved_biobank_ids.update(biobank_ids_by_contact.get(contact_id, set()))
                resolved_collection_ids.update(collection_ids_by_contact.get(contact_id, set()))
            for collection_id in resolved_collection_ids:
                collection = collection_index.get(collection_id)
                if collection and collection.get("biobank"):
                    collection_biobank = collection["biobank"]
                    resolved_biobank_ids.add(
                        collection_biobank["id"] if isinstance(collection_biobank, dict) else str(collection_biobank)
                    )
            if len(resolved_biobank_ids) == 1:
                biobank_id_from_contact = next(iter(resolved_biobank_ids))
                result["matched_biobank_ids"] = [biobank_id_from_contact]
                result["matched_collection_ids"] = (
                    sorted(resolved_collection_ids)
                    if resolved_collection_ids
                    else get_collections_ids_from_biobank(directory, biobank_id_from_contact)
                )
                result["resolution_status"] = "resolved_by_contact_email"
                result["resolution_reliability"] = "high"
                result["resolution_explanation"] = (
                    f"Resolved by exact respondent email match to Directory contact(s) for {biobank_id_from_contact}."
                )
                if explicit_biobank_resolution_note:
                    result["resolution_explanation"] = (
                        explicit_biobank_resolution_note + " " + result["resolution_explanation"]
                    )
                return result
            if dangling_biobank_ids and not resolved_biobank_ids:
                result["resolution_status"] = "manual_review"
                result["resolution_reliability"] = "medium"
                result["resolution_explanation"] = (
                    "Respondent email matches Directory contact(s), but those contacts reference biobank IDs "
                    "that are not present in the current schema snapshot: "
                    + ", ".join(sorted(dangling_biobank_ids))
                    + "."
                )
                if explicit_biobank_resolution_note:
                    result["resolution_explanation"] = (
                        explicit_biobank_resolution_note + " " + result["resolution_explanation"]
                    )
                return result
            if len(resolved_biobank_ids) > 1:
                result["matched_biobank_ids"] = sorted(resolved_biobank_ids)
                result["matched_collection_ids"] = sorted(resolved_collection_ids)
                result["resolution_status"] = "ambiguous"
                result["resolution_reliability"] = "medium"
                result["resolution_explanation"] = (
                    "Respondent email matches Directory contact(s) linked to multiple biobanks; human review is required."
                )
                if explicit_biobank_resolution_note:
                    result["resolution_explanation"] = (
                        explicit_biobank_resolution_note + " " + result["resolution_explanation"]
                    )
                return result

    exact_name_candidates = list(biobanks_by_normalized_name.get(normalized_institution, []))
    if country:
        exact_name_candidates = [candidate for candidate in exact_name_candidates if str(candidate.get("country") or "").upper() == country]
    if len(exact_name_candidates) == 1:
        biobank = exact_name_candidates[0]
        result["matched_biobank_ids"] = [biobank["id"]]
        result["matched_collection_ids"] = get_collections_ids_from_biobank(directory, biobank["id"])
        result["resolution_status"] = "resolved_by_institution_name_certain"
        result["resolution_reliability"] = "medium"
        result["resolution_explanation"] = f"Resolved by unambiguous normalized institution-name match to {biobank['id']}."
        if explicit_biobank_resolution_note:
            result["resolution_explanation"] = explicit_biobank_resolution_note + " " + result["resolution_explanation"]
        return result
    if len(exact_name_candidates) > 1:
        result["matched_biobank_ids"] = sorted(candidate["id"] for candidate in exact_name_candidates)
        result["resolution_status"] = "ambiguous"
        result["resolution_explanation"] = "Multiple biobanks share the same normalized institution name."
        return result

    alias_candidates = match_biobank_alias_candidates(survey_aliases, biobanks_by_alias, country=country)
    if len(alias_candidates) == 1:
        biobank = alias_candidates[0]
        result["matched_biobank_ids"] = [biobank["id"]]
        result["matched_collection_ids"] = get_collections_ids_from_biobank(directory, biobank["id"])
        result["resolution_status"] = "resolved_by_institution_name_certain"
        result["resolution_reliability"] = "medium"
        result["resolution_explanation"] = f"Resolved by institution alias/acronym match to {biobank['id']}."
        if explicit_biobank_resolution_note:
            result["resolution_explanation"] = explicit_biobank_resolution_note + " " + result["resolution_explanation"]
        return result
    if len(alias_candidates) > 1:
        result["matched_biobank_ids"] = sorted(candidate["id"] for candidate in alias_candidates)
        result["resolution_status"] = "ambiguous"
        result["resolution_explanation"] = "Multiple biobanks match the same institution alias or acronym."
        return result

    signature_candidates = list(biobanks_by_signature.get(institution_signature, []))
    if country:
        signature_candidates = [candidate for candidate in signature_candidates if str(candidate.get("country") or "").upper() == country]
    if len(signature_candidates) == 1:
        biobank = signature_candidates[0]
        result["matched_biobank_ids"] = [biobank["id"]]
        result["matched_collection_ids"] = get_collections_ids_from_biobank(directory, biobank["id"])
        result["resolution_status"] = "resolved_by_institution_name_certain"
        result["resolution_reliability"] = "medium"
        result["resolution_explanation"] = f"Resolved by institution-name signature match to {biobank['id']}."
        if explicit_biobank_resolution_note:
            result["resolution_explanation"] = explicit_biobank_resolution_note + " " + result["resolution_explanation"]
        return result
    if len(signature_candidates) > 1:
        result["matched_biobank_ids"] = sorted(candidate["id"] for candidate in signature_candidates)
        result["resolution_status"] = "ambiguous"
        result["resolution_explanation"] = "Multiple biobanks share the same institution-name signature."
        return result

    approximate_candidates = []
    for biobank in directory.getBiobanks():
        if country and str(biobank.get("country") or "").upper() != country:
            continue
        candidate_keys = institution_aliases(biobank.get("name"))
        candidate_keys.update(biobank_id_aliases(biobank.get("id")))
        candidate_signature = normalized_institution_signature(biobank.get("name"))
        score = 0.0
        for survey_key in survey_aliases or {normalized_institution}:
            if not survey_key:
                continue
            for candidate_key in candidate_keys or {normalize_text(biobank.get("name"))}:
                if not candidate_key:
                    continue
                score = max(score, SequenceMatcher(None, survey_key, candidate_key).ratio())
        if (
            score < 0.9
            and institution_signature
            and candidate_signature
            and not set(institution_signature).intersection(candidate_signature)
            and not survey_aliases.intersection(candidate_keys)
        ):
            continue
        domain_bonus = 0.0
        if survey_email_domain:
            domain_counts = collection_contact_domain_counts.get(survey_email_domain, {})
            domain_bonus = min(domain_counts.get(biobank["id"], 0), 3) * 0.03
        score += domain_bonus
        if score >= 0.82:
            approximate_candidates.append((score, biobank))
    approximate_candidates.sort(key=lambda item: item[0], reverse=True)
    if approximate_candidates:
        top_score, top_biobank = approximate_candidates[0]
        second_score = approximate_candidates[1][0] if len(approximate_candidates) > 1 else 0.0
        if top_score >= 0.9 or top_score - second_score >= 0.08:
            result["matched_biobank_ids"] = [top_biobank["id"]]
            result["matched_collection_ids"] = get_collections_ids_from_biobank(directory, top_biobank["id"])
            result["resolution_status"] = "resolved_by_institution_name_approximate"
            result["resolution_reliability"] = "low"
            result["resolution_explanation"] = (
                f"Resolved approximately by institution-name similarity to {top_biobank['id']} (score {top_score:.2f})."
            )
            if explicit_biobank_resolution_note:
                result["resolution_explanation"] = explicit_biobank_resolution_note + " " + result["resolution_explanation"]
            return result
        result["matched_biobank_ids"] = [biobank["id"] for _, biobank in approximate_candidates[:5]]
        result["resolution_status"] = "ambiguous"
        result["resolution_explanation"] = "Multiple approximate institution-name matches require human review."
        return result

    result["resolution_status"] = "missing_from_directory"
    result["resolution_explanation"] = "No exact-ID, contact-email, or institution-name-based match was found in the Directory."
    if explicit_biobank_resolution_note:
        result["resolution_explanation"] = explicit_biobank_resolution_note + " " + result["resolution_explanation"]
    return result


def make_finding(
    *,
    row_resolution: dict[str, Any],
    mapping_id: str,
    entity_type: str,
    entity_id: str,
    status: str,
    survey_value: Any,
    directory_value: Any,
    relation_type: str,
    reliability: str,
    why_relevant: str,
    explanation: str,
    survey_fields: list[str] | None = None,
    strategic_objectives: list[str] | None = None,
    directory_fields: list[str] | None = None,
    comparison_description: str = "",
    proposed_update: dict[str, Any] | None = None,
    export_update_plan: bool = False,
) -> dict[str, Any]:
    """Construct one normalized survey-versus-Directory finding.

    Args:
        row_resolution: Resolved Directory context for the same survey row.
        mapping_id: Stable mapping identifier.
        entity_type: Directory entity type for the finding or update.
        entity_id: Canonical Directory entity identifier.
        status: Finding status classification.
        survey_value: Literal survey-side comparison value.
        directory_value: Literal Directory-side comparison value.
        relation_type: Declared survey-to-Directory relation type.
        reliability: Reliability classification of the comparison.
        why_relevant: Explanation of relevance to Directory consistency.
        explanation: Human-readable finding or update explanation.
        survey_fields: Survey source fields contributing evidence.
        strategic_objectives: Strategic objectives attached to the finding.
        directory_fields: Directory fields compared against survey evidence.
        comparison_description: Description of the comparison rule.
        proposed_update: Optional generated update proposal.
        export_update_plan: Whether update-plan proposals are requested.

    Returns:
        JSON-serializable finding record, including optional update proposal."""
    survey_row = row_resolution["survey_row"]
    return {
        "finding_id": f"{mapping_id}:{entity_type}:{entity_id}:row{survey_row}",
        "survey_row": survey_row,
        "mapping_id": mapping_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "resolution_status": row_resolution["resolution_status"],
        "status": status,
        "survey_value": survey_value,
        "directory_value": directory_value,
        "relation_type": relation_type,
        "reliability": reliability,
        "why_relevant": why_relevant,
        "explanation": explanation,
        "survey_fields": list(survey_fields or []),
        "directory_fields": list(directory_fields or []),
        "comparison_description": comparison_description,
        "strategic_objectives": list(strategic_objectives or []),
        "manual_notes": "",
        "export_update_plan": export_update_plan,
        "proposed_update": proposed_update,
    }


def build_update(
    *,
    mapping_id: str,
    module: str,
    entity_type: str,
    entity_id: str,
    field: str,
    mode: str,
    confidence: str,
    current_value: Any,
    proposed_value: Any,
    explanation: str,
    rationale: str,
    source_check_id: str,
) -> dict[str, Any]:
    """Construct one qcheck-updater-compatible update proposal.

    Args:
        mapping_id: Stable mapping identifier.
        module: QC module prefix attached to an update.
        entity_type: Directory entity type for the finding or update.
        entity_id: Canonical Directory entity identifier.
        field: Directory field targeted by an update.
        mode: Update application mode.
        confidence: Candidate update confidence.
        current_value: Expected current Directory value.
        proposed_value: Proposed replacement or append value.
        explanation: Human-readable finding or update explanation.
        rationale: Evidence supporting the update.
        source_check_id: Source check identifier for updater traceability.

    Returns:
        Normalized update-plan record."""
    proposal = EntityFixProposal(
        update_id=mapping_id,
        module=module,
        entity_type=entity_type,
        entity_id=entity_id,
        field=field,
        mode=mode,
        confidence=confidence,
        current_value_at_export=current_value,
        expected_current_value=current_value,
        proposed_value=proposed_value,
        human_explanation=explanation,
        rationale=rationale,
        source_check_ids=[source_check_id],
        source_warning_messages=[],
        source_warning_actions=[],
    )
    proposal.finalize_checksum()
    return proposal.to_dict()


def index_question_objectives(objectives_mapping: dict[str, Any]) -> dict[str, list[str]]:
    """Index strategic objectives by survey field.

    Args:
        objectives_mapping: Parsed survey question-to-objective configuration.

    Returns:
        Field-to-objective identifier mapping."""
    indexed: dict[str, list[str]] = {}
    for item in objectives_mapping.get("question_mappings", []):
        survey_field = str(item.get("survey_field") or "").strip()
        if not survey_field:
            continue
        indexed[survey_field] = list(item.get("strategic_objectives", []))
    return indexed


def objectives_for_fields(question_objectives: dict[str, list[str]], survey_fields: list[str]) -> list[str]:
    """Collect objectives relevant to a set of survey fields.

    Args:
        question_objectives: Field-indexed objective mapping.
        survey_fields: Survey source fields contributing evidence.

    Returns:
        Sorted unique strategic-objective identifiers."""
    result: set[str] = set()
    for field in survey_fields:
        result.update(question_objectives.get(field, []))
    return sorted(result)


def analyze_survey(args: argparse.Namespace) -> dict[str, Any]:
    """Run the complete Directory consistency analysis.

    Args:
        args: Parsed command-line options for the active subcommand.

    Returns:
        Report payload containing resolutions, findings, summaries, and diagnostics."""
    mapping = load_mapping(args.mapping_file)
    objectives_mapping = load_objectives_mapping(args.objectives_mapping_file)
    question_objectives = index_question_objectives(objectives_mapping)
    survey = load_survey(mapping, args.survey_file)
    directory = build_directory(args)

    biobank_index = {biobank["id"]: biobank for biobank in directory.getBiobanks()}
    collection_index = {collection["id"]: collection for collection in directory.getCollections()}
    contact_index = {contact["id"]: contact for contact in directory.getContacts()}
    network_index = {network["id"]: network for network in directory.getNetworks()}
    contacts_by_email: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for contact in contact_index.values():
        email = cell_text(contact.get("email")).lower()
        if email:
            contacts_by_email[email].append(contact)
    biobank_ids_by_contact, collection_ids_by_contact = build_contact_usage_indexes(biobank_index, collection_index)
    biobanks_by_normalized_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    biobanks_by_alias: dict[str, list[dict[str, Any]]] = defaultdict(list)
    biobanks_by_signature: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for biobank in biobank_index.values():
        biobanks_by_normalized_name[normalize_text(biobank.get("name"))].append(biobank)
        for alias in institution_aliases(biobank.get("name")).union(biobank_id_aliases(biobank.get("id"))):
            biobanks_by_alias[alias].append(biobank)
        biobanks_by_signature[normalized_institution_signature(biobank.get("name"))].append(biobank)
    collection_contact_domain_counts = build_collection_contact_domain_counts(collection_index, contact_index)

    row_resolutions = []
    findings = []
    technology_rows = []
    for row_index, row in survey.iterrows():
        if all(
            value is None or (isinstance(value, float) and pd.isna(value)) or str(value).strip() == ""
            for value in row.tolist()
        ):
            continue

        resolution = resolve_row(
            row,
            int(row_index),
            directory,
            biobank_index,
            collection_index,
            network_index,
            contacts_by_email,
            biobank_ids_by_contact,
            collection_ids_by_contact,
            biobanks_by_normalized_name,
            biobanks_by_alias,
            biobanks_by_signature,
            collection_contact_domain_counts,
        )
        row_resolutions.append(resolution)
        technology_rows.append(build_technology_modality_row(row, resolution))
        if resolution["resolution_status"] in {"missing_from_directory", "ambiguous", "manual_review"}:
            survey_country = normalize_country(row.get("Country"))
            entity_type = "NETWORK" if resolution.get("matched_network_ids") else "BIOBANK"
            entity_id = (
                (resolution.get("matched_network_ids") or [None])[0]
                or resolution["biobank_id_from_survey"]
                or resolution["institution_name"]
                or f"row-{resolution['survey_row']}"
            )
            findings.append(
                make_finding(
                    row_resolution=resolution,
                    mapping_id="row_resolution",
                    entity_type=entity_type,
                    entity_id=entity_id,
                    status=resolution["resolution_status"],
                    survey_value={
                        "institution_name": resolution["institution_name"],
                        "biobank_id": resolution["biobank_id_from_survey"],
                        "collection_ids": resolution["collection_ids_from_survey"],
                        "country": survey_country,
                    },
                    directory_value={
                        "matched_biobank_ids": resolution["matched_biobank_ids"],
                        "matched_network_ids": resolution.get("matched_network_ids", []),
                        "matched_contact_ids": resolution.get("matched_contact_ids", []),
                    },
                    relation_type="entity_resolution",
                    reliability=resolution["resolution_reliability"],
                    why_relevant="The survey row must be mapped to a Directory scope before any consistency analysis is meaningful.",
                    explanation=resolution["resolution_explanation"],
                    survey_fields=[
                        "BiobankID in the Directory (if available)",
                        "List of CollectionID in the Directory (if you only represent a part of a biobank; please use \";\" as separator in case of more than 1 ID)",
                        "Name of Institution",
                        "Country",
                    ],
                    strategic_objectives=[],
                )
            )
            continue

        if resolution["resolution_status"] == "resolved_by_network_id":
            continue

        if len(resolution.get("matched_biobank_ids", [])) == 1:
            biobank_collection_ids = get_collections_ids_from_biobank(directory, resolution["matched_biobank_ids"][0])
            resolution["collection_scope_display"] = summarize_collection_scope(
                resolution.get("matched_collection_ids", []),
                biobank_collection_ids,
            )

        biobank_id = resolution["matched_biobank_ids"][0]
        biobank = biobank_index.get(biobank_id)
        if biobank is None:
            continue
        scope = {
            "biobank_id": biobank_id,
            "collection_ids": resolution["matched_collection_ids"],
        }
        aggregate = aggregate_scope(scope, collection_index)
        contact = choose_contact(
            scope,
            biobank_index=biobank_index,
            collection_index=collection_index,
            contact_index=contact_index,
        )

        survey_country = normalize_country(row.get("Country"))
        findings.append(
            make_finding(
                row_resolution=resolution,
                mapping_id="geo.country",
                entity_type="BIOBANK",
                entity_id=biobank_id,
                status="consistent" if survey_country == str(biobank.get("country") or "").upper() else "inconsistent",
                survey_value=survey_country,
                directory_value=str(biobank.get("country") or "").upper(),
                relation_type="exact_field",
                reliability="high",
                why_relevant="Country is a direct biobank-level comparison and also validates the overall row-to-biobank mapping.",
                explanation=(
                    "Survey country matches Directory country."
                    if survey_country == str(biobank.get("country") or "").upper()
                    else "Survey country differs from Directory country."
                ),
                survey_fields=["Country"],
                strategic_objectives=objectives_for_fields(question_objectives, ["Country"]),
            )
        )

        findings.append(
            make_finding(
                row_resolution=resolution,
                mapping_id="biobank.name",
                entity_type="BIOBANK",
                entity_id=biobank_id,
                status="consistent" if normalize_text(row.get("Name of Institution")) == normalize_text(biobank.get("name")) else "manual_review",
                survey_value=row.get("Name of Institution"),
                directory_value=biobank.get("name"),
                relation_type="normalized_text",
                reliability="medium",
                why_relevant="Institution naming is one of the core mapping checks between the survey respondent and the Directory biobank.",
                explanation=(
                    "Institution name matches after normalization."
                    if normalize_text(row.get("Name of Institution")) == normalize_text(biobank.get("name"))
                    else "Institution name differs after normalization."
                ),
                survey_fields=["Name of Institution"],
                strategic_objectives=objectives_for_fields(question_objectives, ["Name of Institution"]),
            )
        )

        if contact is not None:
            survey_email = cell_text(row.get("E-Mail address")).lower()
            if survey_email:
                findings.append(
                    make_finding(
                        row_resolution=resolution,
                        mapping_id="contact.email",
                        entity_type="CONTACT",
                        entity_id=contact["id"],
                        status="consistent" if survey_email == str(contact.get("email") or "").strip().lower() else "manual_review",
                        survey_value=survey_email,
                        directory_value=str(contact.get("email") or "").strip().lower(),
                        relation_type="exact_field",
                        reliability="high",
                        why_relevant="Respondent email is the strongest contact-level comparison once the row is resolved to a Directory contact.",
                        explanation=(
                            "Respondent email matches Directory contact email."
                            if survey_email == str(contact.get("email") or "").strip().lower()
                            else "Respondent email differs from Directory contact email."
                        ),
                        survey_fields=["E-Mail address"],
                        strategic_objectives=objectives_for_fields(question_objectives, ["E-Mail address"]),
                    )
                )

        interest_value = str(
            row.get("Are you interested in promoting your biobank resources to new partners?")
            or row.get("Are you interested in promoting your biobank resources to new research or industry partners?")
            or ""
        ).strip()
        if interest_value:
            expected_non_profit = None
            expected_commercial = None
            confidence = "uncertain"
            if interest_value == "Yes - academic":
                expected_non_profit = True
            elif interest_value == "Yes - industrial and academic":
                expected_non_profit = True
                expected_commercial = True
            elif interest_value == "Yes":
                expected_non_profit = True
            survey_profile = {
                "interest": interest_value,
                "expected_non_profit": expected_non_profit,
                "expected_commercial": expected_commercial,
            }
            directory_profile = {
                "collaboration_non_for_profit": biobank.get("collaboration_non_for_profit"),
                "collaboration_commercial": biobank.get("collaboration_commercial"),
            }
            status = "manual_review"
            proposed_update = None
            export_update_plan = False
            explanation = "Survey partner-promotion answer only plausibly maps to Directory collaboration flags."
            if expected_non_profit is True and biobank.get("collaboration_non_for_profit") not in (True, "true", "True", 1):
                status = "inconsistent"
                explanation = "Survey partner-promotion answer differs from Directory collaboration flags."
                proposed_update = build_update(
                    mapping_id="survey_so2.biobank.collaboration_non_profit",
                    module="SO2",
                    entity_type="BIOBANK",
                    entity_id=biobank_id,
                    field="collaboration_non_for_profit",
                    mode="set",
                    confidence=confidence,
                    current_value=biobank.get("collaboration_non_for_profit"),
                    proposed_value=True,
                    explanation="Enable non-profit collaboration on the biobank because the SO2 survey states interest in promoting the biobank to academic partners.",
                    rationale="This is a plausible survey-to-Directory alignment, but the survey question is about willingness to promote rather than a strict legal access condition.",
                    source_check_id="SO2:PromotionInterest",
                )
                export_update_plan = True
            findings.append(
                make_finding(
                    row_resolution=resolution,
                    mapping_id="promotion.partnership_interest",
                    entity_type="BIOBANK",
                    entity_id=biobank_id,
                    status=status,
                    survey_value=survey_profile,
                    directory_value=directory_profile,
                    relation_type="derived_policy_mapping",
                    reliability="low",
                    why_relevant="The survey captures willingness to promote the biobank to academic and/or industry partners, which is directionally related to Directory collaboration flags.",
                    explanation=explanation,
                    survey_fields=[
                        "Are you interested in promoting your biobank resources to new partners?",
                        "Are you interested in promoting your biobank resources to new research or industry partners?",
                    ],
                    strategic_objectives=objectives_for_fields(
                        question_objectives,
                        [
                            "Are you interested in promoting your biobank resources to new partners?",
                            "Are you interested in promoting your biobank resources to new research or industry partners?",
                        ],
                    ),
                    proposed_update=proposed_update,
                    export_update_plan=export_update_plan,
                )
            )

            if len(scope["collection_ids"]) == 1:
                collection_id = scope["collection_ids"][0]
                collection = collection_index.get(collection_id)
                if collection is not None:
                    collection_duos = normalize_duo_term_ids(collection.get("data_use") or [])
                    collection_commercial = bool(
                        collection.get("collaboration_commercial") in (True, "true", "True", 1)
                        or biobank.get("collaboration_commercial") in (True, "true", "True", 1)
                    )
                    expected_duo = None
                    duo_status = "manual_review"
                    duo_explanation = "Survey partner-promotion answer does not imply a clear DUO restriction for the mapped collection."
                    duo_proposed_update = None
                    duo_export_update_plan = False
                    if interest_value == "Yes - academic" and not collection_commercial:
                        expected_duo = "DUO:0000018"
                        if expected_duo in collection_duos:
                            duo_status = "consistent"
                            duo_explanation = "Academic-only promotion answer is already reflected by the non-commercial DUO restriction."
                        else:
                            duo_status = "inconsistent"
                            duo_explanation = "Academic-only promotion answer suggests a non-commercial DUO restriction is missing."
                            duo_proposed_update = build_update(
                                mapping_id="survey_so2.collection.duo_non_profit_non_commercial_from_promotion_interest",
                                module="SO2",
                                entity_type="COLLECTION",
                                entity_id=collection_id,
                                field="data_use",
                                mode="append",
                                confidence="uncertain",
                                current_value=collection.get("data_use"),
                                proposed_value=[expected_duo],
                                explanation="Add DUO:0000018 (not for profit, non commercial use only) because the SO2 survey says the mapped collection should be promoted only to academic partners.",
                                rationale="This reuses the same DUO interpretation as the AccessPolicies checks, but the survey answer is still only a directional policy signal and needs curator confirmation.",
                                source_check_id="SO2:PromotionInterestDuo",
                            )
                            duo_export_update_plan = True
                    findings.append(
                        make_finding(
                            row_resolution=resolution,
                            mapping_id="promotion.partnership_interest.duo",
                            entity_type="COLLECTION",
                            entity_id=collection_id,
                            status=duo_status,
                            survey_value={"interest": interest_value, "expected_duo": expected_duo},
                            directory_value={
                                "data_use": collection_duos,
                                "collaboration_commercial": collection.get("collaboration_commercial", biobank.get("collaboration_commercial")),
                            },
                            relation_type="derived_policy_mapping",
                            reliability="low",
                            why_relevant="Academic-only survey promotion answers can also imply a collection-level DUO non-commercial restriction when the mapped collection scope is unambiguous.",
                            explanation=duo_explanation,
                            survey_fields=[
                                "Are you interested in promoting your biobank resources to new partners?",
                                "Are you interested in promoting your biobank resources to new research or industry partners?",
                            ],
                            strategic_objectives=objectives_for_fields(
                                question_objectives,
                                [
                                    "Are you interested in promoting your biobank resources to new partners?",
                                    "Are you interested in promoting your biobank resources to new research or industry partners?",
                                ],
                            ),
                            proposed_update=duo_proposed_update,
                            export_update_plan=duo_export_update_plan,
                        )
                    )

        survey_sample_types = set(split_semicolon_values(row.get("Which types of samples do you manage?")))
        survey_sample_type_notes = set(split_semicolon_values(row.get("Sample types")))
        value_map = mapping.get("value_maps", {}).get("sample_types_to_materials", {})
        expected_materials = set()
        for sample_type in survey_sample_types:
            expected_materials.update(value_map.get(sample_type, []))
        scope_materials = set(aggregate["materials"])
        missing_materials = sorted(expected_materials - scope_materials)
        if survey_sample_types or survey_sample_type_notes:
            proposed_update = None
            export_update_plan = False
            if len(scope["collection_ids"]) == 1 and missing_materials:
                collection_id = scope["collection_ids"][0]
                collection = collection_index.get(collection_id)
                proposed_update = build_update(
                    mapping_id="survey_so2.collection.materials_from_sample_types",
                    module="SO2",
                    entity_type="COLLECTION",
                    entity_id=collection_id,
                    field="materials",
                    mode="append",
                    confidence="uncertain",
                    current_value=collection.get("materials"),
                    proposed_value=missing_materials,
                    explanation="Append missing collection materials based on the SO2 survey sample-type answers.",
                    rationale="This is only safe enough to propose automatically when the survey row maps to exactly one collection. Multi-collection survey scope remains aggregate-only.",
                    source_check_id="SO2:SampleTypes",
                )
                export_update_plan = True
            findings.append(
                make_finding(
                    row_resolution=resolution,
                    mapping_id="sample_types.materials",
                    entity_type="BIOBANK" if len(scope["collection_ids"]) != 1 else "COLLECTION",
                    entity_id=biobank_id if len(scope["collection_ids"]) != 1 else scope["collection_ids"][0],
                    status="consistent" if not missing_materials else "inconsistent",
                    survey_value={
                        "selected_sample_types": sorted(survey_sample_types),
                        "free_text_sample_types": sorted(survey_sample_type_notes),
                        "expected_materials": sorted(expected_materials),
                    },
                    directory_value={"observed_materials": sorted(scope_materials)},
                    relation_type="controlled_vocabulary_mapping",
                    reliability="medium",
                    why_relevant="Survey sample-type selections are the clearest structured source for comparing Directory collection materials.",
                    explanation=(
                        "Material types are consistent between survey and Directory scope."
                        if not missing_materials
                        else "Inconsistent material types between survey and Directory collection."
                    ),
                    survey_fields=["Which types of samples do you manage?", "Sample types"],
                    strategic_objectives=objectives_for_fields(question_objectives, ["Which types of samples do you manage?", "Sample types"]),
                    proposed_update=proposed_update,
                    export_update_plan=export_update_plan,
                )
            )

        survey_size_answer = str(row.get("What is the approximate size of your biobank (number of samples aliquots)?") or "").strip()
        survey_size_bucket = parse_sample_size_bucket(survey_size_answer)
        if survey_size_bucket:
            directory_size_bucket = classify_sample_size_bucket(aggregate["size_total_estimated"])
            if aggregate["size_total_estimated"] is None:
                size_status = "missing_in_directory"
                size_explanation = "Survey sample-size bucket cannot be compared because the mapped Directory scope has no sample counts or order-of-magnitude values."
            elif aggregate["size_estimate_used"]:
                size_status = "manual_review"
                size_explanation = (
                    "Survey sample-size bucket can only be compared against an OoM-backed Directory estimate."
                    if survey_size_bucket == directory_size_bucket
                    else "Survey sample-size bucket differs from the OoM-backed Directory estimate."
                )
            else:
                size_status = "consistent" if survey_size_bucket == directory_size_bucket else "inconsistent"
                size_explanation = (
                    "Survey sample-size bucket matches the explicit Directory sample total for the mapped scope."
                    if survey_size_bucket == directory_size_bucket
                    else "Survey sample-size bucket differs from the explicit Directory sample total for the mapped scope."
                )
            findings.append(
                make_finding(
                    row_resolution=resolution,
                    mapping_id="biobank_size.samples",
                    entity_type="BIOBANK" if len(scope["collection_ids"]) != 1 else "COLLECTION",
                    entity_id=biobank_id if len(scope["collection_ids"]) != 1 else scope["collection_ids"][0],
                    status=size_status,
                    survey_value={"raw_answer": survey_size_answer, "bucket": survey_size_bucket},
                    directory_value={
                        "explicit_total": aggregate["size_sum"],
                        "estimated_total": aggregate["size_total_estimated"],
                        "bucket": directory_size_bucket,
                        "estimate_used": aggregate["size_estimate_used"],
                    },
                    relation_type="aggregate_numeric_comparison",
                    reliability="medium",
                    why_relevant="The survey gives a biobank-level approximate sample-count bucket, while the Directory stores collection-level explicit sizes or order-of-magnitude values.",
                    explanation=size_explanation,
                    survey_fields=["What is the approximate size of your biobank (number of samples aliquots)?"],
                    strategic_objectives=objectives_for_fields(question_objectives, ["What is the approximate size of your biobank (number of samples aliquots)?"]),
                )
            )

        radiology_answer = str(row.get("Does your biobank provide access to radiology datasets?") or "").strip()
        radiology_info = str(row.get("You can provide more information about available radiology pathology imaging data here (e.g., focus of the collections, more details on modalities):") or "").strip()
        if radiology_answer:
            wants_radiology = radiology_answer.startswith("Yes")
            planning_radiology = "planning" in normalize_text(radiology_answer)
            status = "manual_review"
            explanation = "Survey radiology answer needs manual review against the mapped Directory imaging metadata."
            proposed_update = None
            export_update_plan = False
            if planning_radiology:
                status = "not_comparable"
                explanation = "Survey says radiology access is only planned, so it is not directly comparable with current Directory metadata."
            elif wants_radiology:
                if aggregate["has_radiology_hint"]:
                    status = "consistent"
                    explanation = "Survey-reported radiology availability is reflected by radiology-specific imaging metadata or text."
                elif aggregate["has_image_support"]:
                    status = "manual_review"
                    explanation = "Survey-reported radiology availability is reflected only by generic imaging metadata, without radiology-specific hints."
                else:
                    status = "missing_in_directory"
                    explanation = "Survey-reported radiology availability is not reflected by generic imaging metadata or radiology-specific hints."
                    if len(scope["collection_ids"]) == 1:
                        collection_id = scope["collection_ids"][0]
                        collection = collection_index.get(collection_id)
                        current_types = parse_material_value(collection.get("type"))
                        current_categories = parse_material_value(collection.get("data_categories"))
                        if "IMAGE" not in current_types:
                            proposed_update = build_update(
                                mapping_id="survey_so2.collection.image_type_from_radiology",
                                module="SO2",
                                entity_type="COLLECTION",
                                entity_id=collection_id,
                                field="type",
                                mode="append",
                                confidence="uncertain",
                                current_value=collection.get("type"),
                                proposed_value=["IMAGE"],
                                explanation="Add IMAGE collection type because the SO2 survey reports radiology availability for the mapped collection scope.",
                                rationale="The survey provides only generic radiology presence, so the safest structured update is the generic IMAGE type, and only when the survey row maps to exactly one collection.",
                                source_check_id="SO2:RadiologyPresence",
                            )
                            export_update_plan = True
                        elif "IMAGING_DATA" not in current_categories:
                            proposed_update = build_update(
                                mapping_id="survey_so2.collection.imaging_data_from_radiology",
                                module="SO2",
                                entity_type="COLLECTION",
                                entity_id=collection_id,
                                field="data_categories",
                                mode="append",
                                confidence="uncertain",
                                current_value=collection.get("data_categories"),
                                proposed_value=["IMAGING_DATA"],
                                explanation="Add IMAGING_DATA to the collection because the SO2 survey reports radiology availability for the mapped collection scope.",
                                rationale="The survey does not specify a reliable structured modality update, so only the generic imaging data category is proposed automatically.",
                                source_check_id="SO2:RadiologyPresence",
                            )
                            export_update_plan = True
            else:
                if aggregate["has_radiology_hint"]:
                    status = "inconsistent"
                    explanation = "Survey says no radiology access, but the mapped Directory scope contains radiology-specific imaging metadata or text."
                elif aggregate["has_image_support"]:
                    status = "manual_review"
                    explanation = "Survey says no radiology access, but the mapped Directory scope contains generic imaging metadata that may reflect non-radiology imaging."
                else:
                    status = "consistent"
                    explanation = "Survey says no radiology access and the mapped Directory scope shows no radiology-specific imaging hints."
            findings.append(
                make_finding(
                    row_resolution=resolution,
                    mapping_id="imaging.radiology_presence",
                    entity_type="BIOBANK" if len(scope["collection_ids"]) != 1 else "COLLECTION",
                    entity_id=biobank_id if len(scope["collection_ids"]) != 1 else scope["collection_ids"][0],
                    status=status,
                    survey_value={"answer": radiology_answer, "details": radiology_info},
                    directory_value={
                        "has_image_support": aggregate["has_image_support"],
                        "has_radiology_hint": aggregate["has_radiology_hint"],
                        "types": aggregate["types"],
                        "data_categories": aggregate["data_categories"],
                        "imaging_modalities": aggregate["imaging_modalities"],
                    },
                    relation_type="derived_presence_and_text_support",
                    reliability="medium",
                    why_relevant="Radiology availability can be compared through generic imaging fields plus radiology-specific modality and description hints in the Directory.",
                    explanation=explanation,
                    survey_fields=[
                        "Does your biobank provide access to radiology datasets?",
                        "You can provide more information about available radiology pathology imaging data here (e.g., focus of the collections, more details on modalities):",
                    ],
                    strategic_objectives=objectives_for_fields(
                        question_objectives,
                        [
                            "Does your biobank provide access to radiology datasets?",
                            "You can provide more information about available radiology pathology imaging data here (e.g., focus of the collections, more details on modalities):",
                        ],
                    ),
                    proposed_update=proposed_update,
                    export_update_plan=export_update_plan,
                )
            )

        wsi_answer = str(row.get("Does your biobank provide access to whole-slide image (WSI) histopathology datasets? E.g., disease-focused cohorts with clinical and/or molecular annotations or normal-tissue reference histology across multiple organs from non-diseased donors?") or "").strip()
        wsi_info = str(row.get("You can provide more information about available digital pathology imaging data here (e.g., focus of the collections, more details on modalities):") or "").strip()
        if wsi_answer:
            wants_wsi = wsi_answer.startswith("Yes")
            status = "consistent"
            explanation = "Survey-reported WSI availability is reflected by generic imaging metadata or text."
            proposed_update = None
            export_update_plan = False
            if wants_wsi and not aggregate["has_image_support"] and not aggregate["has_wsi_hint"]:
                status = "missing_in_directory"
                explanation = "Survey-reported WSI availability is not reflected by generic imaging metadata or text."
                if len(scope["collection_ids"]) == 1:
                    collection_id = scope["collection_ids"][0]
                    collection = collection_index.get(collection_id)
                    current_types = parse_material_value(collection.get("type"))
                    current_categories = parse_material_value(collection.get("data_categories"))
                    if "IMAGE" not in current_types:
                        proposed_update = build_update(
                            mapping_id="survey_so2.collection.image_type_from_wsi",
                            module="SO2",
                            entity_type="COLLECTION",
                            entity_id=collection_id,
                            field="type",
                            mode="append",
                            confidence="uncertain",
                            current_value=collection.get("type"),
                            proposed_value=["IMAGE"],
                            explanation="Add IMAGE collection type because the SO2 survey reports WSI availability for the mapped collection scope.",
                            rationale="The Directory has no WSI-specific field, so the safest structured alignment is the generic IMAGE collection type, and only when the survey row maps to exactly one collection.",
                            source_check_id="SO2:WSIPresence",
                        )
                        export_update_plan = True
                    elif "IMAGING_DATA" not in current_categories:
                        proposed_update = build_update(
                            mapping_id="survey_so2.collection.imaging_data_from_wsi",
                            module="SO2",
                            entity_type="COLLECTION",
                            entity_id=collection_id,
                            field="data_categories",
                            mode="append",
                            confidence="uncertain",
                            current_value=collection.get("data_categories"),
                            proposed_value=["IMAGING_DATA"],
                            explanation="Add IMAGING_DATA to the collection because the SO2 survey reports WSI availability for the mapped collection scope.",
                            rationale="The survey provides only generic WSI presence; no WSI-specific structured Directory field exists yet.",
                            source_check_id="SO2:WSIPresence",
                        )
                        export_update_plan = True
            findings.append(
                make_finding(
                    row_resolution=resolution,
                    mapping_id="imaging.wsi_presence",
                    entity_type="BIOBANK" if len(scope["collection_ids"]) != 1 else "COLLECTION",
                    entity_id=biobank_id if len(scope["collection_ids"]) != 1 else scope["collection_ids"][0],
                    status=status,
                    survey_value={"answer": wsi_answer, "details": wsi_info},
                    directory_value={
                        "has_image_support": aggregate["has_image_support"],
                        "has_wsi_hint": aggregate["has_wsi_hint"],
                        "types": aggregate["types"],
                        "data_categories": aggregate["data_categories"],
                        "imaging_modalities": aggregate["imaging_modalities"],
                    },
                    relation_type="derived_presence_and_text_support",
                    reliability="medium",
                    why_relevant="WSI availability can currently only be compared through generic imaging attributes and free text in the Directory.",
                    explanation=explanation,
                    survey_fields=[
                        "Does your biobank provide access to whole-slide image (WSI) histopathology datasets? E.g., disease-focused cohorts with clinical and/or molecular annotations or normal-tissue reference histology across multiple organs from non-diseased donors?",
                        "You can provide more information about available digital pathology imaging data here (e.g., focus of the collections, more details on modalities):",
                    ],
                    strategic_objectives=objectives_for_fields(
                        question_objectives,
                        [
                            "Does your biobank provide access to whole-slide image (WSI) histopathology datasets? E.g., disease-focused cohorts with clinical and/or molecular annotations or normal-tissue reference histology across multiple organs from non-diseased donors?",
                            "You can provide more information about available digital pathology imaging data here (e.g., focus of the collections, more details on modalities):",
                        ],
                    ),
                    proposed_update=proposed_update,
                    export_update_plan=export_update_plan,
                )
            )

    summary = {
        "survey_rows": len(row_resolutions),
        "resolved_rows": sum(1 for item in row_resolutions if item["resolution_status"].startswith("resolved_")),
        "missing_rows": sum(1 for item in row_resolutions if item["resolution_status"] == "missing_from_directory"),
        "ambiguous_rows": sum(1 for item in row_resolutions if item["resolution_status"] == "ambiguous"),
        "findings_by_status": dict(sorted((status, sum(1 for finding in findings if finding["status"] == status)) for status in sorted({finding["status"] for finding in findings}))),
        "proposed_update_findings": sum(1 for finding in findings if finding.get("proposed_update")),
    }
    return {
        "report_metadata": {
            "tool": "survey-so2-directory.py",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "directory_schema": directory.getSchema(),
        },
        "survey_metadata": {
            "survey_file": str(args.survey_file),
            "mapping_file": str(args.mapping_file),
            "objectives_mapping_file": str(args.objectives_mapping_file),
        },
        "strategic_objectives": objectives_mapping.get("strategic_objectives", {}),
        "row_resolutions": row_resolutions,
        "findings": findings,
        "technology_modalities": build_technology_modalities_payload(technology_rows),
        "summary": summary,
    }


def write_json(path: str | Path, payload: dict[str, Any]) -> None:
    """Write a JSON payload with stable indentation and UTF-8 encoding.

    Args:
        path: Destination JSON path.
        payload: JSON-serializable object to write.

    Returns:
        None.

    Raises:
        InputError: If serialization or writing fails.
    """
    target = Path(path)
    try:
        content = json.dumps(payload, indent=2, ensure_ascii=True) + "\n"
        target.write_text(content, encoding="utf-8")
    except (OSError, TypeError, ValueError) as exc:
        raise InputError(f"Could not write JSON {target}: {exc}") from exc


def build_biobank_summary(report: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Aggregate findings by resolved biobank.

    Args:
        report: Completed SO2 findings report.

    Returns:
        Biobank-indexed finding summary."""
    findings_by_row: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for finding in report.get("findings", []):
        findings_by_row[int(finding["survey_row"])].append(finding)

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for resolution in report.get("row_resolutions", []):
        if not str(resolution.get("resolution_status", "")).startswith("resolved_"):
            continue
        matched_biobank_ids = resolution.get("matched_biobank_ids", [])
        if not matched_biobank_ids:
            continue
        for biobank_id in matched_biobank_ids:
            grouped[biobank_id].append(
                {
                    "survey_row": int(resolution["survey_row"]),
                    "institution_name": resolution.get("institution_name", ""),
                    "resolution_status": resolution.get("resolution_status", ""),
                    "resolution_reliability": resolution.get("resolution_reliability", ""),
                    "resolution_explanation": resolution.get("resolution_explanation", ""),
                    "matched_collection_ids": list(resolution.get("matched_collection_ids", [])),
                    "collection_scope_display": resolution.get("collection_scope_display", ""),
                    "findings": sorted(
                        findings_by_row.get(int(resolution["survey_row"]), []),
                        key=lambda item: (str(item.get("status", "")), str(item.get("mapping_id", "")), str(item.get("entity_id", ""))),
                    ),
                }
            )
    for biobank_id in grouped:
        grouped[biobank_id].sort(key=lambda item: item["survey_row"])
    return dict(sorted(grouped.items()))


def build_objective_summary(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Aggregate findings by strategic objective.

    Args:
        report: Completed SO2 findings report.

    Returns:
        Objective-indexed finding summary."""
    objective_metadata = report.get("strategic_objectives", {})
    summary: dict[str, dict[str, Any]] = {}
    for objective_id, metadata in objective_metadata.items():
        summary[objective_id] = {
            "title": metadata.get("title", objective_id),
            "description": metadata.get("description", ""),
            "findings": [],
            "biobanks": defaultdict(list),
        }
    for finding in report.get("findings", []):
        for objective_id in finding.get("strategic_objectives", []):
            if objective_id not in summary:
                summary[objective_id] = {
                    "title": objective_id,
                    "description": "",
                    "findings": [],
                    "biobanks": defaultdict(list),
                }
            summary[objective_id]["findings"].append(finding)
            biobank_key = "<unresolved>"
            entity_id = str(finding.get("entity_id") or "")
            if finding.get("entity_type") == "BIOBANK":
                biobank_key = entity_id
            else:
                row_biobanks = []
                for resolution in report.get("row_resolutions", []):
                    if int(resolution.get("survey_row", -1)) == int(finding.get("survey_row", -2)):
                        row_biobanks = list(resolution.get("matched_biobank_ids", []))
                        break
                if row_biobanks:
                    biobank_key = row_biobanks[0]
            summary[objective_id]["biobanks"][biobank_key].append(finding)
    return summary


def display_entity_label(finding: dict[str, Any]) -> str:
    """Build the human-readable label for a finding entity.

    Args:
        finding: One normalized consistency finding.

    Returns:
        Literal entity label for report display."""
    entity_label = f"{finding['entity_type']} {finding['entity_id']}"
    if str(finding.get("status", "")) == "missing_from_directory":
        survey_value = finding.get("survey_value")
        if isinstance(survey_value, dict):
            country = cell_text(survey_value.get("country"))
            if country:
                return f"({country}) {entity_label}"
    return entity_label


def render_entity_label_latex(label: str) -> str:
    """Render one entity label with safe LaTeX line breaks.

    Args:
        label: Literal entity label to render.

    Returns:
        LaTeX-safe entity-label markup."""
    match = re.fullmatch(r"(\([A-Z]{2}\)\s+)?(BIOBANK|COLLECTION|CONTACT|NETWORK)\s+(.+)", label)
    if not match:
        return escape_report_value(label)
    country_prefix = match.group(1) or ""
    entity_type = match.group(2)
    entity_id = match.group(3)
    prefix = f"{country_prefix}{entity_type} "
    return escape_latex(prefix) + escape_latex_breakable_entity(entity_id)



TECHNOLOGY_MODALITY_LABELS = {modality["id"]: modality["label"] for modality in TECHNOLOGY_MODALITIES}


def summarize_technology_counts(counts: dict[str, Any]) -> str:
    """Format modality counts for the report narrative.

    Args:
        counts: Modality counts to format.

    Returns:
        Compact modality count summary."""
    return ", ".join(
        f"{TECHNOLOGY_MODALITY_LABELS[modality['id']]}={int(counts.get(modality['id'], 0))}"
        for modality in TECHNOLOGY_MODALITIES
    )



def build_technology_matrix_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Build rows for the technology availability matrix.

    Args:
        payload: JSON-serializable report or analysis payload.

    Returns:
        Sorted matrix rows with institution and modality values."""
    rows = []
    for row in payload.get("rows", []):
        modality_ids = [modality["id"] for modality in TECHNOLOGY_MODALITIES if int(row.get(modality["id"], 0)) == 1]
        if not modality_ids:
            continue
        biobank_ids = [part for part in str(row.get("matched_biobank_ids", "")).split(";") if part]
        rows.append(
            {
                "survey_row": int(row.get("survey_row", 0)),
                "institution_name": str(row.get("institution_name", "")),
                "biobank_ids": biobank_ids,
                "modality_ids": modality_ids,
                "modality_count": len(modality_ids),
            }
        )
    rows.sort(key=lambda item: (-item["modality_count"], item["institution_name"].casefold(), item["survey_row"]))
    return rows



def render_tex(report: dict[str, Any]) -> str:
    """Render the Directory consistency report as self-contained LaTeX.

    Args:
        report: Completed SO2 findings report.

    Returns:
        Complete report TeX source."""
    summary = report.get("summary", {})
    findings = report.get("findings", [])
    grouped = defaultdict(list)
    for finding in findings:
        grouped[finding["status"]].append(finding)
    biobank_summary = build_biobank_summary(report)
    objective_summary = build_objective_summary(report)
    technology_payload = report.get("technology_modalities") if isinstance(report.get("technology_modalities"), dict) else None
    appendix_entries = build_appendix_entries(report)
    lines = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage{fontspec}",
        r"\usepackage[a4paper,margin=2.3cm]{geometry}",
        r"\usepackage{array}",
        r"\usepackage{longtable}",
        r"\usepackage{booktabs}",
        r"\usepackage[table]{xcolor}",
        r"\usepackage{hyperref}",
        r"\usepackage{xurl}",
        r"\setmainfont{DejaVu Serif}",
        r"\urlstyle{same}",
        r"\definecolor{soGreen}{HTML}{1F6F3F}",
        r"\definecolor{soRed}{HTML}{9E2A2B}",
        r"\definecolor{soOrange}{HTML}{B26A00}",
        r"\definecolor{soBlue}{HTML}{1D4E89}",
        r"\newcolumntype{L}[1]{>{\raggedright\arraybackslash}p{#1}}",
        r"\setcounter{tocdepth}{2}",
        r"\title{BBMRI-ERIC SO2 Survey vs Directory Report}",
        r"\date{" + escape_latex(report["report_metadata"]["generated_at"]) + "}",
        r"\begin{document}",
        r"\maketitle",
        r"\tableofcontents",
        r"\clearpage",
        r"\section{Summary}",
        r"\begin{itemize}",
        rf"\item Survey rows analyzed: {summary.get('survey_rows', 0)}",
        rf"\item Resolved rows: {summary.get('resolved_rows', 0)}",
        rf"\item Missing-from-Directory rows: {summary.get('missing_rows', 0)}",
        rf"\item Ambiguous rows: {summary.get('ambiguous_rows', 0)}",
        rf"\item Findings with proposed updates: {summary.get('proposed_update_findings', 0)}",
        r"\end{itemize}",
    ]
    if technology_payload is not None:
        technology_summary = technology_payload.get("summary", {})
        lines.append(r"\subsection{Technology Modalities}")
        lines.append(
            escape_latex_with_inline_breaks(
                "The technology UpSet graph defaults to the direct technology field for NGS, proteomics, and metabolomics. Genotyping/panels are inferred from positive free-text details under the Other checkbox, while Other itself is counted only for the remaining positive free-text details; radiology and pathology/WSI come from their dedicated survey questions."
            )
        )
        lines.append(r"\begin{itemize}")
        lines.append(r"\item " + escape_latex(f"Rows included in technology graph: {technology_summary.get('rows_considered', 0)}"))
        lines.append(r"\item " + escape_latex(f"Rows with at least one modality: {technology_summary.get('rows_with_any_modality', 0)}"))
        lines.append(r"\item " + escape_latex("Combined modality counts: " + summarize_technology_counts(technology_summary.get("modality_counts", {}))))
        lines.append(r"\item " + escape_latex("Direct technology-field counts: " + summarize_technology_counts(technology_summary.get("field_only_counts", {}))))
        question_yes_counts = technology_summary.get("question_yes_counts", {})
        lines.append(
            r"\item "
            + escape_latex(
                "Dedicated question yes-counts: "
                + ", ".join(
                    [
                        f"Radiology={int(question_yes_counts.get('radiology', 0))}",
                        f"Pathology/WSI={int(question_yes_counts.get('pathology', 0))}",
                    ]
                )
            )
        )
        inconsistency_counts = technology_summary.get("inconsistency_counts", {})
        lines.append(
            r"\item "
            + escape_latex(
                "Field/question mismatches: "
                + ", ".join(
                    [
                        f"Radiology={int(inconsistency_counts.get('radiology', 0))}",
                        f"Pathology/WSI={int(inconsistency_counts.get('pathology', 0))}",
                    ]
                )
            )
        )
        lines.append(r"\item " + escape_latex(f"Rows selecting 'I don't know' in the technology field: {technology_summary.get('rows_with_unknown_selected', 0)}"))
        lines.append(r"\end{itemize}")
        inconsistencies = technology_summary.get("inconsistencies", [])
        if inconsistencies:
            lines.append(r"\subsubsection*{Technology Source Inconsistencies}")
            lines.append(
                escape_latex_with_inline_breaks(
                    "These rows disagree between the direct technology multichoice field and the dedicated radiology or WSI/pathology question. The UpSet graph follows the dedicated question for radiology/pathology, but the disagreement is listed here for review."
                )
            )
            lines.append(r"\begin{longtable}{L{0.9cm}L{3.7cm}L{1.8cm}L{4.4cm}L{4.7cm}}")
            lines.append(r"\toprule Row & Institution & Modality & Technology field & Dedicated question \\ \midrule")
            for item in inconsistencies:
                lines.append(
                    f"{escape_latex(item['survey_row'])} & "
                    f"{escape_latex_with_inline_breaks(item.get('institution_name', ''))} & "
                    f"{escape_latex(TECHNOLOGY_MODALITY_LABELS.get(item.get('modality', ''), str(item.get('modality', ''))))} & "
                    f"{escape_latex_with_inline_breaks(item.get('field_value', ''))} & "
                    f"{escape_latex_with_inline_breaks(item.get('question_answer', ''))} "
                    + "\\\\"
                )
            lines.append(r"\end{longtable}")
    if biobank_summary:
        lines.append(r"\section{Biobank-Oriented Summary}")
        lines.append(
            "This section regroups resolved survey responses by mapped Directory biobank. "
            "If the same biobank submitted multiple survey answers, each answer is summarized separately."
        )
        for biobank_id, survey_answers in biobank_summary.items():
            row_count = len(survey_answers)
            lines.append(
                r"\subsection{"
                + escape_latex_breakable_entity(biobank_id)
                + escape_latex(f" ({row_count} survey answer{'s' if row_count != 1 else ''})")
                + "}"
            )
            for answer in survey_answers:
                lines.append(
                    r"\subsubsection*{"
                    + escape_latex_with_inline_breaks(
                        f"Survey row {answer['survey_row']}: {answer['institution_name'] or '<unnamed respondent>'}"
                    )
                    + "}"
                )
                lines.append(
                    escape_latex_with_inline_breaks(
                        f"Resolution: {answer['resolution_status']} ({answer['resolution_reliability']}). {answer['resolution_explanation']}"
                    )
                    + r"\\"
                )
                if answer["matched_collection_ids"]:
                    collection_scope_display = answer.get(
                        "collection_scope_display",
                        ", ".join(answer["matched_collection_ids"]),
                    )
                    lines.append(
                        escape_latex_with_inline_breaks(
                            "Mapped collections: " + collection_scope_display
                        )
                        + r"\\"
                    )
                lines.append(r"\begin{itemize}")
                if answer["findings"]:
                    for finding in answer["findings"]:
                        entity_label = f"{finding['entity_type']} {finding['entity_id']}"
                        update_suffix = " [proposed update]" if finding.get("proposed_update") else ""
                        lines.append(
                            r"\item "
                            + colored_status_text(str(finding["status"]))
                            + escape_latex(": ")
                            + finding_link(str(finding["mapping_id"]))
                            + escape_latex(" -> ")
                            + render_entity_label_latex(entity_label)
                            + escape_latex(". ")
                            + escape_report_value(
                                f"{format_finding_result(finding, concise_consistent=True)}{update_suffix}"
                            )
                        )
                else:
                    lines.append(r"\item No findings were recorded for this survey row.")
                lines.append(r"\end{itemize}")
    if objective_summary:
        lines.append(r"\section{Strategic-Objective Summary}")
        lines.append(
            "This section aggregates findings by BBMRI SO2 strategic objective and then regroups the same findings by biobank within each objective."
        )
        for objective_id in sorted(objective_summary):
            objective = objective_summary[objective_id]
            objective_findings = objective["findings"]
            status_counts = defaultdict(int)
            survey_rows = set()
            for finding in objective_findings:
                status_counts[str(finding.get("status", ""))] += 1
                survey_rows.add(int(finding.get("survey_row", -1)))
            title = objective.get("title", objective_id)
            lines.append(r"\subsection{" + escape_latex(f"{objective_id} - {title}") + "}")
            if objective.get("description"):
                lines.append(escape_latex(objective["description"]))
            lines.append(r"\begin{itemize}")
            lines.append(r"\item " + escape_latex(f"Findings: {len(objective_findings)}"))
            lines.append(r"\item " + escape_latex(f"Survey responses represented: {len(survey_rows)}"))
            lines.append(r"\item " + escape_latex(f"Biobanks represented: {len(objective['biobanks'])}"))
            status_summary = ", ".join(f"{status}={count}" for status, count in sorted(status_counts.items())) or "none"
            lines.append(r"\item " + escape_latex(f"Statuses: {status_summary}"))
            lines.append(r"\end{itemize}")
            if objective_id == "SO2.1" and technology_payload is not None:
                technology_rows = build_technology_matrix_rows(technology_payload)
                if technology_rows:
                    lines.append(r"\subsubsection*{Technology Modality Matrix}")
                    lines.append(
                        escape_latex_with_inline_breaks(
                            "Rows are survey respondents with at least one advertised technology modality, sorted by the number of modalities so multi-modality respondents appear first."
                        )
                    )
                    lines.append(r"{\scriptsize")
                    lines.append(r"\begin{longtable}{L{0.8cm}L{4.7cm}L{3.2cm}L{0.7cm}L{0.7cm}L{0.7cm}L{0.7cm}L{0.7cm}L{0.7cm}L{0.7cm}L{0.8cm}}")
                    lines.append(r"\toprule Row & Respondent & Biobank IDs & NGS & G/P & Rad & Path & Prot & Met & Other & N \\ \midrule")
                    for item in technology_rows:
                        biobank_cell = "; ".join(item["biobank_ids"]) if item["biobank_ids"] else "---"
                        marks = {modality_id: ("Y" if modality_id in item["modality_ids"] else "") for modality_id in TECHNOLOGY_MODALITY_LABELS}
                        lines.append(
                            f"{escape_latex(item['survey_row'])} & "
                            f"{escape_latex_with_inline_breaks(item['institution_name'] or '<unnamed respondent>')} & "
                            f"{escape_latex_with_inline_breaks(biobank_cell)} & "
                            f"{escape_latex(marks.get('sequencing', ''))} & "
                            f"{escape_latex(marks.get('genotyping_panels', ''))} & "
                            f"{escape_latex(marks.get('radiology', ''))} & "
                            f"{escape_latex(marks.get('pathology', ''))} & "
                            f"{escape_latex(marks.get('proteomics', ''))} & "
                            f"{escape_latex(marks.get('metabolomics', ''))} & "
                            f"{escape_latex(marks.get('other_technology', ''))} & "
                            f"{escape_latex(item['modality_count'])} \\\\"
                        )
                    lines.append(r"\bottomrule")
                    lines.append(r"\end{longtable}")
                    lines.append(r"}")
            if objective_findings:
                lines.append(r"\begin{longtable}{L{1.5cm}L{3.2cm}L{3.2cm}L{6.5cm}}")
                lines.append(r"\toprule Row & Mapping & Entity & Explanation \\ \midrule")
                for finding in sorted(
                    objective_findings,
                    key=lambda item: (int(item.get("survey_row", 0)), str(item.get("mapping_id", "")), str(item.get("entity_id", ""))),
                ):
                    entity_label = display_entity_label(finding)
                    lines.append(
                        f"{escape_latex(finding['survey_row'])} & "
                        f"{finding_link(str(finding['mapping_id']))} & "
                        f"{render_entity_label_latex(entity_label)} & "
                        f"{escape_report_value(format_finding_result(finding, concise_consistent=True))} \\\\"
                    )
                lines.append(r"\bottomrule")
                lines.append(r"\end{longtable}")
            else:
                lines.append("No findings were mapped to this strategic objective in the current report.")
            lines.append(r"\subsubsection*{Per biobank}")
            if objective["biobanks"]:
                for biobank_id in sorted(objective["biobanks"]):
                    lines.append(r"\paragraph{}" + escape_latex_breakable_entity(biobank_id) + r"\\")
                    lines.append(r"\begin{itemize}")
                    for finding in sorted(
                        objective["biobanks"][biobank_id],
                        key=lambda item: (int(item.get("survey_row", 0)), str(item.get("mapping_id", "")), str(item.get("entity_id", ""))),
                    ):
                        lines.append(
                            r"\item "
                            + escape_latex(
                                f"Row {finding['survey_row']}: "
                            )
                            + colored_status_text(str(finding["status"]))
                            + escape_latex(" / ")
                            + finding_link(str(finding["mapping_id"]))
                            + escape_latex(" / ")
                            + render_entity_label_latex(display_entity_label(finding))
                            + escape_latex(
                                " / "
                            )
                            + escape_report_value(format_finding_result(finding, concise_consistent=True))
                        )
                    lines.append(r"\end{itemize}")
            else:
                lines.append("No biobank-level grouping is available because this objective currently has no mapped findings.")
    statuses_to_render = ordered_statuses(
        list(set(grouped.keys()) | STABLE_STATUS_SECTIONS)
    ) if grouped else []
    if statuses_to_render:
        lines.append(r"\section{Findings by Status}")
    for status in statuses_to_render:
        lines.append(r"\subsection{" + colored_status_text(status) + "}")
        intro = STATUS_SECTION_INTROS.get(str(status))
        if intro:
            lines.append(escape_latex_with_inline_breaks(intro))
        status_findings = grouped.get(status, [])
        if not status_findings:
            lines.append("No findings with this status in the current report.")
            continue
        lines.append(r"\begin{longtable}{L{1.5cm}L{3.2cm}L{3.2cm}L{6.5cm}}")
        lines.append(r"\toprule Row & Mapping & Entity & Explanation \\ \midrule")
        for finding in status_findings:
            entity_label = display_entity_label(finding)
            lines.append(
                f"{escape_latex(finding['survey_row'])} & "
                f"{finding_link(str(finding['mapping_id']))} & "
                f"{render_entity_label_latex(entity_label)} & "
                f"{escape_report_value(format_finding_result(finding, concise_consistent=True))} \\\\"
            )
        lines.append(r"\bottomrule")
        lines.append(r"\end{longtable}")
    if appendix_entries:
        lines.append(r"\appendix")
        lines.append(r"\section{Finding-Type Reference}")
        lines.append(
            "Each finding type is documented here once. Links in the main report point to these appendix entries."
        )
        for mapping_id, entry in appendix_entries.items():
            label = latex_label(f"appendix-{mapping_id}")
            lines.append(r"\subsection{" + escape_latex(mapping_id) + r"\label{" + label + "}}")
            if entry["why_relevant"]:
                lines.append(r"\textbf{Purpose:} " + escape_latex(entry["why_relevant"]) + r"\\")
            if entry["relation_type"]:
                lines.append(r"\textbf{Relation type:} " + escape_latex(entry["relation_type"]) + r"\\")
            if entry["reliability_levels"]:
                lines.append(
                    r"\textbf{Reliability seen in report:} "
                    + escape_latex(", ".join(entry["reliability_levels"]))
                    + r"\\"
                )
            if entry["survey_fields"]:
                lines.append(
                    r"\textbf{Survey field(s):} "
                    + escape_latex_with_inline_breaks("; ".join(entry["survey_fields"]))
                    + r"\\"
                )
            if entry["directory_fields"]:
                lines.append(
                    r"\textbf{Directory field(s):} "
                    + escape_latex_with_inline_breaks("; ".join(entry["directory_fields"]))
                    + r"\\"
                )
            if entry["comparison_description"]:
                lines.append(
                    r"\textbf{Comparison method:} "
                    + escape_latex_with_inline_breaks(entry["comparison_description"])
                    + r"\\"
                )
            if entry["strategic_objectives"]:
                lines.append(
                    r"\textbf{Strategic objective(s):} "
                    + escape_latex(", ".join(entry["strategic_objectives"]))
                    + r"\\"
                )
    lines.append(r"\end{document}")
    return "\n".join(lines) + "\n"


def render_pdf(tex_content: str, tex_path: str | Path, pdf_path: str | Path | None) -> None:
    """Compile rendered report TeX and publish the requested PDF.

    Args:
        tex_content: Rendered TeX content to compile.
        tex_path: Target TeX source path.
        pdf_path: Optional target PDF path.

    Returns:
        ``None`` after publishing requested TeX/PDF outputs."""
    tex_output_path = Path(tex_path)
    tex_output_path.write_text(tex_content, encoding="utf-8")
    if pdf_path is None:
        return
    latexmk = shutil.which("latexmk")
    xelatex = shutil.which("xelatex")
    if latexmk is None and xelatex is None:
        raise InputError("Neither latexmk nor XeLaTeX is installed or on PATH; cannot render PDF.")
    pdf_output_path = Path(pdf_path)
    with tempfile.TemporaryDirectory(prefix="survey-so2-tex-") as build_dir:
        build_dir_path = Path(build_dir)
        build_tex_path = build_dir_path / "report.tex"
        build_tex_path.write_text(tex_content, encoding="utf-8")
        if latexmk is not None:
            subprocess.run(
                [latexmk, "-norc", "-pdfxe", "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", build_tex_path.name],
                cwd=build_dir,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
        else:
            for _ in range(2):
                subprocess.run(
                    [xelatex, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", build_tex_path.name],
                    cwd=build_dir,
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
        built_pdf_path = build_dir_path / (build_tex_path.stem + ".pdf")
        if not built_pdf_path.exists():
            raise InputError("XeLaTeX finished without producing the expected PDF.")
        pdf_output_path.write_bytes(built_pdf_path.read_bytes())


def confidence_at_least(confidence: str, minimum: str) -> bool:
    """Compare two named update confidence levels.

    Args:
        confidence: Candidate update confidence.
        minimum: Required minimum confidence.

    Returns:
        Whether the candidate confidence meets the configured minimum."""
    order = {"uncertain": 0, "almost_certain": 1, "certain": 2}
    return order[confidence] >= order[minimum]


def export_update_plan_from_report(report: dict[str, Any], output_json: str | Path, min_confidence: str) -> dict[str, Any]:
    """Export eligible report proposals as an updater plan.

    Args:
        report: Completed SO2 findings report.
        output_json: Output JSON path.
        min_confidence: Minimum confidence name.

    Returns:
        Serialized update-plan payload written to the requested path."""
    updates = []
    for finding in report.get("findings", []):
        if not finding.get("export_update_plan"):
            continue
        proposal = finding.get("proposed_update")
        if not proposal:
            continue
        if not confidence_at_least(proposal["confidence"], min_confidence):
            continue
        updates.append(proposal)
    payload = {
        "format_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": {
            "tool": "survey-so2-directory.py",
            "source": "SO2 survey",
            "report_generated_at": report.get("report_metadata", {}).get("generated_at", ""),
        },
        "updates": updates,
    }
    payload["file_checksum"] = compute_checksum({key: value for key, value in payload.items() if key != "file_checksum"})
    write_json(output_json, payload)
    return payload



def _require_distinct_descriptive_outputs(input_paths: list[str | Path], output_paths: list[str | Path | None]) -> None:
    """Reject descriptive outputs that alias inputs or one another.

    Args:
        input_paths: Protected input paths for render output validation.
        output_paths: Optional output targets to validate.

    Returns:
        ``None`` after validating output-path distinctness."""
    resolved_inputs = {Path(path).resolve() for path in input_paths}
    resolved_outputs = [Path(path).resolve() for path in output_paths if path is not None]
    if any(path in resolved_inputs for path in resolved_outputs):
        raise InputError("Descriptive output path must not overwrite input XLSX or JSON files.")
    if len(set(resolved_outputs)) != len(resolved_outputs):
        raise InputError("Descriptive output paths must not alias each other.")


def _require_new_descriptive_file_outputs(
    output_paths: list[str | Path | None], overwrite: bool = False,
) -> None:
    """Validate safety of descriptive file output targets.

    Args:
        output_paths: Optional output targets to validate.
        overwrite: Whether explicit replacement of existing outputs is allowed.

    Returns:
        ``None`` after targets satisfy new-file or explicit-overwrite rules."""
    for output_path in output_paths:
        if output_path is None:
            continue
        target = Path(output_path)
        if target.is_symlink() or (target.exists() and not overwrite):
            raise InputError(f"Descriptive output must be a new file: {target}")
        if not target.parent.is_dir():
            raise InputError(
                f"Descriptive output parent directory does not exist: {target.parent}"
            )


def _require_new_or_empty_chart_dir(chart_dir: str | Path | None, overwrite: bool = False) -> None:
    """Validate safety of a standalone-chart output directory.

    Args:
        chart_dir: Optional target directory for standalone chart PDFs.
        overwrite: Whether explicit replacement of existing outputs is allowed.

    Returns:
        ``None`` after the directory satisfies publication rules."""
    if chart_dir is None:
        return
    target = Path(chart_dir)
    if target.is_symlink():
        raise InputError(f"Chart directory must not be a symbolic link: {target}")
    if target.exists() and (not target.is_dir() or (not overwrite and any(target.iterdir()))):
        raise InputError(f"Chart directory must be new or empty: {target}")


def _load_descriptive_report_module() -> Any:
    """Import the optional descriptive-report implementation lazily.

    Returns:
        Loaded descriptive-report module."""
    import so2_descriptive_report
    return so2_descriptive_report


def _parse_piechart_ratio(value: str) -> float:
    """Parse a positive width-to-height pie-chart ratio.

    Args:
        value: Ratio text in ``WIDTH:HEIGHT`` form.

    Returns:
        Positive width divided by height.

    Raises:
        InputError: If the ratio is malformed or non-positive.
    """
    try:
        width, height = (float(part) for part in value.split(":", 1))
    except (ValueError, AttributeError) as exc:
        raise InputError("--max-piechart-ratio must use WIDTH:HEIGHT, for example 4:3") from exc
    if width <= 0 or height <= 0:
        raise InputError("--max-piechart-ratio values must be positive")
    return width / height


def _load_association_heatmap_registry(descriptive: Any, path: str | Path) -> tuple[Any, str]:
    """Load one non-symlinked association registry and retain its raw-byte digest.

    Args:
        descriptive: Loaded descriptive-report module providing registry validation.
        path: Registry JSON path supplied to ``describe``.

    Returns:
        Validated registry definitions and the SHA-256 of the exact file bytes.

    Raises:
        InputError: If the registry is absent, unsafe, unreadable, or invalid.
    """
    registry_path = Path(path)
    if registry_path.is_symlink():
        raise InputError(f"Association heatmap registry must not be a symbolic link: {registry_path}")
    try:
        registry_bytes = registry_path.read_bytes()
    except OSError as exc:
        raise InputError(f"Could not read association registry {registry_path}: {exc}") from exc
    try:
        definitions = descriptive.load_association_heatmap_registry(registry_path)
    except descriptive.InputError as exc:
        raise InputError(str(exc)) from exc
    return definitions, sha256(registry_bytes).hexdigest()


def _render_descriptive_payload(
    payload: dict[str, Any],
    args: argparse.Namespace,
    input_paths: list[str | Path],
    additional_json_output: Path | None = None,
) -> None:
    """Render a validated descriptive payload through the shared output pipeline.

    Args:
        payload: JSON-serializable report or analysis payload.
        args: Parsed command-line options for the active subcommand.
        input_paths: Protected input paths for render output validation.
        additional_json_output: Optional JSON target to serialize only after
            rendering has added chart paths, then publish atomically with the
            TeX, PDF, and chart outputs.

    Returns:
        ``None`` after requested report artifacts are rendered."""
    if not (args.output_tex or args.output_pdf or args.output_chart_dir):
        raise InputError("render-descriptive-report requires at least one of --output-tex, --output-pdf, or --output-chart-dir.")
    tex_path = args.output_tex or str(Path(args.input_json).with_suffix(".tex"))
    if getattr(args, "map_assets_dir", None):
        from survey_map_report import validate_report_map_paths
        try:
            validate_report_map_paths(args.map_assets_dir,
                [tex_path, args.output_pdf, args.output_chart_dir, additional_json_output], tex_path)
        except ValueError as exc:
            raise InputError(str(exc)) from exc
    _require_distinct_descriptive_outputs(input_paths, [tex_path, args.output_pdf, args.output_chart_dir])
    _require_new_or_empty_chart_dir(args.output_chart_dir, getattr(args, "overwrite", False))
    _require_new_descriptive_file_outputs([tex_path, args.output_pdf], getattr(args, "overwrite", False))
    descriptive = _load_descriptive_report_module()
    map_assets = None
    map_directory = getattr(args, "map_assets_dir", None)
    if map_directory:
        try:
            from survey_map_report import load_report_map_assets
            map_assets = load_report_map_assets(payload, map_directory, "so2")
        except (ValueError, OSError) as exc:
            raise InputError(str(exc)) from exc
    upset_assets = None
    upset_assets_dir = getattr(args, "upset_assets_dir", None)
    if upset_assets_dir is not None:
        try:
            from so2_descriptive_upsets import validate_upset_asset_bundle
            upset_assets = validate_upset_asset_bundle(payload, DEFAULT_UPSET_REGISTRY, upset_assets_dir)
        except Exception as exc:
            raise InputError(str(exc)) from exc
    try:
        render_kwargs = {
            "report_path": tex_path,
            "include_contribution_tables": getattr(args, "long_report", False),
            "include_parent_context": getattr(args, "include_parent_context", False),
            "include_exploratory_association_heatmaps": getattr(
                args, "include_exploratory_association_heatmaps", False,
            ),
            "max_piechart_ratio": _parse_piechart_ratio(getattr(args, "max_piechart_ratio", "4:3")),
        }
        if upset_assets is not None:
            render_kwargs["upset_assets"] = upset_assets
        if map_assets is not None:
            render_kwargs["map_assets"] = map_assets
        rendered = descriptive.render_descriptive_tex(payload, args.output_chart_dir, **render_kwargs)
        additional_text_outputs = None
        if additional_json_output is not None:
            try:
                additional_text_outputs = {
                    additional_json_output: json.dumps(payload, indent=2, ensure_ascii=True) + "\n",
                }
            except (TypeError, ValueError) as exc:
                raise InputError(f"Could not serialize descriptive JSON: {exc}") from exc
        descriptive.render_descriptive_pdf(
            rendered, tex_path, args.output_pdf, args.output_chart_dir,
            overwrite=getattr(args, "overwrite", False),
            additional_text_outputs=additional_text_outputs,
        )
    except descriptive.InputError as exc:
        raise InputError(str(exc)) from exc


def run_export_eus_form_json(args: argparse.Namespace) -> int:
    """Generate the reviewable runtime form manifest from an EUSurvey archive.

    Args:
        args: Parsed maintenance-command options containing EUS input and JSON output paths.

    Returns:
        The successful process status.

    Raises:
        InputError: If decoding or writing the EUS-derived manifest fails.
    """
    try:
        from so2_eusurvey import FormInputError, load_active_form, write_form_manifest
        form = load_active_form(args.form_eus)
        write_form_manifest(form, args.output_json)
    except (FormInputError, OSError) as exc:
        raise InputError(str(exc)) from exc
    return EXIT_OK


def run_describe(args: argparse.Namespace) -> int:
    """Create a standalone descriptive payload and optionally render it.

    Args:
        args: Parsed describe-command arguments.

    Returns:
        The successful process status.

    Raises:
        InputError: If inputs, output targets, payload construction, rendering,
            publication, or cleanup fails.
    """
    render_requested = bool(args.output_tex or args.output_pdf or args.output_chart_dir)
    from so2_readiness_scores import DEFAULT_MAPPING, DEFAULT_REFERENCE, load_scoring_mapping, score_sources, build_readiness_model, bind_form_fields
    from so2_response_merging import default_response_identity_path
    configured_identities = getattr(args, "response_identities", None)
    identity_path = Path(configured_identities) if configured_identities else default_response_identity_path(Path(__file__).resolve().parent / "survey-mappings")
    derived_tex_path = (
        args.output_tex or str(Path(args.output_json).with_suffix(".tex"))
        if render_requested else None
    )
    if getattr(args, "map_assets_dir", None):
        from survey_map_report import validate_report_map_paths
        try:
            validate_report_map_paths(args.map_assets_dir,
                [args.output_json, derived_tex_path, args.output_pdf, args.output_chart_dir], derived_tex_path)
        except ValueError as exc:
            raise InputError(str(exc)) from exc
    _require_distinct_descriptive_outputs(
        [args.survey_file, args.descriptive_schema, args.form_json, args.association_heatmap_registry, str(identity_path), str(DEFAULT_MAPPING), str(DEFAULT_REFERENCE)],
        [args.output_json, derived_tex_path, args.output_pdf, args.output_chart_dir],
    )
    _require_new_or_empty_chart_dir(args.output_chart_dir, args.overwrite)
    _require_new_descriptive_file_outputs([args.output_json, derived_tex_path, args.output_pdf], args.overwrite)
    descriptive = _load_descriptive_report_module()
    try:
        schema = descriptive.load_descriptive_schema(args.descriptive_schema)
        association_definitions, association_registry_sha256 = _load_association_heatmap_registry(
            descriptive, args.association_heatmap_registry,
        )
        form_structure = descriptive.load_form_manifest_structure(args.form_json)
        workbook = descriptive.read_descriptive_workbook(args.survey_file, schema)
        source_row_column = schema.get("output", {}).get("source_row_column") if isinstance(schema, dict) else None
        questions = descriptive.validate_descriptive_schema(
            schema,
            [column for column in workbook.responses.columns if column != source_row_column],
        )
        readiness_mapping = None
        readiness_sources = None
        scoring_ids = ("q_053_", "q_055_", "q_056_", "q_057_", "q_058_", "q_060_", "q_061_")
        if any(question.question_id.startswith(scoring_ids) for question in questions):
            readiness_mapping = load_scoring_mapping(schema["questions"])
            readiness_form_bindings = bind_form_fields(readiness_mapping, form_structure)
            scoring_columns = {key: next(q.column for q in questions if q.question_id == component["question_id"])
                               for key, component in readiness_mapping["components"].items()}
            original_scoring_records = [
                {"source_row": int(record[source_row_column]),
                 "answers": {key: "" if descriptive._is_blank(record[column]) else str(record[column])
                             for key, column in scoring_columns.items()}}
                for record in workbook.responses.to_dict("records")
            ]
            readiness_sources = score_sources(original_scoring_records, readiness_mapping)
        descriptive.validate_association_definitions(
            association_definitions,
            {question.question_id: question for question in questions},
        )
        selected_association_definitions = tuple(
            definition for definition in association_definitions
            if definition.mode == "default" or args.include_exploratory_association_heatmaps
        )
        from so2_response_merging import merge_descriptive_responses
        try:
            identity_mapping = json.loads(identity_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InputError(f"Cannot load SO2 response identities: {exc}") from exc
        workbook, responses_summary = merge_descriptive_responses(workbook, schema, questions, identity_mapping)
        payload = descriptive.build_descriptive_payload(
            workbook, schema, form_structure,
            association_definitions=selected_association_definitions,
            association_registry_sha256=association_registry_sha256,
        )
        payload["responses_summary"] = responses_summary
        if readiness_mapping is not None:
            payload["form_structure"]["field_bindings"] = {
                component["form_uid"]: form_structure["field_bindings"][component["form_uid"]]
                for component in readiness_mapping["components"].values()
            }
            merged_records = {int(record[source_row_column]): record for record in workbook.responses.to_dict("records")}
            readiness_groups = [
                {"source_rows": group["source_rows"], "biobank_id": group["biobank_id"],
                 "institution": str(merged_records[group["representative_source_row"]][schema["columns"]["institution_column"]]),
                 "country": descriptive._country_code(merged_records[group["representative_source_row"]][schema["columns"]["country_column"]])}
                for group in responses_summary["observation_sources"]
            ]
            payload["readiness_scores"] = build_readiness_model(readiness_sources, readiness_groups, readiness_mapping, workbook.source_sha256, readiness_form_bindings)
        for question in payload["questions"]:
            question["analytical_unit"] = "reviewed_biobank_or_unresolved_submission"
            for category in (*question["categories"], *question["pie_categories"]):
                category["percent_basis_label"] = "included observations" if category["value"] == "Missing" else "answering observations"
        payload["provenance"]["received_response_rows"] = responses_summary["received_submissions"]
        payload["provenance"]["response_identities_path"] = str(identity_path)
        payload["provenance"]["response_identities_sha256"] = sha256(identity_path.read_bytes()).hexdigest()
    except (descriptive.InputError, ValueError) as exc:
        raise InputError(str(exc)) from exc
    if render_requested:
        render_args = argparse.Namespace(
            input_json=args.output_json,
            output_tex=args.output_tex,
            output_pdf=args.output_pdf,
            output_chart_dir=args.output_chart_dir,
            long_report=args.long_report,
            include_parent_context=getattr(args, "include_parent_context", False),
            include_exploratory_association_heatmaps=(
                args.include_exploratory_association_heatmaps
            ),
            max_piechart_ratio=args.max_piechart_ratio,
            upset_assets_dir=getattr(args, "upset_assets_dir", None),
            map_assets_dir=getattr(args, "map_assets_dir", None),
            overwrite=args.overwrite,
        )
        _render_descriptive_payload(
            payload,
            render_args,
            [args.survey_file, args.descriptive_schema, args.form_json, args.association_heatmap_registry, str(identity_path), str(DEFAULT_MAPPING), str(DEFAULT_REFERENCE)],
            Path(args.output_json),
        )
    else:
        if getattr(args, "map_assets_dir", None):
            from survey_map_report import load_report_map_assets
            try:
                load_report_map_assets(payload, args.map_assets_dir, "so2")
            except (ValueError, OSError) as exc:
                raise InputError(str(exc)) from exc
        write_json(args.output_json, payload)
    return EXIT_OK


def run_export_descriptive_upset_r(args: argparse.Namespace) -> int:
    """Write an external optional ComplexUpset bundle from descriptive JSON.

    Args:
        args: Parsed command options containing payload, registry, and output paths.

    Returns:
        Successful process status.

    Raises:
        InputError: If the payload, registry, or output directory is invalid.
    """
    try:
        payload = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise InputError("Descriptive-statistics payload root must be an object.")
        descriptive = _load_descriptive_report_module()
        descriptive._validate_render_payload(payload)
        from so2_descriptive_upsets import InputError as UpSetInputError, write_upset_r_bundle
        write_upset_r_bundle(payload, args.upset_registry, args.output_dir, args.overwrite)
    except (OSError, json.JSONDecodeError, UpSetInputError) as exc:
        raise InputError(str(exc)) from exc
    return EXIT_OK


def run_render_descriptive_report(args: argparse.Namespace) -> int:
    """Render an existing standalone descriptive-statistics payload.

    Args:
        args: Parsed render-descriptive-report arguments.

    Returns:
        The successful process status.

    Raises:
        InputError: If the payload cannot be read or validated, targets are
            unsafe, or rendering fails.
    """
    try:
        payload = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"Could not read descriptive-statistics payload {args.input_json}: {exc}") from exc
    if not isinstance(payload, dict):
        raise InputError(
            "Descriptive-statistics payload root must be an object (JSON object required)."
        )
    if payload.get("payload_type") != "so2_descriptive_statistics":
        raise InputError("Expected a descriptive-statistics payload.")
    _render_descriptive_payload(payload, args, [args.input_json])
    return EXIT_OK

def run_analyze(args: argparse.Namespace) -> int:
    """Run the analyze subcommand and write its findings report.

    Args:
        args: Parsed command-line options for the active subcommand.

    Returns:
        Process exit status for the completed command."""
    report = analyze_survey(args)
    write_json(args.output_json, report)
    if getattr(args, "output_tech_upset_prefix", None):
        write_technology_upset_artifacts(report, args.output_tech_upset_prefix)
    if args.output_tex or args.output_pdf:
        tex_path = args.output_tex or (str(Path(args.output_json).with_suffix(".tex")))
        render_pdf(render_tex(report), tex_path, args.output_pdf)
    return EXIT_OK


def run_render(args: argparse.Namespace) -> int:
    """Run the render-report subcommand from existing findings JSON.

    Args:
        args: Parsed command-line options for the active subcommand.

    Returns:
        Process exit status for the completed command."""
    report = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    if getattr(args, "output_tech_upset_prefix", None):
        write_technology_upset_artifacts(report, args.output_tech_upset_prefix)
    if args.output_tex or args.output_pdf:
        tex_path = args.output_tex or str(Path(args.input_json).with_suffix(".tex"))
        render_pdf(render_tex(report), tex_path, args.output_pdf)
    elif not getattr(args, "output_tech_upset_prefix", None):
        raise InputError("render-report requires at least one of --output-tex, --output-pdf, or --output-tech-upset-prefix.")
    return EXIT_OK


def run_export_update_plan(args: argparse.Namespace) -> int:
    """Run the update-plan export subcommand.

    Args:
        args: Parsed command-line options for the active subcommand.

    Returns:
        Process exit status for the completed command."""
    report = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    export_update_plan_from_report(report, args.output_json, args.min_confidence)
    return EXIT_OK


def run_merge_mucp(args: argparse.Namespace) -> int:
    """Generate combined evidence and statistics for the requested reporting cohort.

    Args:
        args: Parsed peer-command input, matching, Directory and report output options.

    Returns:
        Successful process status after all requested artifacts have been published.

    Raises:
        InputError: If sources, matching, rendering or transactional publication fail.
    """
    try:
        from survey_combined import execute_merge
        from so2_descriptive_report import InputError as DescriptiveInputError
        payload = execute_merge(args, build_directory)
    except (ValueError, OSError, ImportError, DescriptiveInputError) as exc:
        raise InputError(str(exc)) from exc
    print(f"Selected reporting units ({payload['metadata']['cohort']['join']}): {len(payload['biobanks'])}")
    coverage = payload["metadata"].get("mucp_source_coverage", {})
    if coverage:
        print(f"MuCP responses included: {coverage['included_records']} / {coverage['input_records']}")
    print(f"Biobanks represented in both surveys: {payload['matching_summary']['overlapping_biobanks']}")
    for bb in payload["biobanks"]:
        print(f"{bb['country']:2s}  {bb['biobank_id']}  {bb['name']}  SO2={len(bb['so2_source_records'])} MuCP={len(bb['mucp_source_records'])}")
    print(f"Manual review: {len(payload['manual_review_matches'])}; unmatched SO2: {len(payload['unmatched_so2'])}; unmatched MuCP: {len(payload['unmatched_mucp'])}; excluded: {len(payload['excluded_source_records'])}")
    print(f"Accepted biobanks: SO2={payload['matching_summary']['so2_matched_biobanks']}; MuCP={payload['matching_summary']['mucp_matched_biobanks']}")
    print(f"Combined JSON: {args.output_json}")
    for name in ("output_tex", "output_pdf", "output_chart_dir", "output_biobank_pdf_dir", "output_match_review", "output_upset_r_dir"):
        if getattr(args, name, None):
            print(f"{name}: {getattr(args, name)}")
    return EXIT_OK


def main() -> int:
    """Dispatch the selected SO2 command-line subcommand.

    Returns:
        Process exit status, including handled input or interruption errors."""
    parser = build_cli()
    args = parser.parse_args()
    configure_logging(args)
    try:
        if args.command == "analyze":
            return run_analyze(args)
        if args.command == "render-report":
            return run_render(args)
        if args.command == "export-update-plan":
            return run_export_update_plan(args)
        if args.command == "export-eus-form-json":
            return run_export_eus_form_json(args)
        if args.command == "describe":
            return run_describe(args)
        if args.command == "render-descriptive-report":
            return run_render_descriptive_report(args)
        if args.command == "export-descriptive-upset-r":
            return run_export_descriptive_upset_r(args)
        if args.command == "merge-mucp":
            return run_merge_mucp(args)
        if args.command in {"export-so2-map-r", "export-mucp-map-r"}:
            from survey_map_assets import export_map_inputs
            try:
                print(f"Map inputs: {export_map_inputs(args, build_directory)}")
            except (ValueError, OSError) as exc:
                raise InputError(str(exc)) from exc
            return EXIT_OK
        raise InputError(f"Unsupported command {args.command!r}.")
    except InputError as exc:
        logging.error("%s", exc)
        return EXIT_INPUT_ERROR
    except KeyboardInterrupt:
        logging.error("Interrupted by Ctrl+C; no incomplete report is published.")
        return EXIT_RUNTIME_ERROR
    except subprocess.CalledProcessError as exc:
        logging.error("XeLaTeX failed: %s", exc.stdout or exc)
        return EXIT_RUNTIME_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
