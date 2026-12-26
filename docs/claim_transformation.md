# Claim Resource Transformation

## 1. Overview

The Claim transformation pipeline converts staged FHIR
Claim resources into validated relational financial
Silver records.

## 2. Input Datasets

- `data/staging/Claim.csv`
- `data/silver/patients.csv`

## 3. Output Datasets

| Dataset | Records | Columns |
|---|---:|---:|
| claims.csv | 14,016 | 22 |
| claims_rejected.csv | 0 | 27 |
| claims_warnings.csv | 0 | 6 |

## 4. Transformation Results

| Metric | Result |
|---|---:|
| Source records | 14,016 |
| Accepted records | 14,016 |
| Rejected records | 0 |
| Validation errors | 0 |
| Validation warnings | 0 |
| Acceptance rate | 100% |

## 5. Claim Type Distribution

| Claim type | Records |
|---|---:|
| Professional | 7,011 |
| Pharmacy | 6,468 |
| Institutional | 537 |
| Total | 14,016 |

## 6. Financial Reconciliation

| Metric | USD amount |
|---|---:|
| Source claimed amount | 21,882,466.81 |
| Silver claimed amount | 21,882,466.81 |
| Financial variance | 0.00 |

All monetary amounts are preserved using Python Decimal.

Claim amounts represent claimed charges rather than
actual recorded payments.

## 7. Validation Rules

- Required field validation.
- UUID format and uniqueness.
- Accepted Patient reference resolution.
- Claim status and use validation.
- Creation timestamp validation.
- Billing period chronological validation.
- Monetary amount and currency validation.
- Amount-currency pair completeness.
- Nested JSON array validation.
- Source lineage preservation.

Negative and zero Claim amounts generate warnings.
Invalid monetary amounts and unsupported currencies
generate errors.

## 8. Nested Claim Information

| Nested field | Elements |
|---|---:|
| Insurance | 14,016 |
| Diagnoses | 4,017 |
| Procedures | 19,245 |
| Claim items | 48,984 |
| Supporting information | 11,706 |

Nested information is preserved as JSON arrays rather
than normalized into additional relational tables.

## 9. Reusable Financial Pipeline

The Claim transformation module introduces the following
reusable financial functions:

- `resolve_financial_patient_reference()`
- `validate_financial_status_and_use()`
- `validate_financial_dates()`
- `validate_financial_amount()`
- `run_financial_pipeline()`

These functions are reused during ExplanationOfBenefit
transformation.

## 10. Independent Verification

All 14,016 Claim records passed independent verification
against their original staging records.

Verification covered all 22 mapped fields, primary keys,
Patient foreign keys, source lineage, exact monetary
amounts, timestamps and nested JSON preservation.

## 11. Execution

```powershell
python -m scripts.transform_claims
```

## 12. Current Limitations

- Silver outputs are stored as CSV files.
- Provider, Facility and Prescription references are
  preserved but not independently resolved.
- Nested billing item business rules are outside the
  current validation scope.
- Full FHIR conformance testing has not been implemented.

## 13. Completion Status

Completed successfully.