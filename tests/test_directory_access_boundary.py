"""Keep low-level Directory client imports out of exporters and QC plugins."""

import ast
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
CLIENT_MODULES = {"molgenis", "molgenis_emx2", "molgenis_emx2_pyclient", "directory_session_compat"}


def _client_imports(source, filename="<example>"):
    """Find explicit imports of Directory clients, including imports inside functions.

    Args:
        source: Python source text to inspect without importing or executing it.
        filename: Display path for parser diagnostics, or a label for an inline example.

    Returns:
        Line numbers and module names for imports bypassing the shared read API.
    """
    violations = []
    for node in ast.walk(ast.parse(source, filename=filename)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names = [node.module]
        else:
            continue
        violations.extend((node.lineno, name) for name in names
                          if name.split(".")[0] in CLIENT_MODULES)
    return violations


@pytest.mark.parametrize(("source", "expected"), [
    ("from directory import Directory", []),
    ("import os, molgenis_emx2_pyclient as client", [(1, "molgenis_emx2_pyclient")]),
    ("def load():\n    from molgenis_emx2.directory_client import Client",
     [(2, "molgenis_emx2.directory_client")]),
    ("from directory_session_compat import DirectorySession", [(1, "directory_session_compat")]),
])
def test_import_detection(source, expected):
    """Distinguish shared reads from direct client imports regardless of spelling.

    Args:
        source: Small import example, optionally nested or aliased.
        expected: Offending lines and module names, or an empty list for a shared read.

    Returns:
        None. Asserts that only the expected imports are reported.
    """
    assert _client_imports(source) == expected


def test_exporters_and_checks_use_shared_directory_access():
    """Detect new direct client imports without running a CLI or contacting the Directory.

    Returns:
        None. On failure, lists the file and line of each import to move.
    """
    violations = []
    for path in sorted([*ROOT.glob("exporter-*.py"), *(ROOT / "checks").rglob("*.py")]):
        for line, name in _client_imports(path.read_text(encoding="utf-8"), str(path)):
            violations.append(f"{path.relative_to(ROOT)}:{line}: {name}")
    assert not violations, "Use the shared directory.py read API:\n" + "\n".join(violations)
