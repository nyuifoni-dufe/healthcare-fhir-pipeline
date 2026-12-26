"""
Script: transform_conditions.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Transform FHIR Condition staging records into
    validated relational Silver datasets.

Responsibilities:
    1. Load Condition staging records.
    2. Resolve Patient and Encounter references.
    3. Validate patient relationship consistency.
    4. Validate Condition identifiers.
    5. Validate clinical and verification statuses.
    6. Validate clinical timestamps and chronology.
    7. Preserve nested clinical coding information.
    8. Preserve source lineage.
    9. Generate Silver and Verify datasets.
    10. Reconcile source and output record counts.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import json                 # Parse and serialize JSON
import pandas as pd         # Read staging datasets

from pathlib import Path    # Manage filesystem paths
from uuid import UUID       # Normalize resource identifiers


# ==========================================================
# 2. IMPORT REUSABLE VALIDATION FUNCTIONS
# ==========================================================

# Reuse the validation framework developed on Day 8.

from scripts.validation_rules import (
    ValidationIssue,
    load_validation_config,
    is_missing,
    find_duplicate_ids,
    validate_common_record,
    validate_timestamp,
    validate_period,
    parse_timestamp,
    parse_integer,
    has_errors
)


# ==========================================================
# 3. IMPORT SHARED TRANSFORMATION FUNCTIONS
# ==========================================================

# Reuse Patient transformation utilities.

from scripts.transform_patients import (
    parse_object_array,
    clean_optional_text,
    write_csv
)

# Reuse Patient reference resolution and JSON preservation
# functions developed during Encounter transformation.

from scripts.transform_encounters import (
    build_patient_lookup,
    resolve_patient_reference,
    preserve_json_array
)

# Reuse the accepted Encounter reference lookup
# developed during Observation transformation.

from scripts.transform_observations import (
    build_encounter_lookup
)


# ==========================================================
# 4. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

# Resolve the project root independently of the current
# working directory.

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Define the source Condition staging dataset.

STAGING_PATH = (
    PROJECT_ROOT / "data" / "staging" / "Condition.csv"
)

# Define the accepted Silver Condition dataset.

SILVER_PATH = (
    PROJECT_ROOT / "data" / "silver" / "conditions.csv"
)

# Define the rejected Condition dataset.

VERIFY_PATH = (
    PROJECT_ROOT / "data" / "verify" / "conditions_rejected.csv"
)

# Define the accepted-record warning dataset.

WARNINGS_PATH = (
    PROJECT_ROOT / "data" / "verify" / "conditions_warnings.csv"
)


# ==========================================================
# 5. DEFINE THE CONDITION TARGET SCHEMA
# ==========================================================

# The target schema follows the source-to-target mapping
# developed on Day 5.
#
# Each Silver record represents one individual
# FHIR Condition resource.

TARGET_COLUMNS = [
    "condition_id",
    "patient_id",
    "encounter_id",
    "category",
    "clinical_status",
    "verification_status",
    "code_coding",
    "code_text",
    "onset_datetime",
    "abatement_datetime",
    "recorded_datetime",
    "source_file",
    "source_entry_index",
    "source_full_url"
]


# ==========================================================
# 6. LOAD CONDITION STAGING RECORDS
# ==========================================================

def load_condition_records(config):

    """
    Load Condition staging records into dictionaries.

    Parameters:
        config (dict):
            Centralized validation configuration.

    Returns:
        list:
            Collection of Condition staging records.
    """

    # ------------------------------------------------------
    # 1. Verify that the source file exists
    # ------------------------------------------------------

    if not STAGING_PATH.exists():

        raise FileNotFoundError(
            f"Condition staging file not found: {STAGING_PATH}"
        )

    # ------------------------------------------------------
    # 2. Load the staging dataset
    # ------------------------------------------------------

    # Read fields as strings to preserve UUIDs,
    # timestamps and JSON structures.
    #
    # keep_default_na=False prevents pandas from
    # automatically converting missing values into NaN.

    df = pd.read_csv(
        STAGING_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 3. Retrieve validation configuration
    # ------------------------------------------------------

    condition_rules = config["resources"]["Condition"]

    general_rules = config["general_rules"]

    # ------------------------------------------------------
    # 4. Identify required staging columns
    # ------------------------------------------------------

    required_columns = set(
        condition_rules["required_fields"]
    )

    # Include required source lineage columns.

    required_columns.update(
        general_rules["required_lineage_fields"]
    )

    # Include Patient and Encounter references.

    required_columns.update(
        condition_rules["references"].keys()
    )

    # Include the resource classification column.

    required_columns.add("resourceType")

    # ------------------------------------------------------
    # 5. Verify mapped source columns
    # ------------------------------------------------------

    # These columns must exist in the current staging schema,
    # even when individual values are optional.
    #
    # Missing columns indicate possible schema drift.

    required_columns.update([
        "category",
        "clinicalStatus.coding",
        "verificationStatus.coding",
        "code.text",
        "onsetDateTime",
        "abatementDateTime",
        "recordedDate"
    ])

    missing_columns = (
        required_columns - set(df.columns)
    )

    if missing_columns:

        raise ValueError(
            "Missing Condition staging columns: "
            f"{sorted(missing_columns)}"
        )

    # ------------------------------------------------------
    # 6. Convert DataFrame rows into dictionaries
    # ------------------------------------------------------

    return df.to_dict(orient="records")

# ==========================================================
# 7. CLINICAL RESOURCE REFERENCE RESOLUTION
# ==========================================================

def resolve_clinical_references(
    record,
    patient_lookup,
    encounter_lookup
):

    """
    Resolve Patient and Encounter references for
    clinical FHIR resources.

    Parameters:
        record (dict):
            Source clinical resource.

        patient_lookup (dict):
            Accepted Silver Patient reference lookup.

        encounter_lookup (dict):
            Accepted Silver Encounter reference lookup.

    Returns:
        tuple:
            Resolved Patient UUID,
            resolved Encounter UUID,
            validation issues.
    """

    # ------------------------------------------------------
    # 1. Resolve the Patient reference
    # ------------------------------------------------------

    # Reuse the existing Patient reference resolver.

    patient_id, issues = resolve_patient_reference(
        record,
        patient_lookup
    )

    encounter_id = None

    # ------------------------------------------------------
    # 2. Retrieve original Encounter reference information
    # ------------------------------------------------------

    source_file = record.get("_source_file")

    encounter_reference = record.get(
        "encounter.reference"
    )

    # Missing required references will be reported
    # by the common resource validator.

    if (
        is_missing(source_file)
        or is_missing(encounter_reference)
    ):

        return patient_id, encounter_id, issues

    # ------------------------------------------------------
    # 3. Construct the Encounter lookup key
    # ------------------------------------------------------

    # FHIR references must be resolved within their
    # original source bundle context.

    lookup_key = (
        source_file,
        encounter_reference
    )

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
                    "Encounter reference does not resolve "
                    "to an accepted Silver Encounter"
                )
            )
        )

        return patient_id, encounter_id, issues

    # ------------------------------------------------------
    # 5. Extract resolved Encounter information
    # ------------------------------------------------------

    # The Encounter lookup contains both its identifier
    # and the associated Patient identifier.

    encounter_id, encounter_patient_id = (
        encounter_details
    )

    # ------------------------------------------------------
    # 6. Verify Patient-Encounter relationship consistency
    # ------------------------------------------------------

    # A valid Patient and a valid Encounter are not sufficient.
    #
    # The referenced Encounter must belong to the
    # same Patient referenced by the clinical resource.

    if patient_id is not None:

        if patient_id != encounter_patient_id:

            issues.append(
                ValidationIssue(
                    code="PATIENT_ENCOUNTER_MISMATCH",
                    field="encounter.reference",
                    message=(
                        "Referenced Encounter belongs "
                        "to a different Patient"
                    )
                )
            )

    # ------------------------------------------------------
    # 7. Return resolved identifiers and validation issues
    # ------------------------------------------------------

    return patient_id, encounter_id, issues

# ==========================================================
# 8. CONDITION STATUS CONFIGURATION
# ==========================================================

# Define the supported clinical status codes based
# on the project's documented validation rules.

ALLOWED_CLINICAL_STATUSES = {
    "active",
    "recurrence",
    "relapse",
    "inactive",
    "remission",
    "resolved"
}

# Define the supported verification status codes.

ALLOWED_VERIFICATION_STATUSES = {
    "unconfirmed",
    "provisional",
    "differential",
    "confirmed",
    "refuted",
    "entered-in-error"
}

# Define clinical statuses that are consistent with
# an abatement timestamp under the project rules.

ABATED_CLINICAL_STATUSES = {
    "inactive",
    "remission",
    "resolved"
}

# Define the expected status coding systems.

CLINICAL_STATUS_SYSTEM = (
    "http://terminology.hl7.org/CodeSystem/condition-clinical"
)

VERIFICATION_STATUS_SYSTEM = (
    "http://terminology.hl7.org/CodeSystem/condition-ver-status"
)

# ==========================================================
# 9. NESTED STATUS CODING VALIDATION
# ==========================================================

def validate_status_coding(
    record,
    field,
    expected_system,
    allowed_codes
):

    """
    Validate a nested status coding array.

    Parameters:
        record (dict):
            Source Condition record.

        field (str):
            Source status coding column.

        expected_system (str):
            Expected clinical coding system.

        allowed_codes (set):
            Supported status codes.

    Returns:
        tuple:
            Validated status code and validation issues.
    """

    # ------------------------------------------------------
    # 1. Parse the nested JSON coding array
    # ------------------------------------------------------

    codings, issues = parse_object_array(
        record,
        field
    )

    # Invalid JSON is already reported by the parser.

    if codings is None:

        return None, issues

    # ------------------------------------------------------
    # 2. Handle missing optional statuses
    # ------------------------------------------------------

    if is_missing(record.get(field)):

        return None, issues

    # A populated status field must contain coding data.

    if not codings:

        issues.append(
            ValidationIssue(
                code="EMPTY_STATUS_CODING",
                field=field,
                message="Status coding array cannot be empty"
            )
        )

        return None, issues

    # ------------------------------------------------------
    # 3. Identify codes from the expected coding system
    # ------------------------------------------------------

    status_codes = set()

    for coding in codings:

        system = coding.get("system")

        code = coding.get("code")

        # Only interpret status codes from the expected
        # coding system.
        #
        # Additional coding systems may be preserved in
        # the original JSON without being interpreted here.

        if system != expected_system:

            continue

        # Verify that the code contains an allowed value.

        if (
            not isinstance(code, str)
            or code not in allowed_codes
        ):

            issues.append(
                ValidationIssue(
                    code="INVALID_STATUS_CODE",
                    field=field,
                    message=(
                        "Status coding contains "
                        "an unsupported code"
                    )
                )
            )

            continue

        status_codes.add(code)

    # ------------------------------------------------------
    # 4. Require a valid status from the expected system
    # ------------------------------------------------------

    if not status_codes:

        issues.append(
            ValidationIssue(
                code="MISSING_VALID_STATUS_CODING",
                field=field,
                message=(
                    "No valid status code was found "
                    "in the expected coding system"
                )
            )
        )

        return None, issues

    # ------------------------------------------------------
    # 5. Detect conflicting status codes
    # ------------------------------------------------------

    if len(status_codes) > 1:

        issues.append(
            ValidationIssue(
                code="CONFLICTING_STATUS_CODES",
                field=field,
                message=(
                    "Status coding contains "
                    "conflicting status values"
                )
            )
        )

        return None, issues

    # ------------------------------------------------------
    # 6. Return the validated status
    # ------------------------------------------------------

    return next(iter(status_codes)), issues

# ==========================================================
# 10. CONDITION CLINICAL AND VERIFICATION STATUS VALIDATION
# ==========================================================

def validate_condition_status(record, condition_rules):

    """
    Validate Condition clinical and verification statuses.

    Returns:
        tuple:
            Clinical status,
            verification status,
            validation issues.
    """

    issues = []

    # ------------------------------------------------------
    # 1. Validate clinical status
    # ------------------------------------------------------

    clinical_field = condition_rules[
        "clinical_status_field"
    ]

    clinical_status, clinical_issues = (
        validate_status_coding(
            record,
            clinical_field,
            CLINICAL_STATUS_SYSTEM,
            ALLOWED_CLINICAL_STATUSES
        )
    )

    issues.extend(clinical_issues)

    # ------------------------------------------------------
    # 2. Validate verification status
    # ------------------------------------------------------

    verification_field = condition_rules[
        "verification_status_field"
    ]

    verification_status, verification_issues = (
        validate_status_coding(
            record,
            verification_field,
            VERIFICATION_STATUS_SYSTEM,
            ALLOWED_VERIFICATION_STATUSES
        )
    )

    issues.extend(verification_issues)

    # ------------------------------------------------------
    # 3. Reject excluded verification statuses
    # ------------------------------------------------------

    # Retrieve excluded values from the centralized
    # validation configuration.

    excluded_statuses = condition_rules[
        "excluded_verification_status"
    ]

    # Conditions entered in error must not be loaded
    # into the analytical Silver dataset.

    if verification_status in excluded_statuses:

        issues.append(
            ValidationIssue(
                code="EXCLUDED_VERIFICATION_STATUS",
                field=verification_field,
                message=(
                    "Verification status is excluded "
                    "by project validation rules"
                )
            )
        )

    # ------------------------------------------------------
    # 4. Return validation results
    # ------------------------------------------------------

    return (
        clinical_status,
        verification_status,
        issues
    )

# ==========================================================
# 11. CONDITION TIMESTAMP AND CHRONOLOGY VALIDATION
# ==========================================================

def validate_condition_dates(
    record,
    condition_rules,
    clinical_status
):

    """
    Validate Condition timestamps and conditional
    abatement requirements.

    Returns:
        list: Detected validation issues.
    """

    issues = []

    # ------------------------------------------------------
    # 1. Retrieve configured timestamp fields
    # ------------------------------------------------------

    onset_field = condition_rules["start_field"]

    abatement_field = condition_rules["end_field"]

    recorded_field = "recordedDate"

    # ------------------------------------------------------
    # 2. Validate onset timestamp
    # ------------------------------------------------------

    issues.extend(
        validate_timestamp(
            record,
            onset_field
        )
    )

    # ------------------------------------------------------
    # 3. Validate abatement timestamp
    # ------------------------------------------------------

    # Abatement is optional.
    # Missing timestamps are not automatically errors.

    issues.extend(
        validate_timestamp(
            record,
            abatement_field
        )
    )

    # ------------------------------------------------------
    # 4. Validate recorded timestamp
    # ------------------------------------------------------

    issues.extend(
        validate_timestamp(
            record,
            recorded_field
        )
    )

    # ------------------------------------------------------
    # 5. Validate onset and abatement chronology
    # ------------------------------------------------------

    # The reusable period validator compares timestamps
    # while accounting for their respective UTC offsets.

    issues.extend(
        validate_period(
            record,
            onset_field,
            abatement_field
        )
    )

    # ------------------------------------------------------
    # 6. Validate conditional abatement status
    # ------------------------------------------------------

    # An abated condition must have an appropriate
    # clinical status under project rule CON-013.

    abatement_value = record.get(abatement_field)

    if not is_missing(abatement_value):

        if clinical_status not in ABATED_CLINICAL_STATUSES:

            issues.append(
                ValidationIssue(
                    code="INVALID_ABATEMENT_STATUS",
                    field=abatement_field,
                    message=(
                        "An abated Condition must have "
                        "an inactive, remission or resolved "
                        "clinical status"
                    )
                )
            )

    # ------------------------------------------------------
    # 7. Return all timestamp validation issues
    # ------------------------------------------------------

    return issues

# ==========================================================
# 12. CLINICAL CODING VALIDATION
# ==========================================================

def validate_clinical_coding(record, field):

    """
    Validate and preserve a clinical coding array.

    Parameters:
        record (dict):
            Source clinical resource.

        field (str):
            Source clinical coding column.

    Returns:
        tuple:
            Preserved JSON coding array and validation issues.
    """

    # ------------------------------------------------------
    # 1. Parse and validate the JSON array structure
    # ------------------------------------------------------

    codings, issues = parse_object_array(
        record,
        field
    )

    # Invalid JSON has already been reported
    # by the reusable parser.

    if codings is None:

        return None, issues

    # Missing required coding fields will be reported
    # by the common resource validator.

    if is_missing(record.get(field)):

        return None, issues

    # ------------------------------------------------------
    # 2. Verify that clinical coding information exists
    # ------------------------------------------------------

    valid_codes = 0

    for coding in codings:

        code = coding.get("code")

        # Count populated clinical code strings.

        if isinstance(code, str) and code.strip():

            valid_codes += 1

    # A populated coding array must contain at least
    # one meaningful clinical code.

    if valid_codes == 0:

        issues.append(
            ValidationIssue(
                code="MISSING_CLINICAL_CODE",
                field=field,
                message=(
                    "Clinical coding must contain "
                    "at least one populated code"
                )
            )
        )

        return None, issues

    # ------------------------------------------------------
    # 3. Preserve original clinical coding information
    # ------------------------------------------------------

    # Preserve the complete original JSON array,
    # including coding systems, codes and descriptions.

    return record[field].strip(), issues

# ==========================================================
# 13. INDIVIDUAL CONDITION TRANSFORMATION
# ==========================================================

def transform_condition(
    record,
    config,
    duplicate_ids,
    patient_lookup,
    encounter_lookup
):

    """
    Validate and transform an individual FHIR Condition
    into a relational Silver record.

    Parameters:
        record (dict):
            Source Condition staging record.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Known duplicate Condition identifiers.

        patient_lookup (dict):
            Accepted Silver Patient reference lookup.

        encounter_lookup (dict):
            Accepted Silver Encounter reference lookup.

    Returns:
        tuple:
            Transformed Condition record and validation issues.

        Invalid records return None and their validation issues.
    """

    # ------------------------------------------------------
    # 1. Retrieve Condition-specific validation rules
    # ------------------------------------------------------

    condition_rules = config["resources"]["Condition"]

    # ------------------------------------------------------
    # 2. Apply common resource validation
    # ------------------------------------------------------

    # Validate:
    # - Required fields
    # - UUID format
    # - Identifier uniqueness
    # - Resource classification
    # - Source lineage

    issues = validate_common_record(
        record,
        "Condition",
        config,
        duplicate_ids
    )

    # ------------------------------------------------------
    # 3. Resolve Patient and Encounter references
    # ------------------------------------------------------

    patient_id, encounter_id, reference_issues = (
        resolve_clinical_references(
            record,
            patient_lookup,
            encounter_lookup
        )
    )

    issues.extend(reference_issues)

    # ------------------------------------------------------
    # 4. Validate clinical and verification statuses
    # ------------------------------------------------------

    (
        clinical_status_code,
        verification_status_code,
        status_issues

    ) = validate_condition_status(
        record,
        condition_rules
    )

    issues.extend(status_issues)

    # ------------------------------------------------------
    # 5. Validate Condition timestamps
    # ------------------------------------------------------

    # Validate onset, abatement and recorded timestamps.
    #
    # Ensure that abatement does not precede onset
    # and is consistent with the clinical status.

    issues.extend(
        validate_condition_dates(
            record,
            condition_rules,
            clinical_status_code
        )
    )

    # ------------------------------------------------------
    # 6. Validate and preserve Condition categories
    # ------------------------------------------------------

    category, category_issues = preserve_json_array(
        record,
        "category"
    )

    issues.extend(category_issues)

    # ------------------------------------------------------
    # 7. Validate and preserve clinical diagnosis codes
    # ------------------------------------------------------

    code_coding, coding_issues = validate_clinical_coding(
        record,
        "code.coding"
    )

    issues.extend(coding_issues)

    # ------------------------------------------------------
    # 8. Extract the Condition description
    # ------------------------------------------------------

    # Preserve the original clinical description
    # while removing surrounding whitespace.

    code_text = clean_optional_text(
        record.get("code.text"),
        "code.text",
        issues
    )

    # ------------------------------------------------------
    # 9. Determine final Condition acceptance
    # ------------------------------------------------------

    # Reject records containing any validation error.
    #
    # Warning-only records remain eligible for Silver.

    if has_errors(issues):

        return None, issues

    # ------------------------------------------------------
    # 10. Normalize the Condition identifier
    # ------------------------------------------------------

    condition_id = str(
        UUID(record["id"].strip())
    )

    # ------------------------------------------------------
    # 11. Preserve validated status JSON arrays
    # ------------------------------------------------------

    # Although individual status codes were extracted
    # for validation, preserve the complete original
    # coding arrays in the Silver dataset.

    clinical_field = condition_rules[
        "clinical_status_field"
    ]

    verification_field = condition_rules[
        "verification_status_field"
    ]

    clinical_status = record.get(clinical_field)

    verification_status = record.get(verification_field)

    # Preserve missing optional values as None.

    if is_missing(clinical_status):

        clinical_status = None

    else:

        clinical_status = clinical_status.strip()

    if is_missing(verification_status):

        verification_status = None

    else:

        verification_status = verification_status.strip()

    # ------------------------------------------------------
    # 12. Convert clinical timestamps
    # ------------------------------------------------------

    # Convert validated timestamps into timezone-aware
    # Python datetime objects.

    onset_datetime = parse_timestamp(
        record.get(condition_rules["start_field"])
    )

    abatement_datetime = parse_timestamp(
        record.get(condition_rules["end_field"])
    )

    recorded_datetime = parse_timestamp(
        record.get("recordedDate")
    )

    # ------------------------------------------------------
    # 13. Construct the Silver Condition record
    # ------------------------------------------------------

    transformed_record = {

        # Primary key.

        "condition_id": condition_id,

        # Patient and Encounter foreign keys.

        "patient_id": patient_id,

        "encounter_id": encounter_id,

        # Clinical classification information.

        "category": category,

        "clinical_status": clinical_status,

        "verification_status": verification_status,

        # Clinical diagnosis coding.

        "code_coding": code_coding,

        "code_text": code_text,

        # Clinical timestamps.
        #
        # Convert valid datetime objects into ISO format.
        # Missing optional timestamps remain None.

        "onset_datetime": (
            onset_datetime.isoformat()
            if onset_datetime is not None
            else None
        ),

        "abatement_datetime": (
            abatement_datetime.isoformat()
            if abatement_datetime is not None
            else None
        ),

        "recorded_datetime": (
            recorded_datetime.isoformat()
            if recorded_datetime is not None
            else None
        ),

        # Preserve source lineage.

        "source_file": record["_source_file"],

        "source_entry_index": parse_integer(
            record["_entry_index"]
        ),

        "source_full_url": record["_full_url"]

    }

    # ------------------------------------------------------
    # 14. Return transformation results
    # ------------------------------------------------------

    return transformed_record, issues

# ==========================================================
# 14. REUSABLE CLINICAL RESOURCE TRANSFORMATION PIPELINE
# ==========================================================

def run_clinical_pipeline(
    resource_type,
    load_records,
    transform_record,
    target_columns,
    silver_path,
    verify_path,
    warnings_path
):

    """
    Execute a reusable clinical resource transformation
    pipeline for Condition and Procedure resources.

    Parameters:
        resource_type (str):
            Name of the FHIR resource.

        load_records (function):
            Function responsible for loading staging records.

        transform_record (function):
            Function responsible for transforming each record.

        target_columns (list):
            Expected Silver target schema.

        silver_path (Path):
            Accepted Silver output location.

        verify_path (Path):
            Rejected record output location.

        warnings_path (Path):
            Accepted-record warning output location.
    """

    # ------------------------------------------------------
    # 1. Load configuration and staging records
    # ------------------------------------------------------

    print(f"--- {resource_type} Transformation Pipeline ---")

    config = load_validation_config()

    records = load_records(config)

    print("Source records:", len(records))

    # Prevent an unexpectedly empty source dataset
    # from replacing previously generated outputs.

    if not records:

        raise ValueError(
            f"{resource_type} staging dataset is empty"
        )

    # ------------------------------------------------------
    # 2. Build accepted parent reference lookups
    # ------------------------------------------------------

    patient_lookup = build_patient_lookup()

    encounter_lookup = build_encounter_lookup(
        patient_lookup
    )

    print(
        "Accepted Patient lookup keys:",
        len(patient_lookup)
    )

    print(
        "Accepted Encounter lookup keys:",
        len(encounter_lookup)
    )

    # ------------------------------------------------------
    # 3. Identify duplicate resource identifiers
    # ------------------------------------------------------

    duplicate_ids = find_duplicate_ids(records)

    print(
        "Distinct duplicate IDs:",
        len(duplicate_ids)
    )

    # Determine the resource-specific target primary key.
    #
    # Examples:
    # Condition -> condition_id
    # Procedure -> procedure_id

    primary_key = f"{resource_type.lower()}_id"

    # ------------------------------------------------------
    # 4. Initialize output collections
    # ------------------------------------------------------

    accepted_records = []

    rejected_records = []

    warning_records = []

    total_errors = 0

    total_warnings = 0

    # ------------------------------------------------------
    # 5. Process individual staging records
    # ------------------------------------------------------

    for record in records:

        # Execute the supplied resource-specific
        # transformation function.

        transformed, issues = transform_record(
            record,
            config,
            duplicate_ids,
            patient_lookup,
            encounter_lookup
        )

        # Count individual validation errors and warnings.

        total_errors += sum(
            issue.severity == "ERROR"
            for issue in issues
        )

        total_warnings += sum(
            issue.severity == "WARNING"
            for issue in issues
        )

        # --------------------------------------------------
        # 6. Handle rejected records
        # --------------------------------------------------

        if transformed is None:

            # Preserve the original staging record for
            # investigation and future reprocessing.

            rejected_record = record.copy()

            # Store structured validation issues as JSON.

            rejected_record["validation_issues"] = json.dumps(
                [
                    issue.to_dict()
                    for issue in issues
                ],
                ensure_ascii=False
            )

            rejected_records.append(rejected_record)

            continue

        # --------------------------------------------------
        # 7. Handle accepted records
        # --------------------------------------------------

        accepted_records.append(transformed)

        # --------------------------------------------------
        # 8. Preserve accepted-record warnings
        # --------------------------------------------------

        # Warning-only records remain eligible for Silver.

        warnings = [
            issue.to_dict()
            for issue in issues
            if issue.severity == "WARNING"
        ]

        if warnings:

            warning_records.append({

                primary_key: transformed[primary_key],

                "patient_id": transformed["patient_id"],

                "encounter_id": transformed["encounter_id"],

                "source_file": transformed["source_file"],

                "source_entry_index": transformed[
                    "source_entry_index"
                ],

                "source_full_url": transformed[
                    "source_full_url"
                ],

                "validation_issues": json.dumps(
                    warnings,
                    ensure_ascii=False
                )

            })

    # ------------------------------------------------------
    # 9. Perform source-to-target record reconciliation
    # ------------------------------------------------------

    # Every source record must be classified as accepted
    # or rejected.

    total_processed = (
        len(accepted_records)
        + len(rejected_records)
    )

    if len(records) != total_processed:

        raise ValueError(
            f"{resource_type} record reconciliation failed"
        )

    # ------------------------------------------------------
    # 10. Verify target schema compatibility
    # ------------------------------------------------------

    # Every accepted record must follow the expected
    # target schema.

    if any(
        list(row.keys()) != target_columns
        for row in accepted_records
    ):

        raise ValueError(
            f"{resource_type} target schema mismatch"
        )

    # ------------------------------------------------------
    # 11. Verify primary key uniqueness
    # ------------------------------------------------------

    resource_ids = {

        row[primary_key]

        for row in accepted_records

    }

    if len(resource_ids) != len(accepted_records):

        raise ValueError(
            f"Duplicate Silver {resource_type} identifiers"
        )

    # ------------------------------------------------------
    # 12. Verify Patient and Encounter relationships
    # ------------------------------------------------------

    # Build a set of accepted Patient identifiers.

    accepted_patient_ids = set(
        patient_lookup.values()
    )

    # Map each accepted Encounter to its associated
    # Patient identifier.

    accepted_encounters = {

        encounter_id: patient_id

        for encounter_id, patient_id
        in encounter_lookup.values()

    }

    orphaned_patients = 0

    orphaned_encounters = 0

    relationship_mismatches = 0

    for row in accepted_records:

        patient_id = row["patient_id"]

        encounter_id = row["encounter_id"]

        if patient_id not in accepted_patient_ids:

            orphaned_patients += 1

        if encounter_id not in accepted_encounters:

            orphaned_encounters += 1

        elif accepted_encounters[encounter_id] != patient_id:

            relationship_mismatches += 1

    # Prevent invalid relationships from being written
    # into Silver.

    if (
        orphaned_patients
        or orphaned_encounters
        or relationship_mismatches
    ):

        raise ValueError(
            f"{resource_type} referential integrity failed"
        )

    # ------------------------------------------------------
    # 13. Define rejection and warning schemas
    # ------------------------------------------------------

    # Preserve all source fields in rejected records.

    rejected_columns = list(
        records[0].keys()
    )

    rejected_columns.append("validation_issues")

    # Preserve resource identifiers and source lineage
    # in the accepted warning report.

    warning_columns = [
        primary_key,
        "patient_id",
        "encounter_id",
        "source_file",
        "source_entry_index",
        "source_full_url",
        "validation_issues"
    ]

    # ------------------------------------------------------
    # 14. Write accepted Silver records
    # ------------------------------------------------------

    write_csv(
        silver_path,
        accepted_records,
        target_columns
    )

    # ------------------------------------------------------
    # 15. Write rejected records
    # ------------------------------------------------------

    write_csv(
        verify_path,
        rejected_records,
        rejected_columns
    )

    # ------------------------------------------------------
    # 16. Write accepted-record warnings
    # ------------------------------------------------------

    write_csv(
        warnings_path,
        warning_records,
        warning_columns
    )

    # ------------------------------------------------------
    # 17. Calculate acceptance rate
    # ------------------------------------------------------

    acceptance_rate = (
        len(accepted_records) / len(records)
    ) * 100

    # ------------------------------------------------------
    # 18. Display pipeline execution summary
    # ------------------------------------------------------

    print(f"\n--- {resource_type} Transformation Summary ---")

    print("Source records:", len(records))

    print("Accepted records:", len(accepted_records))

    print("Rejected records:", len(rejected_records))

    print(
        "Accepted records with warnings:",
        len(warning_records)
    )

    print("Validation errors:", total_errors)

    print("Validation warnings:", total_warnings)

    print(f"Acceptance rate: {acceptance_rate:.2f}%")

    # ------------------------------------------------------
    # 19. Display reconciliation results
    # ------------------------------------------------------

    print(f"\n--- {resource_type} Reconciliation Summary ---")

    print("Unique resource IDs:", len(resource_ids))

    print("Orphaned Patient references:", orphaned_patients)

    print("Orphaned Encounter references:", orphaned_encounters)

    print("Patient-Encounter mismatches:", relationship_mismatches)

    print("Record reconciliation: PASSED")

    print("Target schema verification: PASSED")

    print("Referential integrity: PASSED")

    # ------------------------------------------------------
    # 20. Display generated output locations
    # ------------------------------------------------------

    print("\nSilver output:", silver_path)

    print("Rejected output:", verify_path)

    print("Warning output:", warnings_path)

# ==========================================================
# 15. MAIN CONDITION TRANSFORMATION PIPELINE
# ==========================================================

def main():

    """
    Execute the complete Condition transformation using
    the reusable clinical resource pipeline.
    """

    run_clinical_pipeline(
        resource_type="Condition",
        load_records=load_condition_records,
        transform_record=transform_condition,
        target_columns=TARGET_COLUMNS,
        silver_path=SILVER_PATH,
        verify_path=VERIFY_PATH,
        warnings_path=WARNINGS_PATH
    )


# ==========================================================
# 16. SCRIPT ENTRY POINT
# ==========================================================

# Execute the Condition pipeline only when the script
# is run directly as the main program.
#
# Importing functions into another transformation script
# will not automatically execute the Condition pipeline.

if __name__ == "__main__":

    main()