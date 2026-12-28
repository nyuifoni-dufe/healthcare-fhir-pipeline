# Incremental Ingestion and Source File Tracking

## 1. Overview

The Healthcare FHIR Data Engineering Pipeline supports
file-level incremental change detection using SHA-256
fingerprints and PostgreSQL processing checkpoints.

The implementation identifies new, modified, unchanged,
failed, interrupted, and missing source files.

When processing is required, the pipeline refreshes
the complete staging and Silver datasets to preserve
cross-file dependencies and relational integrity.

When all files are unchanged, extraction, transformation,
and PostgreSQL upsert operations are skipped.

## 2. Implementation Objectives

- Detect new and modified source files.
- Avoid unnecessary processing of unchanged files.
- Maintain successful processing checkpoints.
- Support recovery from failed or interrupted processing.
- Preserve previously successful source fingerprints.
- Maintain clinical and financial data integrity.
- Prevent overlapping incremental pipeline executions.
- Support repeatable pipeline execution.

## 3. Metadata Architecture

Database: healthcare_fhir_db

Healthcare schema: fhir

Operational metadata schema: fhir_metadata

Source tracking table: fhir_metadata.source_files

Operational metadata is separated from the eight core
healthcare tables.

## 4. Source Tracking Table

| Column | Data Type |
|---|---|
| source_file | TEXT |
| file_hash | VARCHAR(64) |
| file_size | BIGINT |
| processing_status | VARCHAR(20) |
| attempt_count | INTEGER |
| first_seen_at | TIMESTAMPTZ |
| last_attempt_at | TIMESTAMPTZ |
| last_successful_hash | VARCHAR(64) |
| last_successful_at | TIMESTAMPTZ |
| error_message | TEXT |

Primary key: source_file

The latest processing attempt and the last successful
processing checkpoint are maintained separately.

## 5. Access Control

The pipeline user receives only the permissions required
for source file tracking.

| Permission | Granted |
|---|---|
| Schema USAGE | Yes |
| Schema CREATE | No |
| SELECT | Yes |
| INSERT | Yes |
| UPDATE | Yes |
| DELETE | No |

The metadata schema and tracking table are created by
the PostgreSQL administrator.

## 6. Source File Fingerprinting

SHA-256 fingerprints are calculated directly from source
file contents.

Files are read in 1 MiB chunks to limit memory consumption.

File discovery, metadata comparison, and repeated manifest
verification are used to detect source file changes.

Windows-compatible metadata comparisons are implemented
using separate path-based and file-handle-based checks.

### Source Assessment Results

| Metric | Result |
|---|---:|
| Bronze source files | 114 |
| Generated fingerprints | 114 |
| Distinct fingerprints | 114 |
| Source size in bytes | 506724537 |
| Source size in MiB | 483.25 |
| Source integrity | PASSED |

## 7. Incremental File Classifications

| Classification | Description |
|---|---|
| NEW | Source file has never been registered |
| MODIFIED | Source differs from its successful checkpoint |
| UNCHANGED | Source matches its successful checkpoint |
| RETRY | Previous processing failed or was interrupted |
| MISSING | Previously tracked source file is absent |

New, modified, and retry files require processing.

Unchanged files do not require processing.

Missing source files are reported and block execution
until investigated.

## 8. Processing Status Lifecycle

Supported processing statuses:

- PROCESSING
- SUCCESS
- FAILED

A processing attempt is registered before extraction
and transformation begin.

Successful checkpoints are committed only after the
healthcare loading transaction and independent
reconciliation have completed successfully.

Failed processing attempts preserve the previous
successful fingerprint and timestamp.

Attempt numbers prevent stale processing attempts
from overwriting newer checkpoints.

## 9. Incremental Processing Workflow

1. Establish a PostgreSQL connection.
2. Acquire the incremental execution advisory lock.
3. Discover and fingerprint Bronze source files.
4. Retrieve source processing checkpoints.
5. Classify current source files.
6. Reconcile file classifications.
7. Check for missing or unsupported source files.
8. Skip execution if no processing is required.
9. Register pending processing attempts.
10. Refresh Bronze-to-Staging extraction.
11. Independently reconcile live staging records.
12. Execute Silver transformations in dependency order.
13. Perform independent Silver reconciliation.
14. Verify preservation of existing database primary keys.
15. Execute transactional PostgreSQL upserts.
16. Independently reconcile committed healthcare records.
17. Verify Bronze and Silver file integrity.
18. Commit successful source processing checkpoints.
19. Close the database connection and release the lock.

## 10. Live Staging Reconciliation

Live staging verification calculates expected records
directly from current Bronze FHIR Bundle entries.

It does not rely on the original static resource inventory.

| Metric | Result |
|---|---:|
| Verified source files | 114 |
| Verified staging tables | 24 |
| Expected source records | 161528 |
| Verified staging records | 161528 |
| Missing records | 0 |
| Unexpected records | 0 |
| Mismatched identities | 0 |
| Duplicate lineage records | 0 |
| Overall reconciliation | PASSED |

## 11. Integration Testing

Incremental processing tests use isolated synthetic
JSON files and uncommitted PostgreSQL tracking records.

| Test Category | Result |
|---|---|
| Source discovery | PASSED |
| SHA-256 fingerprinting | PASSED |
| New file detection | PASSED |
| Modified file detection | PASSED |
| Unchanged file detection | PASSED |
| Missing file detection | PASSED |
| Failed processing recovery | PASSED |
| Interrupted processing recovery | PASSED |
| Attempt count management | PASSED |
| Successful checkpoint preservation | PASSED |
| Stale processing attempt rejection | PASSED |
| Incremental repeat-run idempotency | PASSED |
| Transaction rollback | PASSED |

Total integration checks passed: 30

Synthetic tracking records retained: 0

Tracking record variance: 0

## 12. Incremental Execution Results

| Metric | First Execution | Second Execution |
|---|---:|---:|
| Source files discovered | 114 | 114 |
| Files requiring processing | 114 | 0 |
| Files skipped | 0 | 114 |
| Snapshot refresh | PASSED | SKIPPED |
| PostgreSQL upsert | PASSED | SKIPPED |
| Overall execution | PASSED | PASSED |

The repeated execution avoided reprocessing all
114 unchanged source files.

## 13. Independent Checkpoint Verification

| Metric | Result |
|---|---:|
| Tracked files | 114 |
| Successful files | 114 |
| Failed files | 0 |
| Processing files | 0 |
| Matching fingerprints | 114 |
| Total processing attempts | 114 |

## 14. Final Healthcare Data Reconciliation

| Metric | Result |
|---|---:|
| Verified healthcare tables | 8 |
| Silver records | 144760 |
| PostgreSQL records | 144760 |
| Matching records | 144760 |
| Missing records | 0 |
| Unexpected records | 0 |
| Mismatched records | 0 |
| Financial reconciliation | PASSED |
| Overall reconciliation | PASSED |

## 15. Execution Commands

### Create metadata infrastructure (administrator)

```powershell
& "C:\Program Files\PostgreSQL\16\bin\psql.exe" `
    -U postgres `
    -d healthcare_fhir_db `
    -W `
    -v ON_ERROR_STOP=1 `
    -f sql/create_ingestion_tracking.sql
```

### Source fingerprint verification

```powershell
python -m scripts.incremental --fingerprints-only
```

### Read-only incremental assessment

```powershell
python -m scripts.incremental
```

### Incremental integration testing

```powershell
python -m scripts.test_incremental
```

### Live staging verification

```powershell
python -m scripts.verify_incremental_staging
```

### Execute incremental processing

```powershell
python -m scripts.run_incremental --execute --batch-size 500
```

### Independent database reconciliation

```powershell
python -m scripts.verify_database_data
```

## 16. Implementation Scope and Limitations

- Incremental detection operates at the source file level.
- Pending files trigger a complete snapshot refresh rather
  than isolated file-level transformations.
- Nested Bronze source files are not currently supported.
- Source deletion and record deactivation are not implemented.
- Existing database keys must remain present in Silver.
- The tracking table maintains current checkpoints and
  attempt counts rather than a complete attempt history.
- Healthcare loading and checkpoint registration use
  separate committed transactions.
- If processing is interrupted after healthcare loading,
  idempotent reprocessing supports recovery.
- The advisory lock applies to the incremental runner.
  Standalone scripts must not execute concurrently.
- Live staging verification checks resource identities and
  lineage, not every individual source field.
- Modified, failed, and interrupted file scenarios have
  been tested using synthetic integration records.
- Performance improvements have not been benchmarked.

## 17. Completion Status

Source tracking infrastructure: PASSED

Source file fingerprinting: PASSED

Incremental integration testing: PASSED

Live staging reconciliation: PASSED

Initial incremental execution: PASSED

Incremental idempotency verification: PASSED

Independent checkpoint verification: PASSED

Final data reconciliation: PASSED

Day 19 technical implementation: COMPLETED