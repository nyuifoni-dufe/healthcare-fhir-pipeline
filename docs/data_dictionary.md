# Healthcare FHIR Data Dictionary

## 1. Patient Table

- **Database:** PostgreSQL
- **Schema:** `fhir`
- **Table:** `patients`
- **Data Layer:** Silver
- **Primary Key:** `patient_id`

### Column Definitions

| Column | PostgreSQL Type | Nullable | Key | Description |
|---|---|----------|---|---|
| patient_id | UUID | No       | PK | Unique patient identifier |
| given_name | VARCHAR | Yes      | | First official given name |
| family_name | VARCHAR | Yes      | | Official family name |
| gender | VARCHAR | No       | | Administrative gender |
| birth_date | DATE | No       | | Date of birth |
| deceased_datetime | TIMESTAMPTZ | Yes      | | Recorded date and time of death |
| city | VARCHAR | Yes      | | Patient's city |
| state | VARCHAR | Yes      | | Patient's state |
| country | VARCHAR | Yes      | | Patient's country |
| multiple_birth_boolean | BOOLEAN | Yes      | | Boolean multiple-birth indicator |
| multiple_birth_integer | INTEGER | Yes      | | Multiple-birth order |
| source_file | TEXT | No       | | Original source filename |
| source_entry_index | INTEGER | No       | | Original bundle entry position |
| source_full_url | TEXT | No       | | Original FHIR reference identity |


## Encounter — Data Dictionary

**Table:** `fhir.encounters`

**Grain:** One row per encounter.

### Column Definitions

| Column | Data type | Nullable | Key | Description |
| --- | --- | --- | --- | --- |
| `encounter_id` | UUID | No | PK | Unique encounter identifier |
| `patient_id` | UUID | No | FK | Patient identifier |
| `status` | VARCHAR | No | | Encounter status |
| `class_code` | VARCHAR | No | | Encounter classification code |
| `class_system` | VARCHAR | Yes | | Classification coding system |
| `start_datetime` | TIMESTAMPTZ | No | | Encounter start timestamp |
| `end_datetime` | TIMESTAMPTZ | Yes | | Encounter end timestamp |
| `encounter_type` | JSONB | Yes | | Encounter type information |
| `reason_code` | JSONB | Yes | | Reasons for the encounter |
| `provider_reference` | TEXT | Yes | | Original provider reference |
| `discharge_disposition` | TEXT | Yes | | Recorded discharge information |
| `source_file` | TEXT | No | | Original JSON filename |
| `source_entry_index` | INTEGER | No | | Source bundle entry position |
| `source_full_url` | TEXT | Yes | | Original FHIR reference identity |

### Relationships

- Primary key: `encounter_id`
- Foreign key: `patient_id`
- References: `fhir.patients(patient_id)`

### Proposed Validation Rules

- Encounter ID must be unique and valid.
- Patient ID must reference an existing patient.
- Start datetime must be populated.
- End datetime must not precede start datetime.
- Source entry index must be non-negative.



## Observation — Data Dictionary

**Table:** `fhir.observations`

**Grain:** One row per Observation resource.

### Column Definitions

| Column | Data type | Nullable | Key | Description |
| --- | --- | --- | --- | --- |
| `observation_id` | UUID | No | PK | Unique observation identifier |
| `patient_id` | UUID | No | FK | Associated patient |
| `encounter_id` | UUID | Yes | FK | Associated encounter |
| `status` | VARCHAR | No | | Observation status |
| `category` | JSONB | Yes | | Observation categories |
| `code_coding` | JSONB | Yes | | Clinical coding information |
| `code_text` | TEXT | Yes | | Observation description |
| `effective_datetime` | TIMESTAMPTZ | No | | Time of observation |
| `issued_datetime` | TIMESTAMPTZ | Yes | | Time result was issued |
| `numeric_value` | NUMERIC | Yes | | Numeric measurement |
| `numeric_unit` | VARCHAR | Yes | | Measurement unit |
| `numeric_code` | VARCHAR | Yes | | Measurement unit code |
| `numeric_system` | TEXT | Yes | | Unit coding system |
| `coded_value` | JSONB | Yes | | Coded observation result |
| `coded_value_text` | TEXT | Yes | | Coded result description |
| `string_value` | TEXT | Yes | | Textual observation result |
| `components` | JSONB | Yes | | Nested observation components |
| `source_file` | TEXT | No | | Original JSON filename |
| `source_entry_index` | INTEGER | No | | Source bundle entry position |
| `source_full_url` | TEXT | Yes | | Original FHIR resource reference |

### Relationships

- Primary key: `observation_id`
- Foreign key: `patient_id` references `fhir.patients(patient_id)`
- Foreign key: `encounter_id` references `fhir.encounters(encounter_id)`

### Proposed Validation Rules

- Observation ID must be valid and unique.
- Patient references must resolve successfully.
- Encounter references must resolve when provided.
- The referenced encounter must belong to the associated patient.
- Numeric results must contain valid numeric values.
- Result representations must satisfy applicable FHIR constraints.
- Components must contain valid JSON arrays when present.
- Source entry index must be non-negative.

## Observation Components - Data Dictionary

**Table:** `fhir.observation_components`

**Grain:** One row per component within an Observation.

### Column Definitions

| Column | Data type | Nullable | Key | Description |
|---|---|---|---|---|
| `observation_id` | UUID | No | PK, FK | Parent Observation identifier |
| `component_index` | INTEGER | No | PK | Original zero-based component position |
| `code_coding` | JSONB | Yes | | Clinical component coding |
| `code_text` | TEXT | Yes | | Component description |
| `numeric_value` | NUMERIC | Yes | | Exact numeric measurement |
| `numeric_unit` | VARCHAR | Yes | | Measurement unit |
| `numeric_code` | VARCHAR | Yes | | Measurement unit code |
| `numeric_system` | TEXT | Yes | | Measurement coding system |
| `coded_value` | JSONB | Yes | | Coded clinical result |
| `coded_value_text` | TEXT | Yes | | Coded result description |
| `string_value` | TEXT | Yes | | Textual clinical result |

### Relationships

- Composite primary key: (`observation_id`, `component_index`)
- Foreign key: `observation_id` references
  `fhir.observations(observation_id)`.
- One Observation can contain zero or more components.
- Patient and Encounter relationships are inherited
  through the parent Observation.
- Source lineage is inherited through the parent Observation.

### Validation Rules

- Component primary keys must be unique.
- Component indexes must be non-negative.
- Parent Observation references must resolve successfully.
- Components must contain clinical coding or descriptive text.
- Each component must contain exactly one supported
  result representation under the current project policy.
- Numeric measurements must contain finite decimal values.
- Missing measurement units generate validation warnings.
- Invalid components cause parent Observation rejection.



## Condition — Data Dictionary

**Table:** `fhir.conditions`

**Grain:** One row per Condition resource.

### Column Definitions

| Column | Data type | Nullable | Key | Description |
| --- | --- |---| --- | --- |
| `condition_id` | UUID | No | PK | Unique condition identifier |
| `patient_id` | UUID | No | FK | Associated patient |
| `encounter_id` | UUID | No | FK | Associated encounter |
| `category` | JSONB | Yes | | Condition categories |
| `clinical_status` | JSONB | Yes | | Clinical status coding |
| `verification_status` | JSONB | Yes | | Verification status coding |
| `code_coding` | JSONB | No | | Clinical coding information |
| `code_text` | TEXT | Yes | | Condition description |
| `onset_datetime` | TIMESTAMPTZ | Yes | | Condition onset timestamp |
| `abatement_datetime` | TIMESTAMPTZ | Yes | | Condition abatement timestamp |
| `recorded_datetime` | TIMESTAMPTZ | Yes | | Condition recording timestamp |
| `source_file` | TEXT | No | | Original JSON filename |
| `source_entry_index` | INTEGER | No | | Source bundle entry position |
| `source_full_url` | TEXT | No | | Original FHIR reference |

### Relationships

- Primary key: `condition_id`
- Foreign key: `patient_id` references `fhir.patients(patient_id)`
- Foreign key: `encounter_id` references `fhir.encounters(encounter_id)`

### Proposed Validation Rules

- Condition ID must be valid and unique.
- Patient reference must resolve successfully.
- Encounter reference is required and must resolve to an accepted Silver Encounter under current project rules.
- Abatement datetime must not precede onset datetime when both are present.

---

## Procedure — Data Dictionary

**Table:** `fhir.procedures`

**Grain:** One row per Procedure resource.

### Column Definitions

| Column | Data type | Nullable | Key | Description |
| --- | --- |---| --- | --- |
| `procedure_id` | UUID | No | PK | Unique procedure identifier |
| `patient_id` | UUID | No | FK | Associated patient |
| `encounter_id` | UUID | No | FK | Associated encounter |
| `status` | VARCHAR | No | | Procedure status |
| `code_coding` | JSONB | No | | Clinical coding information |
| `code_text` | TEXT | Yes | | Procedure description |
| `start_datetime` | TIMESTAMPTZ | No | | Procedure start timestamp |
| `end_datetime` | TIMESTAMPTZ | Yes | | Procedure end timestamp |
| `location_reference` | TEXT | Yes | | Original location reference |
| `location_name` | TEXT | Yes | | Location description |
| `reason_code` | JSONB | Yes | | Coded procedure reasons |
| `reason_reference` | JSONB | Yes | | Referenced procedure reasons |
| `source_file` | TEXT | No | | Original JSON filename |
| `source_entry_index` | INTEGER | No | | Source bundle entry position |
| `source_full_url` | TEXT | No | | Original FHIR reference |

### Relationships

- Primary key: `procedure_id`
- Foreign key: `patient_id` references `fhir.patients(patient_id)`
- Foreign key: `encounter_id` references `fhir.encounters(encounter_id)`

### Proposed Validation Rules

- Procedure ID must be valid and unique.
- Patient reference must resolve successfully.
- Encounter reference is required and must resolve to an accepted Silver Encounter under current project rules.
- End datetime must not precede start datetime.
- Status must satisfy the approved value set.


## Claim — Data Dictionary

**Table:** `fhir.claims`

**Grain:** One row per Claim resource.

### Column Definitions

| Column | Data type | Nullable | Key | Description |
| --- | --- |---| --- | --- |
| `claim_id` | UUID | No | PK | Unique claim identifier |
| `patient_id` | UUID | No | FK | Associated patient |
| `status` | VARCHAR | No | | Claim status |
| `claim_type` | JSONB | No | | Claim classification |
| `claim_use` | VARCHAR | No | | Intended claim use |
| `created_datetime` | TIMESTAMPTZ | No | | Claim creation timestamp |
| `billing_start` | TIMESTAMPTZ | Yes | | Billing period start |
| `billing_end` | TIMESTAMPTZ | Yes | | Billing period end |
| `provider_reference` | TEXT | Yes | | Healthcare provider reference |
| `facility_reference` | TEXT | Yes | | Healthcare facility reference |
| `prescription_reference` | TEXT | Yes | | Prescription reference |
| `priority` | JSONB | Yes | | Claim processing priority |
| `insurance` | JSONB | Yes | | Insurance information |
| `diagnoses` | JSONB | Yes | | Claim diagnoses |
| `procedures` | JSONB | Yes | | Claim procedures |
| `claim_items` | JSONB | Yes | | Individual claim items |
| `supporting_info` | JSONB | Yes | | Supporting claim information |
| `total_amount` | NUMERIC | Yes | | Total claim amount |
| `currency` | VARCHAR(3) | Yes | | Currency code |
| `source_file` | TEXT | No | | Original JSON filename |
| `source_entry_index` | INTEGER | No | | Source bundle entry position |
| `source_full_url` | TEXT | No | | Original FHIR reference |

### Relationships

- Primary key: `claim_id`
- Foreign key: `patient_id` references `fhir.patients(patient_id)`

### Proposed Validation Rules

- Claim ID must be valid and unique.
- Patient reference must resolve successfully.
- Financial amounts must contain valid numeric values.
- Currency must be valid when an amount is populated.
- Billing end must not precede billing start.

---

## ExplanationOfBenefit — Data Dictionary

**Table:** `fhir.explanation_of_benefits`

**Grain:** One row per ExplanationOfBenefit resource.

### Column Definitions

| Column | Data type | Nullable | Key | Description |
| --- | --- |---| --- | --- |
| `eob_id` | UUID | No | PK | Unique benefit identifier |
| `patient_id` | UUID | No | FK | Associated patient |
| `claim_id` | UUID | No | FK | Associated claim |
| `status` | VARCHAR | No | | Benefit record status |
| `claim_type` | JSONB | No | | Claim classification |
| `claim_use` | VARCHAR | No | | Intended claim use |
| `outcome` | VARCHAR | No | | Adjudication outcome |
| `created_datetime` | TIMESTAMPTZ | No | | Record creation timestamp |
| `billing_start` | TIMESTAMPTZ | Yes | | Billing period start |
| `billing_end` | TIMESTAMPTZ | Yes | | Billing period end |
| `provider_reference` | TEXT | Yes | | Healthcare provider reference |
| `facility_reference` | TEXT | Yes | | Healthcare facility reference |
| `insurer_name` | TEXT | Yes | | Insurance organization name |
| `insurance` | JSONB | Yes | | Insurance information |
| `diagnoses` | JSONB | Yes | | Associated diagnoses |
| `care_team` | JSONB | Yes | | Associated care team |
| `claim_items` | JSONB | Yes | | Claim item and adjudication information |
| `contained_resources` | JSONB | Yes | | Embedded FHIR resources |
| `benefit_totals` | JSONB | Yes | | Categorized financial totals |
| `payment_amount` | NUMERIC | Yes | | Recorded payment amount |
| `payment_currency` | VARCHAR(3) | Yes | | Payment currency code |
| `source_file` | TEXT | No | | Original JSON filename |
| `source_entry_index` | INTEGER | No | | Source bundle entry position |
| `source_full_url` | TEXT | No | | Original FHIR reference |

### Relationships

- Primary key: `eob_id`
- Foreign key: `patient_id` references `fhir.patients(patient_id)`
- Foreign key: `claim_id` references `fhir.claims(claim_id)`

### Proposed Validation Rules

- EOB ID must be valid and unique.
- Patient and Claim references must resolve.
- EOB and linked Claim must belong to the same patient.
- Payment amounts must contain valid numeric values.
- Currency must be valid when an amount is populated.
- Billing end must not precede billing start.

### Monetary Precision

Monetary values are preserved using Python Decimal during
transformation and will be stored using PostgreSQL NUMERIC.

No rounding is performed in the Silver transformation.

The source dataset contains payment amounts with more than
two decimal places. Reporting-level currency rounding will
be applied separately when required.
