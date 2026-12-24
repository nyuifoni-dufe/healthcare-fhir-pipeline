# Healthcare FHIR Pipeline - Entity Relationship Diagram

## 1. Overview

This document describes the initial relational database
design for the Healthcare FHIR Data Engineering Pipeline.

The Silver layer transforms semi-structured FHIR resources
into validated relational tables in PostgreSQL.

## 2. Entity Relationship Diagram

```mermaid
erDiagram

    PATIENT ||--o{ ENCOUNTER : has
    PATIENT ||--o{ OBSERVATION : has
    PATIENT ||--o{ CONDITION : has
    PATIENT ||--o{ PROCEDURE : undergoes
    PATIENT ||--o{ CLAIM : has
    PATIENT ||--o{ EXPLANATION_OF_BENEFIT : has

    ENCOUNTER ||--o{ OBSERVATION : contains
    ENCOUNTER ||--o{ CONDITION : records
    ENCOUNTER ||--o{ PROCEDURE : includes
    
    OBSERVATION ||--o{ OBSERVATION_COMPONENT : contains

    CLAIM ||--o{ EXPLANATION_OF_BENEFIT : references

    PATIENT {
        UUID patient_id PK
    }

    ENCOUNTER {
        UUID encounter_id PK
        UUID patient_id FK
    }

    OBSERVATION {
        UUID observation_id PK
        UUID patient_id FK
        UUID encounter_id FK
    }
    
    OBSERVATION_COMPONENT {
    UUID observation_id PK, FK
    INTEGER component_index PK
}

    CONDITION {
        UUID condition_id PK
        UUID patient_id FK
        UUID encounter_id FK
    }

    PROCEDURE {
        UUID procedure_id PK
        UUID patient_id FK
        UUID encounter_id FK
    }

    CLAIM {
        UUID claim_id PK
        UUID patient_id FK
    }

    EXPLANATION_OF_BENEFIT {
        UUID eob_id PK
        UUID patient_id FK
        UUID claim_id FK
    }
```

## 3. Core Resource Inventory

| Resource | Target Table | Source Records |
|---|---|---:|
| Patient | patients | 112 |
| Encounter | encounters | 7,548 |
| Observation | observations | 60,184 |
| Condition | conditions | 4,017 |
| Procedure | procedures | 19,245 |
| Claim | claims | 14,016 |
| ExplanationOfBenefit | explanation_of_benefits | 14,016 |
| **Total** | **7 Tables** | **119,138** |

### Derived Relational Tables

| Derived table | Parent resource | Records |
|---|---|---:|
| observation_components | Observation | 25,622 |

The component table is derived from nested Observation
arrays and is not an independent FHIR resource.

The relational design now contains eight planned tables
representing seven core FHIR resource types.

Component source lineage is inherited through the
parent Observation record.

## 4. Database Design Decisions

- PostgreSQL is the relational database platform.
- The fhir schema will contain the core Silver tables.
- UUID values will be used as resource identifiers.
- Primary keys will enforce resource uniqueness.
- Foreign keys will enforce referential integrity.
- JSONB will preserve selected nested FHIR structures.
- NUMERIC will preserve monetary precision.
- TIMESTAMPTZ will store timezone-aware timestamps.

## 5. Source Lineage

Each Silver record will preserve the following metadata:

| Column | Description |
|---|---|
| source_file | Original FHIR bundle filename |
| source_entry_index | Resource position in the original bundle |
| source_full_url | Original FHIR resource full URL |

Source lineage supports traceability, troubleshooting,
auditing and data reconciliation.

## 6. Relationship Consistency

Foreign key existence alone does not guarantee that
related resources belong to the same patient.

The validation engine will verify the following:

- Observation patient matches Encounter patient.
- Condition patient matches Encounter patient.
- Procedure patient matches Encounter patient.
- ExplanationOfBenefit patient matches Claim patient.

## 7. Resource Processing Order

1. Patient
2. Encounter
3. Observation
4. Condition
5. Procedure
6. Claim
7. ExplanationOfBenefit

Parent resources must be validated before dependent
resources are accepted into the Silver layer.

## 8. Scope and Future Expansion

The initial relational model covers seven core FHIR
resources representing 119,138 source records.

The remaining 17 resource types will remain available
in staging and can be incorporated into the relational
model incrementally.

This diagram represents the initial key relationships.
The complete column definitions are documented in the
data dictionary and source-to-target mapping.

**Design Status:** Initial Design Completed