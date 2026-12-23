# Reusable Data Validation Module

## 1. Overview

The validation module provides reusable data quality
functions for the Healthcare FHIR Data Engineering Pipeline.

The module applies configuration-driven validation rules
to source records before their transformation into the
Silver layer.

## 2. Components

| Component | Location |
|---|---|
| Validation module | scripts/validation_rules.py |
| Validation configuration | config/validation_rules.json |
| Data quality rules | docs/data_quality_rules.md |

## 3. Validation Capabilities

| Validation Category | Description |
|---|---|
| Required fields | Detect missing mandatory values |
| UUID validation | Validate resource identifier formats |
| Uniqueness | Detect duplicate resource identifiers |
| Date validation | Validate calendar dates |
| Timestamp validation | Validate timezone-aware timestamps |
| Period validation | Enforce chronological consistency |
| Categorical validation | Check supported categorical values |
| Business rules | Apply exclusions and warnings |
| Integer validation | Validate integer formats and ranges |
| Boolean validation | Convert and validate Boolean values |
| Decimal validation | Validate finite numeric values |
| Monetary validation | Validate amounts and currencies |
| Source lineage | Validate required source metadata |
| Resource type | Verify expected resource classifications |

## 4. Structured Validation Issues

Each validation issue contains the following attributes:

| Attribute | Description |
|---|---|
| code | Machine-readable validation issue code |
| field | Source field associated with the issue |
| message | Human-readable issue description |
| severity | ERROR or WARNING |

The module collects multiple validation issues rather
than stopping after the first failure.

## 5. Severity Classification

| Severity | Planned Action |
|---|---|
| ERROR | Reject record into the Verify layer |
| WARNING | Accept record if no errors exist and retain warning |
| No issues | Accept record into the Silver layer |

## 6. Design Principles

- Separation of validation logic and configuration.
- Reusable functions shared across FHIR resources.
- Explicit data type conversion.
- Preservation of decimal precision.
- Collection of all applicable validation issues.
- Consistent validation issue structures.
- Preservation of source traceability.
- Configuration-driven business rules.

## 7. Duplicate Handling Policy

Duplicate resource identifiers are identified within
each resource table.

All records possessing the same duplicate identifier
are flagged for investigation.

The pipeline does not arbitrarily select one duplicate
record as the authoritative record.

## 8. Integration Test Results

| Test Metric | Expected | Actual | Status |
|---|---:|---:|---|
| Total test records | 4 | 4 | PASS |
| Accepted records | 1 | 1 | PASS |
| Rejected records | 3 | 3 | PASS |
| Validation issues | 9 | 9 | PASS |

### Reconciliation

Total Records = Accepted Records + Rejected Records

4 = 1 + 3

Reconciliation Status: PASSED

Integration Assertions: PASSED

## 9. Current Scope and Limitations

The validation module currently supports common validation
functions and individual data type validations.

The combined integration test uses synthetic Patient records.

Parent reference resolution, nested JSON validation,
detailed resource-specific conditional rules and
Silver and Verify output generation will be integrated
during the resource transformation phase.

A comprehensive automated test suite will be developed
during the scheduled testing phase.

## 10. Completion Status

Reusable Validation Module: COMPLETED

Next Step: Patient Resource Transformation