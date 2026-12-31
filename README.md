# Healthcare FHIR Data Engineering Pipeline

## Project Overview

An end-to-end healthcare data engineering project that
extracts, transforms, validates and loads synthetic FHIR
healthcare data into PostgreSQL for analytical reporting
using Power BI.

The project implements a layered Bronze, Silver and Gold
architecture, incremental ingestion, dimensional modeling,
data quality testing, financial reconciliation and
controlled rejected record reprocessing.

## Key Project Results

| Metric | Result |
|---|---:|
| Source JSON files | 114 |
| Source data size | 483.25 MiB |
| Staging resource types | 24 |
| Staging records | 161,528 |
| Core FHIR resource types transformed | 7 |
| Silver records | 144,760 |
| Silver relational tables | 8 |
| Gold dimension tables | 5 |
| Gold fact tables | 7 |
| Total Gold records | 176,357 |
| Automated regression tests | 43 |
| Power BI report pages | 3 |
| Silver-to-database reconciliation differences | 0 |

These results represent the tested synthetic dataset.
Results may differ when another dataset is processed.

## System Architecture

```mermaid
flowchart LR
    A["FHIR JSON"] --> B["Bronze"]
    B --> C["Staging"]
    C --> D["Silver"]
    D --> E["PostgreSQL"]
    E --> F["Gold"]
    F --> G["Power BI"]
    F --> H["CSV Exports"]

    C -.-> I["Data Quality"]
    D -.-> I
    E -.-> I
    F -.-> I

    D --> J["Rejected Records"]
    J --> K["Isolated Recovery"]

    style B fill:#F5D0A9,color:#0F172A
    style D fill:#E5E7EB,color:#0F172A
    style F fill:#FDE68A,color:#0F172A
    style G fill:#FEF3C7,color:#0F172A
```

See [Detailed System Architecture](docs/architecture.md).

## Technology Stack

| Category | Technologies |
|---|---|
| Programming | Python, SQL, PowerShell |
| Data processing | Pandas, NumPy, JSON, CSV |
| Database | PostgreSQL 16 |
| Data modeling | Relational and dimensional modeling |
| Business intelligence | Power BI, DAX |
| Testing | Pytest, SQL validation |
| Version control | Git |

## Source Dataset

The project uses synthetic healthcare records generated
by Synthea in HL7 FHIR JSON format.

Core resources include:

- Patient
- Encounter
- Observation
- Condition
- Procedure
- Claim
- ExplanationOfBenefit

Observation components are extracted into a separate
relational table.

The original source and generated datasets are excluded
from Git.

## Data Engineering Capabilities

### Ingestion and Transformation

- FHIR JSON bundle extraction.
- Source schema profiling.
- Reusable data validation rules.
- Source-to-target mapping.
- Nested JSON normalization.
- Reference resolution.
- Rejected record and warning reporting.

### Database Engineering

- Transactional bulk loading.
- Primary and foreign key enforcement.
- Composite relationship constraints.
- PostgreSQL upserts.
- Supporting database indexes.
- Exact monetary reconciliation.

### Pipeline Automation

- SHA-256 source file tracking.
- Incremental change detection.
- Controlled snapshot reprocessing.
- Structured JSON execution logging.
- Failure detection and retry handling.
- Independent pipeline verification.

### Data Quality and Security

- 43 automated regression tests.
- Silver-to-PostgreSQL reconciliation.
- Gold schema and data verification.
- CSV content and fingerprint verification.
- Least-privilege reporting account.
- Isolated rejected Claim recovery with an audit trail.

## Power BI Analytics

Three interactive Power BI report pages were developed
using the PostgreSQL Gold dimensional model.

### 1. Healthcare Analytics Overview

Patient demographics, encounter volume, encounter types
and historical utilization trends.

![Healthcare Analytics Overview](reports/screenshots/healthcare_overview.png)

### 2. Clinical Analytics

Clinical observations, observation components,
conditions and procedures.

![Clinical Analytics](reports/screenshots/clinical_analytics.png)

### 3. Financial Analytics

Healthcare claims, explanation of benefits, payment
categories and financial trends.

![Financial Analytics](reports/screenshots/financial_analytics.png)

## Analytical Results

| Metric | Verified value |
|---|---:|
| Total patients | 112 |
| Patients with encounters | 112 |
| Total encounters | 7,548 |
| Average encounter duration | 379.28 minutes |
| Total observations | 60,184 |
| Total observation components | 25,622 |
| Total conditions | 4,017 |
| Total procedures | 19,245 |
| Total claims | 14,016 |
| Total claim amount | $21,882,466.81 |
| Total EOB records | 14,016 |
| Total EOB payments | $17,023,715.89 |

All 12 reporting metrics were independently reconciled
against PostgreSQL.

These financial values represent synthetic healthcare
data and do not represent actual healthcare expenditure.

## Project Structure

```text
healthcare_fhir_pipeline/
├── config/          # Centralized validation configuration
├── data/            # Local Bronze, staging, Silver and Gold data
├── docs/            # Architecture and technical documentation
├── logs/            # Local structured execution logs
├── notebooks/       # Exploratory analysis
├── reports/         # Power BI report and dashboard screenshots
├── scripts/         # Python and PowerShell processing modules
├── sql/             # Database schemas and transformation scripts
├── tests/           # Automated regression tests
├── .gitignore
├── README.md
└── requirements.txt
```

## Getting Started

### Prerequisites

- Python
- PostgreSQL 16
- PowerShell
- Synthetic FHIR JSON data
- Power BI Desktop for interactive reporting

### Install Python Dependencies

```powershell
python -m venv .venv

.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
```

Database provisioning, local environment configuration
and source data preparation are required before running
the pipeline.

See [Setup and Execution Guide](docs/setup_and_execution.md).

### Pipeline Execution

```powershell
python -m scripts.pipeline --mode assess

python -m scripts.pipeline --mode execute

python -m scripts.pipeline --mode verify
```

### Automated Quality Verification

```powershell
powershell.exe -NoProfile -File .\scripts\run_quality_checks.ps1
```

## Technical Documentation

| Document | Description |
|---|---|
| [Architecture](docs/architecture.md) | End-to-end system design |
| [Data Dictionary](docs/data_dictionary.md) | Table and column definitions |
| [Source-to-Target Mapping](docs/source_to_target_mapping.md) | FHIR transformation mapping |
| [Entity Relationship Diagram](docs/entity_relationship_diagram.md) | Silver relational model |
| [Gold Data Model](docs/gold_data_model.md) | Analytical dimensional model |
| [Incremental Ingestion](docs/incremental_ingestion.md) | Source change detection |
| [Pipeline Orchestration](docs/pipeline_orchestration.md) | Execution and automation |
| [Power BI Reporting](docs/power_bi_reporting.md) | Report design and metrics |
| [Data Quality Testing](docs/automated_data_quality_testing.md) | Validation results |
| [Rejected Record Reprocessing](docs/rejected_record_reprocessing.md) | Controlled record recovery |
| [Development Log](docs/development_log.md) | Detailed project development history |

## Security and Project Boundaries

- The project uses synthetic healthcare data.
- Database credentials and generated datasets remain local.
- Power BI uses a restricted reporting account.
- The Power BI file containing imported data is excluded
  from Git; dashboard screenshots are provided instead.
- Gold refreshes and Power BI refreshes are separate
  operations.
- Rejected Claim recovery produces isolated candidate
  outputs rather than automatically publishing corrections.

This project demonstrates data engineering practices in
a local development environment. It is not a certified
production healthcare system.

## Final Project Acceptance

The project completed final acceptance testing on
December 31, 2026.

- 43 automated regression tests passed.
- All 5 quality verification stages passed.
- Zero Silver-to-database reconciliation differences.
- All 114 unchanged source files successfully skipped.
- Repository packaging verified through a local clone.

See [Final Acceptance Report](docs/final_acceptance_report.md)
for complete results and documented limitations.


## Author

Nyuifoni Ngo

Healthcare Data Engineering Portfolio Project