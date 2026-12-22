# Healthcare FHIR Pipeline

## Project Overview

An end-to-end healthcare data engineering pipeline that
extracts, transforms, validates, and loads synthetic FHIR
healthcare data into PostgreSQL for analytics and reporting.

## Source Dataset

- Source: Synthea
- Format: FHIR JSON
- Number of files: 114
- Total data size: 483.25 MiB
- Data classification: Synthetic healthcare data

## Technology Stack

- Python
- Pandas
- NumPy
- PostgreSQL
- Power BI
- Git
- Pytest
## Source Data Discovery

The Bronze dataset was explored using a reusable Python script
that processes FHIR JSON bundles individually, aggregates
resource counts, identifies unique patient IDs, handles
file-level exceptions, and performs record count reconciliation.

| Metric | Value |
|---|---:|
| Source JSON files | 114 |
| Dataset size | 483.25 MiB |
| Total FHIR entries | 161,528 |
| Distinct resource types | 24 |
| Unique patient IDs | 112 |
| Core resource entries | 119,138 |
| Failed files | 0 |
| Unclassified entries | 0 |
| Batch reconciliation | Passed |

### Resource Inventory

The resource inventory is available in
`docs/resource_inventory.csv`.

### Execution

Process a sample of 10 files:

    python scripts/explore_json.py --limit 10

Process the complete dataset:

    python scripts/explore_json.py

## Bronze to Staging Extraction

Implemented a reusable two-pass Python extraction pipeline
to process Synthea FHIR JSON bundles.

### Extraction Features

- Recursive JSON dictionary flattening.
- JSON serialization of nested arrays.
- Dynamic schema discovery.
- Resource-based CSV generation.
- File-by-file processing.
- Source data lineage tracking.
- Exception handling.
- Independent record count reconciliation.

### Extraction Results

| Metric | Value |
|---|---:|
| Source files | 114 |
| Source entries | 161,528 |
| Staging records | 161,528 |
| Staging tables | 24 |
| Record count difference | 0 |
| Independent reconciliation | Passed |

### Execution

Extract the complete dataset:

    python scripts/json_to_table.py

Verify staging tables:

    python scripts/verify_staging.py

## Staging Data Profiling

Developed a reusable Python data profiling solution to assess
the completeness, uniqueness, cardinality and observed data
types of all staging tables.

### Profiling Results

| Metric | Value |
|---|---:|
| Tables profiled | 24 |
| Records profiled | 161,528 |
| Table columns profiled | 413 |
| Missing resource IDs | 0 |
| Duplicate resource IDs within tables | 0 |
| Mixed-type columns detected | 0 |
| Completely empty columns | 0 |

### Profiling Reports

- docs/column_profile.csv
- docs/resource_id_profile.csv
- docs/data_type_profile.csv

### Key Findings

- All resource IDs are populated and unique within their
  respective tables.
- Several fields have high missing-value percentages due to
  optional or alternative FHIR attributes.
- No mixed-type columns were detected by the profiling logic.
- Further business and FHIR validation is required.

### Execution

Profile all staging tables:

    python scripts/profile_data.py

Profile an individual resource:

    python scripts/profile_data.py --resource Patient