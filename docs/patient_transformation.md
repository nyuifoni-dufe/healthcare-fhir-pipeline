# Patient Resource Transformation

## 1. Overview

The Patient transformation pipeline converts flattened
FHIR Patient staging records into validated relational
records suitable for the Silver layer.

## 2. Pipeline Components

| Component | Location |
|---|---|
| Source dataset | data/staging/Patient.csv |
| Transformation script | scripts/transform_patients.py |
| Validation module | scripts/validation_rules.py |
| Validation configuration | config/validation_rules.json |
| Silver output | data/silver/patients.csv |
| Rejected records | data/verify/patients_rejected.csv |
| Warning records | data/verify/patients_warnings.csv |

## 3. Transformation Summary

| Metric | Result |
|---|---:|
| Source records | 112 |
| Source columns | 21 |
| Silver records | 112 |
| Silver columns | 14 |
| Rejected records | 0 |
| Accepted records with warnings | 0 |
| Validation errors | 0 |
| Validation warnings | 0 |
| Acceptance rate | 100% |

## 4. Transformation Rules

### Resource Identification

- Validate Patient identifiers as UUIDs.
- Reject duplicate Patient identifiers.
- Preserve source reference identity.

### Name Transformation

- Parse nested name arrays.
- Select the unique official name.
- Extract the first given name and family name.
- Generate warnings for missing or ambiguous official names.

### Address Transformation

- Parse nested address arrays.
- Select the address when exactly one exists.
- Prefer a unique home address when multiple addresses exist.
- Extract city, state and country.
- Generate warnings when address selection is ambiguous.
- Exclude detailed street addresses and postal codes.

### Demographic Transformation

- Standardize gender values.
- Convert birth dates into ISO date format.
- Convert deceased dates into timezone-aware timestamps.
- Validate birth dates against the assessment date.
- Reject deceased dates that precede birth dates.

### Multiple-Birth Transformation

- Convert Boolean representations into Boolean values.
- Convert integer representations into integers.
- Prevent simultaneous Boolean and integer representations.
- Require populated multiple-birth integers to be positive.

## 5. Multiple-Birth Validation Results

| Representation | Records |
|---|---:|
| Boolean only | 108 |
| Integer only | 4 |
| Both populated | 0 |
| Both missing | 0 |
| Total | 112 |

**Validation Status:** PASSED

## 6. Independent Output Verification

| Verification Check | Result |
|---|---|
| Source-to-output reconciliation | PASSED |
| Target column count | PASSED |
| Patient identifier completeness | PASSED |
| Patient identifier uniqueness | PASSED |
| Required field completeness | PASSED |
| Source lineage reconciliation | PASSED |
| Multiple-birth consistency | PASSED |

## 7. Record Reconciliation

Total Source Records = Accepted Records + Rejected Records

112 = 112 + 0

**Reconciliation Status:** PASSED

## 8. Source Lineage

The following source lineage fields are preserved in
each accepted Patient record:

- source_file
- source_entry_index
- source_full_url

Independent verification confirmed that source lineage
keys reconcile between staging and the combined outputs.

## 9. Rejection and Warning Handling

Records containing validation errors are rejected into
the Verify layer with their original source fields
and structured validation issues.

Records containing only warnings remain eligible
for Silver and have their warnings recorded separately.

Output files contain column headers even when no
rejections or warnings exist.

## 10. Security and Data Minimization

- Unnecessary Patient identifiers are excluded from Silver.
- Telephone numbers are excluded from Silver.
- Detailed street addresses are excluded from Silver.
- Original source datasets remain preserved.
- Generated healthcare data files are excluded from Git.

## 11. Execution

Run the transformation from the project root:

    python -m scripts.transform_patients

## 12. Current Limitations

- Output datasets are replaced during repeated execution.
- Transactional output generation is not yet implemented.
- PostgreSQL loading is scheduled for Week 3.
- The remaining six core resources are transformed
  during subsequent project days.

## 13. Completion Status

Patient transformation: COMPLETED

Independent output verification: PASSED