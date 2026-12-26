# Condition Resource Transformation

## 1. Overview

The Condition transformation pipeline converts staged
FHIR Condition resources into validated relational
Silver records.

## 2. Input Datasets

- `data/staging/Condition.csv`
- `data/silver/patients.csv`
- `data/silver/encounters.csv`

## 3. Output Datasets

| Dataset | Records | Columns |
|---|---:|---:|
| conditions.csv | 4,017 | 14 |
| conditions_rejected.csv | 0 | 17 |
| conditions_warnings.csv | 0 | 7 |

## 4. Transformation Results

| Metric | Result |
|---|---:|
| Source records | 4,017 |
| Accepted records | 4,017 |
| Rejected records | 0 |
| Validation errors | 0 |
| Validation warnings | 0 |
| Acceptance rate | 100% |

## 5. Clinical Status Distribution

| Clinical status | Records |
|---|---:|
| Resolved | 2,903 |
| Active | 1,114 |
| Total | 4,017 |

All Conditions have a confirmed verification status.

## 6. Validation Rules

- Required field validation.
- UUID validation and uniqueness.
- Patient and Encounter reference resolution.
- Patient-Encounter relationship consistency.
- Clinical and verification status validation.
- Clinical coding array validation.
- Timestamp and chronological validation.
- Source lineage validation.

Conditions entered in error are excluded from Silver.

## 7. Conditional Abatement Validation

Abatement timestamps must not precede onset timestamps.

Conditions containing an abatement timestamp must
have an inactive, remission or resolved clinical status
under the current project rules.

| Abatement completeness | Records |
|---|---:|
| Populated | 2,903 |
| Missing | 1,114 |

All resolved Conditions contain abatement timestamps
in the current dataset.

All active Conditions have missing abatement timestamps.

## 8. Referential Integrity

| Metric | Result |
|---|---:|
| Matched Patient references | 4,017 |
| Matched Encounter references | 4,017 |
| Patient-Encounter mismatches | 0 |
| Orphaned references | 0 |

## 9. Reusable Clinical Pipeline Functions

The Condition transformation module introduces:

- `resolve_clinical_references()`
- `validate_clinical_coding()`
- `run_clinical_pipeline()`

These functions are reused during Procedure transformation,
reducing duplicated validation and pipeline execution logic.

## 10. Independent Verification

All 4,017 Silver records were independently compared
against their original staging records.

Verification covered all 14 mapped fields, source lineage,
clinical coding, timestamps, primary keys and foreign keys.

All independent verification checks passed.

## 11. Execution

```powershell
python -m scripts.transform_conditions
```

## 12. Current Limitations

- Silver datasets are stored as CSV files.
- Database loading has not yet been implemented.
- Clinical coding structure is validated, but individual
  codes are not checked against an external terminology database.
- Full FHIR specification conformance is outside the
  current validation scope.

## 13. Completion Status

Completed successfully.