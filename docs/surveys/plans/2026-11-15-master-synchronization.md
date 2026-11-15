# Shared Upstream Synchronization

Requirement: `survey-analysis` follows current `master` for shared Directory,
QC, exporters and libraries; SO2/MuCP separation is the sole branch purpose.
The ongoing policy belongs in survey-specific instructions and specifications.

## Ledger

- Baseline: survey branch `09196d4`; fetched upstream `d667a03` (17 missing
  commits). Incoming changes include Directory metadata/version/vocabulary APIs,
  QC vocabulary migration checks, geocoding, dependency security and map fixes.
- Preserved reviewed OEC work separately as `78296c9`; its 106-test validation
  and generated PDF evidence are recorded in the participation-map ledger.
- Integrated `origin/master` without conflicts, stopped before merge commit.
  Shared Directory/QC files match upstream exactly. No changes to `master`,
  private survey inputs or generated reports.
- Implemented: beginning/end-of-development upstream refresh policy, explicit
  merge workflow, core/survey validation, safe local preservation and no reverse
  whole-branch merge. No background automation or network calls in survey CLIs.
- Integration review found a survey-specific regional-inset mismatch: upstream
  Azores/Madeira masks removed mainland Portugal. Synthetic sf regression observed
  RED; adapt only the survey helper to upstream regional-mask removal, retaining
  mainland geometry and its single country-total anchor. Shared files stay equal
  to `origin/master`. Real R/sf regression is GREEN; independent review confirmed
  the repair. Final affected survey/map/contract run: 106 passed, 24 warnings,
  including actual eight-variant geospatial rendering. Python compilation and
  both whitespace checks pass.
- Full merged-tree suite: 1,575 passed, 45 skipped, five failures. Each of these
  also fails in a clean detached checkout of upstream `d667a03`:

  `tests/test_cli_help.py::test_cli_help_runs[exporter-bbmri-cohorts.py]`

  `tests/test_cli_help.py::test_each_exporter_has_a_documentation_section`

  `tests/test_rmaps_membership.py::test_python_node_registry_matches_r_map_countries`

  `tests/test_rmaps_membership.py::test_rare_disease_circle_sizes_are_independent_of_color`

  `tests/test_rmaps_membership.py::test_nolabelcountry_omits_country_text_and_preserves_points`

  Causes are the legacy exporter Yapsy import under Python 3.14, an outdated
  exporter-table assertion, and three proot tests lacking checkout cwd. With a
  temporary cwd-preserving R launcher, the actual Python/R membership test passes
  without changing shared tests or permanent configuration. Installed certifi
  2026.10.23 satisfies the incoming security floor. The temporary baseline
  worktree was removed; upstream failures remain explicit rather than patched
  into a branch-specific core fork.
- Final fetch still reports `d667a03`. Shared production files match that
  upstream tree; only the survey adapter, regression and branch documentation
  differ. The final Git transaction records the merge and checks its ancestry.
  `master` remains unchanged; no push requested.
