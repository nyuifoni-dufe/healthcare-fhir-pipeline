# PostgreSQL Upsert and Idempotency

## 1. Overview

The Healthcare FHIR Data Engineering Pipeline supports
transactional PostgreSQL upserts to enable safe data
reprocessing and idempotent pipeline execution.

The implementation prevents duplicate records, updates
changed records, preserves unchanged records, and retains
existing records that are absent from incoming datasets.

## 2. Upsert Objectives

- Prevent duplicate database records.
- Insert newly discovered records.
- Update existing records when source values change.
- Avoid unnecessary updates to unchanged records.
- Preserve existing records absent from incoming datasets.
- Maintain referential integrity.
- Preserve financial precision.
- Support repeatable pipeline execution.
- Ensure transactional consistency.

## 3. Conflict Key Strategy

Each table uses its primary key to identify conflicting
records during an upsert operation.

| Table | Conflict Key |
|---|---|
| patients | patient_id |
| encounters | encounter_id |
| observations | observation_id |
| observation_components | observation_id, component_index |
| conditions | condition_id |
| procedures | procedure_id |
| claims | claim_id |
| explanation_of_benefits | eob_id |

The observation components table uses a composite
primary key to uniquely identify individual components.

## 4. Record Classification

Incoming records are classified into three categories.

| Classification | Description |
|---|---|
| Inserted | Incoming primary key does not exist in the database |
| Updated | Primary key exists, but one or more non-key values differ |
| Unchanged | Primary key and all non-key values match |

Existing database records absent from incoming datasets
are retained.

PostgreSQL IS DISTINCT FROM is used for NULL-safe
comparison of incoming and existing values.

## 5. Upsert Processing Workflow

1. Validate Silver datasets.
2. Generate source file fingerprints.
3. Establish a PostgreSQL transaction.
4. Verify database schema and constraints.
5. Acquire appropriate table locks.
6. Create temporary staging tables.
7. Load incoming records into staging tables.
8. Reject duplicate incoming primary keys.
9. Classify incoming records.
10. Execute INSERT ON CONFLICT DO UPDATE.
11. Verify incoming records against database records.
12. Reconcile financial amounts.
13. Reconcile database record counts.
14. Verify source file fingerprints.
15. Commit the transaction.

Parent tables are processed before dependent child tables
to preserve referential integrity.

Any processing or reconciliation failure triggers
transaction rollback.

## 6. Execution Commands

### Pre-load validation

```powershell
python -m scripts.load
```

### Initial database load

```powershell
python -m scripts.load --execute
```

The initial loading mode requires empty target tables.

### PostgreSQL upsert

```powershell
python -m scripts.load --execute --upsert --batch-size 500
```

### Repeated upsert with an alternative batch size

```powershell
python -m scripts.load --execute --upsert --batch-size 250
```

### Upsert integration testing

```powershell
python -m scripts.test_database_upserts
```

### Independent data reconciliation

```powershell
python -m scripts.verify_database_data
```

## 7. Integration Testing

| Test Category | Result |
|---|---|
| Upsert integration scenarios | 9 passed |
| New record insertion | PASSED |
| Existing record updates | PASSED |
| Unchanged record detection | PASSED |
| Existing record retention | PASSED |
| Patient value update | PASSED |
| Observation component value update | PASSED |
| Duplicate incoming record rejection | PASSED |
| Synthetic test record cleanup | PASSED |

All synthetic integration test records were rolled back.

## 8. Idempotency Verification

The complete Silver dataset was processed twice using
different batch sizes.

| Metric | First Execution | Second Execution |
|---|---:|---:|
| Batch size | 500 | 250 |
| Tables processed | 8 | 8 |
| Incoming records | 144760 | 144760 |
| Original database records | 144760 | 144760 |
| Inserted records | 0 | 0 |
| Updated records | 0 | 0 |
| Unchanged records | 144760 | 144760 |
| Verified incoming records | 144760 | 144760 |
| Final database records | 144760 | 144760 |
| Transaction status | COMMITTED | COMMITTED |
| Overall verification | PASSED | PASSED |

Both executions produced consistent database results.

## 9. Independent Data Reconciliation

| Metric | Result |
|---|---:|
| Verified tables | 8 |
| Silver records | 144760 |
| Database records | 144760 |
| Matching records | 144760 |
| Missing records | 0 |
| Unexpected records | 0 |
| Mismatched records | 0 |
| Financial reconciliation | PASSED |
| Overall reconciliation | PASSED |

## 10. Financial Integrity

Financial amounts are stored and reconciled using exact
decimal arithmetic.

| Financial Resource | USD Total |
|---|---:|
| Claim | 21882466.81 |
| ExplanationOfBenefit | 17023715.88800000058655 |

Financial variance: 0.

## 11. Implementation Scope and Limitations

- Upsert operations do not delete existing records.
- Incoming changed values replace existing values.
- Historical resource version arbitration is not implemented.
- Components absent from incoming datasets are retained.
- Referential integrity violations trigger transaction rollback.
- Performance benchmarking has not yet been conducted.
- File-level incremental ingestion will be implemented
  separately.

## 12. Completion Status

PostgreSQL upsert implementation: PASSED

Integration testing: PASSED

Idempotency verification: PASSED

Independent data reconciliation: PASSED

Financial reconciliation: PASSED

Day 18 technical implementation: COMPLETED