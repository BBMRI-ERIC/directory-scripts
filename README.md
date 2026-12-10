# BBMRI-ERIC Directory Scripts

This repository contains the BBMRI-ERIC Directory data-quality checker and a
collection of exporters, reports, map generators, maintenance tools, analyses,
and reusable Python libraries built around the Directory.

The original and primary entry point is the data-quality checker:

```bash
python3 data-check.py
```

## Quick Start

```bash
pip3 install -r requirements.txt
python3 data-check.py
```

For authentication, cache behavior, Python compatibility, and common command
line options, see [Setup and common operation](docs/setup.md).

## Tool Families

If you maintain records for a National Node, start with **Data quality** to
find entries that need attention. Choose **Exports and reports** to get a
spreadsheet without changing any records. Use **Data maintenance** when you
intend to change records, or **Reusable Python modules** if you need to write
your own analysis instead of running a ready-made tool.

| Family | Main entry points | Documentation |
|---|---|---|
| Data quality | `data-check.py`, `checks/`, `qcheck-updater.py` | [Data quality](docs/data-quality.md) |
| Schema and vocabulary comparison | `directory-miabis-conformance.py` (metadata only) | [MIABIS comparison](docs/auxiliary-tools.md#directory-and-miabis-comparison) |
| Exports and reports | `exporter-*.py` | [Exporters](docs/exporters.md) |
| Maps and geospatial output | `geocoding.py`, `R-maps/` | [Maps](docs/maps.md) |
| Data maintenance and synchronization | `directory-tables-modifier.py`, updater/importer/sync tools | [Maintenance tools](docs/maintenance-tools.md) |
| Auxiliary analyses and utilities | `eosc-organisation-matcher.py`, search and statistics | [Auxiliary tools](docs/auxiliary-tools.md) |
| Reusable Python modules | `directory.py` and focused helper modules | [Libraries](docs/libraries.md) |

SO2 and MuCP survey tools are maintained on the separate
[survey-analysis branch](https://github.com/BBMRI-ERIC/directory-scripts/tree/survey-analysis/docs/surveys).

## Common Examples

Run the default quality checks and write an XLSX report:

```bash
python3 data-check.py -X results.xlsx
```

Email checks use DNS by default. See the [QC guide](docs/data-quality.md) for
the optional SMTP server check and how to disable outbound checks.

Export the main Directory entities:

```bash
python3 exporter-all.py -X directory.xlsx
```

Generate the GeoJSON used by the map framework:

```bash
python3 geocoding.py geocoding.config -o bbmri-directory-geojson
```

Every CLI provides its authoritative option list through `-h` or `--help`.

## Documentation Model

- `docs/` is user-facing documentation: installation, commands, inputs,
  outputs, examples, and operational safety warnings.
- [DEVELOPMENT.md](DEVELOPMENT.md) contains architecture and detailed
  functionality specifications for maintainers.
- [AGENTS.md](AGENTS.md) contains concise, non-negotiable implementation
  guardrails derived from those specifications.
- [R-maps/README.md](R-maps/README.md) contains the detailed R map workflow.

User documentation explains how to operate the current implementation. It is
not the canonical location for internal behavioral contracts.

## Development

Install test dependencies and run the suite:

```bash
pip3 install -r requirements-test.txt
pytest -q
```

Start with [the contributor instructions](AGENTS.md) and
[branch selection](DEVELOPMENT.md#branch-selection). They apply whether you
work by hand or with an assistant. [DEVELOPMENT.md](DEVELOPMENT.md) covers
architecture, testing expectations, and functionality specifications.
