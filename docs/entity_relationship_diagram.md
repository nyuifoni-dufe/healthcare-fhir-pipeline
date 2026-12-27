# Healthcare FHIR Pipeline - Final Entity Relationship Diagram

## 1. Overview

This document defines the finalized PostgreSQL relational
data model for the Healthcare FHIR Data Engineering Pipeline.

- Database: healthcare_fhir_db
- Schema: fhir
- Core FHIR resource types: 7
- Relational tables: 8
- Total columns: 134
- Expected database records: 144,760
- Design status: Finalized

## 2. Entity Relationship Diagram

```mermaid
erDiagram

    PATIENTS ||--o{ ENCOUNTERS : has
    PATIENTS ||--o{ OBSERVATIONS : has
    PATIENTS ||--o{ CONDITIONS : has
    PATIENTS ||--o{ PROCEDURES : undergoes
    PATIENTS ||--o{ CLAIMS : has
    PATIENTS ||--o{ EXPLANATION_OF_BENEFITS : has

    ENCOUNTERS ||--o{ OBSERVATIONS : contains
    ENCOUNTERS ||--o{ CONDITIONS : records
    ENCOUNTERS ||--o{ PROCEDURES : includes

    OBSERVATIONS ||--o{ OBSERVATION_COMPONENTS : contains
    CLAIMS ||--o{ EXPLANATION_OF_BENEFITS : references

    PATIENTS {
        UUID patient_id PK
        VARCHAR gender
        DATE birth_date
    }

    ENCOUNTERS {
        UUID encounter_id PK
        UUID patient_id FK
        VARCHAR status
        TIMESTAMPTZ start_datetime
        TIMESTAMPTZ end_datetime
    }

    OBSERVATIONS {
        UUID observation_id PK
        UUID patient_id FK
        UUID encounter_id FK
        JSONB code_coding
        NUMERIC numeric_value
        TIMESTAMPTZ effective_datetime
    }

    OBSERVATION_COMPONENTS {
        UUID observation_id PK, FK
        INTEGER component_index PK
        JSONB code_coding
        NUMERIC numeric_value
    }

    CONDITIONS {
        UUID condition_id PK
        UUID patient_id FK
        UUID encounter_id FK
        JSONB code_coding
        TIMESTAMPTZ onset_datetime
        TIMESTAMPTZ abatement_datetime
    }

    PROCEDURES {
        UUID procedure_id PK
        UUID patient_id FK
        UUID encounter_id FK
        JSONB code_coding
        TIMESTAMPTZ start_datetime
        TIMESTAMPTZ end_datetime
    }

    CLAIMS {
        UUID claim_id PK
        UUID patient_id FK
        JSONB claim_type
        NUMERIC total_amount
        VARCHAR currency
    }

    EXPLANATION_OF_BENEFITS {
        UUID eob_id PK
        UUID patient_id FK
        UUID claim_id FK
        VARCHAR outcome
        NUMERIC payment_amount
        VARCHAR payment_currency
    }
```

The diagram displays key relationships and selected
attributes. Complete column definitions are maintained
in the data dictionary.

## 3. Table Grain and Record Inventory

| Table | Grain | Records | Columns |
|---|---|---:|---:|
| patients | One row per patient | 112 | 14 |
| encounters | One row per encounter | 7,548 | 14 |
| observations | One row per observation | 60,184 | 20 |
| observation_components | One row per observation component | 25,622 | 11 |
| conditions | One row per condition | 4,017 | 14 |
| procedures | One row per procedure | 19,245 | 15 |
| claims | One row per claim | 14,016 | 22 |
| explanation_of_benefits | One row per benefit resource | 14,016 | 24 |
| Total | | 144,760 | 134 |

Observation components are derived records rather
than independent FHIR source resources.

## 4. Primary Key Design

| Table | Primary key |
|---|---|
| patients | patient_id |
| encounters | encounter_id |
| observations | observation_id |
| observation_components | observation_id, component_index |
| conditions | condition_id |
| procedures | procedure_id |
| claims | claim_id |
| explanation_of_benefits | eob_id |

Original FHIR UUIDs are preserved as natural resource
identifiers.

Observation components use a composite primary key
consisting of the parent Observation identifier and
the original zero-based component position.

## 5. Foreign Key Design

All resource tables other than patients and
observation_components reference patients.

Observation, Condition and Procedure resources also
reference encounters.

Observation components reference observations.

ExplanationOfBenefit resources reference claims.

All required relationships are enforced using
non-null foreign key columns.

## 6. Composite Relationship Constraints

Simple foreign keys verify parent existence.
Composite foreign keys additionally enforce patient
ownership consistency.

### Parent Unique Constraints

- encounters: UNIQUE (encounter_id, patient_id)
- claims: UNIQUE (claim_id, patient_id)

### Composite Foreign Keys

| Child table | Foreign key columns | Parent table |
|---|---|---|
| observations | encounter_id, patient_id | encounters |
| conditions | encounter_id, patient_id | encounters |
| procedures | encounter_id, patient_id | encounters |
| explanation_of_benefits | claim_id, patient_id | claims |

All 97,462 composite relationships were independently
verified with zero violations.

The current dataset contains one EOB per Claim.
The relational model permits multiple EOB resources
per Claim.

## 7. PostgreSQL Data Type Strategy

| Data type | Purpose |
|---|---|
| UUID | Resource identifiers |
| DATE | Calendar dates |
| TIMESTAMPTZ | Timezone-aware timestamps |
| NUMERIC | Exact financial amounts and measurements |
| JSONB | Nested FHIR structures |
| INTEGER | Entry and component indexes |
| BOOLEAN | Logical indicators |
| VARCHAR | Statuses and codes |
| TEXT | Descriptions and references |

Unconstrained NUMERIC is used to preserve original
decimal precision.

JSONB preserves nested data structures and supports
future analytical queries. Original source formatting
is retained in the Bronze layer.

Nullable Silver CSV fields will be converted to SQL
NULL during loading.

## 8. Check Constraint Strategy

The database will enforce:

- Non-negative source entry indexes.
- Non-negative Observation component indexes.
- Allowed resource statuses and categorical values.
- Valid chronological relationships.
- Mutually exclusive multiple-birth representations.
- Supported Observation result representations.
- Complete monetary amount and currency pairs.
- Supported currency codes.
- Finite numeric values and JSON array structure.

Warning-only validation rules remain the responsibility
of the Python validation engine.

Business rules that require more complex clinical
interpretation remain in the application layer.

## 9. Index Strategy

| Table | Additional index columns |
|---|---|
| encounters | patient_id, start_datetime |
| observations | patient_id, effective_datetime |
| observations | encounter_id, patient_id |
| conditions | patient_id, onset_datetime |
| conditions | encounter_id, patient_id |
| procedures | patient_id, start_datetime |
| procedures | encounter_id, patient_id |
| claims | patient_id, created_datetime |
| explanation_of_benefits | patient_id, created_datetime |
| explanation_of_benefits | claim_id, patient_id |

Primary key and unique constraint indexes will not
be duplicated unnecessarily.

Index performance will be assessed using actual
analytical query execution plans.

## 10. Source Lineage

Each core resource preserves:

- source_file
- source_entry_index
- source_full_url

Observation components inherit source lineage through
their parent Observation.

Source lineage metadata supports auditing,
troubleshooting and reproducible processing.

## 11. Loading Sequence

1. patients
2. encounters
3. observations
4. observation_components
5. conditions
6. procedures
7. claims
8. explanation_of_benefits

Parent records must exist before dependent records
are inserted.

Automatic cascading deletions are not enabled.
Any authorized deletion must respect dependencies.

## 12. Database Design Readiness

| Assessment | Result |
|---|---:|
| PostgreSQL connectivity | PASSED |
| Tables verified | 8 |
| Columns verified | 134 |
| Records verified | 144,760 |
| Populated typed values checked | 2,098,618 |
| Invalid typed values | 0 |
| Missing mandatory values | 0 |
| Composite relationships verified | 97,462 |
| Composite relationship violations | 0 |
| Check constraint violations | 0 |

All readiness assessments passed against the
current Silver datasets.

## 13. Scope and Limitations

The finalized relational design covers seven core
FHIR resource types and one derived component table.

The remaining 17 resource types are retained in staging.

The readiness assessments were performed in Python.
Database-level enforcement will be tested after
creating the PostgreSQL tables.

## 14. Design Status

The relational data model is finalized and ready
for PostgreSQL DDL implementation on Day 16.