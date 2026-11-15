# Participation Map Label Refinement

Approved request: retain the survey counts and layouts, reduce SO2 country/count
labels by 50% (9 to 4.5 pt), reduce MuCP country/count labels by 70% (9 to 2.7 pt),
and bring each MuCP bar pair visibly closer together (0.4 mm clear gap).
Keep titles and legends at their existing sizes. Export additional label-free
percentage maps for both layouts; include those alongside the four labelled
SO2 maps in the PDF (six map pages in total).
Regenerate the existing `*-with-maps.pdf` filenames, then commit and push only
source/tests/documentation on `survey-analysis`. Original reports and private
source records remain untouched.

## Execution Ledger

- Verified: original-size/path-gap regressions observed RED, then passed with
  4.5/2.7 pt labels and painted-edge clearance. Focused asset/report tests passed,
  including explicit label-free audits and four-map report inclusion.
- Verified: shared R geometry/renderer, Python manifests/validation, operator
  guide and specifications. Final targeted validation: 97 tests passed (24
  existing SyntaxWarnings), including actual eight-variant geospatial rendering,
  KOMA page-fit, branch/distribution boundaries and Python documentation contracts.
  Changed Python files compile; `git diff --check` passes.
- Verified: actual eight-variant render (six SO2 exports, two MuCP exports),
  sixteen zero-collision device audits, and visual inspection of all SO2 variants
  and the six embedded map pages. Both complete PDFs regenerated under the
  existing names using frozen source/identity evidence: SO2 165 pages (maps
  10-13), MuCP 480 pages (maps 13-14). Portable companion PDFs match current
  source-map bytes; both reports share identical SO2 and inventory bindings.
- Independent review requested with Sol 6.1-medium found one painted-stroke clearance defect;
  corrected by accounting for the Directory outline half-width. Its exact
  regression was observed RED then GREEN; reviewer confirmed the focused repair.
  The reviewer did not expose runtime model metadata.
- Verified: final quality gate and scoped delta review. Only source, tests and
  documentation belong in the commit; generated reports/bundles remain local.

## Verification

Use `tests/test_survey_map_assets.py`, `tests/test_survey_map_report_integration.py`,
`tests/test_survey_maps_rendering.py` and `tests/r/test_survey_participation.R`
for the changed contracts. Then run all participation-map tests, branch-boundary
tests and Python documentation contracts. Inspect the full task delta and
verify remote synchronization after publishing. No Directory/QC/manual changes.

## Label-Free PDF Inclusion Correction

The initial implementation incorrectly kept label-free variants out of the
report. The clarified requirement includes both in the PDF as well as separate
exports. Regression tests now require six report pages and all six portable
companion PDFs; the former four-map behaviour was observed failing these tests.
The correction removes the renderer's explicit label-free filter without changing
map inputs, counts, R output or MuCP inclusion. Regenerate SO2 under the same
filename, then verify label-free variants on their actual PDF pages.

Verified: 60 targeted tests passed, including report publication/rollback,
asset validation, KOMA page-fit, branch boundaries and Python documentation
contracts. Changed Python compilation and diff checks passed. The regenerated
SO2 PDF has 167 pages with all six maps on pages 10-15. Label-free standard/OEC
maps were visually inspected on pages 12 and 15. All six companion PDFs match
the validated source assets byte-for-byte; source/count bindings are unchanged.
MuCP remains unchanged at 480 pages with its two maps on pages 13-14.

## OEC Membership Scope

Approved correction: OEC maps for both surveys include participation data only
for BBMRI-ERIC members and observers, not UK/France or other non-members. Keep
neutral geographic context, full source/count evidence and standard maps.

- Implemented: freeze the shared registry's membership codes and source hash;
  filter OEC counts before fills, scales, labels, bars and callouts; validate
  displayed/excluded country lists separately for each device and variant.
- Regression tests observed RED for missing membership metadata and unfiltered
  R rendering. Tests also cover observers, standard-map preservation, malformed
  membership and excluded-country audits.
- Verified: 106 targeted tests passed (24 existing SyntaxWarnings), including
  eight real geospatial variants, member/observer filtering on both devices,
  standard-layout preservation, KOMA page fit and Python documentation contracts.
  Changed Python compilation and diff checks pass. Independent read-only review
  requested with Sol 6.1-medium returned no findings.
- Verified: all eight source maps rendered; all sixteen device audits pass.
  OEC overlays contain 26 eligible countries and exclude nine others; standard
  maps retain all 35. Four OEC images were visually inspected, including the
  label-free variant. Full source counts and inventory bindings remain intact.
- Verified: both complete PDFs regenerated under the existing filenames: SO2
  167 pages (maps 10-15, OEC 13-15), MuCP 480 pages (maps 13-14, OEC 14).
  All four embedded OEC pages were visually inspected and checked for absent
  GB/FR labels and explicit membership captions. All portable companion PDFs
  match current source-map bytes, and both reports retain identical full SO2
  participation and inventory bindings. Source changes remain uncommitted.
