---
name: assertive-quality-gate
description: "Enforce a quality gate for this repository: assertive programming, Python API documentation quality, pytest/hypothesis test adequacy, and developer documentation updates. Use this skill before every push, when the user asks to review code, and when the user asks to test code, especially for reusable modules such as directory.py and for plugins in checks/."
---

# Assertive Quality Gate

Apply this workflow as a required gate before push, and as the default process for code review or testing requests.

## Step 1: Identify scope and risk

- Inspect changed files and classify risk.
- Prioritize reusable modules first (`directory.py`, shared helpers), then script-level changes.
- Detect whether `checks/` was changed; if yes, enable the checks-specific validation in Step 6.
- Apply the [shared development contract](../../DEVELOPMENT.md#shared-development-contract). Identify the owning API and existing callers. Check that callers share Directory semantics without putting report-specific policy into `directory.py`.

## Step 2: Enforce assertive programming

- Verify that critical assumptions are defended explicitly.
- Use explicit exceptions for runtime requirements; reserve `assert` for internal diagnostics that are safe to disable. Check:
  - required inputs and configuration values
  - required columns/keys in structured data
  - preconditions before destructive operations
  - impossible states in branching logic
  - meaningful output guarantees and invariants at the boundary that produces them
- Prefer actionable error messages that state what is missing, where, and how to fix.
- Avoid silent fallback for ambiguous or risky behavior.

## Step 3: Enforce Python API documentation

- Ensure public classes, methods, and reusable functions have proper docstrings.
- Apply the repository's [Google-style docstring contract](../../DEVELOPMENT.md#coding-style); compare the stated purpose, each argument and result with the implementation.
- Prioritize reusable modules, especially `directory.py`, for complete and accurate doc coverage.
- Remove stale docstrings that no longer match behavior.

## Step 4: Enforce tests with pytest and hypothesis

- Check the test-first regression or characterization evidence. Identify a behavioral test for each public method or function in touched shared modules, and report any existing gaps rather than treating imports or execution counts as coverage.
- Use `pytest` for unit/integration tests.
- Use `hypothesis` when data-shape variability or parser/transform robustness matters.
- Focus on:
  - happy path
  - boundary conditions
  - invalid inputs and failure paths
  - regression tests for fixed bugs
- For updater/review workflows, add tests that the user-facing review output matches the real effect of the change:
  - append updates must not look like replacements
  - unordered multi-value fields must not produce order-only mismatches
  - equivalent ontology term spellings (for example `DUO_...` vs `DUO:...`) must be treated as no-op duplicates
  - live-value mismatches must be handled per update in interactive review rather than through one abortive global prompt
  - field-specific rationale text must stay attached only to the relevant field/fix
- If full test coverage is not feasible in one change, document the precise gap and risk.

## Step 5: Keep developer documentation current

- Update the relevant Node guide under `docs/` and the maintainer contract in `DEVELOPMENT.md`. A Node user should be able to choose the right tool, run it and interpret the output without reading its source.
- Keep examples executable and aligned with current CLI/API semantics.
- State non-obvious operational constraints explicitly (credentials, safety gates, side effects).
- For platform-sensitive changes, record which target environments were actually tested and where an exception is documented.

## Step 6: Additional gate for `checks/` changes

When files in `checks/` are modified, enforce all of the following:

- Use `make_check_id(...)` with identifiers that are specific, stable, and aligned with actual check purpose.
- Ensure every `DataCheckWarning(...)` message is actionable:
  - identify the offending entity
  - describe the violated rule clearly
  - include enough context to reproduce and fix
- Validate warning severity is appropriate (`ERROR`, `WARNING`, `INFO`) for the impact.
- Ensure messages avoid vague wording and hidden assumptions.

## Step 7: Execute verification commands

For Node membership, observer status, or contact configuration changes, enforce
the Node Membership Synchronization checklist in `DEVELOPMENT.md`. Do not treat
skipped Python/R consistency checks as passing; report missing representative
emails and request them rather than inventing contacts or changing membership.

Run a representative verification set from repo root:

```bash
python3 -m py_compile <changed-python-files>
pytest -q
```

Run targeted checks when relevant:

```bash
pytest -q -k "<module_or_feature>"
```

If `hypothesis` tests are added or changed, run the affected subset explicitly.

If tests cannot run in the environment, report the exact blocker and provide concrete commands for local execution.

## Step 8: Report outcome in strict format

For review/test requests, report in this order:

1. Findings (highest severity first, with file references)
2. Test status (what was run, what passed/failed, what was not run)
3. Residual risks and explicit follow-ups

For pre-push gating, block push when high-severity findings or unaddressed critical test gaps remain.
