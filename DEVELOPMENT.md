# Development Notes

This document is the canonical maintainer reference for architecture, detailed
functionality specifications, invariants, code organization, and testing. It
also serves as the project's functionality-specification mechanism until a
dedicated specification system replaces it.

## Security Boundaries

QC must discover executable plugins relative to its installed checkout. Keep
authentication secrets out of logs, including optional-table cache backfills.
URL probes must pin a vetted public IP while preserving hostname validation,
revalidate each redirect, and bound total wall time including DNS. Remote
email checks default to DNS MX lookup. Only `--check-email-smtp` may proceed
from a usable MX record to a greeting on TCP port 25. Check both IPv4 and IPv6
answers for each MX before connecting to a pinned public address; never send
SMTP commands or mailbox details. Try MX hosts in preference order within a
15-second SMTP-stage budget. Cache DNS separately from SMTP so a DNS-only
result cannot satisfy the stronger check. Missing or null MX is a warning;
failure to confirm a greeting is informational, not evidence against the
mailbox. Disabling remote email checks overrides the SMTP option.
Treat exported spreadsheet strings as data, including array-formula syntax;
only exporter-designated HTTP(S) columns may produce active links.

## Vocabulary Guidance And Implementation Comparison

The detailed contract is in
`docs/specifications/2026-11-05-vocabulary-migration-and-miabis-conformance-design.md`.
`vocabulary-guidance.json` contains immutable evidence, production observations,
separate software/model/ontology expectations, migration advice, MIABIS bindings,
structural changes and stable Manual references. Validate it using the versioned
JSON schema and `vocabulary_guidance.py`. It is neither a vocabulary mirror nor a
runtime log. Reviewed advice is not automatically official semantic equivalence.
Expected software release/commit and model/ontology source commits identify the
development baselines for the QC rules and Manual guidance. Production observations
are separate evidence, not their authority. Optional software `revision` values
must be full immutable Git SHAs; legacy guidance may omit them explicitly.
Changing a production observation must not silently retarget the development
baseline. Manual edition history records reference commits where recoverable,
leaving missing historical software/model baselines unrecorded rather than
inferring them from publication or deployment dates.

`directory.get_directory_metadata_snapshot(...)` must not construct Directory or
read entity records. The allowlist covers schema/manifest metadata and selected
references. Caches preserve target/schema identity, retrieval time and channel;
offline means zero requests. Authentication precedes private schema selection.
Manifest reads are independent of schema compatibility. Partial refreshes retain
prior usable references and their original times; software observations have
their own timestamp and must not imply that cached model/terms were read live.
Omitted read-only properties remain unknown. Fingerprints compare business
structure without target-specific runtime IDs or display headings.

`VOC:DeprecatedValue` is an ERROR, read-only for collections and services, with no
update proposals. Explicit declarations establish deprecation, not an absent name
or historical mention. Relevant meaning fingerprints gate advice. Unsupported
paths produce reduced-coverage diagnostics without disabling unrelated checks.
SERVICE reporting/suppressions do not add service mutation support to the updater.

Print version context once in text, never as repeated entity/XLSX findings.
Combine differences into WARNING if any known component is older, otherwise INFO
for newer-only differences; equal versions need no mismatch message. Unknown
ordering remains unverified. Master release creation, server installation and
model/ontology migration are separate events. Expected baselines are not minimum
capability requirements; mismatch alone does not abort QC.

The separate metadata-only conformance command compares complete supported lists,
including unresolved concepts and extensions. No fuzzy string match proves equal
meaning, and no ordinary QC plugin audits MIABIS implementation conformance.
Implementation differences belong in reviewed Manual guidance. Additional data
rules and network-policy changes need separate approval.
Linked component attribute lists/cardinalities and scope overviews must actually
be assessed, not merely downloaded. Preserve reference-source conflicts separately
from implementation differences. Match observed contents against complete pinned
source history and unchanged intervals, reporting multiple compatible revisions
or explicit no-match differences. A structural model match excludes unassessed
properties and never identifies a deployment commit/date.

The Manual expands advice in `vocabulary-migration-guidance.tex`. Per-entry and
whole-document fingerprint comments allow `scripts/validate_manual_guidance.py`
to flag changed advice/sources or missing labels, not certify prose semantics.
Public links must not imply unpublished sections are available. On Python without
`imp`, a narrow compatible plugin manager preserves file discovery and IPlugin
activation without changing Yapsy installations.

## Directory Version API

`directory.get_directory_versions(...)` and
`directory.compare_directory_versions(expected_software_commit,
expected_model_commit, ...)` provide metadata-only inspection/comparison.
`Directory.getVersions(...)` and `Directory.compareVersions(...)` are thin
conveniences bound to an existing instance's target/schema. Neither constructs
another Directory nor retains credentials. Private refresh authentication is
explicit. Transport stays in `directory.py`; generic source/history computation
lives in `directory_versions.py`, sharing verified source bytes and CSV parsing
with `vocabulary_sources.py`. Existing QC compatibility reporting is unchanged.

The JSON-compatible result separates software, schema, vocabulary contents,
observation times/channels, scope, completeness and diagnostics. It never invents
a model deployment SHA from a content match. Software uses the reported manifest
commit, resolving short IDs against the fixed upstream repository for comparison.
Caller expectations are hexadecimal immutable IDs, not branches. Software ancestry
uses validated GitHub base/head response identity, never dates or SHA ordering.

Model and vocabulary migrations are independent of binary releases. A separate
model source SHA selects the ERIC/staging model CSV and vocabulary CSVs. All
business vocabulary properties participate except runtime fields, display order
and derived inverse references. Normalize references using their declared types
and EMX2 CSV array quoting; scalar JSON-looking strings remain scalar text.
Reject duplicate identities and ambiguous populated CSV fields, while permitting
empty trailing padding. Expected CSV defaults are distinct from unavailable
observed model flags: missing assessed properties produce unknown, not equality.
Unexposed model properties and software-generated ontology definitions are
explicitly unverified. The existing QC fingerprint projection is not broadened
or reinterpreted by this stricter public comparison API.

The default `ontology_tables=None` discovers model-linked and transitively linked
reference tables from DirectoryOntologies metadata. Explicit subsets, including
an empty tuple, cannot establish whole-model equality. Metadata discovery must
never read entity tables, even if malformed reference metadata names one. Existing
explicit three-vocabulary metadata callers retain their cache identity. Complete
discovery caches must include every resolved reference, and incomplete refreshes
(including failure of a newly added reference) must retain prior complete evidence
and its original observation time. Manifest freshness is tracked independently.

Comparison statuses are older/equal/newer/diverged/unknown; opposing known model
directions aggregate as mixed. Unknown components prevent a whole-model direction.
Narrowed scope exposes only `model_overall.scoped_status`. Direct equality means
equal assessed contents, not proof of a deployed migration revision. For unequal
contents, search bounded complete file history, following renames and pagination,
using an independent immutable history tip (default resolves upstream master only
when needed). Multiple matching revisions pointing in different directions,
truncation, missing sources and rate limits remain unknown. Default history cap
is 100 versions per file; the running binary never bounds model history.

Directory metadata and source bytes have separate integrity-checked caches.
`offline=True` means zero HTTP calls, even with refresh requested, and preserves
original observation timestamps. No credentials enter source requests or cache
payloads. The APIs emit no entity findings; callers own presentation/policy.
Operator examples and cache/source limitations belong in `docs/libraries.md`.

## Documentation ownership

Tracked Markdown is shared project documentation, not a personal notebook. Use
neutral descriptions for private reference datasets and repository-relative or
environment-based paths. Omit person-specific labels and session-only notes while
retaining substantive specifications, public attribution and source citations.

- [`README.md`](README.md) is a concise landing page for discovery and first
  steps. It must link outward rather than accumulate per-script manuals.
- `docs/` contains user/operator documentation: installation, commands, inputs,
  outputs, workflow examples, deployment notes, and operational safety.
- `DEVELOPMENT.md` contains canonical behavioral and architectural contracts,
  including rationale needed to maintain them correctly.
- [`AGENTS.md`](AGENTS.md) contains concise, non-negotiable implementation
  guardrails. It should point here instead of duplicating detailed
  specifications.
- Every topic should have one canonical home. Cross-links and short summaries
  are preferable to copied sections that can drift.
- An interface or behavior change is incomplete until the relevant operator
  guide and this specification are both updated. Update `AGENTS.md` when the
  change also affects an enforceable repository-wide rule.
- User documentation explains how to operate current behavior; it is not, by
  itself, the authoritative definition of internal behavior.

Start from [README.md](README.md) for the documentation index and from
[`docs/setup.md`](docs/setup.md) for user-facing installation and common CLI
operation.

## Certificate Bundle Security

Runtime requirements must require `certifi>=2026.10.19` for
GHSA-6q48-6c7w-9gw2. Do not restore a year-limited compatible-release pin that
admits the affected CA bundle or prevents future trust-store security updates.
Deployment remediation also requires upgrading each installed environment or
rebuilding its image; changing the requirements file alone does not replace an
already installed bundle. Keep TLS verification enabled.

## Architecture

### Shared development contract

These are review criteria for every contributor. The checked-in rules apply
equally to work done by hand or with an assistant; no model, plugin or chat
history is required to maintain the code.

1. **Find the owner before writing code.** Look in [the library guide](docs/libraries.md),
   then search for the public API, local implementations and their callers.
   Use an existing API if it expresses the required behavior. If a tool needs
   a missing Directory operation (retrieval, identity, scope, relationships,
   or cache semantics), extend `directory.py`. When extracting an existing
   operation, move equivalent callers to it in the same change and test that
   their observable behavior is preserved. Explain any caller that must differ.
2. **Keep the design simple enough to maintain by hand.** Generic computations
   belong in a focused helper; a rule peculiar to one report stays with that
   report. For example, walking collection ancestors is Directory behavior;
   deciding which ancestor's Negotiator representative to suggest is report
   policy. Add neither a Directory method per report nor an abstraction for
   hypothetical future callers. Prefer one plainly named operation over new
   layers, boolean mode switches, or duplicate implementations.
3. **Make contracts checkable.** Document purpose, each input and the meaning
   of each result as specified under [Coding Style](#coding-style). Validate
   external inputs at their boundary. Check meaningful output guarantees and
   internal invariants where the code establishes them (for example, two
   indexes of the same relationship must agree). Use actionable exceptions
   for conditions that must hold in production: Python can disable `assert`.
   Do not repeatedly rescan an entire snapshot to revalidate trusted data.
4. **Test behavior, not just execution.** For a feature or bug fix, first run
   a focused test and see it fail for the intended reason; implement the
   smallest fix, then refactor with the test passing. For a behavior-preserving
   extraction, first pin the old callers' behavior with passing tests. Every
   public function and method of `directory.py` and the common helpers needs
   an identifiable test that asserts its contract. Parameterized and consumer
   tests count when they actually check the result, failure or side effect.
   Compare the public surface of touched modules against tests; cover empty,
   invalid and out-of-scope inputs where meaningful. Record existing omissions
   explicitly; neither a green suite nor a line-coverage percentage proves
   all public contracts are tested.
5. **Keep common workflows portable.** Target Linux, native Windows Python,
   Cygwin Python on Windows, and macOS. Use portable paths and subprocess
   argument lists; avoid assumptions about shells, drive letters or Unix-only
   utilities. Test platform-sensitive changes in the affected environments
   and distinguish native evidence from mocks or platforms not run. An
   exception needs a concrete dependency (for example, automating desktop
   Outlook on Windows), maintainer justification and an operator note with
   affected features, prerequisites and alternatives if available. Isolate
   the dependency so unrelated commands still work.
6. **Write for the Nodes.** Introduce each tool or public library with the
   task it solves, when to choose it, and one runnable example. Explain inputs,
   outputs, how to interpret the result, and whether it changes Directory data.
   Define specialist terms on first use. Put this in the relevant operator
   guide, linked from the README, rather than asking users to read the source.

### Branch selection

| What is changing? | Where to develop and integrate it |
|---|---|
| A simple general fix or a self-contained, single-purpose tool using existing interfaces | Design, implement and test directly on `master`. A separate branch or pull request is not required by this workflow. |
| A major change, e.g. a breaking shared API, a data migration, or a redesign affecting several tools | Start a topic branch from `master`. Open a pull request against `master` with the contract, affected callers, tests and compatibility notes. Merge through the reviewed PR. |
| Deliberately separate functionality, e.g. SO2/MuCP survey reporting | Keep the code, tests, specifications and operator guides on `survey-analysis`. For major survey changes, target the PR at that branch, not `master`. Bring shared improvements from `master` into the survey branch, not the survey branch wholesale into `master`. |

Use the intended audience first, then the impact, not the number of files.
If a survey needs a generally useful Directory fix, develop that fix against
`master` under the appropriate rule above, then bring it into the survey
branch. A small change that grows into a major one moves to a topic branch
before integration. All routes have the same testing and review standards;
branch selection does not authorize pushing or merging.

### Repository structure

- Top-level scripts are CLIs for validation, export, search, and maintenance.
- Every production Python module at the repository root, in `checks/`, or in
  `R-maps/` must state its purpose in a concise module-level docstring.
- Every `exporter-*.py` module must have both a summary-table entry and a detailed operator section in
  `docs/exporters.md`. The table is only an index; inputs, outputs, selection
  behavior, important options, and runnable examples belong in the detailed
  section.
- `checks/` contains Yapsy plugins only. Files there should be warning-producing checks, plus their matching `*.yapsy-plugin` descriptors.
- Plugin imports must distinguish hard dependencies from optional runtime helpers. Missing optional packages must not prevent the whole plugin from loading; degrade gracefully and keep the deterministic/local part of the check active when possible.
- Reusable infrastructure belongs outside `checks/` in top-level helper modules.
- Contact-assignment heuristics should reuse `contact_assignment_utils.py`; keep simple “contact reused across biobanks” visibility checks separate from stronger “likely foreign-institution contact” warnings so the informational signal can be disabled without losing the warning-level logic.
- `checks/ContactReuse.py` must not emit `CTR:CrossBiobankReuse` for a contact that already qualifies for `CTA:CrossBiobankInstitutionContact`; stronger warning-level ownership evidence supersedes the weaker INFO for the same contact. Contacts serving as main biobank contacts for multiple biobanks should remain shared cross-institution INFO-only cases, not WARNINGs.
- `checks/AccessPolicies.py` follows the current schema and must use only the generic `access_*` collection fields. Do not revive legacy modality-specific `sample_access_*`, `data_access_*`, or `image_access_*` field checks; regression tests should fail if those old check IDs or field names creep back in.

### Core module boundaries

- `directory.py`
  - single shared abstraction for Directory / Molgenis access
  - owns shared data retrieval, schema handling, withdrawal scoping, and graph helpers
  - `getParentBiobank(collectionID, raise_on_missing=False)` is the only shared
    collection-to-biobank ownership traversal API for exporters. It returns a
    visible parent biobank, logs and returns `None` for unavailable entities by
    default, raises `KeyError` for unavailable collection/parent records when
    requested, and raises `ValueError` for malformed ownership metadata. Do not
    infer ownership by slicing IDs or matching names.
  - owns optional normalized Negotiator data when loaded through
    `loadNegotiatorRepresentatives(path)` or
    `loadNegotiatorOrphansReport(path)`, or injected through
    `setNegotiatorRepresentatives(data)`. Consumers must check
    `hasNegotiatorData()` where optional loading is intended; otherwise the
    query methods deliberately raise a clear `RuntimeError`. The public query
    surface is `getNegotiatorResources()`,
    `getUnmatchedNegotiatorResourceIds()`,
    `getCollectionNegotiatorRepresentatives(collection_id)`,
    `getBiobankNegotiatorCoverage(biobank_id)`, and
    `getNegotiatorCoverage()`. Returned registrations and representative sets
    are immutable/defensive views.
    Both XLSX loaders and the injected setter compute unmatched IDs against the configured visibility
    scope and replace resource records and unmatched IDs atomically. Direct
    representative queries must not expose registrations for absent or
    out-of-scope collections or owners; raw registrations remain available
    separately for reconciliation.
  - Negotiator coverage means actual direct non-empty representatives only.
    Parent-chain and same-biobank candidates in
    `exporter-negotiator-orphans.py` are advisory suggestions and must never
    be included in coverage states or aggregate counts. Any change to this
    coverage contract must add or update a parity test covering both the
    Directory API and `exporter-negotiator-orphans.py` summary semantics.
  - Services and Studies are first-class cached/traversable entities there too: keep biobank<->service traversal and biobank->collection->study traversal logic in `directory.py` instead of reconstructing parentage ad hoc in exporters
  - for study linkage, treat `Collections.studies` as the authoritative relationship source; use `getCollectionStudies(...)`, `getCollectionStudyIds(...)`, `getStudyCollectionIds(...)`, and `getStudyCountries(...)` rather than reconstructing study membership from stale or partial `Studies.collections` payloads in scripts
  - owns shared quality-information access too: new code should prefer `getBiobankQualityInfo(...)`, `getCollectionQualityInfo(...)`, `getBiobankQualityInfoWide(...)`, `getCollectionQualityInfoWide(...)`, and `getQualityStandardsOntology(...)` over ad hoc DataFrame filtering/pivoting in exporters
  - optional quality tables are unavailable when their required columns are
    absent; that state must stay distinct from an available table with zero
    rows. Reports must not manufacture zero counts for unavailable quality
    data.
- `exporter-nn-biobank-stats.py`
  - owns only the versioned `CATEGORY_POLICY` mapping and report rendering;
    keep category names, supported flags, type mappings, and tie priority in
    that one policy structure so future taxonomy changes remain localized.
  - `build_report_model(...)` is the sole aggregate source for both stdout and
    XLSX. Renderers may format unavailable values differently (`N/A` versus
    blank) but must not recalculate classifications, coverage, or counts.
  - keep unavailable source/category/quality data distinct from real zeroes,
    use direct Directory ownership traversal, and atomically replace XLSX
    output only after a complete workbook has been written.
- `exporter-flourish-nn.py`
  - owns direct Flourish `Points` export. Country point metadata is checked-in data, not a runtime XLSX template. Member/observer staging areas are included by default; EXT content is included only through its explicit switches and is assigned to reported country under the documented rules.
  - shared membership in `nncontacts.py` must not be derived from available contact emails: SI, QA and DK are eligible even without known contacts. EXT, EU and IARC are not country nodes. IARC is explicitly represented as a separate Flourish point at its current Lyon premises (longitude 4.8273207, latitude 45.7266385), not merged into France. Its HTML links to selected biobanks, never `Countries=IARC`. Cyprus uses the Europe display region.
  - Qatar's `EXT_QBB` counts use reported country QA with `--include-ext`; no fake staging identity is created. Missing nodes cause a visible warning, not an invented count or placeholder entity. DK metadata is ready for future records; rechecking requires refreshing the Directory cache after registration. Withdrawal filtering and all-country selection remain unchanged.
  - collection type figures are non-exclusive selected-collection observations. Column G must begin with `<br>`, omit zero counts, and end with the country catalogue link.
  - Negotiator registration sources are explicit and mutually exclusive:
    current representatives XLSX, orphan-export XLSX, or the reserved future
    API mode. Orphan-export loading is fixed to `negotiator_collection_stats`
    and must never count advisory `auto_by_*` assignments as registrations.
  - validate every hierarchy component before selecting the voting frontier;
    a rootless cycle must cause provisional `others`, not disappear from the
    classification. Initialize supported empty categories with zero counts.
    Provenance uses `Directory.getSchema()` and the retained
    `skip_graph_dag_validation` constructor state, not assumed defaults.
- `geojsonutils.py`
  - shared coordinate parsing and GeoJSON feature-writing helpers
  - reuse it from exporters/tools that expose mapped entities instead of duplicating DMS/DMM/decimal coordinate normalization or ad hoc GeoJSON serialization
- `directory_session_compat.py`
  - compatibility wrapper for write-capable Molgenis sessions
  - provides the repository-local `DirectorySession` context-manager surface on top of `molgenis_emx2_pyclient.Client`
  - use this from maintenance CLIs instead of importing the removed legacy `molgenis_emx2.directory_client...` path directly
- `checks/`
  - owns actual QC logic that emits `DataCheckWarning(...)`
  - keep the easy-to-disable `INFO` plugin `checks/ContactReuse.py` separate from the warning-level probabilistic plugin `checks/ContactAssignments.py`
- helper modules such as `nncontacts.py`, `warningscontainer.py`, `warning_suppressions.py`, `orphacodes.py`, `oomutils.py`, `text_consistency.py`, `fact_descriptor_sync.py`
- `R-maps/`
  - shared home for the emerging `ggplot2` + `sf` replacement of legacy
    Tilemill renderers
  - keep shared palettes, projections, Natural Earth layer loading, and output
    size presets in common R helpers there rather than duplicating them between
    map scripts
  - map membership classifications live in `R-maps/map_config.R`: standard
    and OEC member/observer lists must agree, and OEC gray overrides must not
    include those countries. Use ISO alpha-2 `ME` for Montenegro (`MNE`).
    The 2026-10-21 requested changes classify PT/CY as members and UA/ME/DK/TR
    as observers; retain other classifications. Federated Platform participation
    remains a separate colour overlay, including CY. Keep country-label lists
    current without inventing Directory records or node-marker locations.
    OEC colour lookup and visible-land selection share the mapping of Natural
    Earth's `adm0_a3=KOS` to `XK` without changing source identifiers; Kosovo is
    in the gray group, with explicit member or
    observer status taking precedence over that fallback in every size variant.
  - Python rare-disease preparation uses `nncontacts.py` member/observer Node
    classification and staging-area parsing. Keep its country set equal to the
    union of the R member and observer lists. EXT-managed biobanks are green
    regardless of country; other member/observer-country biobanks are magenta.
    Circle sizing must be independent of this color classification.
  - `bbmri-members-nolabelcountry` and `global-nolabelcountry` reuse their
    `-nolabels` builders with `include_country_labels = FALSE`; keep the default
    enabled for existing callers and include both variants in common exports.
  - OEC size-dependent styling belongs in `bbmri_oec_scales_for_output(...)`.
    Normalize symbol/stroke scales by configured export width before blending
    small and big for medium (`oec_medium_style_blend = 0.5`); keep the endpoint
    and unsuffixed symbol styles and other map families unchanged. Country
    polygon outlines, including coasts and inset borders, use big's line scale
    multiplied by output-width/big-width for every variant. Geography and
    export dimensions remain independent of this styling. Resolve device-aware
    anchors at the actual PNG/PDF/SVG physical dimensions (300 dpi conversion),
    not on a differently sized measurement canvas.
  - Portuguese archipelagos use shared `portugal_regions` bounds/label anchors
    in `map_config.R`. Non-OEC country-label generation appends Azores/Madeira
    labels only when PT labels are enabled and relevant land geometry exists.
    OEC regional insets clip PT land and biobank points to `mask_bbox`; only
    those island regions leave the main layer. Country-wide insets such as QA
    keep their existing whole-country removal and HQ connector. Regional panels
    require neither node nor biobank records and use `draw_connector = FALSE`;
    point-frame conversion must preserve empty attribute columns and return
    zero-length numeric `x`/`y` columns for these valid empty layers.
    They have text labels independent of node positions. Mainland PT, its node,
    actual point coordinates, output aspect ratios and membership colours remain
    unchanged. Test region routing separately from country-wide inset routing.
- `checks/CollectionContent.py` now owns conservative ORPHA/ICD diagnosis crosswalk completion too when an `OrphaCodes` mapper is loaded: keep exact mappings highest-confidence, allow narrower-to-broader crosswalk fixes only in the accepted direction, and suppress duplicate legacy informational warnings when a newer concrete append fix already covers the same source diagnosis.
- `warningscontainer.py` should write XLSX cells by actual value type; withdrawn flags may be real booleans in warning/entity listings and must not be forced through string-only worksheet APIs.
  - own reusable logic that can be consumed by multiple scripts or plugins
- `xlsxutils.py` must disable automatic URL conversion and enforce Excel
  worksheet hyperlink limits: write explicit links only up to the limit, retain
  plain display values thereafter, and report omitted links once per sheet.

### Directory cache scope

- The shared `data-check-cache/directory` cache is keyed by entity class/table, not by target URL.
- This is acceptable for the current operating model, but it means alternate Directory targets share the same cache namespace.
- When switching a tool to a non-default Directory instance, purge the `directory` cache before switching back or comparing runs across targets.

- `directory.py` should stay cache-first for read workflows: when a complete schema snapshot is already cached, reuse it without forcing a live API session; if live refresh fails, fall back to the cached snapshot when it is complete and otherwise raise a clear runtime error.
- The same cache-first rule applies to quality metadata: `directory.py` should backfill missing optional `QualityInfoBiobanks` / `QualityInfoCollections` tables into an otherwise-complete schema cache when live access is available, and `QualityStandards` ontology caching must be keyed by Directory base URL.

### Scoped local validation

A lightweight in-repo validation layer is used narrowly in this repository.

- Use it for local inputs and repository-owned artifacts:
  - tool/runtime settings
  - shareable AI-cache payloads
  - warning-suppression JSON
- Do not use it as a full wrapper around live Molgenis Directory entities.
  - Molgenis already enforces much of the structural validity for stored data.
  - wrapping the whole live payload graph would add brittleness and duplicate validation noise.
- Non-fatal validation problems must not crash the tool:
  - QC path: log script-level validation warnings and continue
  - maintenance CLIs: raise user-facing input errors only when the tool cannot proceed safely
- Validation warnings should be suppressible via `--suppress-validation-warnings` where supported.

### Deterministic text checks vs AI-reviewed findings

Narrative-vs-structure checks are split into two categories:

- Deterministic checks
  - implemented directly as plugins
  - current example: `checks/TextConsistency.py`
  - use regexes / heuristics / explicit code logic
  - run directly on live Directory data during `data-check.py`
  - emit stable deterministic IDs such as:
    - `TXT:AgeRange`
    - `TXT:StudyType`
    - `TXT:FFPEMaterial`
    - `TXT:CovidDiag`

- AI-reviewed findings
  - stored in `ai-check-cache/`
  - reserved only for findings that genuinely need full AI-model review on live data and cannot be expressed robustly as deterministic logic
  - emitted at runtime by `checks/AIFindings.py` as `AI:Curated`
  - current rule families cover:
    - access-governance metadata gaps
    - participant phenotypic/clinical-profile gaps
    - data-category gaps
    - material-metadata gaps

Rule of thumb:
- if a rule can be implemented with regexes, heuristics, or ordinary Python logic, it should be a deterministic plugin
- `ai-check-cache/` is only for the residual fuzzy cases

### Fact-sheet alignment helpers vs runtime checks/tools

- `fact_descriptor_sync.py`
  - shared derivation/comparison logic for collection descriptors vs fact sheets
  - used by both `checks/FactTables.py` and `collection-factsheet-descriptor-updater.py`
  - owns special handling such as:
    - ignoring `*` fact-sheet aggregate values for descriptor comparison
    - treating `NAV` material as ambiguous/non-authoritative when richer materials may be hidden by k-anonymity suppression
    - preserving broader ICD-10 metadata codes when they already cover more specific fact-sheet diagnoses

- Design note for material updates:
  - NAV-only fact output is not definitive evidence that collection-level materials are wrong.
  - Fact rows can be suppressed by k-anonymity, so richer metadata may still be valid.
  - Treat such cases as review-required and document the ambiguity clearly in user-facing tooling/docs.
- Design note for age updates:
  - preserve fact-sheet month/day/week/year units when they can be inferred consistently
  - do not auto-update age metadata when fact rows mix incompatible units
  - when facts use one consistent unit, age proposals should cover the full min..max span represented by the fact rows even if the fact table has gaps between age buckets

- `checks/FactTables.py`
  - runtime QC warning producer
  - uses the shared helper logic to avoid reporting known deterministic false positives

- `collection-factsheet-descriptor-updater.py`
  - explicit maintenance CLI
  - uses the same shared helper logic to propose and optionally apply descriptor updates to staging-area `Collections`

- `qcheck-updater.py`
  - explicit maintenance CLI for QC-derived fix plans
  - consumes structured `fix_proposals` exported from `data-check.py`
  - supports human-readable listing, dry-run, interactive apply, and forced batch apply
- `directory-tables-modifier.py`
  - for `CollectionFacts` k-anonymity filtering in import/sync, keep semantics aligned with `FT:KAnonViolation`: skip only rows with `0 < number_of_donors < k` / `0 < number_of_samples < k` (do not auto-drop zero-valued rows)
- `k_anonymity.py`
  - shared helper for the `0 < value < k` rule; use it from both check code (`checks/FactTables.py`, fix proposals) and table tooling (`directory-tables-modifier.py`) to prevent semantic drift

If descriptor-alignment logic changes, keep both the check and the updater behavior consistent.

### `ai_cache.py` vs `checks/AIFindings.py`

These two files serve different layers:

- `ai_cache.py`
  - helper/infrastructure module
  - loads JSON files from `ai-check-cache/`
  - validates payload structure
  - computes and compares checksums
  - reports stale-cache issues back to the caller
  - does not emit `DataCheckWarning(...)` itself

- `checks/AIFindings.py`
  - actual Yapsy plugin
  - consumes `ai_cache.py`
  - turns cache records into runtime `DataCheckWarning(...)`
  - logs script warnings when cache entries are stale
  - supports both `COLLECTION` and `BIOBANK` AI-reviewed findings
  - owns the manual-facing `CHECK_DOCS` for the cache-backed check

So:
- `ai_cache.py` is infrastructure
- `checks/AIFindings.py` is a check

That is why `ai_cache.py` stays outside `checks/`.

### Check documentation metadata

Checks can carry machine-readable `CHECK_DOCS` metadata directly in plugin source.

Use `CHECK_DOCS` for:
- developer/manual-facing summaries
- explicit field declarations
- business-context explanations that cannot be reconstructed reliably from AST parsing alone

Keep `CHECK_DOCS` aligned with the emitted `DataCheckWarning(...)` calls.

Manual-facing summaries must state the actual accepted ontology categories,
including any deprecated terms still accepted by the implementation, without
runtime interpolation placeholders. Regenerate the sibling Data Manager Manual
from these definitions after changes; review merged overrides, all check IDs,
attribute references and the compiled PDF. The read-only ID linter writes
`checks-id-map.json` with `--write-report`; the documentation generator writes
the check caches, Markdown and TeX but does not refresh that ID report itself.
See [the synchronization workflow](docs/data-quality.md#regenerating-the-manual).
Multiple implementation branches may emit the same check ID. The manual's
Markdown and TeX renderers group identical effective documentation into one
entry and one anchor, retaining every implementation link. Raw extraction
records remain separate. Conflicting effective metadata for a repeated ID
must fail generation rather than silently discard one variant.

### Warning suppressions

- `warning-suppressions.json`
  - reviewed false-positive suppressions
  - supports legacy map format and structured v2 list format with metadata
  - canonical v2 fields: `check_id`, `entity_id`, optional `entity_type`, `suppress_warning`, `suppress_fix`, `reason`, `added_by`, `added_on`, `expires_on`, `ticket`
  - a single structured entry can suppress the runtime warning, the exported QC fixes, or both; default is both
  - warning IDs (`FT:KAnonViolation`) suppress attached fixes too when `suppress_fix` is left enabled; module/update IDs (`FT/facts.k_anonymity.drop_rows_k10`) still suppress only the matching fix proposal path
  - used only to hide known residual false positives from QC output
- exported QC update-plan JSON
  - checksum-signed fix-plan artifact produced by `data-check.py -U/--export-update-plan ...`
  - consumed by `qcheck-updater.py`
  - carries both per-update integrity checksums and expected current field values
  - omits fix proposals that match configured warning suppressions
- `warning_suppressions.py`
  - loader/normalizer for suppression JSON
  - provides diagnostics for unknown check IDs, stale entity IDs, and expired suppressions
- `warning-suppressions-manage.py`
  - CLI for add/list/validate/prune-stale management of suppression entries
- `warningscontainer.py`
  - applies suppressions before warnings are written to stdout/XLSX
  - debug mode can print suppressed warning details for runtime traceability

Suppressions are not a substitute for fixing deterministic logic. Prefer code fixes first; keep suppressions for reviewed residual cases.

After changing check docs metadata, validate with:

```bash
python3 ../BBMRI-ERIC-Directory-Data-Manager-Manual/scripts/generate_checks_docs.py
```

## Fact-sheet aggregation specification

Status: Normative project specification

Specification baseline: 2026-08-31

### Row classification

#### FS-ROW-001: Tracked dimensions

Fact-sheet aggregation MUST use the tracked dimensions `sex`, `age_range`,
`sample_type`, and `disease`.

#### FS-ROW-002: Aggregate row classes

An all-star row MUST contain `*` in every tracked dimension. An
all-but-one-star row MUST contain exactly one concrete tracked-dimension value
and `*` in every other tracked dimension. A no-star fallback row MUST contain a
concrete, non-empty, non-`*` value in every tracked dimension.

Rows with one or more missing tracked-dimension values MUST NOT be treated as
no-star fallback rows.

### Authoritative reporting

#### FS-AGG-001: Aggregation levels are non-additive

Sample and donor counts from all-star, all-but-one-star, and no-star rows MUST
NOT be added across aggregation levels. Multiple all-but-one-star values within
one fact sheet MUST NOT be summed to reconstruct an all-star total because
values can overlap.

#### FS-AGG-002: Authoritative marginal contribution

For one collection, dimension, and value, exactly one populated
all-but-one-star row MUST be treated as the authoritative marginal
contribution. If multiple matching all-but-one-star rows exist, the contribution
MUST be treated as ambiguous and excluded from aggregate reporting.

#### FS-AGG-003: Cross-collection aggregation

An exporter MAY sum one selected contribution per collection, dimension, and
value across collections. It MUST retain the number of contributing collections
and contribution provenance.

Authoritative all-but-one-star contributions and assumption-violating no-star
fallback contributions MUST be reported as separate statistics. Their counts,
observations, or contributing-collection totals MUST NOT be combined, even when
they come from different collections.

### Unsafe no-star fallback

#### FS-FALLBACK-001: Explicit opt-in

No-star fallback MUST be disabled by default. Collection-based exporters that
expose fact-sheet distributions MUST provide the long option
`--allow-no-star-fact-sums` to enable it.

Enabling the option MUST produce a visible warning explaining that no-star rows
are not guaranteed to be disjoint or complete and that derived sums may
double-count or undercount records.

#### FS-FALLBACK-002: Per-missing-value substitution

When fallback is enabled and a collection has no matching all-but-one-star row
for a dimension and value, the exporter MAY sum populated fully concrete
no-star rows matching that value as an assumption-violating substitute.

Fallback MUST NOT be used when an authoritative all-but-one-star row exists or
when multiple matching all-but-one-star rows make the contribution ambiguous. A
collection MUST NOT contribute both authoritative and fallback counts to the
same dimension and value. Fallback contributions MUST NOT be added to
authoritative cross-collection distribution totals.

#### FS-FALLBACK-003: No synthetic all-star totals

No-star fallback MUST NOT contribute to all-star sample totals, all-star donor
totals, collection-level aggregate comparisons, or statistics claiming
authoritative all-but-one-star coverage.

#### FS-FALLBACK-004: Provenance

Stdout and XLSX distribution output MUST place authoritative all-but-one-star
contributions and no-star fallback contributions in separate sections or
tables. Summary output MUST state whether fallback was enabled and how many
collections, values, and rows used it. When fallback is enabled, both stdout and
XLSX output MUST contain a visible warning that no-star sums violate aggregation
assumptions.

### Quality and consistency

#### FS-QC-001: Aggregate-row presence

Fact-sheet statistics and QC MUST report whether a fact sheet containing at
least one row has exactly one all-star row and whether it has all-but-one-star
rows covering each concrete dimension value represented by any fact row,
including a value represented only by no-star rows. A fact row is populated for
count reporting when at least one sample or donor count is a non-boolean integer;
zero is a populated count.

Missing and duplicate all-but-one-star rows MUST remain distinguishable.

#### FS-QC-002: Individual marginal bounds

When exactly one all-star row is available, each individual all-but-one-star
sample or donor count MUST NOT exceed the corresponding all-star count. Values
within a dimension MUST NOT be summed for this comparison.

#### FS-QC-003: Exact collection aggregates

When collection `size` or `number_of_donors` is an integer and the corresponding
all-star count is an integer, QC MUST compare them for equality.

#### FS-QC-004: Order-of-magnitude aggregates

When sample or donor order-of-magnitude metadata and the corresponding all-star
count are available, QC MUST verify that the exact all-star count lies in the
interval represented by the order of magnitude. This consistency check MUST use
the interval itself, not the configurable point-estimate coefficient used for
exporter totals.

### Verification

The implementation MUST have automated tests for row classification, fallback
selection and exclusion, provenance, warning output, all-but-one presence and
duplicate detection, individual marginal bounds, exact aggregate comparison,
OoM interval comparison, directory statistics, and common exporter CLI wiring.

## Fact-sheet emulation analysis specification

`exporter-fact-sheet-emulation.py` and `fact_sheet_emulation.py` provide a
read-only analysis of collection families that may have been created
historically to characterize samples, donors, or data before CollectionFacts
were available. This analysis is a migration aid, not a migration mechanism.

### FS-EMU-001: Operational identity versus characterization

A collection MUST be treated as operationally distinct when evidence shows a
different purpose, SOP, storage lifecycle, quality requirement, access or
governance regime, study relationship, network role, location, or responsible
organization. Differences that primarily describe the contents of a holding,
such as sex, material, diagnosis, age, anatomical site, imaging modality, or
data category, are characterization evidence and may indicate fact-sheet
emulation. A varying field MUST NOT be classified as characterization merely
because it is convenient for a proposed migration.
When a structured `purpose` field is present it is operational evidence.
Conflicting populated descriptions MUST block automatic readiness and be sent
for expert review because they may reveal different purposes or protocols.

The detector MUST distinguish required equality from contextual evidence. The
following fields MUST be excluded from the non-dimension equality signature:
collection `id`, `name`, descriptive text, sample/donor counts,
order-of-magnitude counts, and administrative timestamps or audit fields. Their
differences MUST NOT by themselves establish operational independence. Names,
IDs, and descriptions MUST nevertheless be retained as contextual evidence for
conceptual identity and operational-boundary markers. All other compared fields
MUST preserve missingness and be classified as same, unknown, or conflicting
under FS-EMU-003. Recorded metadata equality is evidence, not proof, when
fields are missing, copied, generic, or boilerplate.

### FS-EMU-002: Candidate-family boundaries

The detector MUST identify direct sibling families under the same parent when
they share a plausible conceptual identity. Top-level families MUST be formed
conservatively within one biobank, using exact non-dimension equivalence plus
variation in at least one current fact-sheet dimension (`age`, `diagnosis`,
`sample_type`/material, or `sex`). This exact-equivalence path is the primary
deterministic discovery rule and MUST require at least two members and at
least two distinct populated dimension values. Exact equivalence MUST be
calculated without treating names, IDs, descriptions, counts, or audit fields
as required equal fields.

Differently named top-level diagnosis partitions MAY be discovered only with a
strong additional anchor: an identical informative description, a specific
delimited ID/name series, or a sufficiently long shared description frame with
a diagnosis-derived difference. Generic names, generic materials, a shared
biobank, or a placeholder description MUST NOT be an anchor. Diagnosis-family
anchors MUST corroborate, not override, conflicting operational evidence.

A biobank MUST NOT, by itself, be a reason to group all of its collections.
Families MUST NOT cross biobanks or cross unrelated parent collections. A
top-level family without an existing umbrella collection is a candidate for
one new target collection, not a request to select an arbitrary source as the
target.

Name and ID evidence MUST be compared contextually, including differences
around phase, wave, round, visit, baseline, follow-up, re-examination, pilot,
eligibility/inclusion/exclusion criteria, site/centre, recruitment or collection
period, prospective/retrospective, autopsy/post-mortem, intervention, and
acquisition terms. A marker is operational-boundary evidence only when the
member-specific qualifier or surrounding text differs in a way that indicates
a separate protocol, acquisition round, lifecycle, governance arrangement, or
operational cohort.

Marker presence in shared study background is neutral. Ambiguous uses such as
disease stage, laboratory phase, anatomical "part", or publication language
MUST be sent to review rather than treated as a boundary or removed during
normalization.

The detector MUST NOT merge transitively through a weak intermediate match.
Each proposed family boundary requires auditable identity evidence and a
comparison of operational fields for the actual members.

Sibling families without either an umbrella-name/dimension-suffix relationship
or varying structured characterization evidence MUST remain unresolved and
MUST NOT receive fact-row migration previews. Before an existing parent or
top-level umbrella is recommended as a target, its operational metadata MUST
also be compared with the source members; conflicts or material unknowns block
target reuse.

### FS-EMU-003: Field comparison states

For every compared field, the detector MUST distinguish:

- **same:** all populated values agree after documented normalization;
- **unknown:** one or more values are missing, while no populated values
  conflict; and
- **conflicting:** two or more populated values differ.

Missing values are not evidence of equality. Conflicting operational fields
MUST lower emulation confidence and block automatic migration readiness.
Characterization conflicts SHOULD increase the evidence for a virtual
partition, but MUST NOT override an operational conflict.

Complete absence is reported as unknown. A partially populated operational
field blocks readiness because the members cannot be compared. Complete
absence of critical collection identity fields (`contact`, `license`,
`storage_temperatures`, or `type`) also blocks readiness; complete absence of
other optional fields remains visible for expert review but is not by itself a
hard blocker. `network` and `networks` input shapes MUST be compared as one
canonical network-membership field.

Descriptions MUST additionally have one of these evidence states:

- **informative-equal:** normalized informative descriptions agree;
- **dimension-derived difference:** the differing bounded text is a current
  fact-sheet value such as diagnosis, age, material/sample type, or sex;
- **operational-boundary difference:** the differing text identifies a phase,
  lifecycle, protocol, recruitment/acquisition period, site, intervention, or
  other operational separation;
- **placeholder/uninformative:** the text is empty, generic, or boilerplate
  such as a missing-description response; or
- **ambiguous:** the difference cannot be assigned safely to a dimension or an
  operational boundary.

The original descriptions and bounded differing sentence or snippet MUST be
retained for audit. Description markers MUST be evaluated from differences
between members, not from keyword presence alone. Shared background language
MUST NOT be treated as a boundary, and a dimension-derived description
difference MUST NOT override an operational conflict.

### FS-EMU-004: Schema-coupled type exception

The Directory schema may require collection type `IMAGE` when
`body_part_examined` is populated. A type difference that is explained solely
by this schema coupling MUST be reported as a mechanical exception and MUST
NOT be treated as an operational distinction. Any other type difference
remains operational evidence and requires review.

### FS-EMU-005: Separate confidence and readiness

The report MUST expose two independent assessments:

- **emulation confidence:** how strongly the available records support the
  interpretation that a family is a historical fact-sheet substitute; and
- **migration readiness:** whether the evidence is sufficient to represent the
  family safely using the current fact-sheet schema.

A family can have high emulation confidence but low migration readiness, for
example when its varying attribute is anatomical site and the current schema
has no such fact dimension, or when exact counts are unavailable. Operational
conflicts, blocking unknown fields, incompatible target metadata, unsupported
dimensions, ambiguous multi-valued attributes, insufficient conceptual
identity, and missing source mappings are migration blockers.

Diagnosis-based fact previews MUST also be blocked when source diagnoses are
multi-valued, incomplete, duplicated across collection strata, represented only
as coarse ranges, or paired with negation/control language that cannot be
represented as an unambiguous disease marginal.

Anatomical-site, organ, imaging-modality, image-dataset, timepoint,
recruitment-site, data-category, and similar partitions are unsupported or
future dimensions unless the current schema explicitly represents them. A
strongly patterned anatomy or imaging family MAY be emitted as `review-only`;
it MUST NOT be counted as current fact-sheet emulation or receive a fact
preview when acquisition, SOP, lifecycle, or operational identity is unknown
or conflicting. Scientific-question, data-element, or variable catalogues
MUST be excluded from positive fact-sheet classification when their members
represent different research questions rather than a supported distribution
dimension.

### FS-EMU-006: Counts and fact-row construction

Only exact integer sample and donor counts MAY be used in a proposed fact-row
preview. Order-of-magnitude values MUST remain explicitly marked as estimates
and MUST NOT be converted into exact counts. For every complete, single-valued
current fact-sheet dimension whose values are unique across the source members,
the exporter MUST copy each source collection's exact aggregate counts unchanged
into an independent all-but-one-star row for the target: that dimension is fixed
and every other fact dimension is `*`. If several dimensions independently meet
these requirements, each dimension receives its own marginal rows. Proposed
marginals MUST NOT be added, either within one dimension or across dimensions.

The exporter MUST NOT emit no-star intersection previews from collection-level
aggregates. Incomplete, multi-valued, or duplicate source mappings MUST NOT be
summed to manufacture a missing marginal. An absent target collection ID MAY
block migration readiness, but MUST NOT suppress an otherwise unambiguous
advisory marginal preview. Existing target all-star rows or collection-level
totals MAY be cited as provenance evidence, but MUST NOT be emitted as proposed
facts. Every proposed fact row MUST retain its source collection ID.

### FS-EMU-007: Current and future dimensions

The detector MUST distinguish dimensions representable by the current
fact-sheet schema from dimensions that are only candidates for future
extension. Current dimensions include the supported sex, material/sample-type,
and diagnosis mappings. Existing Directory attributes such as
`body_part_examined`, imaging modality, image dataset type, data category, and
collection category MAY be reported as future-dimension candidates with their
source field, values, ontology, coverage, representability, and provenance.
The report MUST NOT relabel an anatomical or organ partition as a disease
partition without disease-specific evidence. Candidate dimensions should be
assessed for generalizability across sample, image, and data modalities and
for whether they describe contents rather than operations.

### FS-EMU-008: Advisory AI packets

For unresolved or migration-blocked cases, the exporter MUST be able to emit
JSON and Markdown review packets from the same structured analysis. Each packet
MUST include instructions, expected outputs, suspect family and collection
IDs, field-level comparisons, dimension candidates, blockers, provenance, and
the rules against summing counts or converting OoM values. AI output is
advisory only: it MUST be returned for expert review and MUST NOT be treated
as a qcheck update or executable Directory mutation. Deterministic comparison
and ontology matching MUST precede any optional AI interpretation.

Prompt packet values MUST be bounded: strings longer than 1,000 characters
retain beginning and ending evidence plus original length and a checksum, and
long sequences retain bounded edge items plus their count and checksum. Full
source values remain available through the Directory and workbook traceability
references rather than being duplicated into an unbounded model prompt.
Identical fields and fields unknown for every member MUST be represented as
compact per-role summaries; detailed comparison rows remain required for
variation, conflict, and partial missingness.


Review instructions MUST tell the reviewer to distinguish collection-boundary
language from shared study background, to treat phase/re-examination and
acquisition markers as possible operational boundaries, and not to interpret
scientific questions or data-element catalogues as fact-sheet strata. The
expected response MUST separately state emulation confidence, migration
readiness, operational-boundary evidence, unsupported/future dimensions, and
required follow-up.

The default XLSX report MUST omit the verbose `Field comparison` and
`Boundary evidence` tables intended for diagnostic processing.
`--advanced-reporting` MUST include both worksheets. JSON and Markdown
AI-review packets MUST retain the same field comparisons and boundary evidence
regardless of the XLSX setting.

### FS-EMU-009: Privacy and expert review

Reports MUST contain only the minimum Directory evidence needed to assess a
family. Proposed dimensions and counts require expert review for semantic
validity, privacy or re-identification risk, k-anonymity implications, and
source completeness. A high-confidence family is not automatically safe to
publish or collapse.

Every family report MUST expose, at minimum, the discovery rule, parent and
biobank boundary, member IDs, identity anchor, varied current dimensions,
field-level equality states, description evidence state, marker category and
qualifier where present, bounded evidence snippet, operational conflicts and
unknowns, unsupported-dimension candidates, abstention reason, emulation
confidence, migration readiness, and source/provenance references. These
fields are evidence for review and MUST NOT be interpreted as a recommendation
to collapse without expert sign-off.

### FS-EMU-010: No writes or updater payloads

The exporter and helper MUST be read-only with respect to Directory entities.
They MUST NOT modify Directory tables, cached entity records, source
collections, or CollectionFacts, and MUST NOT emit payloads intended for direct
consumption by `qcheck-updater.py`. The shared Directory loader MAY perform its
normal cache refresh or an explicitly requested cache purge. Any later collapse,
target creation, fact-sheet generation, or source-ID redirect MUST be
implemented as a separately approved workflow with its own validation and
human sign-off.

## Node Membership Synchronization

Any edit to Node membership, observer status, or contact configuration in Python
or R must trigger a cross-language review in the same change, before commit:

1. Inspect `NNContacts.MEMBER_NODE_CODES` and `NODE_TO_EMAILS` in `nncontacts.py`,
   and `standard_country_groups`, `oec_country_groups`, `fedplat_country_groups`
   and country-label settings in `R-maps/map_config.R`. `map_common.R` consumes
   configuration; it is not the country-list definition.
2. Require exact equality between Python's combined member/observer country set
   and the union of the standard R member and observer lists. Require standard
   and OEC lists to agree separately for each status, with disjoint statuses and
   no member/observer in OEC `gray`. Normalize Montenegro to `ME`, not `MNE`.
   Keep `EXT`, `EU`, and `IARC` outside country membership.
3. Review federated-platform overlays without erasing their separate meaning:
   participating countries may be in `fedplat` instead of the base member color.
   Review country-name visibility without overriding deliberate label-free
   variants. Membership changes must not invent Directory records.
4. Compare membership against `NODE_TO_EMAILS` explicitly. Missing contacts are
   not missing membership: ask the user for representative email lists, retain
   the existing escalation fallback until supplied, and report the unresolved
   coverage. Never guess emails, silently copy another Node's contacts, or
   remove a legitimate Node to make coverage appear complete. Likewise ask for
   missing OEC Node coordinates; update both point and HQ-line overlays only
   with supplied or confirmed information. Do not block correct classification
   on unavailable contact or coordinate data.
   Governance-table imports must distinguish active operational/Node records
   from former and external contacts; concatenate approved active emails and
   do not infer a Node-routing role for external contacts from country alone.
   Exclude AoM/FC-only contacts; active MC contacts remain eligible even with
   additional AoM/FC membership. Steering Committee (SC) membership is an AoM
   subset, not an independent operational qualification. Exclude strategic-only
   contacts, including existing mappings identified as strategic-only during
   review. Do not infer groups for unreviewed legacy
   contacts. A Node left without operational contacts retains its membership
   and existing escalation fallback while confirmed contacts are requested.
   Active Work Programme records also qualify. Evaluate eligibility per record
   before deduplicating emails: an excluded AoM/FC-only record must not veto a
   separate eligible active MC record for the same email. Store each eligible
   email once per country, trimming incidental whitespace.
   For known aliases reviewed for single-recipient routing, retain an existing
   address if it is still eligible in the source instead of adding a second
   address for the same person; otherwise replace it with the approved current
   address. Multiple addresses for one person require explicit approval.
   Preserve approved legacy contacts that lack new source evidence rather than
   treating absence as retirement. Correct malformed email text only after
   confirmation. Keep bare comma-separated email storage for compatibility;
   display names are not required to identify a confirmed contact.
   The November 2026 approved review retains the existing HU/LV aliases,
   preserves both Slovak contacts, and leaves Sweden in membership with no
   operational contact mapping. Sweden therefore uses escalation routing until
   a new operational contact is confirmed; never retain former contacts just
   to keep contact coverage complete. EU/EXT routing and global escalation
   recipients are independent of this country-contact refresh.
5. Run the following from the repository root before committing any affected
   configuration change. R and `sf` must be available; skipped consistency tests
   are not a successful gate. Fix discrepancies, rerun, and record results in
   the commit review. If the runtime is unavailable, report the blocker rather
   than declaring consistency verified.

```bash
python3 -m pytest -q tests/test_rmaps_membership.py tests/test_nncontacts.py
Rscript -e 'source("R-maps/map_config.R"); cfg <- bbmri_map_config(); a <- cfg$standard_country_groups; b <- cfg$oec_country_groups; stopifnot(setequal(a$member, b$member), setequal(a$observer, b$observer), length(intersect(a$member, a$observer)) == 0L, length(intersect(c(a$member, a$observer), b$gray)) == 0L)'
```

This is a required AI editing/review procedure, not an installed Git hook.
Operator instructions are in [the map guide](docs/maps.md#updating-node-membership-and-contacts).

## Coding Style

- Python 3, 4-space indentation, keep existing vim modelines intact.
- Prefer `snake_case` names and small reusable helpers.
- Keep exporters thin: CLI + orchestration only.
- Keep shared Directory logic in `directory.py`.
- When code needs parent/context data for an entity already selected by the
  current withdrawn scope, use scope-independent loaded lookups
  (`getLoadedBiobankById(...)`, `getLoadedCollectionById(...)`) rather than
  user-facing scope-filtered lookups. Whole-snapshot analysis may use
  `getLoadedCollections()` but must treat its shared record mappings as
  read-only. This prevents withdrawn-only exports and ancestor counting from
  dropping active parents or double-counting children.
- Implement fact-sheet summaries through `fact_sheet_summary.py` and follow the [fact-sheet aggregation specification](#fact-sheet-aggregation-specification); exporters must not define alternate aggregation semantics.
- `exporter-all.py` is the broad entity dump: when its sheet layout changes, keep the workbook tabs and stdout sections aligned across biobanks, collections, services, studies, contacts, and networks, and keep any withdrawn-in-main-workbook option additive rather than replacing the existing separate-workbook path.
- Put cross-cutting reusable logic in helper modules, not duplicated across scripts.
- Keep CLI help output consistent across scripts: standard options first (`-h`, `-v`, `-d`, then Directory target/auth options), then tool-specific options.
- Keep short options globally consistent inside one CLI: do not reuse `-t` for tool-specific meanings in scripts that already expose `-t/--token` via shared auth helpers.
- Use explicit runtime validation for assumptions that depend on input/data/config.
- Prefer clear exceptions and actionable messages over silent fallback.
- Python documentation contract: every explicit class, method, function, nested helper, fixture, and test in every tracked `*.py` file needs a purpose docstring. Use Google-style sections: every non-`self`/`cls` positional-only, positional, keyword-only, variadic, and keyword-variadic input requires an `Args:` entry explaining its meaning; value-producing functions require `Returns:`; generators require `Yields:`; procedures require `Returns:` explicitly stating `None`; and `__init__` requires `Args:` but no `Returns:`. Variadic names may retain their star prefixes or use bare names with their variadic role explained. Dataclasses must document every generated field in `Attributes:`. When material, document ownership, mutability, optionality, ordering, side effects, and user-facing exceptions without inventing guarantees. The AST regression test enumerates all `git ls-files '*.py'` with no baseline exemptions. It rejects missing/empty sections and detectable tautologies, including identifier-only scaffolding independent of phrase order. This is a structural and lexical gate, not proof of semantic accuracy: reviewers must compare every changed contract with its implementation. A passing gate never substitutes for that review.
- For helper entry points that may be called from tests with ad hoc `argparse.Namespace` objects, access optional CLI attributes defensively with `getattr(..., None)` instead of assuming every parser-added attribute is present.

## Testing

### Geocoding Coordinate Authority

`geocoding.py` is the guarded standalone CLI; `geocoding_utils.py` owns local
validation, source resolution, cache provenance, research packets and statistics.
Reuse `Directory`, `cli_common` and `geojsonutils`. Importing geocoding modules
must not parse arguments, open caches or request data. Operators use `docs/maps.md`.

- Apply existing INI OR filters and name/ID/node exclusions before all coordinate
  sources, research requests and counts. Preserve feature properties and withdrawn scope.
- Precedence is manual always; usable supplied Directory pair; applicable manual
  conditional; current-address geocoding or (only without a street) accepted
  institution research; coarse address fallback; explained unresolved. Research
  cannot override a supplied pair or any street, even when street lookup fails.
- Policies are `always`, `missing-coordinates` and `missing-location`. The last
  requires both missing/unusable supplied coordinates and missing street/address;
  city/postcode do not count as street. Research uses only `missing-location`.
- Each explicit local JSON file is authoritative and complete. Unknown versions,
  kinds, fields, policies/statuses, duplicate keys/IDs and invalid/non-finite
  coordinates fail before requests/output. Omitted files authorize no entries.
  Cache records cannot resurrect removed or unresolved/ambiguous entries.
- The local schema is `schemas/geocoding-locations-v1.schema.json`; runtime
  validation requires no new dependency. Resolved research requires a supported
  address, coordinates, evidence, confidence and request binding. Ambiguous and
  unresolved entries may omit coordinates/address and never supply positions.
- Context fingerprints bind exact ID and whitespace-normalized institution,
  biobank/research country, contact address country, city and postcode. Address
  queries use contact country independently of the biobank grouping country.
  Internal contact IDs can locate proven-compatible
  legacy query entries, but never appear in research packets. Fresh address keys
  use actual field values; biobank fallback keys bind the full current address.
  Research cache use additionally requires the current snapshot's exact entry.
- Check cached query variants before live calls, most-specific first. No
  bank-level shortcut may beat a more-specific compatible query cache entry.
  Persist stable negatives, not service outages. No startup probe, AI API, cache purge
  or request solely to enrich statistics. Retain effective retry/rate limits;
  do not activate the previously unreachable TLS-verification bypass.
- Address-geocoding acceptance requires returned city/locality-or-better
  evidence, not just detailed query fields. Never issue country-only queries
  or accept country/state/county/unverified matches as positions. Explicit coarse
  provider types override misleading child address fields. Search rank alone
  does not qualify postcodes/natural features; a city-rank administrative feature,
  explicit local place type, or returned locality context must support acceptance.
  Request provider address details. V3 address records retain result metadata and
  are revalidated on reuse. Old records without precision evidence cannot bypass
  necessary validation; leave them on disk and perform real needed lookups.
  This is a locality threshold, not a metric accuracy guarantee. Directory,
  manual and accepted institution coordinates retain their explicit authority.
- Structured results retain one winning source, successful channel, query fields,
  reason and evidence. Count selected biobanks once; address cache/API counts
  describe successes, not attempts. Query specificity is not positional accuracy.
  Warm institution caches remain AI-derived. Supplementary institution counts
  group names/countries using case/whitespace only, not locations or fuzzy matching.
- Optional Markdown includes only eligible missing-location targets, full current
  catalogue, exact bindings, schema and invented example. Organizational text is
  untrusted JSON data; omit personal contacts. Carry unchanged/out-of-scope entries
  forward without re-research so external output is a complete replacement snapshot.
- Research instructions MUST bind biobank-name lookup to the supplied country,
  including when juridical_person is missing or a placeholder. Require evidence
  of country agreement for identity, address and coordinates; copying the input
  country is insufficient. Conflicts remain ambiguous/unresolved; missing country
  requires independent identity evidence. Do not silently substitute foreign
  headquarters. This is a researcher check, not importer boundary validation.
  Street-level representative institutional locations are sufficient; do not
  demand exact buildings, laboratories or specimen storage rooms. Require an
  explicit approximation/precision explanation, retaining the city/locality
  minimum and prohibitions on unsupported centroids or guessed institutions/sites.
- Empty legacy INI coordinate sections remain valid; nonempty sections require
  exact-ID manual migration with policy always. Other INI behavior remains active.
  Rename the executable and update callers, retaining hidden argument aliases,
  not a wrapper. Validate aliases before requests; stage outputs, roll back failed
  publication and retain backups if restoration fails. Close caches on every exit.

Regression gates cover current addresses/coordinates defeating old caches,
snapshot removal/omission, every policy, INI scope, research ambiguity and full
carry-forward, summary reconciliation, coordinate formats, caller/help contracts,
path aliases and failed publication/rollback. Use fake geocoders and temporary
outputs rather than live requests or user reports.

Exporter tests must direct every generated artifact to `tmp_path` and run
default-output paths in an isolated working directory. Never let an in-process
CLI test overwrite an existing report in the developer's checkout. Use a
pre-existing sentinel file when testing output isolation; a successful export
alone does not prove that local artifacts were preserved.

### Fast checks

```bash
python3 -m py_compile <changed-python-files>
pytest -q
```

### Focused tests

Examples:

```bash
pytest -q tests/test_directory.py
pytest -q tests/test_text_consistency.py tests/test_text_consistency_check.py
pytest -q tests/test_ai_cache.py tests/test_ai_findings_check.py
```

### Live Directory tests

```bash
pytest -q tests/test_directory_live_cache_modes.py --live-directory --live-directory-mode both
```

Optional live settings:
- `--live-directory-schema <SCHEMA>`
- env `DIRECTORY_TEST_SCHEMA`
- env `DIRECTORYUSERNAME`
- env `DIRECTORYPASSWORD`

### When changing checks

At minimum, run:

```bash
pytest -q tests/test_check_docs_metadata.py
python3 ../BBMRI-ERIC-Directory-Data-Manager-Manual/scripts/generate_checks_docs.py
```

If deterministic text checks changed, also run:

```bash
pytest -q tests/test_text_consistency.py tests/test_text_consistency_check.py
```

If AI cache handling changed, also run:

```bash
pytest -q tests/test_ai_cache.py tests/test_ai_findings_check.py
```

## AI review workflow

Use the [live AI review checklist](skills/run-ai-checks/SKILL.md) when you need full AI-model review of live data.

That workflow should:
- use the strongest available model
- review live current data
- avoid duplicating deterministic checks
- update `ai-check-cache/` only for genuinely AI-only findings
- keep checksum metadata current
- re-run the normal QC path after cache updates

Typical follow-up validation:

```bash
python3 data-check.py -N | rg 'AI:Curated'
```

<a id="codex-skills-workflow"></a>

## Contributor review checklists

The checklists tracked under `skills/` are authoritative for this checkout.
If an installed copy differs, use the tracked version, not the stale copy.
Contributors without a skill runner can follow the same Markdown checklists.
If a workflow requires a skill, include its instructions and any required
support files in this repository, link it here, and state when it applies.
An external plugin or a file in a contributor's home directory is not a
substitute.

**Starting with another assistant.** Give it the root `AGENTS.md`, the
applicable subdirectory instructions, and the relevant section of this file.
For example: "Read those files, identify the target branch and the module
that owns the behavior, and show how you will test the change." Use the same
commands and evidence whether working by hand or with an assistant. The
repository does not prescribe a model, provider or framework. If the assistant cannot inspect the checkout
or run tests, a contributor supplies the relevant files and runs the checks;
record any check not run rather than claiming it passed. Use approved
environments for sensitive inputs; never paste credentials into prompts.

- [Review and commit](skills/review-and-commit/SKILL.md) (default pre-commit workflow):
  - use before every commit in this repository
  - enforces scope review, correctness/safety review, required tests, and documentation sync
  - ensures only required files are staged (no local artifacts/caches)
  - requires comprehensive commit message body (behavior changes, safety implications, tests run, deferred limits)
  - when both repositories are touched (`directory-scripts` and `../BBMRI-ERIC-Directory-Data-Manager-Manual`), prepare separate commits unless explicitly requested otherwise
- [Assertive quality gate](skills/assertive-quality-gate/SKILL.md):
  - required before push, and whenever code review/testing is requested
  - focuses on assertive programming, API docstrings, and regression-oriented tests
- [Review check redundancy](skills/review-check-redundancy/SKILL.md):
  - required when touching `checks/`, `text_consistency.py`, `checks/AIFindings.py`, `ai_cache.py`, or `ai-check-cache/`
  - verifies no duplicate/overlapping checks are introduced without justification
- [Propose AI checks](skills/propose-ai-checks/SKILL.md): only on an explicit
  request for new AI-assisted checks; proposal and approval precede implementation.
- [Run AI checks](skills/run-ai-checks/SKILL.md):
  - only when live AI-reviewed findings are intentionally refreshed
  - keeps deterministic rules out of AI cache and validates checksum/cache freshness
- [Execute a reviewed plan](skills/execute-reviewed-plan/SKILL.md): when an
  approved plan calls for this workflow. Delegation and isolated worktrees
  are not prerequisites for ordinary fixes.

Practical rule: if you are going to commit, start with `review-and-commit`; this keeps commit quality and cross-file consistency stable over time.

## QC-derived update workflow

- `DataCheckWarning` may carry structured `fix_proposals` alongside the human warning text.
- `data-check.py -U/--export-update-plan ...` serializes those proposals into a JSON fix plan.
- `qcheck-updater.py` reads that file, filters it, lists it in a human-readable form, and can dry-run or apply the updates to a staging schema.
- Dry-run must follow the same interactive per-update review path as a real apply; the only behavioral difference is that it stops before `save_table(...)`.
- Interactive review must accept `y` to apply, `n` to skip, and `i` to ignore as false positive; the ignore path writes canonical coupled suppressions for the update's source check IDs into `warning-suppressions.json` and then continues with the next update.
- Interactive maintenance CLIs should treat Ctrl+C as a normal user abort: catch `KeyboardInterrupt` in `main()`, log a short interruption message naming the script/action, and return the script's abort/runtime exit code instead of dumping a traceback.
- The updater is intentionally a consumer of exported QC evidence, not a second implementation of the QC logic.
- The current updater apply path supports both biobank-scoped and collection-scoped fixes: biobank metadata updates in `Biobanks`, collection metadata updates in `Collections`, and explicit row deletions in `CollectionFacts` (for example k-anonymity cleanup). Contact/network fixes are still out of scope until there is explicit support for them.
- Current default QC baseline for fact-row donor k-anonymity is `k=10` (`FT:KAnonViolation`) for public aggregated data; any lower/waived threshold should be an explicitly documented exception (for example pre-anonymized source data).
- `--list` is the non-writing inspection mode and should use the same canonical multi-value formatting as interactive review so order-only differences are not presented as live mismatches.
- Checksums are advisory integrity markers: warn on mismatch, but keep an override path so deliberate user edits remain possible.
- Every update also carries `expected_current_value`; apply logic must compare it with the live staging-area value and warn before writing when the values diverge.
- In interactive mode, expected-current-value mismatches must be handled per update during review; declining one mismatched proposal must not abort unrelated updates.
- Unordered multi-value fields must be compared canonically; order-only differences in `data_use`, `type`, `diagnosis_available`, `materials`, or `sex` are not meaningful.
- Review output must show the real effect of append updates: the final target value plus the incremental addition, not a replacement-looking payload.
- `uncertain` proposals are still exported because they can represent genuine alternative curator choices; do not auto-merge or auto-apply them blindly.
- Ontology-backed fixes such as DUO terms must carry explanations validated against the official ontology source during development; do not improvise ontology descriptions at runtime.
- DUO terms must be normalized across `DUO_0000000` and `DUO:0000000` forms before comparison and duplicate detection.
- This workflow only makes sense when the staging area is the authoritative editable source. If a node imports/synchronizes data from another primary system, fix that primary source instead.

### Current fix-producing module labels

- exported `module` values intentionally match the visible QC check-prefix family that users see in warning IDs
- current labels:
  - `AP`
    - DUO/access-policy proposals from `checks/AccessPolicies.py`
  - `CC`
    - collection-content/type fixes from `checks/CollectionContent.py`
  - `C19`
    - COVID-specific fixes from `checks/COVID.py`
  - `FT`
    - fact-sheet-derived diagnosis/material/sex/age/count fixes from `checks/FactTables.py`
  - `TXT`
    - deterministic narrative-to-structure fixes from `checks/TextConsistency.py`
- keep the semantic category in `update_id`; do not overload `module` with a second naming scheme
- keep field-specific rationale specific: notes from one domain (for example age-range caveats) must not leak into unrelated diagnosis/material/count proposals
- when an ontology-backed value is already present under an equivalent storage form (for example `DUO_0000007` vs `DUO:0000007`), both the checks and the updater must treat the proposal as a no-op rather than prompting for a duplicate addition

### Confidence handling

- `certain`
  - deterministic, directly implied by structured source data
- `almost_certain`
  - still deterministic, but with a small policy/curation assumption that must stay visible to the user
- `uncertain`
  - export and list these proposals, but treat them as curator-choice candidates rather than safe batch updates

### Selection and conflict handling

- Filters combine as `AND`; comma-separated/repeated values within the same filter combine as `OR`.
- Supported selectors:
  - exact entity id
  - hierarchy root id
  - staging area
  - `check_id`
  - `update_id`
  - `module`
  - `confidence`
- Use `exclusive_group` for mutually exclusive alternatives in one field; the updater must not auto-merge those proposals.
- If multiple updates for the same entity/field disagree on mode or target value, keep them as conflicts and skip automatic apply.

## Withdrawal scope

Directory-backed tools exclude withdrawn biobanks/collections by default.
Directory cache directories are schema-qualified (`directory-ERIC`, `directory-BBMRI-EU`, ...). Cache purging for `directory` must affect only the currently selected schema cache; target-URL separation is still not provided.

For `data-check.py` and similar read/check entrypoints, non-`ERIC` staging schemas must be selected only after authentication. The user-facing behavior should be:
- read credentials from CLI or `.env`
- fail early with a clear input/configuration error if a non-`ERIC` schema is requested without credentials
- authenticate first, then set the target schema, so private staging areas do not fail with a misleading low-level schema-not-found exception
- treat quality-info tables as optional for non-`ERIC` schemas and degrade to empty DataFrames instead of failing when those tables are absent

Collection withdrawal is logically inherited:
- withdrawn collection -> withdrawn
- biobank withdrawn -> all child collections treated as withdrawn
- ancestor collection withdrawn -> descendant collection treated as withdrawn

Use:
- `-w` / `--include-withdrawn` to include withdrawn content
- `--only-withdrawn` to restrict the run to withdrawn content

Node/staging-area scope and reported country must stay distinct:
- `Directory.get*NN(...)` is for BBMRI node / staging-area routing and workbook grouping, derived from entity IDs via `nncontacts.py`
- `Directory.get*Country(...)` is for actual reported country values
- non-member biobanks hosted in countries such as `US` or `VN` must still route/group under `EXT`, not under country-specific tabs


## EOSC organisation matching specification

### EOSC-001: Boundaries and source identity
`eosc-organisation-matcher.py` is a single-purpose auxiliary read-only Directory
consumer. Keep its identity grouping, review coverage, packet generation, imports,
approval and export selection, workbook I/O, and CLI orchestration in distinct
sections of this one script, not separate EOSC-only runtime modules. Pure matching
functions remain independent of I/O; import workbook and Directory dependencies
only where needed so CLI help and pure matching do not load them.
The CLI MUST reuse Directory and shared logging/authentication/schema/cache helpers.
It MUST NOT expose withdrawn-scope flags or make runtime AI/translation/web-search
calls. Directory withdrawal is checked before grouping; active IDs are recomputed
on every operation, never taken from frozen mapping provenance.

The registry MUST be scoped to Directory target and schema. Source country and
node/staging prefix MUST remain distinct. Identity normalization is conservative
NFC/case/whitespace plus a documented known-country alias table; it MUST NOT drop
hospital/department qualifiers, accents or affiliation terms. Raw name variants
retain their own exported ID lists. Unknown country values MUST NOT establish
deterministic compatibility. Missing/placeholder/email juridical persons cannot be
approved or imported as positive matches.

### EOSC-002: Membership and XLSX
The reader MUST support the first, named or one-based selected worksheet; a unique
column-A organisation-ID heading; text IDs with leading zeros; repeated contributor
headings; and rows beyond autofilter bounds. Missing required identity fields
other than country, uncached formula identities and duplicate IDs fail with
actionable errors. The country heading is required; blank country values are
warned about and retained as unknown, never supporting automatic compatibility.
Blank/external-ID rows are not membership records but remain in the source copy.

Normal stdout MUST contain exactly Organisation ID, EOSC-A Name, BBMRI-ERIC Name,
List of biobankIDs, followed by distinct Member and Observer totals. Mandated
Organisations count as Members. Membership is read from the workbook and remains
separate from identity evidence. Exact Active is the default eligible status;
other literal statuses require explicit operator selection. No mixed-status
eligibility decision is inferred from AI identity approval. Sort by EOSC country,
name/ID and original Directory name; diagnostics are stderr only.

Optional XLSX MUST have exactly two sheets: four-column matches, and the complete
selected source tab as literal cached values. Fill the first empty contributor
slot with EOSC Node BBMRI-ERIC, or append a contributor column when necessary.
Do not overwrite another contributor, duplicate existing tags, or treat a formula
with no cached result as an empty slot. Do not copy other worksheets or formulas.
Input workbooks and existing output paths MUST never be overwritten.

### EOSC-003: Persistent evidence and review coverage
Version-1 registries store append-only review decisions and explicit approvals.
Decision outcomes are match, rejected_pair, no_match, and unresolved. A rejected
pair excludes only recorded target comparisons. No-match coverage is limited to
explicitly reviewed EOSC IDs and their identity fingerprints; it is never global
proof of non-membership. Unresolved decisions may block further default research
only when missing information/human clarification prevents matching.

Each decision MUST carry stable review/subject IDs, Directory identity fingerprint,
per-target EOSC identity fingerprints, rationale, relation, evidence, caveats and
follow-up where relevant. Approval is independent and defaults to proposed.
Evidence-context dependencies explicitly name biobanks whose name/description/URL
were used. Inventory IDs alone MUST NOT invalidate institutional identity; changes
to declared context dependencies MUST invalidate the dependent review.

### EOSC-004: Incremental scheduling
Identical inputs and existing review coverage MUST NOT repeat AI research.
Unchanged match proposals waiting for approval are reused, not re-investigated.
New Directory identities queue uncovered comparisons. New/changed EOSC identity
records reopen only uncovered comparisons for unmapped identities; unchanged
rejected pairs remain covered. For mapped identities, new conservative exact-name
conflicts are queued and prevent ambiguous normal export; unrelated new members
do not trigger reanalysis. Status, source row, workbook formatting and irrelevant
metadata changes MUST NOT invalidate institutional identity.

Explicit unresolved/all scopes and case selection may reopen investigations.
A positive batch limit bounds case count, reports deferred work, and MUST NOT
mark omitted cases completed. Registry history remains available when an entity
is inactive; it is not counted merely because it previously matched.

The latest assessment for each target governs scheduling, including when stale;
older negative findings MUST NOT silently revive after a later match loses its
context validity. A later assessment clears an earlier resolved subject blocker.
An empty-coverage unresolved attempt is remembered separately from actual reviewed
comparisons, avoiding repeat research without inventing negative evidence.
Merely examining an alternative during a positive match is not a rejected pair.

### EOSC-005: Codex packets
Markdown and JSON packets MUST derive from one structured packet, include a
content fingerprint and source scope, stable cases, reason for inclusion,
previous decisions, target IDs, a deduplicated reference catalogue, current active
context and an explicit response template. Source text MUST be identified as
untrusted data, rendered without allowing embedded Markdown to become instructions.
Long context strings are explicitly excerpted with length and checksum evidence.
The reviewer must consult full Directory data if omitted context is material.
Do not include contact records or credentials.

Packet creation is read-only with respect to review coverage and approvals.
Instructions MUST restrict research to listed cases/targets, require primary
institutional/legal sources, distinguish affiliation from legal identity and
biobank responsibility, require explicit actual review coverage and context
dependencies, and forbid AI approval or direct Directory/registry modification.
Zero-case packets MUST explicitly instruct the reviewer not to repeat research.

### EOSC-006: Imports and approvals
Imports accept partial case results, validate packet integrity/scope, case IDs,
per-case prior-decision fingerprints and current identity/context evidence.
Unknown/duplicate cases, out-of-scope targets, stale evidence, invalid evidence
URLs/dates, missing positive evidence, approval fields and conflicting positive
targets MUST be rejected without mutating the input registry. Identical result
imports are idempotent. Unrelated case updates do not invalidate a packet's other
cases. Different results after the same case changed require a regenerated packet.

AI imports MUST remain proposals and preserve all prior evidence and approvals.
Only an explicit human approval operation with reviewer identity can approve
selected current matches. This operation MUST preserve caveats and provenance.
Conflicting targets require explicit curator resolution, never silent replacement.
Approved or conservative unique exact full-name matches may be exported; existing
reviews, including negative/stale records, MUST NOT be bypassed by automatic matching.
Non-current approved mappings are excluded and diagnosed.

### EOSC-007: Legacy migration and local artifacts
Migration of the local 1.0-proposal MUST preserve the complete original entries,
including all complex-case justifications and identifiers, as provenance. It
creates proposed, not implicitly approved, decisions. Only specific reviewed pairs
become coverage; the earlier broad screening must not fabricate comprehensive
negative findings. Inactive entries remain audit data. Context-dependent
abbreviated-name evidence retains its active biobank dependencies.

Normal operations write only explicitly requested new paths. Migration, import
and approval support validation-only dry runs and new registry destinations;
the operator chooses the latest version on subsequent runs. Local workbooks,
generated packets, cached snapshots, proposals and superpowers plans MUST NOT be
staged merely because this tool consumes them. A curated registry may be shared
only as an explicitly reviewed artifact without sensitive source data.
The Data Manager Manual is not an operator manual for this unrelated auxiliary tool.

### EOSC-008: Verification
Synthetic regression tests MUST cover source parsing/output integrity, unchanged
review reuse, scoped negatives, EOSC deltas, declared-context staleness, membership
vs identity, active inventory refresh, original variants and unique counts,
partial/idempotent/stale imports, approval separation, invalid identities,
case limits, literal output, no-overwrite paths and offline help.
Real-workbook smoke checks may use the existing local cache without forced refresh;
they MUST NOT modify source workbooks or grant production approvals.
