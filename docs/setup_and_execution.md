# Setup and Execution Guide

## 1. Prerequisites

- Python 3.14 (tested environment)
- PostgreSQL 16
- Git
- Windows PowerShell
- Power BI Desktop (optional for data processing)
- Synthea-generated FHIR JSON bundles

The following instructions assume execution from the
project root directory.

## 2. Python Environment

Create and activate a virtual environment:

```powershell
python -m venv .venv

.\.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt
```

## 3. Prepare Source Data

Generate or obtain synthetic FHIR JSON bundles from
Synthea and place them directly inside:

```text
data/bronze/
```

Do not mix non-bundle JSON files with source bundles.

The original project was tested with 114 JSON files.
Different Synthea datasets may produce different results.

## 4. Initialize PostgreSQL

These statements are intended for a fresh local
development environment.

Open psql as a PostgreSQL administrator:

```powershell
$psql = "C:\Program Files\PostgreSQL\16\bin\psql.exe"

& $psql -X -U postgres -d postgres -W
```

Create the pipeline account:

```sql
CREATE ROLE fhir_pipeline_user
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOREPLICATION
    NOBYPASSRLS;

SET password_encryption = 'scram-sha-256';

\password fhir_pipeline_user
```

Create the database and grant connectivity:

```sql
CREATE DATABASE healthcare_fhir_db;

GRANT CONNECT ON DATABASE healthcare_fhir_db
TO fhir_pipeline_user;
```

Connect to the new database:

```sql
\connect healthcare_fhir_db

CREATE SCHEMA fhir
AUTHORIZATION fhir_pipeline_user;

REVOKE ALL ON SCHEMA fhir FROM PUBLIC;

\q
```

## 5. Configure the Environment

Create a local `.env` file in the project root:

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=healthcare_fhir_db
DB_USER=fhir_pipeline_user
DB_SCHEMA=fhir
```

Passwords are not stored in this file.

The `.env` file is excluded from Git.

## 6. Deploy Database Schemas

### Administrative initialization

```powershell
& $psql `
    -X `
    -h localhost `
    -U postgres `
    -d healthcare_fhir_db `
    -W `
    -v ON_ERROR_STOP=1 `
    -f sql/create_ingestion_tracking.sql `
    -f sql/create_gold_schema.sql
```

### Create Silver and Gold tables

```powershell
& $psql `
    -X `
    -h localhost `
    -U fhir_pipeline_user `
    -d healthcare_fhir_db `
    -W `
    -v ON_ERROR_STOP=1 `
    -f sql/create_tables.sql `
    -f sql/create_gold_dimensions.sql `
    -f sql/create_gold_facts.sql `
    -f sql/create_gold_indexes.sql
```

These are initial deployment scripts, not repeatable
database migrations.

## 7. Verify Database Connectivity

```powershell
python -m scripts.database
```

Enter the pipeline database password when prompted.

## 8. Execute the Data Pipeline

Assess source files:

```powershell
python -m scripts.pipeline --mode assess
```

Execute ingestion, transformation and database loading:

```powershell
python -m scripts.pipeline --mode execute
```

Verify the processed datasets:

```powershell
python -m scripts.pipeline --mode verify
```

Incremental execution tracks source file changes.
A detected change triggers a controlled snapshot refresh.

## 9. Populate the Gold Layer

```powershell
& $psql `
    -X `
    -h localhost `
    -U fhir_pipeline_user `
    -d healthcare_fhir_db `
    -W `
    -v ON_ERROR_STOP=1 `
    -f sql/refresh_gold.sql
```

Gold refreshes are separate from Silver pipeline execution.

## 10. Export Gold Data

```powershell
python -m scripts.export_gold
```

Validate the generated CSV exports:

```powershell
python -m scripts.verify_gold_exports
```

## 11. Configure Reporting Access

Execute the reporting role creation script as a
PostgreSQL administrator:

```powershell
& $psql `
    -X `
    -h localhost `
    -U postgres `
    -d healthcare_fhir_db `
    -W `
    -v ON_ERROR_STOP=1 `
    -f sql/create_reporting_role.sql
```

The script creates a restricted reporting account and
prompts for its password.

Connect Power BI Desktop using:

| Setting | Value |
|---|---|
| Server | localhost:5432 |
| Database | healthcare_fhir_db |
| Username | fhir_reporting_user |
| Schema | fhir_gold |
| Connectivity mode | Import |

See [Power BI Reporting](power_bi_reporting.md)
for model relationships, DAX measures and report details.

## 12. Configure Non-Interactive Pipeline Authentication

The PowerShell pipeline wrapper requires a PostgreSQL
password file at:

```text
%LOCALAPPDATA%\HealthcareFHIR\credentials\pgpass.conf
```

Create the credentials directory outside the repository.

Use the PostgreSQL password-file format:

```text
localhost:5432:healthcare_fhir_db:fhir_pipeline_user:<password>
```

Replace the placeholder using a local text editor.
Escape special delimiter characters when necessary.

Restrict file and directory access using Windows
filesystem permissions.

Never commit or share this file. It contains a
plaintext database credential.

## 13. Execute Automated Quality Testing

```powershell
powershell.exe -NoProfile -File .\scripts\run_quality_checks.ps1
```

The complete workflow verifies:

- 43 automated regression tests.
- End-to-end pipeline integrity.
- Gold schema and data reconciliation.
- Gold CSV integrity and content.
- Reporting account permissions and metrics.

The workflow requires the configured pipeline password
file and interactive authentication for certain stages.

## 14. Refresh Sequence

When source data changes:

1. Execute the incremental pipeline.
2. Refresh the Gold layer.
3. Regenerate Gold CSV exports.
4. Run automated quality verification.
5. Refresh the Power BI report.

## 15. Reproducibility and Limitations

- Database initialization is intended for a fresh environment.
- Original datasets and Power BI files are not distributed.
- Exact project metrics depend on the input FHIR dataset.
- Python dependencies are not currently version-pinned.
- The setup sequence documents the implemented workflow;
  an independent installation from a fresh GitHub clone
  has not yet been verified.
- Production deployment requires additional security,
  infrastructure and operational controls.