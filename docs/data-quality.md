# Data quality checks

`data-check.py` is the repository's primary tool. It loads the Directory,
runs checks from `checks/`, and writes warnings to stdout and optionally XLSX.

QC loads executable plugins from the checkout's own `checks/` directory, not
from the input or working directory. Remote URL checks connect directly to
public HTTP/HTTPS destinations on standard ports, verify HTTPS certificates,
and recheck every redirect. Private links, credential-bearing URLs and
nonstandard ports are not probed. Each lookup has a 20-second overall deadline;
disable remote checks with `-r` if outbound traffic is not appropriate.
Email checks query the domain's DNS mail-exchanger (MX) records by default.
For a stronger check, run `python3 data-check.py --check-email-smtp` from a
machine that allows outbound TCP port 25. After a successful MX lookup, QC
tries the advertised public mail servers in preference order and waits for an
SMTP service-ready greeting. It sends neither a recipient address nor a message.

A greeting confirms the domain has a reachable mail server; it does not verify
that a particular mailbox exists. Missing or null MX records produce
`CTF:EmailUnreachable` (WARNING) and no connection. If DNS times out, the
result is unknown and QC skips SMTP. If MX records exist but no server greets
the runner, QC reports `CTF:EmailSmtpUnconfirmed` (INFO): outbound port 25 may
be blocked locally. Checks are cached by domain rather than repeated per
contact. `--disable-checks-remote emails` or `-r` disables **both** network
steps even with `--check-email-smtp`; local checks still run.

## Data-quality framework and Data Manager Manual

The executable framework in this repository and the published
[BBMRI-ERIC Directory Data Manager's Manual](https://zenodo.org/doi/10.5281/zenodo.2583446)
serve different, connected purposes. The manual is also available through the
[Help page in the BBMRI-ERIC Directory](https://directory.bbmri-eric.eu/ERIC/pages/#/Help),
which is the normal public entry point.

- `data-check.py`, the plugins in `checks/`, and their tests define and execute
  the actual validation behavior. The implementation is authoritative for what
  is checked, which warning IDs are emitted, and which fix proposals are
  generated.
- The Data Manager Manual explains the Directory fields and the checks to data
  managers. Its "Data quality framework" chapter is generated from plugin code
  and `CHECK_DOCS` metadata, then combined with reviewed manual overrides.
- The documentation generator also adds references from Directory attributes
  in the manual to the checks that use them. This connects field-entry guidance
  with the relevant validation rules.
- The manual does not run checks or modify Directory data. Conversely, adding
  or changing a check here does not update the published manual automatically.

When check behavior, warning text, fields, severity, or remediation guidance
changes, update the implementation and `CHECK_DOCS` here, regenerate the manual
from the sibling `BBMRI-ERIC-Directory-Data-Manager-Manual` repository, inspect
the generated chapter and field references, and only then synchronize the
reviewed manual sources and publish the updated PDF. For BBMRI-ERIC internal
editors, the
[Overleaf authoring project](https://www.overleaf.com/project/697dfc6afe719b05d2c3c35b)
is used to maintain and synchronize the manual sources; access is restricted to
authorized collaborators.

### Regenerating The Manual

With both repositories cloned side by side, run from the manual repository:

```bash
python3 scripts/lint_check_ids.py --write-report
python3 scripts/generate_checks_docs.py --checks-dir ../directory-scripts/checks
latexmk -pdf -xelatex BBMRI-ERIC-Directory-Data-Manager-Manual.tex
```

The first command only reports IDs; inspect its diagnostics rather than using
`--fix` blindly. It writes `checks-id-map.json`; that report is not produced by
the documentation generator itself.

Review `checks-cache.json`, `checks-merged.json`, `checks-id-map.json`,
`CHECKS.md`, `checks-doc.tex`, and the attribute-to-check references in the main
TeX source. Preserve reviewed overrides, but check that they do not mask changed
implementation semantics. Inspect the rebuilt PDF and commit the manual sources
separately from any changes here. Regeneration does not publish a new PDF to
Zenodo or synchronize Overleaf automatically.

The current collection-category checks use the Directory ontology names
`Biological samples` and `Clinical dataset`, and recognize `Body image`,
`Whole slide image`, `Photo image`, and the deprecated `IMAGING_DATA` category
for imaging. Retired `BIOLOGICAL_SAMPLES` and `MEDICAL_RECORDS` codes no longer
satisfy those checks; warning identifiers remain unchanged.

## Dataset And Service Vocabulary Changes

`VOC:DeprecatedValue` reports **ERROR** for explicitly deprecated values in
`Collections.data_categories` and `Services.serviceTypes`. The API may still
accept them. Services retain their own entity identity, owning Node and owner
withdrawal scope. This check generates no automatic fixes.

```bash
python3 data-check.py -v -X qc.xlsx
python3 data-check.py -v --refresh-vocabulary-reference -X qc.xlsx
python3 data-check.py --offline-reference -r -X qc.xlsx
```

`--offline-reference` prohibits network reads for schema/vocabulary references
only. Entity loading and other remote plugins retain their existing options;
`-r` disables normal remote-check plugins, not entity retrieval. Reference refresh
does not purge entity caches. References are cached separately by target/schema/
tables. `--vocabulary-guidance path/to/guidance.json` selects other reviewed advice.

QC prints code/guidance revisions, reference revisions and available instance
metadata once. The **QC development baseline** names the software commit and
model/vocabulary commits used to develop the rules and Manual guidance. These
references are authoritative for that edition, not claims about the version
installed on a particular server. The separately labelled **Directory observation**
describes the instance or cached snapshot being checked. Older guidance without
a recorded software commit reports that omission explicitly.
One combined compatibility message is WARNING if any known
component is older, INFO if differences are newer only, and absent if equal.
Unknown/divergent versions are unverified. Newer software plus an older model is
one WARNING. INFO is visible without `-v`. Nothing is repeated per finding or
in XLSX; unsupported paths have separate reduced-coverage diagnostics, while
other checks continue.

Master updates produce installable software releases, not automatic installation.
Data managers apply model/ontology migrations separately; software commit alone
does not identify live vocabularies. Cached dates are not fresh production checks
or deployment dates. Guidance is used only when relevant definitions match its
reviewed fingerprints. Unrelated new terms do not invalidate advice. IMAGING_DATA
does not justify every image type, and Other does not automatically mean Other
sample-derived dataset. Absent retired names in old snapshots are reported as
reference/snapshot uncertainty, not invented deprecation errors. Invalid optional
guidance suppresses unsupported advice, not independently supported checks.
Local diagnostics support `--suppress-validation-warnings`.

Details belong in the Manual's **Recent changes and migration guidance** section.
Use the [public Manual DOI](https://zenodo.org/doi/10.5281/zenodo.2583446); new
sections are unavailable publicly until the revised edition is published. Normal
QC does not run the separate
[MIABIS implementation comparison](auxiliary-tools.md#directory-and-miabis-comparison).

For Manual maintenance, run this from directory-scripts as well as regenerating
the check catalogue:

```bash
python3 scripts/validate_manual_guidance.py \
  --manual-root ../BBMRI-ERIC-Directory-Data-Manager-Manual
```

It checks labels, advice fingerprints and overall source/version context. Changed
fingerprints require prose review; passing does not certify scientific meaning.

## Running checks

Run the default suite:

```bash
python3 data-check.py
```

Purge all QC caches and write an XLSX report:

```bash
python3 data-check.py --purge-all-caches -X results.xlsx
```

Refresh only the Directory cache and suppress normal stdout:

```bash
python3 data-check.py -v --purge-cache directory -N -X results.xlsx
```

Inspect only withdrawn content:

```bash
python3 data-check.py --only-withdrawn -X withdrawn.xlsx
```

Enable ORPHA/ICD-10 crosswalk checks:

```bash
python3 data-check.py -O en_product1.xml
```

Use `--disable-checks-all-remote` or `--disable-checks-remote emails` when
remote validation must be disabled. Local syntax, placeholder-domain, and
country-suffix email checks remain active.

For common authentication, cache, scope, and emergency options, see
[Setup and common operation](setup.md).

## Warning suppressions

Reviewed false positives can be recorded in `warning-suppressions.json`. The
recommended structured entries contain `check_id`, `entity_id`, optional
`entity_type`, warning/fix suppression flags, a reason, ownership metadata, and
optional expiry or ticket information.

Manage entries through the CLI rather than editing them casually:

```bash
python3 warning-suppressions-manage.py list
python3 warning-suppressions-manage.py add --check-id FT:KAnonViolation \
  --entity-id ENTITY_ID --entity-type COLLECTION --reason "..." \
  --added-by USER
python3 warning-suppressions-manage.py validate
python3 warning-suppressions-manage.py prune-stale --dry-run
```

Suppressions can hide warnings, attached fix proposals, or both. Debug mode
lists suppressed warning IDs, entity IDs, and available reasons. Prefer fixing
a deterministic check over suppressing a reproducible logic error.

## QC-derived updates

Some warnings carry structured fix proposals. Export, inspect, dry-run, and
apply them with:

```bash
python3 data-check.py -U qc-updates.json -r -N
python3 qcheck-updater.py -i qc-updates.json -s BBMRI-CZ --list
python3 qcheck-updater.py -i qc-updates.json -s BBMRI-CZ -n --module AP
python3 qcheck-updater.py -i qc-updates.json -s BBMRI-CZ --module AP --force
```

Dry-run follows the same per-update review path as apply but stops before
writing. During interactive review, `y` approves, `n` skips, and `i` records the
proposal as a reviewed false positive. The updater verifies advisory checksums
and compares the live value with the value observed when the plan was created.

Apply updates only when the Directory staging area is the authoritative source.
If it is synchronized from another system, fix that primary system instead.

## Fact-sheet checks

Fact-sheet QC reports:

- presence and uniqueness of all-star aggregate rows
- presence, completeness, and duplication of all-but-one-star marginal rows
- individual marginal bounds against the all-star row
- exact all-star comparisons with collection sample and donor totals
- all-star comparisons with sample and donor order-of-magnitude intervals
- donor k-anonymity warnings using the current public-data baseline of `k=10`

Marginal rows are compared independently and are never summed to reconstruct a
collection total. The normative behavior is in the
[fact-sheet aggregation specification](../DEVELOPMENT.md#fact-sheet-aggregation-specification).

## AI-reviewed findings

Normal QC runs consume committed findings from `ai-check-cache/`; they do not
call a model. Deterministic regex and heuristic checks belong in normal plugins,
not in that cache. Use the [live AI review checklist](../skills/run-ai-checks/SKILL.md) only when a live,
model-assisted review and cache refresh is intentionally requested.

## Check documentation

Checks with non-obvious behavior carry `CHECK_DOCS` metadata in their plugin
source. After changing check behavior or metadata, regenerate and inspect the
[Directory Data Manager's Manual](https://zenodo.org/doi/10.5281/zenodo.2583446)
source output as described in
[DEVELOPMENT.md](../DEVELOPMENT.md#check-documentation-metadata).
