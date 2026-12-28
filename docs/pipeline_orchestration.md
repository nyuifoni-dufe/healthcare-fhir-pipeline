# Pipeline Orchestration, Logging and Automation

## 1. Overview

The Healthcare FHIR Data Engineering Pipeline provides
centralized orchestration, structured execution logging,
non-interactive database authentication, and automated
pipeline execution.

Existing extraction, transformation, validation, loading,
and incremental processing modules are reused through a
centralized command-line interface.

## 2. Implementation Objectives

- Centralize pipeline execution.
- Generate unique pipeline run identifiers.
- Record structured execution logs.
- Track individual processing stages.
- Measure execution durations.
- Support successful and skipped executions.
- Detect processing failures.
- Support non-interactive database authentication.
- Enable unattended pipeline execution.
- Preserve healthcare data integrity.

## 3. Pipeline Components

| Component | Responsibility |
|---|---|
| scripts/pipeline.py | Centralized orchestration |
| scripts/pipeline_logging.py | Structured execution logging |
| scripts/run_incremental.py | Incremental processing |
| scripts/database.py | Database connectivity and authentication |
| scripts/run_pipeline.ps1 | Windows automation entry point |
| scripts/test_pipeline.py | Orchestration testing |
| logs/ | Local execution logs |

## 4. Execution Modes

| Mode | Description |
|---|---|
| ASSESS | Read-only incremental source assessment |
| EXECUTE | Execute incremental processing when required |
| VERIFY | Independently reconcile pipeline datasets |
| TEST | Structured logging demonstration |

The default orchestration mode is ASSESS.

## 5. Structured Logging

Each execution receives a unique UUID-based run identifier
and an individual JSON Lines log file.

Log naming convention:

pipeline_<run_id>.jsonl

### Logged Attributes

- UTC execution timestamp.
- Pipeline run identifier.
- Execution mode.
- Event type.
- Processing stage.
- Execution status.
- Execution duration.
- Aggregate operational metrics.
- Sanitized exception type.
- Successful, failed, and skipped stage counts.

### Supported Events

| Event | Description |
|---|---|
| RUN_STARTED | Pipeline execution initiated |
| STAGE_STARTED | Processing stage initiated |
| STAGE_FINISHED | Processing stage completed |
| RUN_FINISHED | Pipeline execution completed |

## 6. Execution Status Management

| Status | Description |
|---|---|
| RUNNING | Execution is active |
| SUCCESS | Execution completed successfully |
| FAILED | Execution encountered an error |
| SKIPPED | Processing was not required |

A skipped incremental execution is a successful
operational outcome and returns exit code zero.

## 7. Process Exit Codes

| Exit Code | Description |
|---|---|
| 0 | Successful or skipped execution |
| 1 | Processing failure |
| 2 | Invalid command-line arguments |
| 130 | User-interrupted execution |

Exit codes are propagated to calling automation systems.

## 8. Database Authentication

Two authentication methods are supported:

- Interactive password authentication.
- Non-interactive PostgreSQL password-file authentication.

Interactive authentication remains the default.

Non-interactive authentication uses:

FHIR_DB_AUTH=passfile

PGPASSFILE=<restricted local credential file path>

The password file is stored outside the Git repository
and OneDrive project directory.

The credential directory is protected by Windows
filesystem permissions.

The password file contains plaintext credentials and
must not be shared, committed, or included in logs.

Production deployments should use an approved secrets
management solution.

## 9. Automation Workflow

The PowerShell automation script performs the following:

1. Resolve the project directory.
2. Locate the Python virtual environment.
3. Verify credential file availability.
4. Configure non-interactive authentication.
5. Set the project working directory.
6. Execute the centralized pipeline.
7. Capture the Python process exit code.
8. Restore the original working directory.
9. Restore environment configuration.
10. Return the execution result.

## 10. Execution Commands

### Read-only assessment

```powershell
python -m scripts.pipeline --mode assess
```

### Incremental execution

```powershell
python -m scripts.pipeline --mode execute --batch-size 500
```

### Independent verification

```powershell
python -m scripts.pipeline --mode verify
```

### Automated assessment

```powershell
powershell.exe -NoProfile -File .\scripts\run_pipeline.ps1 -Mode assess
```

### Automated incremental execution

```powershell
powershell.exe -NoProfile -File .\scripts\run_pipeline.ps1 -Mode execute
```

### Automated verification

```powershell
powershell.exe -NoProfile -File .\scripts\run_pipeline.ps1 -Mode verify
```

## 11. Failure Handling

The orchestrator stops execution when a processing
stage encounters an exception or a subprocess returns
a non-zero exit code.

Structured logs record the failed stage and exception
type without storing raw exception messages.

Successful source checkpoints are only registered
after healthcare loading and independent reconciliation.

Failed checkpoint processing preserves previous
successful source fingerprints.

The incremental runner uses a PostgreSQL advisory lock
to prevent overlapping executions of that runner.

## 12. Orchestration Testing

| Test Category | Tests Passed |
|---|---:|
| Structured logging | 6 |
| Command-line mode dispatch | 4 |
| Exit codes and failure handling | 6 |
| Non-interactive authentication | 2 |
| Incremental orchestration | 3 |
| Total | 21 |

Orchestration tests use mocked components and temporary
files to avoid modifying production source data or
healthcare database records.

## 13. Regression Testing

| Test Category | Result |
|---|---|
| Silver validation | 12 passed |
| Pipeline orchestration | 21 passed |
| Combined pytest regression | 33 passed |
| Incremental integration checks | 30 passed |
| Overall regression testing | PASSED |

### Combined Regression Command

```powershell
python -m pytest -v tests/test_silver_validation.py scripts/test_pipeline.py
```

### Incremental Integration Command

```powershell
python -m scripts.test_incremental
```

## 14. Operational Execution Results

| Execution Mode | Successful Runs | Skipped Runs | Failed Runs |
|---|---:|---:|---:|
| TEST | 1 | 0 | 0 |
| ASSESS | 2 | 0 | 0 |
| EXECUTE | 0 | 4 | 0 |
| VERIFY | 4 | 0 | 0 |
| Total | 7 | 4 | 0 |

Total observed completed runs: 11.

### Representative Automated Execution Results

| Mode | Duration | Exit Code |
|---|---:|---:|
| Assessment | 0.996 seconds | 0 |
| Incremental execution | 1.241 seconds | 0 |
| Verification | 42.422 seconds | 0 |
| Final verification | 61.981 seconds | 0 |

These are individual observed execution durations,
not controlled performance benchmarks.

## 15. Incremental Checkpoint Preservation

| Metric | Result |
|---|---:|
| Original tracking records | 114 |
| Final tracking records | 114 |
| Synthetic records retained | 0 |
| Tracking record variance | 0 |
| Overall verification | PASSED |

## 16. Final Healthcare Data Verification

| Metric | Result |
|---|---:|
| Healthcare tables | 8 |
| Database columns | 134 |
| Database constraints | 90 |
| Database indexes | 20 |
| Healthcare records | 144760 |
| Overall automated verification | PASSED |

## 17. Security and Implementation Limitations

- Generated JSONL logs are excluded from Git.
- Database passwords are excluded from source code.
- Structured logs contain operational metadata rather than
  raw healthcare records or exception messages.
- Existing standalone script console output is not
  subject to the same structured logging restrictions.
- Logging is local and does not provide centralized
  monitoring or alerting.
- Abrupt process termination or logging failures may
  leave incomplete execution logs.
- The advisory lock protects incremental runner executions.
  Standalone scripts must not execute concurrently.
- Non-interactive authentication uses a restricted local
  plaintext password file.
- No recurring scheduled task has been registered.
- Orchestration failure scenarios are tested using mocks.
- A complete live pending-file refresh through the newly
  logged runner has not yet been retested.

## 18. Completion Status

Centralized pipeline orchestration: PASSED

Structured logging: PASSED

Stage duration tracking: PASSED

Non-interactive authentication: PASSED

Automated pipeline execution: PASSED

Orchestration testing: PASSED

Regression testing: PASSED

Incremental checkpoint preservation: PASSED

Final automated verification: PASSED

Day 20 technical implementation: COMPLETED