# Source-to-Target Mapping

## 1. Patient Mapping

### Dataset Information

- **Source:** `data/staging/Patient.csv`
- **Target:** `data/silver/patients.csv`
- **Database Table:** `fhir.patients`
- **Expected Source Records:** 112

### Field Mapping

| Source Field | Target Field | Transformation |
|---|---|---|
| id | patient_id | Validate and convert to UUID |
| name[].given[0] | given_name | Extract first official given name |
| name[].family | family_name | Extract official family name |
| gender | gender | Trim and standardize case |
| birthDate | birth_date | Convert to date |
| deceasedDateTime | deceased_datetime | Convert to timezone-aware datetime |
| address[].city | city | Extract city |
| address[].state | state | Extract state |
| address[].country | country | Extract country |
| multipleBirthBoolean | multiple_birth_boolean | Convert to Boolean |
| multipleBirthInteger | multiple_birth_integer | Convert to integer |
| _source_file | source_file | Direct mapping |
| _entry_index | source_entry_index | Convert to integer |
| _full_url | source_full_url | Preserve source reference identity |


## Encounter — Source-to-Target Mapping

- **Source:** `data/staging/Encounter.csv`
- **Target:** `data/silver/encounters.csv`
- **Database table:** `fhir.encounters`
- **Source records:** 7,548

### Field Mappings

| Source field | Target column | Transformation |
| --- | --- | --- |
| `id` | `encounter_id` | Validate and convert to UUID |
| `subject.reference` | `patient_id` | Resolve Patient reference |
| `status` | `status` | Standardize status |
| `class.code` | `class_code` | Preserve class code |
| `class.system` | `class_system` | Preserve coding system |
| `period.start` | `start_datetime` | Convert timezone-aware datetime |
| `period.end` | `end_datetime` | Convert datetime if present |
| `type` | `encounter_type` | Preserve JSON array |
| `reasonCode` | `reason_code` | Preserve JSON array |
| `serviceProvider.reference` | `provider_reference` | Preserve reference |
| `hospitalization.dischargeDisposition.text` | `discharge_disposition` | Extract discharge text |
| `_source_file` | `source_file` | Direct mapping |
| `_entry_index` | `source_entry_index` | Convert to integer |
| `_full_url` | `source_full_url` | Preserve reference identity |

### Mapping Notes

- Resolve Patient references using the source bundle.
- Preserve missing optional values as null.
- Do not assume a timezone when one is missing.
- Retain provider references as text.
- Preserve original source records in Bronze.


## Observation — Source-to-Target Mapping

- **Source:** `data/staging/Observation.csv`
- **Target:** `data/silver/observations.csv`
- **Database table:** `fhir.observations`
- **Source records:** 60,184

### Field Mappings

| Source field | Target column | Transformation |
| --- | --- | --- |
| `id` | `observation_id` | Validate and convert to UUID |
| `subject.reference` | `patient_id` | Resolve Patient reference |
| `encounter.reference` | `encounter_id` | Resolve Encounter reference |
| `status` | `status` | Standardize status |
| `category` | `category` | Preserve JSON array |
| `code.coding` | `code_coding` | Preserve clinical coding information |
| `code.text` | `code_text` | Preserve observation description |
| `effectiveDateTime` | `effective_datetime` | Convert timezone-aware datetime |
| `issued` | `issued_datetime` | Convert timezone-aware datetime |
| `valueQuantity.value` | `numeric_value` | Convert to numeric |
| `valueQuantity.unit` | `numeric_unit` | Preserve measurement unit |
| `valueQuantity.code` | `numeric_code` | Preserve measurement code |
| `valueQuantity.system` | `numeric_system` | Preserve coding system |
| `valueCodeableConcept.coding` | `coded_value` | Preserve JSON array |
| `valueCodeableConcept.text` | `coded_value_text` | Preserve coded result description |
| `valueString` | `string_value` | Preserve textual result |
| `component` | `components` | Preserve JSON array |
| `_source_file` | `source_file` | Direct mapping |
| `_entry_index` | `source_entry_index` | Convert to integer |
| `_full_url` | `source_full_url` | Preserve source reference |

### Mapping Notes

- Preserve numeric, coded and textual observation results.
- Retain measurement units and coding systems.
- Preserve components as JSON before extracting them into a separate component table.
- Do not replace missing measurement values with zero.
- Resolve Patient and Encounter references using source bundle information.
- Preserve original source records in Bronze.

## Observation Components - Source-to-Target Mapping

- **Source:** `data/staging/Observation.csv`
- **Source field:** `component`
- **Target:** `data/silver/observation_components.csv`
- **Database table:** `fhir.observation_components`
- **Parent Observations:** 2,851
- **Component records:** 25,622

### Field Mappings

| Source field | Target column | Transformation |
|---|---|---|
| `id` | `observation_id` | Normalize parent Observation UUID |
| `component` array position | `component_index` | Generate zero-based component index |
| `component.code.coding` | `code_coding` | Preserve clinical coding array |
| `component.code.text` | `code_text` | Preserve clinical description |
| `component.valueQuantity.value` | `numeric_value` | Convert to exact Decimal |
| `component.valueQuantity.unit` | `numeric_unit` | Preserve measurement unit |
| `component.valueQuantity.code` | `numeric_code` | Preserve measurement unit code |
| `component.valueQuantity.system` | `numeric_system` | Preserve measurement coding system |
| `component.valueCodeableConcept.coding` | `coded_value` | Preserve coded result array |
| `component.valueCodeableConcept.text` | `coded_value_text` | Preserve coded result description |
| `component.valueString` | `string_value` | Preserve textual result |

### Mapping Notes

- Generate one child record per source component.
- Preserve the original component array position.
- Retain original component JSON in the parent Observation.
- Preserve numeric precision using Python Decimal.
- Reject unsupported component result representations.
- Reject the parent Observation when any component
  contains a validation error.
- Preserve source traceability through the parent Observation.

## Condition — Source-to-Target Mapping

- **Source:** `data/staging/Condition.csv`
- **Target:** `data/silver/conditions.csv`
- **Database table:** `fhir.conditions`
- **Source records:** 4,017

### Field Mappings

| Source field | Target column | Transformation |
| --- | --- | --- |
| `id` | `condition_id` | Validate and convert to UUID |
| `subject.reference` | `patient_id` | Resolve Patient reference |
| `encounter.reference` | `encounter_id` | Resolve Encounter reference |
| `category` | `category` | Preserve JSON array |
| `clinicalStatus.coding` | `clinical_status` | Preserve JSON array |
| `verificationStatus.coding` | `verification_status` | Preserve JSON array |
| `code.coding` | `code_coding` | Preserve clinical coding information |
| `code.text` | `code_text` | Preserve condition description |
| `onsetDateTime` | `onset_datetime` | Convert datetime |
| `abatementDateTime` | `abatement_datetime` | Convert datetime if present |
| `recordedDate` | `recorded_datetime` | Convert datetime |
| `_source_file` | `source_file` | Direct mapping |
| `_entry_index` | `source_entry_index` | Convert to integer |
| `_full_url` | `source_full_url` | Preserve source reference |

### Mapping Notes

- Preserve clinical and verification status information.
- Preserve clinical coding systems.
- Missing abatement dates remain null.
- Validate chronological consistency.
- Maintain Patient and Encounter relationships.

---

## Procedure — Source-to-Target Mapping

- **Source:** `data/staging/Procedure.csv`
- **Target:** `data/silver/procedures.csv`
- **Database table:** `fhir.procedures`
- **Source records:** 19,245

### Field Mappings

| Source field | Target column | Transformation |
| --- | --- | --- |
| `id` | `procedure_id` | Validate and convert to UUID |
| `subject.reference` | `patient_id` | Resolve Patient reference |
| `encounter.reference` | `encounter_id` | Resolve Encounter reference |
| `status` | `status` | Standardize procedure status |
| `code.coding` | `code_coding` | Preserve clinical coding information |
| `code.text` | `code_text` | Preserve procedure description |
| `performedPeriod.start` | `start_datetime` | Convert datetime |
| `performedPeriod.end` | `end_datetime` | Convert datetime |
| `location.reference` | `location_reference` | Preserve original reference |
| `location.display` | `location_name` | Preserve location description |
| `reasonCode` | `reason_code` | Preserve JSON array |
| `reasonReference` | `reason_reference` | Preserve JSON array |
| `_source_file` | `source_file` | Direct mapping |
| `_entry_index` | `source_entry_index` | Convert to integer |
| `_full_url` | `source_full_url` | Preserve source reference |

### Mapping Notes

- Preserve procedure codes and descriptions.
- Validate procedure start and end timestamps.
- Preserve optional reasons without inventing values.
- Retain location references as text.
- Maintain Patient and Encounter relationships.



## Claim — Source-to-Target Mapping

- **Source:** `data/staging/Claim.csv`
- **Target:** `data/silver/claims.csv`
- **Database table:** `fhir.claims`
- **Source records:** 14,016

### Field Mappings

| Source field | Target column | Transformation |
| --- | --- | --- |
| `id` | `claim_id` | Validate and convert to UUID |
| `patient.reference` | `patient_id` | Resolve Patient reference |
| `status` | `status` | Standardize claim status |
| `type.coding` | `claim_type` | Preserve JSON array |
| `use` | `claim_use` | Preserve claim use |
| `created` | `created_datetime` | Convert datetime |
| `billablePeriod.start` | `billing_start` | Convert datetime |
| `billablePeriod.end` | `billing_end` | Convert datetime |
| `provider.reference` | `provider_reference` | Preserve reference |
| `facility.reference` | `facility_reference` | Preserve reference |
| `prescription.reference` | `prescription_reference` | Preserve reference |
| `priority.coding` | `priority` | Preserve JSON array |
| `insurance` | `insurance` | Preserve JSON array |
| `diagnosis` | `diagnoses` | Preserve JSON array |
| `procedure` | `procedures` | Preserve JSON array |
| `item` | `claim_items` | Preserve JSON array |
| `supportingInfo` | `supporting_info` | Preserve JSON array |
| `total.value` | `total_amount` | Convert to exact numeric |
| `total.currency` | `currency` | Preserve currency code |
| `_source_file` | `source_file` | Direct mapping |
| `_entry_index` | `source_entry_index` | Convert to integer |
| `_full_url` | `source_full_url` | Preserve source reference |

### Mapping Notes

- Preserve financial amounts using exact numeric types.
- Retain currency information.
- Preserve nested insurance and claim item information.
- Validate billing period chronology.
- Do not replace missing financial amounts with zero.

---

## ExplanationOfBenefit — Source-to-Target Mapping

- **Source:** `data/staging/ExplanationOfBenefit.csv`
- **Target:** `data/silver/explanation_of_benefits.csv`
- **Database table:** `fhir.explanation_of_benefits`
- **Source records:** 14,016

### Field Mappings

| Source field | Target column | Transformation |
| --- | --- | --- |
| `id` | `eob_id` | Validate and convert to UUID |
| `patient.reference` | `patient_id` | Resolve Patient reference |
| `claim.reference` | `claim_id` | Resolve Claim reference |
| `status` | `status` | Standardize status |
| `type.coding` | `claim_type` | Preserve JSON array |
| `use` | `claim_use` | Preserve claim use |
| `outcome` | `outcome` | Preserve adjudication outcome |
| `created` | `created_datetime` | Convert datetime |
| `billablePeriod.start` | `billing_start` | Convert datetime |
| `billablePeriod.end` | `billing_end` | Convert datetime |
| `provider.reference` | `provider_reference` | Preserve reference |
| `facility.reference` | `facility_reference` | Preserve reference |
| `insurer.display` | `insurer_name` | Preserve insurer name |
| `insurance` | `insurance` | Preserve JSON array |
| `diagnosis` | `diagnoses` | Preserve JSON array |
| `careTeam` | `care_team` | Preserve JSON array |
| `item` | `claim_items` | Preserve JSON array |
| `contained` | `contained_resources` | Preserve JSON array |
| `total` | `benefit_totals` | Preserve categorized financial totals |
| `payment.amount.value` | `payment_amount` | Convert to exact numeric |
| `payment.amount.currency` | `payment_currency` | Preserve currency code |
| `_source_file` | `source_file` | Direct mapping |
| `_entry_index` | `source_entry_index` | Convert to integer |
| `_full_url` | `source_full_url` | Preserve source reference |

### Mapping Notes

- Resolve Claim and Patient references.
- Preserve benefit totals and payment amounts separately.
- Retain currency information.
- Preserve nested adjudication and claim item information.
- Verify that the linked Claim belongs to the same patient.



