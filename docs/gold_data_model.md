# Gold Layer Dimensional Data Model

## 1. Overview

The Gold layer provides an analytical data model for healthcare
reporting and business intelligence.

It uses validated healthcare data from the PostgreSQL Silver
schema and organizes it into fact and dimension tables.

## 2. Database Architecture

| Schema | Responsibility |
|---|---|
| fhir | Validated healthcare records |
| fhir_metadata | Incremental ingestion tracking |
| fhir_gold | Analytical facts and dimensions |

## 3. Dimensional Model

The Gold layer implements a fact constellation schema consisting
of seven fact tables and five shared dimension tables.

### Dimension Tables

| Dimension | Primary Key | Granularity |
|---|---|---|
| dim_patient | patient_key | One patient |
| dim_date | date_key | One calendar date |
| dim_encounter_type | encounter_type_key | One classification system and code |
| dim_clinical_code | clinical_code_key | One clinical coding system and code |
| dim_claim_type | claim_type_key | One claim coding system and code |

### Fact Tables

| Fact Table | Primary Key | Granularity |
|---|---|---|
| fact_encounters | encounter_id | One encounter |
| fact_observations | observation_id | One observation |
| fact_observation_components | observation_id, component_index | One observation component |
| fact_conditions | condition_id | One condition |
| fact_procedures | procedure_id | One procedure |
| fact_claims | claim_id | One claim |
| fact_eob | eob_id | One explanation of benefits |

## 4. Dimensional Relationships

```mermaid
erDiagram

    dim_patient ||--o{ fact_encounters : classifies
    dim_patient ||--o{ fact_observations : classifies
    dim_patient ||--o{ fact_observation_components : classifies
    dim_patient ||--o{ fact_conditions : classifies
    dim_patient ||--o{ fact_procedures : classifies
    dim_patient ||--o{ fact_claims : classifies
    dim_patient ||--o{ fact_eob : classifies

    dim_date ||--o{ fact_encounters : dates
    dim_date ||--o{ fact_observations : dates
    dim_date ||--o{ fact_observation_components : dates
    dim_date ||--o{ fact_conditions : dates
    dim_date ||--o{ fact_procedures : dates
    dim_date ||--o{ fact_claims : dates
    dim_date ||--o{ fact_eob : dates

    dim_encounter_type ||--o{ fact_encounters : categorizes

    dim_clinical_code |o--o{ fact_observations : categorizes
    dim_clinical_code |o--o{ fact_observation_components : categorizes
    dim_clinical_code |o--o{ fact_conditions : categorizes
    dim_clinical_code |o--o{ fact_procedures : categorizes

    dim_claim_type |o--o{ fact_claims : categorizes
    dim_claim_type |o--o{ fact_eob : categorizes
```

The diagram represents analytical dimension-to-fact relationships.
Date dimensions support multiple date roles, including nullable
dates. Additional composite foreign keys enforce transactional
relationships within PostgreSQL.

## 5. Source-to-Target Mapping

| Silver Source | Gold Target | Expected Records |
|---|---|---:|
| patients | dim_patient | 112 |
| encounters | fact_encounters | 7548 |
| observations | fact_observations | 60184 |
| observation_components | fact_observation_components | 25622 |
| conditions | fact_conditions | 4017 |
| procedures | fact_procedures | 19245 |
| claims | fact_claims | 14016 |
| explanation_of_benefits | fact_eob | 14016 |
| Total | | 144760 |

The remaining four dimensions will be derived from calendar
dates and distinct coding classifications.

These are expected load counts, not current Gold record counts.

## 6. Analytical Measures

| Measure | Source |
|---|---|
| Patient count | dim_patient |
| Encounter count | fact_encounters |
| Encounter duration | fact_encounters.duration_seconds |
| Observation count | fact_observations |
| Numeric clinical measurements | fact_observations.numeric_value |
| Condition count | fact_conditions |
| Procedure count | fact_procedures |
| Procedure duration | fact_procedures.duration_seconds |
| Total claim amount | fact_claims.total_amount |
| Total EOB payment | fact_eob.payment_amount |

Clinical measurements must be analyzed using compatible clinical
codes and measurement units.

Claim amounts and EOB payments represent different financial
measures and must be aggregated separately.

## 7. Design Decisions

- Patient UUIDs are retained as stable dimension keys.
- Classification dimensions use generated surrogate keys.
- Patient demographics use a Type 1 dimension design.
- Calendar dimensions use YYYYMMDD integer keys.
- Timestamp-based calendar dates will use UTC.
- Monetary values retain PostgreSQL NUMERIC precision.
- Observation components retain their composite primary keys.
- Composite foreign keys protect patient and encounter consistency.
- Unnecessary identifying information is excluded from Gold.
- Clinical free-text results remain in the Silver layer.
- Coding array mapping requires source profiling before loading.

## 8. Data Governance

The Gold schema is owned by fhir_pipeline_user.

Public access is revoked during schema initialization.

Patient names and exact birth dates are excluded from the
analytical patient dimension.

Patient UUIDs remain pseudonymous identifiers and should still
be protected.

## 9. Gold Schema Validation

| Validation Metric | Verified Value |
|---|---:|
| Dimension tables | 5 |
| Fact tables | 7 |
| Total tables | 12 |
| Total columns | 97 |
| Primary keys | 12 |
| Foreign keys | 35 |
| Unique constraints | 7 |
| Check constraints | 31 |
| Total constraints | 85 |
| Total indexes | 45 |
| Initial Gold records | 0 |

Overall Gold schema verification: PASSED.

## 10. Silver Regression Testing

| Metric | Result |
|---|---:|
| Original healthcare tables | 8 |
| Matching records | 144760 |
| Missing records | 0 |
| Unexpected records | 0 |
| Mismatched records | 0 |
| Successful pipeline stages | 6 |
| Failed pipeline stages | 0 |

Financial reconciliation: PASSED.

Original Silver pipeline verification: PASSED.

## 11. Implementation Scripts

- sql/create_gold_schema.sql
- sql/create_gold_dimensions.sql
- sql/create_gold_facts.sql
- sql/create_gold_indexes.sql
- sql/verify_gold_schema.sql

## 12. Implementation Status

Gold schema creation, dimensional modeling, data population,
independent reconciliation and repeat-run content verification
are complete.

The Gold layer contains 176357 records across 12 tables.

See [Gold Transformation and Validation](gold_transformation_and_validation.md)
for detailed implementation and reconciliation results.