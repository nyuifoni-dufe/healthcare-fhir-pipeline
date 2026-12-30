# Automated Data Quality Testing

## 1. Objective

Implement a repeatable data quality verification workflow
covering source data, Silver transformations, PostgreSQL,
Gold dimensional models, CSV exports and reporting access.

## 2. Quality Testing Components

| File | Purpose |
|---|---|
| sql/test_gold_quality.sql | Validate Gold completeness and dimension labels |
| scripts/verify_gold_exports.py | Validate CSV structure, fingerprints and database contents |
| sql/test_reporting_access.sql | Verify reporting account permissions |
| scripts/run_quality_checks.ps1 | Execute the consolidated quality testing workflow |

## 3. Regression Testing Results

- Automated pytest tests: 33 passed.
- Pipeline verification stages: 6 passed.
- Silver records reconciled: 144,760.
- Missing records: 0.
- Unexpected records: 0.
- Mismatched records: 0.
- Financial reconciliation: PASSED.

## 4. Gold Data Quality Results

| Validation | Result |
|---|---|
| Silver-to-Gold table completeness and counts | PASSED |
| Clinical code display name accuracy | PASSED |
| Claim type display name accuracy | PASSED |
| Total additional Gold quality checks | 10 passed |

## 5. Gold CSV Verification

- Dimension tables: 5.
- Fact tables: 7.
- Dimension records: 31,709.
- Fact records: 144,648.
- Total exported records: 176,357.
- Manifest validation: PASSED.
- SHA-256 integrity validation: PASSED.
- PostgreSQL content reconciliation: PASSED.

## 6. Controlled Failure Testing

Failure testing was performed using isolated temporary CSV
copies without modifying the original exports or database.

| Test scenario | Expected exit code | Observed exit code |
|---|---:|---:|
| Missing CSV file | 1 | 1 |
| Modified CSV fingerprint | 1 | 1 |
| Modified CSV with updated manifest fingerprint | 1 | 1 |
| Restored CSV exports | 0 | 0 |

The database reconciliation check detected modified data
even when its updated SHA-256 fingerprint matched the
manifest.

## 7. Reporting Account Security

- Reporting account: fhir_reporting_user.
- Default read-only configuration: Enabled.
- Readable Gold tables: 12.
- Writable Gold tables: 0.
- Silver schema access: Restricted.
- Metadata schema access: Restricted.
- Administrative privileges: Restricted.

## 8. Financial Reconciliation

| Metric | Verified value |
|---|---:|
| Total Claims | 14,016 |
| Total Claim Amount | $21,882,466.81 |
| Total EOB Records | 14,016 |
| Total EOB Payments | $17,023,715.89 |

Monetary reporting values are displayed to two decimal places.
PostgreSQL retains the original numeric precision.

## 9. Automated Execution

Run the complete quality verification workflow:

```powershell
powershell.exe -NoProfile -File .\scripts\run_quality_checks.ps1
```

The workflow stops immediately if a validation stage fails.

## 10. Final Execution Results

- Verification date: December 30, 2026.
- Successful quality stages: 5 of 5.
- Execution duration: 155.88 seconds.
- Process exit code: 0.
- Overall quality status: PASSED.

## 11. Limitations

- Database authentication requires passwords when prompted.
- CSV verification uses exact byte comparisons and in-memory
  reference exports.
- CSV verification should not run concurrently with exports.
- Controlled failure scenarios are executed separately.
- Power BI refresh and dashboard KPI comparisons remain manual.
- Reporting permission tests are not a comprehensive security audit.

## 12. Conclusion

The automated quality verification workflow successfully
validated the healthcare data pipeline across its data
processing, analytical and reporting layers without
modifying source or database records.