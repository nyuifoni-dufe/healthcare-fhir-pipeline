"""
Script: transform_observations.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Transform FHIR Observation staging records into
    validated relational datasets for the Silver layer.

Responsibilities:
    1. Load Observation staging records.
    2. Load accepted Patient and Encounter records.
    3. Resolve Patient and Encounter foreign keys.
    4. Validate cross-resource relationship consistency.
    5. Validate Observation identifiers and statuses.
    6. Validate clinical timestamps.
    7. Transform numeric, coded and string results.
    8. Extract nested Observation components.
    9. Preserve source lineage.
    10. Generate Silver and Verify datasets.
    11. Reconcile source and output record counts.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import json                # Parse and serialize JSON
import pandas as pd        # Load staging and Silver datasets

from pathlib import Path   # Manage filesystem paths
from uuid import UUID      # Normalize resource identifiers
from decimal import Decimal, InvalidOperation  # Preserve exact numeric precision


# ==========================================================
# 2. IMPORT REUSABLE VALIDATION FUNCTIONS
# ==========================================================

# Reuse the validation framework developed on Day 8.
# Some functions will be used in later sections.

from scripts.validation_rules import (
    ValidationIssue,
    load_validation_config,
    is_missing,
    is_valid_uuid,
    find_duplicate_ids,
    validate_common_record,
    validate_allowed_value,
    validate_flagged_value,
    validate_timestamp,
    validate_decimal,
    parse_timestamp,
    parse_decimal,
    parse_integer,
    has_errors
)


# ==========================================================
# 3. IMPORT SHARED TRANSFORMATION FUNCTIONS
# ==========================================================

# Reuse JSON parsing, text cleaning and CSV writing
# functions developed during Patient transformation.

from scripts.transform_patients import (
    parse_object_array,
    clean_optional_text,
    write_csv,
    reject_json_constant
)

# Reuse Patient reference lookup and resolution functions
# developed during Encounter transformation.

from scripts.transform_encounters import (
    build_patient_lookup,
    resolve_patient_reference,
    preserve_json_array,
    normalize_status
)




# ==========================================================
# 4. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

# Resolve the project root directory.

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# Define the source Observation staging dataset.

STAGING_PATH = (
    PROJECT_ROOT / "data" / "staging" / "Observation.csv"
)


# Define the accepted Encounter parent dataset.

ENCOUNTER_PATH = (
    PROJECT_ROOT / "data" / "silver" / "encounters.csv"
)


# Define the accepted Observation output file.

SILVER_PATH = (
    PROJECT_ROOT / "data" / "silver" / "observations.csv"
)


# Define the Observation component child table.

COMPONENT_PATH = (
    PROJECT_ROOT / "data" / "silver" / "observation_components.csv"
)


# Define the rejected Observation output.

VERIFY_PATH = (
    PROJECT_ROOT / "data" / "verify" / "observations_rejected.csv"
)


# Define the accepted-record warning report.

WARNINGS_PATH = (
    PROJECT_ROOT / "data" / "verify" / "observations_warnings.csv"
)


# ==========================================================
# 5. DEFINE THE TARGET OBSERVATION SCHEMA
# ==========================================================

# This schema follows the source-to-target mapping
# developed on Day 5.

TARGET_COLUMNS = [
    "observation_id",
    "patient_id",
    "encounter_id",
    "status",
    "category",
    "code_coding",
    "code_text",
    "effective_datetime",
    "issued_datetime",
    "numeric_value",
    "numeric_unit",
    "numeric_code",
    "numeric_system",
    "coded_value",
    "coded_value_text",
    "string_value",
    "components",
    "source_file",
    "source_entry_index",
    "source_full_url"
]

# ==========================================================
# DEFINE THE OBSERVATION COMPONENT TARGET SCHEMA
# ==========================================================

# Each component belongs to a parent Observation.
#
# The combination of observation_id and component_index
# forms a composite primary key.
#
# component_index preserves the original component position
# within the source FHIR JSON array.

COMPONENT_COLUMNS = [
    "observation_id",
    "component_index",
    "code_coding",
    "code_text",
    "numeric_value",
    "numeric_unit",
    "numeric_code",
    "numeric_system",
    "coded_value",
    "coded_value_text",
    "string_value"
]


# ==========================================================
# 6. LOAD OBSERVATION STAGING RECORDS
# ==========================================================

def load_observation_records(config):

    """
    Load Observation staging records into dictionaries.

    Parameters:
        config (dict):
            Centralized validation configuration.

    Returns:
        list:
            Collection of Observation records.

    Raises:
        FileNotFoundError:
            If the Observation staging file is missing.

        ValueError:
            If required staging columns are missing.
    """

    # ------------------------------------------------------
    # 1. Verify that the staging file exists
    # ------------------------------------------------------

    if not STAGING_PATH.exists():

        raise FileNotFoundError(
            f"Observation staging file not found: {STAGING_PATH}"
        )

    # ------------------------------------------------------
    # 2. Load the staging dataset
    # ------------------------------------------------------

    # Read values as strings to preserve identifiers,
    # numeric precision, timestamps and JSON structures.

    df = pd.read_csv(
        STAGING_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 3. Retrieve validation configuration
    # ------------------------------------------------------

    observation_rules = config["resources"]["Observation"]

    general_rules = config["general_rules"]

    # ------------------------------------------------------
    # 4. Identify required staging columns
    # ------------------------------------------------------

    required_columns = set(
        observation_rules["required_fields"]
    )

    # Include required source lineage columns.

    required_columns.update(
        general_rules["required_lineage_fields"]
    )

    # Include Patient and Encounter reference columns.

    required_columns.update(
        observation_rules["references"].keys()
    )

    # Include resource classification.

    required_columns.add("resourceType")

    # ------------------------------------------------------
    # 5. Verify source schema compatibility
    # ------------------------------------------------------

    missing_columns = (
        required_columns - set(df.columns)
    )

    if missing_columns:

        raise ValueError(
            f"Missing Observation staging columns: "
            f"{sorted(missing_columns)}"
        )

    # ------------------------------------------------------
    # 6. Convert DataFrame rows into dictionaries
    # ------------------------------------------------------

    return df.to_dict(orient="records")

# ==========================================================
# 7. BUILD ACCEPTED ENCOUNTER REFERENCE LOOKUP
# ==========================================================

def build_encounter_lookup(patient_lookup):

    """
    Build a reference lookup from accepted Silver Encounters.

    Parameters:
        patient_lookup (dict):
            Accepted Silver Patient reference lookup.

    Returns:
        dict:
            Composite Encounter reference keys mapped
            to Encounter and Patient UUIDs.

    Lookup structure:
        (source_file, source_full_url)
            -> (encounter_id, patient_id)

    Raises:
        FileNotFoundError:
            If the Silver Encounter dataset is missing.

        ValueError:
            If invalid or ambiguous parent records exist.
    """

    # ------------------------------------------------------
    # 1. Verify that the Encounter dataset exists
    # ------------------------------------------------------

    if not ENCOUNTER_PATH.exists():

        raise FileNotFoundError(
            f"Silver Encounter file not found: {ENCOUNTER_PATH}"
        )

    # ------------------------------------------------------
    # 2. Load accepted Encounter records
    # ------------------------------------------------------

    encounters = pd.read_csv(
        ENCOUNTER_PATH,
        dtype="string",
        keep_default_na=False
    )

    # ------------------------------------------------------
    # 3. Verify required parent columns
    # ------------------------------------------------------

    required_columns = {
        "encounter_id",
        "patient_id",
        "source_file",
        "source_full_url"
    }

    missing_columns = (
        required_columns - set(encounters.columns)
    )

    if missing_columns:

        raise ValueError(
            f"Missing Silver Encounter columns: "
            f"{sorted(missing_columns)}"
        )

    # Do not process Observations against an empty
    # Encounter parent dataset.

    if encounters.empty:

        raise ValueError(
            "Silver Encounter dataset contains no records"
        )

    # ------------------------------------------------------
    # 4. Initialize lookup collections
    # ------------------------------------------------------

    encounter_lookup = {}

    seen_ids = set()

    # Retrieve all accepted Silver Patient IDs.

    accepted_patient_ids = set(
        patient_lookup.values()
    )

    # ------------------------------------------------------
    # 5. Process accepted Encounter records
    # ------------------------------------------------------

    for record in encounters.to_dict(orient="records"):

        encounter_id = record["encounter_id"]

        patient_id = record["patient_id"]

        source_file = record["source_file"]

        full_url = record["source_full_url"]

        # Validate both resource identifiers.

        if not is_valid_uuid(encounter_id):

            raise ValueError(
                "Invalid Encounter ID detected in Silver"
            )

        if not is_valid_uuid(patient_id):

            raise ValueError(
                "Invalid Encounter Patient ID detected"
            )

        # Normalize UUID representations.

        encounter_id = str(
            UUID(encounter_id.strip())
        )

        patient_id = str(
            UUID(patient_id.strip())
        )

        # Verify that the Encounter belongs to an
        # accepted Silver Patient.

        if patient_id not in accepted_patient_ids:

            raise ValueError(
                "Orphaned Encounter detected in Silver"
            )

        # Verify source reference completeness.

        if is_missing(source_file) or is_missing(full_url):

            raise ValueError(
                "Incomplete Encounter source lineage"
            )

        # Detect unexpected duplicate Encounter IDs.

        if encounter_id in seen_ids:

            raise ValueError(
                "Duplicate Encounter ID detected in Silver"
            )

        seen_ids.add(encounter_id)

        # Construct a composite reference key.

        lookup_key = (
            source_file,
            full_url
        )

        # Prevent ambiguous Encounter references.

        if lookup_key in encounter_lookup:

            raise ValueError(
                "Duplicate Encounter reference key detected"
            )

        # Store both Encounter and Patient IDs.

        encounter_lookup[lookup_key] = (
            encounter_id,
            patient_id
        )

    # ------------------------------------------------------
    # 6. Return completed lookup
    # ------------------------------------------------------

    return encounter_lookup

# ==========================================================
# 8. OBSERVATION REFERENCE RESOLUTION
# ==========================================================

def resolve_observation_references(
    record,
    patient_lookup,
    encounter_lookup
):

    """
    Resolve Observation Patient and Encounter references.

    Parameters:
        record (dict):
            Source Observation record.

        patient_lookup (dict):
            Accepted Silver Patient lookup.

        encounter_lookup (dict):
            Accepted Silver Encounter lookup.

    Returns:
        tuple:
            Resolved Patient ID,
            resolved Encounter ID,
            validation issues.
    """

    # Initialize validation issues.

    issues = []

    # ------------------------------------------------------
    # 1. Resolve the Patient reference
    # ------------------------------------------------------

    # Reuse the reference resolver developed on Day 10.
    # Both Observation and Encounter use subject.reference
    # to reference the Patient in our dataset.

    patient_id, patient_issues = resolve_patient_reference(
        record,
        patient_lookup
    )

    issues.extend(patient_issues)

    # ------------------------------------------------------
    # 2. Retrieve the Encounter reference
    # ------------------------------------------------------

    source_file = record.get("_source_file")

    encounter_reference = record.get("encounter.reference")

    # Initialize the Encounter ID as missing.

    encounter_id = None

    # Missing mandatory fields will be reported by
    # the common required-field validator.

    if (
        is_missing(source_file)
        or is_missing(encounter_reference)
    ):

        return patient_id, encounter_id, issues

    # ------------------------------------------------------
    # 3. Construct the Encounter lookup key
    # ------------------------------------------------------

    lookup_key = (
        source_file,
        encounter_reference
    )

    # Retrieve the Encounter and its associated Patient.

    encounter_details = encounter_lookup.get(
        lookup_key
    )

    # ------------------------------------------------------
    # 4. Handle unresolved Encounter references
    # ------------------------------------------------------

    if encounter_details is None:

        issues.append(
            ValidationIssue(
                code="UNRESOLVED_ENCOUNTER_REFERENCE",
                field="encounter.reference",
                message=(
                    "Observation Encounter reference does "
                    "not resolve to an accepted Encounter"
                )
            )
        )

        return patient_id, encounter_id, issues

    # Unpack both values stored in the lookup.

    encounter_id, encounter_patient_id = encounter_details

    # ------------------------------------------------------
    # 5. Validate Patient-Encounter consistency
    # ------------------------------------------------------

    # Perform the comparison only when the Observation
    # Patient reference was successfully resolved.

    if patient_id is not None:

        if patient_id != encounter_patient_id:

            issues.append(
                ValidationIssue(
                    code="PATIENT_ENCOUNTER_MISMATCH",
                    field="subject.reference",
                    message=(
                        "Observation Patient does not match "
                        "the referenced Encounter Patient"
                    )
                )
            )

    # ------------------------------------------------------
    # 6. Return resolved references and issues
    # ------------------------------------------------------

    return patient_id, encounter_id, issues


# ==========================================================
# 9. OBSERVATION STATUS VALIDATION
# ==========================================================

def validate_observation_status(record, observation_rules):

    """
    Validate the Observation status against supported
    values and project-specific exclusion rules.

    Parameters:
        record (dict):
            Source Observation record.

        observation_rules (dict):
            Observation-specific validation configuration.

    Returns:
        list:
            Detected status validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # ------------------------------------------------------
    # 1. Normalize the Observation status
    # ------------------------------------------------------

    status = normalize_status(
        record.get("status")
    )

    # Create a temporary dictionary without modifying
    # the original staging record.

    normalized_record = {
        "status": status
    }

    # ------------------------------------------------------
    # 2. Validate supported status values
    # ------------------------------------------------------

    issues.extend(
        validate_allowed_value(
            normalized_record,
            "status",
            observation_rules["allowed_status"]
        )
    )

    # ------------------------------------------------------
    # 3. Apply project-specific exclusions
    # ------------------------------------------------------

    # Records marked entered-in-error are excluded
    # from our Silver analytical dataset.

    issues.extend(
        validate_flagged_value(
            normalized_record,
            "status",
            observation_rules["excluded_status"]
        )
    )

    return issues

# ==========================================================
# 10. OBSERVATION TIMESTAMP VALIDATION
# ==========================================================

def validate_observation_dates(record):

    """
    Validate Observation clinical timestamps.

    Parameters:
        record (dict):
            Source Observation record.

    Returns:
        list:
            Detected timestamp validation issues.
    """

    # Initialize validation issues.

    issues = []

    # ------------------------------------------------------
    # 1. Validate the effective timestamp
    # ------------------------------------------------------

    # Missing required effective timestamps are handled
    # by the common required-field validator.
    #
    # Populated timestamps must be valid and timezone-aware.

    issues.extend(
        validate_timestamp(
            record,
            "effectiveDateTime"
        )
    )

    # ------------------------------------------------------
    # 2. Validate the issued timestamp
    # ------------------------------------------------------

    # Issued timestamps are optional under our current
    # project configuration.
    #
    # Missing values remain null.

    issues.extend(
        validate_timestamp(
            record,
            "issued"
        )
    )

    return issues

# ==========================================================
# 11. OBSERVATION RESULT VALIDATION
# ==========================================================

def validate_observation_results(
    record,
    observation_rules
):

    """
    Validate supported Observation result representations.

    Parameters:
        record (dict):
            Source Observation record.

        observation_rules (dict):
            Observation-specific validation configuration.

    Returns:
        tuple:
            Active result types,
            parsed Observation components,
            validation issues.
    """

    # Initialize validation issues.

    issues = []

    # Store the result representations present
    # in the current Observation.

    active_result_types = []

    # ------------------------------------------------------
    # 1. Parse coded result arrays
    # ------------------------------------------------------

    # Validate the JSON structure of the coded result.
    # Distinguish a populated coding array from
    # an explicitly empty array.

    coded_values, coded_issues = parse_object_array(
        record,
        "valueCodeableConcept.coding"
    )

    issues.extend(coded_issues)

    # ------------------------------------------------------
    # 2. Identify populated result representations
    # ------------------------------------------------------

    # Retrieve supported result groups from the
    # centralized validation configuration.

    result_groups = observation_rules["result_types"]

    for result_type, fields in result_groups.items():

        field_presence = []

        for field in fields:

            if field == "valueCodeableConcept.coding":

                # A valid, empty coding array does not
                # represent an actual coded result.
                #
                # Invalid populated arrays remain marked
                # as present and generate parsing errors.

                if coded_values is None:

                    present = not is_missing(
                        record.get(field)
                    )

                else:

                    present = bool(coded_values)

            else:

                # All other result fields are evaluated
                # using the reusable missing-value checker.

                present = not is_missing(
                    record.get(field)
                )

            field_presence.append(present)

        # At least one populated field indicates that
        # this result representation is present.

        if any(field_presence):

            active_result_types.append(result_type)

    # ------------------------------------------------------
    # 3. Validate mutually exclusive top-level results
    # ------------------------------------------------------

    maximum_results = observation_rules[
        "maximum_top_level_result_types"
    ]

    if len(active_result_types) > maximum_results:

        issues.append(
            ValidationIssue(
                code="MULTIPLE_OBSERVATION_RESULT_TYPES",
                field="value[x]",
                message=(
                    "Observation contains multiple "
                    "top-level result representations"
                )
            )
        )

    # ------------------------------------------------------
    # 4. Validate numeric results
    # ------------------------------------------------------

    # Reuse the Decimal validator developed on Day 8.
    # Missing optional numeric values are permitted.

    issues.extend(
        validate_decimal(
            record,
            "valueQuantity.value"
        )
    )

    # Measurements without units may require review.
    # Do not automatically invent a measurement unit.

    if "numeric" in active_result_types:

        if is_missing(record.get("valueQuantity.unit")):

            issues.append(
                ValidationIssue(
                    code="MISSING_MEASUREMENT_UNIT",
                    field="valueQuantity.unit",
                    message=(
                        "Numeric Observation has no "
                        "measurement unit"
                    ),
                    severity="WARNING"
                )
            )

    # ------------------------------------------------------
    # 5. Parse Observation components
    # ------------------------------------------------------

    component_field = observation_rules[
        "component_field"
    ]

    components, component_issues = parse_observation_components(
        record,
        component_field
    )

    issues.extend(component_issues)

    # ------------------------------------------------------
    # 6. Validate component-only Observations
    # ------------------------------------------------------

    # A component-only Observation has no top-level result
    # but contains one or more component objects.

    if components and not active_result_types:

        if not observation_rules["allow_component_only"]:

            issues.append(
                ValidationIssue(
                    code="COMPONENT_ONLY_NOT_ALLOWED",
                    field=component_field,
                    message=(
                        "Component-only Observation is "
                        "excluded by project rules"
                    )
                )
            )

    # ------------------------------------------------------
    # 7. Detect Observations without supported results
    # ------------------------------------------------------

    # Avoid generating an unnecessary warning when
    # component parsing has already failed.

    if components is not None:

        if not active_result_types and not components:

            issues.append(
                ValidationIssue(
                    code="NO_SUPPORTED_OBSERVATION_RESULT",
                    field="value[x]",
                    message=(
                        "Observation has no supported "
                        "result or component values"
                    ),
                    severity=observation_rules[
                        "missing_supported_result_severity"
                    ]
                )
            )

    # ------------------------------------------------------
    # 8. Return result validation information
    # ------------------------------------------------------

    return active_result_types, components, issues

# ==========================================================
# 12. COMBINED OBSERVATION VALIDATION
# ==========================================================

def validate_observation_record(
    record,
    config,
    duplicate_ids,
    patient_lookup,
    encounter_lookup
):

    """
    Apply common and Observation-specific validation rules.

    Parameters:
        record (dict):
            Source Observation record.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Known duplicate Observation identifiers.

        patient_lookup (dict):
            Accepted Silver Patient lookup.

        encounter_lookup (dict):
            Accepted Silver Encounter lookup.

    Returns:
        tuple:
            Resolved Patient ID,
            resolved Encounter ID,
            active result types,
            parsed components,
            validation issues.
    """

    # Retrieve Observation-specific configuration.

    observation_rules = config["resources"]["Observation"]

    # ------------------------------------------------------
    # 1. Apply common resource validation
    # ------------------------------------------------------

    issues = validate_common_record(
        record,
        "Observation",
        config,
        duplicate_ids
    )

    # ------------------------------------------------------
    # 2. Resolve Patient and Encounter references
    # ------------------------------------------------------

    patient_id, encounter_id, reference_issues = (
        resolve_observation_references(
            record,
            patient_lookup,
            encounter_lookup
        )
    )

    issues.extend(reference_issues)

    # ------------------------------------------------------
    # 3. Validate Observation status
    # ------------------------------------------------------

    issues.extend(
        validate_observation_status(
            record,
            observation_rules
        )
    )

    # ------------------------------------------------------
    # 4. Validate Observation timestamps
    # ------------------------------------------------------

    issues.extend(
        validate_observation_dates(record)
    )

    # ------------------------------------------------------
    # 5. Validate clinical result representations
    # ------------------------------------------------------

    result_types, components, result_issues = (
        validate_observation_results(
            record,
            observation_rules
        )
    )

    issues.extend(result_issues)

    # ------------------------------------------------------
    # 6. Return combined validation results
    # ------------------------------------------------------

    return (
        patient_id,
        encounter_id,
        result_types,
        components,
        issues
    )

# ==========================================================
# 13. PRECISION-SAFE OBSERVATION COMPONENT PARSING
# ==========================================================

def parse_observation_components(record, field):

    """
    Parse nested Observation components while preserving
    exact numeric precision.

    Parameters:
        record (dict):
            Source Observation staging record.

        field (str):
            Source column containing the component array.

    Returns:
        tuple:
            Parsed component array and validation issues.
    """

    # Initialize validation issues.

    issues = []

    # Retrieve the component JSON string.

    raw_value = record.get(field)

    # ------------------------------------------------------
    # 1. Handle missing optional components
    # ------------------------------------------------------

    # Not every Observation contains components.
    # Missing components are represented by an empty list.

    if is_missing(raw_value):
        return [], issues

    # ------------------------------------------------------
    # 2. Parse components while preserving precision
    # ------------------------------------------------------

    try:

        # parse_float=Decimal prevents JSON decimal numbers
        # from being converted into binary floating-point
        # values.

        components = json.loads(
            raw_value,
            parse_float=Decimal,
            parse_constant=reject_json_constant
        )

    except (ValueError, TypeError, InvalidOperation):

        # Reject malformed JSON without stopping the
        # entire transformation pipeline.

        issues.append(
            ValidationIssue(
                code="INVALID_JSON",
                field=field,
                message=f"{field} contains invalid JSON"
            )
        )

        return None, issues

    # ------------------------------------------------------
    # 3. Validate the component array structure
    # ------------------------------------------------------

    if not isinstance(components, list):

        issues.append(
            ValidationIssue(
                code="INVALID_JSON_ARRAY",
                field=field,
                message=f"{field} must contain a JSON array"
            )
        )

        return None, issues

    # Each component must be a JSON object.

    if not all(
        isinstance(component, dict)
        for component in components
    ):

        issues.append(
            ValidationIssue(
                code="INVALID_ARRAY_ELEMENT",
                field=field,
                message=f"{field} must contain JSON objects"
            )
        )

        return None, issues

    return components, issues


# ==========================================================
# 14. COMPONENT CODING EXTRACTION
# ==========================================================

def serialize_component_json(value):

    """
    Serialize JSON values, including nested Decimal numbers,
    without converting Decimal values to floats or strings.
    """

    # The standard JSON encoder cannot serialize Decimal
    # directly. A finite Decimal is already a valid JSON
    # numeric representation.

    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite decimal value")
        return str(value)

    # Recursively serialize list elements and object values.
    # Use json.dumps for keys and standard JSON primitives
    # to preserve appropriate escaping and JSON types.

    if isinstance(value, list):
        return "[" + ",".join(
            serialize_component_json(item)
            for item in value
        ) + "]"

    if isinstance(value, dict):
        return "{" + ",".join(
            json.dumps(key, ensure_ascii=False)
            + ":"
            + serialize_component_json(item)
            for key, item in value.items()
        ) + "}"

    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False
    )


def extract_component_concept(concept, field, issues):

    """
    Extract coding and descriptive text from a component
    clinical concept (code or valueCodeableConcept).

    Parameters:
        concept (dict): Nested concept object.
        field (str): Source field path used for issue reporting.
        issues (list): Existing validation issue collection.

    Returns:
        tuple: Serialized coding array and cleaned text.
    """

    # Initialize optional output fields to None.

    coding_json = None
    concept_text = None

    # Missing optional concepts are handled by the calling
    # function when it determines whether a value is required.

    if concept is None:
        return coding_json, concept_text

    # A CodeableConcept must be represented by a JSON object.

    if not isinstance(concept, dict):
        issues.append(
            ValidationIssue(
                code="INVALID_CODEABLE_CONCEPT",
                field=field,
                message=f"{field} must contain a JSON object"
            )
        )
        return coding_json, concept_text

    # ------------------------------------------------------
    # 1. Extract and validate the coding array
    # ------------------------------------------------------

    coding = concept.get("coding")

    if coding is not None:

        # Require an array of objects when coding is present.
        # A valid empty list supplies no coding information.

        if (
            not isinstance(coding, list)
            or not all(
                isinstance(item, dict)
                for item in coding
            )
        ):
            issues.append(
                ValidationIssue(
                    code="INVALID_COMPONENT_CODING",
                    field=f"{field}.coding",
                    message="Coding must be an array of objects"
                )
            )

        elif coding:

            # Preserve the complete coding array as JSON
            # without reducing it to only its first coding.

            coding_json = serialize_component_json(coding)

    # ------------------------------------------------------
    # 2. Extract optional descriptive text
    # ------------------------------------------------------

    concept_text = clean_optional_text(
        concept.get("text"),
        f"{field}.text",
        issues
    )

    return coding_json, concept_text


# ==========================================================
# 15. INDIVIDUAL OBSERVATION COMPONENT TRANSFORMATION
# ==========================================================

def transform_observation_component(
    observation_id,
    component,
    component_index
):

    """
    Transform one nested Observation component into an
    11-column relational Silver child record.

    Parameters:
        observation_id (str): Canonical parent Observation UUID.
        component (dict): Parsed source component object.
        component_index (int): Zero-based array position.

    Returns:
        tuple: Transformed row and validation issues.
    """

    # Initialize an issue list and identify the original
    # source field path, e.g. component[0].valueQuantity.value.

    issues = []
    field_prefix = f"component[{component_index}]"

    # ------------------------------------------------------
    # 1. Initialize the target row and composite key
    # ------------------------------------------------------

    # Initialize unavailable clinical values to None.
    # Do not fabricate zero measurements or empty codes.

    row = dict.fromkeys(COMPONENT_COLUMNS)

    row["observation_id"] = observation_id
    row["component_index"] = component_index

    # ------------------------------------------------------
    # 2. Extract the component clinical code
    # ------------------------------------------------------

    code_coding, code_text = extract_component_concept(
        component.get("code"),
        f"{field_prefix}.code",
        issues
    )

    row["code_coding"] = code_coding
    row["code_text"] = code_text

    # Every component must contain a clinical code
    # representation under the current project policy.

    if code_coding is None and code_text is None:
        issues.append(
            ValidationIssue(
                code="MISSING_COMPONENT_CODE",
                field=f"{field_prefix}.code",
                message="Component must contain a clinical code"
            )
        )

    # ------------------------------------------------------
    # 3. Identify mutually exclusive result representations
    # ------------------------------------------------------

    supported_result_types = {
        "valueQuantity",
        "valueCodeableConcept",
        "valueString"
    }

    # Detect populated value[x] fields, including unsupported
    # types, rather than silently discarding unknown results.

    active_results = [
        field
        for field, value in component.items()
        if field.startswith("value")
        and not is_missing(value)
    ]

    # The project's current dataset requires exactly one
    # supported result per component. This is not a general
    # validator for every possible FHIR component.

    if len(active_results) != 1:
        issues.append(
            ValidationIssue(
                code="INVALID_COMPONENT_RESULT_COUNT",
                field=f"{field_prefix}.value[x]",
                message=(
                    "Component must contain exactly "
                    "one supported result representation"
                )
            )
        )
        return row, issues

    result_type = active_results[0]

    if result_type not in supported_result_types:
        issues.append(
            ValidationIssue(
                code="UNSUPPORTED_COMPONENT_RESULT",
                field=f"{field_prefix}.{result_type}",
                message="Component result type is unsupported"
            )
        )
        return row, issues

    # ------------------------------------------------------
    # 4. Transform a numeric measurement
    # ------------------------------------------------------

    if result_type == "valueQuantity":

        quantity = component.get("valueQuantity")

        # A Quantity must be an object containing its value
        # and optional measurement metadata.

        if not isinstance(quantity, dict):
            issues.append(
                ValidationIssue(
                    code="INVALID_COMPONENT_QUANTITY",
                    field=f"{field_prefix}.valueQuantity",
                    message="Quantity must be a JSON object"
                )
            )
            return row, issues

        # Reuse the exact Decimal conversion developed on
        # Day 8. Zero is a valid measurement, not missing.

        numeric_value = parse_decimal(quantity.get("value"))

        if numeric_value is None:
            issues.append(
                ValidationIssue(
                    code="INVALID_COMPONENT_NUMERIC_VALUE",
                    field=f"{field_prefix}.valueQuantity.value",
                    message=(
                        "Component numeric value must "
                        "contain a valid finite decimal"
                    )
                )
            )

        row["numeric_value"] = numeric_value

        # Preserve the measurement unit, code and system.

        row["numeric_unit"] = clean_optional_text(
            quantity.get("unit"),
            f"{field_prefix}.valueQuantity.unit",
            issues
        )

        row["numeric_code"] = clean_optional_text(
            quantity.get("code"),
            f"{field_prefix}.valueQuantity.code",
            issues
        )

        row["numeric_system"] = clean_optional_text(
            quantity.get("system"),
            f"{field_prefix}.valueQuantity.system",
            issues
        )

        # Missing measurement units are a warning rather
        # than a reason to invent a unit or reject the value.

        if row["numeric_unit"] is None:
            issues.append(
                ValidationIssue(
                    code="MISSING_COMPONENT_UNIT",
                    field=f"{field_prefix}.valueQuantity.unit",
                    message="Component has no measurement unit",
                    severity="WARNING"
                )
            )

    # ------------------------------------------------------
    # 5. Transform a coded clinical result
    # ------------------------------------------------------

    elif result_type == "valueCodeableConcept":

        coded_value, coded_text = extract_component_concept(
            component.get("valueCodeableConcept"),
            f"{field_prefix}.valueCodeableConcept",
            issues
        )

        row["coded_value"] = coded_value
        row["coded_value_text"] = coded_text

        # An empty coded result has no useful result value.

        if coded_value is None and coded_text is None:
            issues.append(
                ValidationIssue(
                    code="MISSING_COMPONENT_CODED_VALUE",
                    field=f"{field_prefix}.valueCodeableConcept",
                    message="Component coded result is empty"
                )
            )

    # ------------------------------------------------------
    # 6. Transform a text result
    # ------------------------------------------------------

    elif result_type == "valueString":

        row["string_value"] = clean_optional_text(
            component.get("valueString"),
            f"{field_prefix}.valueString",
            issues
        )

    # ------------------------------------------------------
    # 7. Return the transformed row and all validation issues
    # ------------------------------------------------------

    return row, issues


# ==========================================================
# 16. OBSERVATION COMPONENT COLLECTION TRANSFORMATION
# ==========================================================

def transform_observation_components(
    observation_id,
    components
):

    """
    Transform all components belonging to a parent Observation.

    Parameters:
        observation_id (str): Canonical Observation UUID.
        components (list): Parsed component objects.

    Returns:
        tuple: Component child rows and validation issues.

    Note:
        The calling parent transformation must reject the
        entire parent and discard all of its child rows if
        any component has an ERROR. This prevents orphaned
        rows and partial component loss.
    """

    component_rows = []
    issues = []

    # Observations without components have no child rows.

    if not components:
        return component_rows, issues

    # enumerate preserves each original zero-based array
    # position, even when an individual component fails.

    for component_index, component in enumerate(components):

        component_row, component_issues = (
            transform_observation_component(
                observation_id,
                component,
                component_index
            )
        )

        # Accumulate all warnings and errors for the caller,
        # including those from rejected components.

        issues.extend(component_issues)

        if not has_errors(component_issues):
            component_rows.append(component_row)

    # Do not publish any Silver files at this stage.
    # The next step will integrate the parent transformation
    # and decide whether the complete Observation is accepted.

    return component_rows, issues

# ==========================================================
# 17. INDIVIDUAL OBSERVATION TRANSFORMATION
# ==========================================================

def transform_observation(
    record,
    config,
    duplicate_ids,
    patient_lookup,
    encounter_lookup
):

    """
    Validate and transform an individual FHIR Observation
    into relational Silver parent and child records.

    Parameters:
        record (dict):
            Source Observation staging record.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Known duplicate Observation identifiers.

        patient_lookup (dict):
            Accepted Silver Patient reference lookup.

        encounter_lookup (dict):
            Accepted Silver Encounter reference lookup.

    Returns:
        tuple:
            Transformed parent Observation record,
            transformed component records,
            validation issues.

        If validation fails:
            None, empty list, validation issues.
    """

    # ------------------------------------------------------
    # 1. Apply combined Observation validation
    # ------------------------------------------------------

    # Reuse the validation functions developed in the
    # previous sections.
    #
    # These functions validate:
    # - Required fields
    # - UUID format and uniqueness
    # - Patient foreign keys
    # - Encounter foreign keys
    # - Patient-Encounter consistency
    # - Observation status
    # - Clinical timestamps
    # - Result representations
    # - Component array structure

    (
        patient_id,
        encounter_id,
        result_types,
        components,
        issues
    ) = validate_observation_record(
        record,
        config,
        duplicate_ids,
        patient_lookup,
        encounter_lookup
    )

    # Reject invalid records before performing additional
    # transformation operations.

    if has_errors(issues):
        return None, [], issues

    # ------------------------------------------------------
    # 2. Normalize the Observation primary key
    # ------------------------------------------------------

    # Convert the source identifier into a standardized
    # UUID string representation.

    observation_id = str(
        UUID(record["id"].strip())
    )

    # ------------------------------------------------------
    # 3. Validate and preserve clinical categories
    # ------------------------------------------------------

    # Observation categories are represented as nested
    # JSON arrays.
    #
    # Preserve the original JSON rather than discarding
    # clinical classification information.

    category, category_issues = preserve_json_array(
        record,
        "category"
    )

    issues.extend(category_issues)

    # ------------------------------------------------------
    # 4. Validate and preserve clinical coding
    # ------------------------------------------------------

    # Preserve the complete clinical coding array,
    # including coding systems, codes and descriptions.

    code_coding, coding_issues = preserve_json_array(
        record,
        "code.coding"
    )

    issues.extend(coding_issues)

    # Observation clinical coding is required by
    # the current project validation rules.
    #
    # An empty JSON array does not provide a clinical code.

    if code_coding is not None:

        if not json.loads(code_coding):

            issues.append(
                ValidationIssue(
                    code="MISSING_OBSERVATION_CODING",
                    field="code.coding",
                    message=(
                        "Observation must contain "
                        "clinical coding information"
                    )
                )
            )

    # Extract the optional clinical description.

    code_text = clean_optional_text(
        record.get("code.text"),
        "code.text",
        issues
    )

    # ------------------------------------------------------
    # 5. Convert clinical timestamps
    # ------------------------------------------------------

    # Convert validated timestamp strings into
    # timezone-aware Python datetime objects.

    effective_datetime = parse_timestamp(
        record.get("effectiveDateTime")
    )

    issued_datetime = parse_timestamp(
        record.get("issued")
    )

    # The issued timestamp is optional.
    # Missing values remain None.

    # ------------------------------------------------------
    # 6. Initialize result fields
    # ------------------------------------------------------

    # Initialize every supported result representation
    # as None.
    #
    # Only populate fields belonging to the actual
    # result representation.

    numeric_value = None
    numeric_unit = None
    numeric_code = None
    numeric_system = None

    coded_value = None
    coded_value_text = None

    string_value = None

    # ------------------------------------------------------
    # 7. Transform numeric Observation results
    # ------------------------------------------------------

    if "numeric" in result_types:

        # Convert the source measurement into Decimal
        # to preserve exact numeric precision.

        numeric_value = parse_decimal(
            record.get("valueQuantity.value")
        )

        # Preserve the measurement unit.

        numeric_unit = clean_optional_text(
            record.get("valueQuantity.unit"),
            "valueQuantity.unit",
            issues
        )

        # Preserve the measurement unit code.

        numeric_code = clean_optional_text(
            record.get("valueQuantity.code"),
            "valueQuantity.code",
            issues
        )

        # Preserve the measurement coding system.

        numeric_system = clean_optional_text(
            record.get("valueQuantity.system"),
            "valueQuantity.system",
            issues
        )

    # ------------------------------------------------------
    # 8. Transform coded Observation results
    # ------------------------------------------------------

    elif "coded" in result_types:

        # Preserve the complete coded result array.

        coded_value, coded_issues = preserve_json_array(
            record,
            "valueCodeableConcept.coding"
        )

        issues.extend(coded_issues)

        # Extract the textual description of the
        # coded clinical result.

        coded_value_text = clean_optional_text(
            record.get("valueCodeableConcept.text"),
            "valueCodeableConcept.text",
            issues
        )

    # ------------------------------------------------------
    # 9. Transform string Observation results
    # ------------------------------------------------------

    elif "string" in result_types:

        # Preserve the original text-based result.

        string_value = clean_optional_text(
            record.get("valueString"),
            "valueString",
            issues
        )

    # ------------------------------------------------------
    # 10. Preserve original component JSON
    # ------------------------------------------------------

    # Retain the original component JSON array in the
    # parent table, even though components are also
    # normalized into a separate relational child table.
    #
    # This supports source traceability and auditing.

    component_field = config["resources"][
        "Observation"
    ]["component_field"]

    raw_components = record.get(component_field)

    if is_missing(raw_components):
        component_json = None
    else:
        component_json = raw_components.strip()

    # ------------------------------------------------------
    # 11. Transform component child records
    # ------------------------------------------------------

    # Reuse the component transformation function
    # developed in the previous section.

    component_rows, component_issues = (
        transform_observation_components(
            observation_id,
            components
        )
    )

    issues.extend(component_issues)

    # ------------------------------------------------------
    # 12. Determine final record acceptance
    # ------------------------------------------------------

    # Reject the entire Observation if any validation
    # error exists.
    #
    # Discard all associated component rows to prevent:
    # - Orphaned child records
    # - Partial component loading
    # - Inconsistent parent-child relationships

    if has_errors(issues):
        return None, [], issues

    # ------------------------------------------------------
    # 13. Construct the Silver Observation record
    # ------------------------------------------------------

    transformed_record = {

        # Primary key and foreign keys.

        "observation_id": observation_id,

        "patient_id": patient_id,

        "encounter_id": encounter_id,

        # Observation classification.

        "status": normalize_status(
            record.get("status")
        ),

        "category": category,

        "code_coding": code_coding,

        "code_text": code_text,

        # Clinical timestamps.

        "effective_datetime": (
            effective_datetime.isoformat()
            if effective_datetime is not None
            else None
        ),

        "issued_datetime": (
            issued_datetime.isoformat()
            if issued_datetime is not None
            else None
        ),

        # Numeric result fields.

        "numeric_value": numeric_value,

        "numeric_unit": numeric_unit,

        "numeric_code": numeric_code,

        "numeric_system": numeric_system,

        # Coded result fields.

        "coded_value": coded_value,

        "coded_value_text": coded_value_text,

        # String result field.

        "string_value": string_value,

        # Original component JSON.

        "components": component_json,

        # Source lineage fields.

        "source_file": record["_source_file"],

        "source_entry_index": parse_integer(
            record["_entry_index"]
        ),

        "source_full_url": record["_full_url"]

    }

    # ------------------------------------------------------
    # 14. Return the complete transformation result
    # ------------------------------------------------------

    return transformed_record, component_rows, issues

# ==========================================================
# 18. MAIN OBSERVATION TRANSFORMATION PIPELINE
# ==========================================================

def main():

    """
    Execute the complete Observation transformation pipeline.

    Responsibilities:
        1. Load centralized validation configuration.
        2. Load Observation staging records.
        3. Build Patient and Encounter reference lookups.
        4. Identify duplicate Observation identifiers.
        5. Validate and transform Observation records.
        6. Extract and transform component records.
        7. Separate accepted and rejected Observations.
        8. Preserve validation warnings.
        9. Reconcile parent and child records.
        10. Generate Silver and Verify datasets.
        11. Display pipeline execution statistics.
    """

    # ------------------------------------------------------
    # 1. Load configuration and source records
    # ------------------------------------------------------

    print("--- Observation Transformation Pipeline ---")

    # Load the centralized validation rules.

    config = load_validation_config()

    # Load the Observation staging dataset.

    records = load_observation_records(config)

    print("Source records:", len(records))

    # Prevent an unexpectedly empty staging dataset
    # from overwriting previously generated Silver files.

    if not records:

        raise ValueError(
            "Observation staging dataset contains no records"
        )

    # ------------------------------------------------------
    # 2. Build accepted Patient reference lookup
    # ------------------------------------------------------

    # Only accepted Silver Patients are available for
    # Patient foreign key resolution.

    patient_lookup = build_patient_lookup()

    print(
        "Accepted Patient lookup keys:",
        len(patient_lookup)
    )

    # ------------------------------------------------------
    # 3. Build accepted Encounter reference lookup
    # ------------------------------------------------------

    # Load accepted Silver Encounters and their associated
    # Patient relationships.
    #
    # This lookup supports both Encounter reference
    # resolution and Patient-Encounter consistency checks.

    encounter_lookup = build_encounter_lookup(
        patient_lookup
    )

    print(
        "Accepted Encounter lookup keys:",
        len(encounter_lookup)
    )

    # ------------------------------------------------------
    # 4. Identify duplicate Observation identifiers
    # ------------------------------------------------------

    # Duplicate identifiers must be detected before
    # processing individual Observation records.

    duplicate_ids = find_duplicate_ids(records)

    print(
        "Distinct duplicate IDs:",
        len(duplicate_ids)
    )

    # ------------------------------------------------------
    # 5. Initialize output record collections
    # ------------------------------------------------------

    # Accepted parent Observation records.

    accepted_records = []

    # Accepted component child records.

    accepted_components = []

    # Rejected source Observation records.

    rejected_records = []

    # Accepted Observations containing warnings.

    warning_records = []

    # Initialize validation issue counters.

    total_errors = 0
    total_warnings = 0

    # Track expected component records belonging
    # to accepted parent Observations.

    expected_component_count = 0

    # ------------------------------------------------------
    # 6. Process every Observation record
    # ------------------------------------------------------

    for record in records:

        # Execute the integrated parent and child
        # transformation function.

        parent, children, issues = transform_observation(
            record,
            config,
            duplicate_ids,
            patient_lookup,
            encounter_lookup
        )

        # Count individual validation errors.

        total_errors += sum(
            issue.severity == "ERROR"
            for issue in issues
        )

        # Count individual validation warnings.

        total_warnings += sum(
            issue.severity == "WARNING"
            for issue in issues
        )

        # --------------------------------------------------
        # 7. Handle rejected Observation records
        # --------------------------------------------------

        if parent is None:

            # Preserve all original staging columns.
            #
            # This includes the original component JSON
            # so rejected records can be investigated
            # and reprocessed later.

            rejected_record = record.copy()

            # Serialize validation issues into a JSON array.
            #
            # Multiple rejection reasons can therefore
            # be stored in one CSV field.

            rejected_record["validation_issues"] = json.dumps(
                [
                    issue.to_dict()
                    for issue in issues
                ],
                ensure_ascii=False
            )

            rejected_records.append(rejected_record)

            # Do not retain any child component records
            # belonging to a rejected parent.

            continue

        # --------------------------------------------------
        # 8. Reconcile individual parent components
        # --------------------------------------------------

        # Determine the expected number of components
        # using the preserved source JSON array.

        if parent["components"] is not None:

            source_components = json.loads(
                parent["components"],
                parse_float=Decimal,
                parse_constant=reject_json_constant
            )

            expected_count = len(source_components)

        else:

            expected_count = 0

        # Every accepted parent must retain all its
        # original component records.

        if len(children) != expected_count:

            raise ValueError(
                "Component reconciliation failed for "
                f"Observation {parent['observation_id']}"
            )

        # Verify that the child records preserve the
        # original zero-based component positions.

        actual_indexes = [
            child["component_index"]
            for child in children
        ]

        expected_indexes = list(
            range(expected_count)
        )

        if actual_indexes != expected_indexes:

            raise ValueError(
                "Component index reconciliation failed for "
                f"Observation {parent['observation_id']}"
            )

        # Verify that every child belongs to the
        # current parent Observation.

        if any(
            child["observation_id"]
            != parent["observation_id"]
            for child in children
        ):

            raise ValueError(
                "Component parent relationship mismatch"
            )

        expected_component_count += expected_count

        # --------------------------------------------------
        # 9. Collect accepted parent and child records
        # --------------------------------------------------

        accepted_records.append(parent)

        # extend() adds individual component dictionaries
        # to the child record collection.
        #
        # Using append() here would create nested lists
        # instead of individual relational records.

        accepted_components.extend(children)

        # --------------------------------------------------
        # 10. Preserve accepted-record warnings
        # --------------------------------------------------

        # Warnings do not automatically reject otherwise
        # valid Observation records.

        warnings = [
            issue.to_dict()
            for issue in issues
            if issue.severity == "WARNING"
        ]

        if warnings:

            warning_records.append({

                "observation_id": parent["observation_id"],

                "patient_id": parent["patient_id"],

                "encounter_id": parent["encounter_id"],

                "source_file": parent["source_file"],

                "source_entry_index": parent[
                    "source_entry_index"
                ],

                "source_full_url": parent[
                    "source_full_url"
                ],

                "validation_issues": json.dumps(
                    warnings,
                    ensure_ascii=False
                )

            })

    # ------------------------------------------------------
    # 11. Perform parent record reconciliation
    # ------------------------------------------------------

    # Every source Observation must be classified
    # as either accepted or rejected.

    total_processed = (
        len(accepted_records)
        + len(rejected_records)
    )

    # Prevent output generation if any source record
    # has been lost or counted more than once.

    if len(records) != total_processed:

        raise ValueError(
            "Observation record reconciliation failed"
        )

    # ------------------------------------------------------
    # 12. Perform component record reconciliation
    # ------------------------------------------------------

    # Verify that every component belonging to an accepted
    # Observation has been transformed.

    if len(accepted_components) != expected_component_count:

        raise ValueError(
            "Observation component reconciliation failed"
        )

    # ------------------------------------------------------
    # 13. Verify parent primary key uniqueness
    # ------------------------------------------------------

    observation_ids = {
        row["observation_id"]
        for row in accepted_records
    }

    if len(observation_ids) != len(accepted_records):

        raise ValueError(
            "Duplicate Silver Observation primary keys"
        )

    # ------------------------------------------------------
    # 14. Verify component composite primary keys
    # ------------------------------------------------------

    # The component primary key consists of:
    #
    # observation_id + component_index

    component_keys = {

        (
            row["observation_id"],
            row["component_index"]
        )

        for row in accepted_components

    }

    if len(component_keys) != len(accepted_components):

        raise ValueError(
            "Duplicate Observation component primary keys"
        )

    # ------------------------------------------------------
    # 15. Verify parent-child referential integrity
    # ------------------------------------------------------

    # Every component must reference an accepted
    # Silver Observation.

    orphaned_components = sum(

        row["observation_id"] not in observation_ids

        for row in accepted_components

    )

    # Prevent orphaned records from entering Silver.

    if orphaned_components:

        raise ValueError(
            "Orphaned Observation components detected"
        )

    # ------------------------------------------------------
    # 16. Verify target schemas
    # ------------------------------------------------------

    # Ensure every output record contains the expected
    # target columns in the correct order.

    if any(
        list(row.keys()) != TARGET_COLUMNS
        for row in accepted_records
    ):

        raise ValueError(
            "Observation target schema verification failed"
        )

    if any(
        list(row.keys()) != COMPONENT_COLUMNS
        for row in accepted_components
    ):

        raise ValueError(
            "Component target schema verification failed"
        )

    # ------------------------------------------------------
    # 17. Define rejected record schema
    # ------------------------------------------------------

    # Preserve every original staging column and append
    # the validation issue information.

    rejected_columns = list(
        records[0].keys()
    )

    rejected_columns.append(
        "validation_issues"
    )

    # ------------------------------------------------------
    # 18. Define accepted warning report schema
    # ------------------------------------------------------

    # Preserve primary keys, foreign keys and source
    # lineage so that warnings remain traceable.

    warning_columns = [
        "observation_id",
        "patient_id",
        "encounter_id",
        "source_file",
        "source_entry_index",
        "source_full_url",
        "validation_issues"
    ]

    # ------------------------------------------------------
    # 19. Write accepted Observation records
    # ------------------------------------------------------

    write_csv(
        SILVER_PATH,
        accepted_records,
        TARGET_COLUMNS
    )

    # ------------------------------------------------------
    # 20. Write accepted component records
    # ------------------------------------------------------

    write_csv(
        COMPONENT_PATH,
        accepted_components,
        COMPONENT_COLUMNS
    )

    # ------------------------------------------------------
    # 21. Write rejected Observation records
    # ------------------------------------------------------

    write_csv(
        VERIFY_PATH,
        rejected_records,
        rejected_columns
    )

    # ------------------------------------------------------
    # 22. Write accepted-record warnings
    # ------------------------------------------------------

    write_csv(
        WARNINGS_PATH,
        warning_records,
        warning_columns
    )

    # ------------------------------------------------------
    # 23. Calculate pipeline statistics
    # ------------------------------------------------------

    # Calculate the percentage of source Observations
    # successfully accepted into Silver.

    acceptance_rate = (

        len(accepted_records) / len(records)

    ) * 100

    # Calculate the combined relational record count.
    #
    # Component rows are counted separately because
    # they are derived child records, not independent
    # source FHIR Observation resources.

    total_silver_records = (
        len(accepted_records)
        + len(accepted_components)
    )

    # ------------------------------------------------------
    # 24. Display pipeline execution summary
    # ------------------------------------------------------

    print("\n--- Observation Transformation Summary ---")

    print("Source records:", len(records))

    print("Accepted Observations:", len(accepted_records))

    print("Rejected Observations:", len(rejected_records))

    print(
        "Accepted records with warnings:",
        len(warning_records)
    )

    print("Accepted components:", len(accepted_components))

    print("Total Silver records:", total_silver_records)

    print("Validation errors:", total_errors)

    print("Validation warnings:", total_warnings)

    print(f"Acceptance rate: {acceptance_rate:.2f}%")

    # ------------------------------------------------------
    # 25. Display reconciliation results
    # ------------------------------------------------------

    print("\n--- Observation Reconciliation Summary ---")

    print("Expected components:", expected_component_count)

    print("Actual components:", len(accepted_components))

    print("Unique Observation IDs:", len(observation_ids))

    print("Unique component keys:", len(component_keys))

    print("Orphaned components:", orphaned_components)

    print("Parent record reconciliation: PASSED")

    print("Component reconciliation: PASSED")

    print("Referential integrity: PASSED")

    print("Target schema verification: PASSED")

    # ------------------------------------------------------
    # 26. Display generated output locations
    # ------------------------------------------------------

    print("\nSilver Observation output:", SILVER_PATH)

    print("Silver component output:", COMPONENT_PATH)

    print("Rejected output:", VERIFY_PATH)

    print("Warning output:", WARNINGS_PATH)


# ==========================================================
# 19. SCRIPT ENTRY POINT
# ==========================================================

# Execute the pipeline only when this module is run
# directly as the main program.
#
# Importing functions from this module will not
# automatically execute the transformation.

if __name__ == "__main__":

    main()
