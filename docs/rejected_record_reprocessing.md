# Rejected Record Reprocessing

## 1. Objective

Implement a controlled reprocessing workflow for rejected
FHIR Claim records while preserving source data, resource
identity, referential integrity and auditability.

## 2. Implementation

| File | Purpose |
|---|---|
| scripts/reprocess_claims.py | Controlled Claim monetary correction and reprocessing |
| tests/test_reprocess_claims.py | Automated recovery regression tests |
| scripts/run_quality_checks.ps1 | Integration with the existing quality workflow |

## 3. Reprocessing Workflow

1. Identify rejected records.
2. Review validation errors.
3. Prepare explicitly approved corrections.
4. Verify original values and source lineage.
5. Apply corrections to isolated record copies.
6. Rerun the existing transformation pipeline.
7. Reconcile accepted and rejected records.
8. Generate a reprocessing audit report.

## 4. Controlled Recovery Results

The main dataset contained zero rejected records.
Three synthetic QA Claim records were created to test
the recovery workflow.

| Metric | Before | After |
|---|---:|---:|
| Source records | 3 | 3 |
| Accepted records | 1 | 2 |
| Rejected records | 2 | 1 |
| Acceptance rate | 33.33% | 66.67% |
| Validation errors | 2 | 1 |

One invalid monetary amount was successfully corrected.

The unresolved patient reference remained rejected
because no verified correction was available.

## 5. Data Integrity Controls

- Original file fingerprint verification.
- Resource identifier preservation.
- Source lineage verification.
- Duplicate record prevention.
- Stale correction detection.
- Previously accepted record protection.
- Financial reconciliation.
- Referential integrity validation.

## 6. Financial Recovery Test

| QA metric | Value |
|---|---:|
| Initial accepted Claim amount | $28,576.10 |
| Recovered Claim amount | $28,576.10 |
| Final accepted Claim amount | $57,152.20 |

These amounts relate only to the isolated synthetic
QA fixture and are not included in the main database.

## 7. Repeatable Execution

Two separate reprocessing attempts produced identical
SHA-256 fingerprints for all four generated data files.

Each attempt retained its own unique identifier and
timestamp in the audit report.

## 8. Automated Regression Tests

| Test category | Tests passed |
|---|---:|
| Partial recovery | 1 |
| Complete recovery | 1 |
| Repeatable reprocessing | 1 |
| Invalid correction requests | 6 |
| Unsuccessful replacement | 1 |
| Total | 10 |

## 9. Exit Codes

| Exit code | Meaning |
|---|---|
| 0 | Complete recovery |
| 1 | Reprocessing failure |
| 2 | Partial recovery |

## 10. Execution

Run Claim reprocessing against an isolated working directory:

```powershell
python -m scripts.reprocess_claims --work-dir $qaReprocess
```

Run recovery regression tests:

```powershell
python -m pytest -v tests/test_reprocess_claims.py
```

Run the consolidated quality verification workflow:

```powershell
powershell.exe -NoProfile -File .\scripts\run_quality_checks.ps1
```

## 11. Final Regression Results

- Execution date: December 31, 2026.
- Combined regression suite: 43 tests.
- Quality verification stages: 5 of 5 passed.
- Execution duration: 88.25 seconds.
- Process exit code: 0.
- Overall quality status: PASSED.

## 12. Limitations

- Recovery implementation currently supports Claim monetary
  amount corrections only.
- Reviewer metadata does not constitute authenticated approval.
- Reprocessing does not automatically publish recovered
  records into the main Silver layer or PostgreSQL.
- Unresolved patient references require investigation.
- QA output files must remain outside the Git repository.

## 13. Conclusion

The controlled Claim recovery workflow successfully
demonstrated correction validation, repeatable reprocessing,
audit reporting and preservation of the main healthcare
dataset.