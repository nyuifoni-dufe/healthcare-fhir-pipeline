"""
Script: transform_encounters.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Transform FHIR Encounter staging records into
    validated relational records for the Silver layer.

Responsibilities:
    1. Load Encounter staging records.
    2. Load accepted Patient Silver records.
    3. Resolve Patient references.
    4. Validate Encounter identifiers and demographics.
    5. Validate statuses and encounter periods.
    6. Preserve selected nested JSON structures.
    7. Separate accepted and rejected records.
    8. Generate Silver and Verify datasets.
    9. Reconcile source and output record counts.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import json                # Parse and serialize JSON data
import csv                 # Generate CSV output files
import pandas as pd        # Read staging and Silver datasets

from pathlib import Path   # Manage filesystem paths
from uuid import UUID      # Normalize UUID identifiers
# Reuse transformation utilities developed during Day 9.
# These functions perform generic JSON parsing,
# optional text cleaning and CSV output generation.

from scripts.transform_patients import (
    parse_object_array,
    clean_optional_text,
    write_csv
)


# ==========================================================
# 2. IMPORT REUSABLE VALIDATION FUNCTIONS
# ==========================================================

# Reuse the validation functions developed on Day 8.
# Additional functions will be used as the Encounter
# transformation is implemented.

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
    validate_period,
    parse_timestamp,
    parse_integer,
    has_errors
)


# ==========================================================
# 3. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

# Resolve the absolute project root directory.

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# Define the Encounter staging input file.

STAGING_PATH = (
    PROJECT_ROOT / "data" / "staging" / "Encounter.csv"
)


# Define the accepted Patient dataset.
# Encounter Patient references must resolve against
# this validated parent dataset.

PATIENT_PATH = (
    PROJECT_ROOT / "data" / "silver" / "patients.csv"
)


# Define the accepted Encounter output file.

SILVER_PATH = (
    PROJECT_ROOT / "data" / "silver" / "encounters.csv"
)


# Define the rejected Encounter output file.

VERIFY_PATH = (
    PROJECT_ROOT / "data" / "verify" / "encounters_rejected.csv"
)


# Define the accepted-record warning report.

WARNINGS_PATH = (
    PROJECT_ROOT / "data" / "verify" / "encounters_warnings.csv"
)


# ==========================================================
# 4. DEFINE THE TARGET ENCOUNTER SCHEMA
# ==========================================================

# Explicitly define the target column names and order
# according to the source-to-target mapping document.

TARGET_COLUMNS = [
    "encounter_id",
    "patient_id",
    "status",
    "class_code",
    "class_system",
    "start_datetime",
    "end_datetime",
    "encounter_type",
    "reason_code",
    "provider_reference",
    "discharge_disposition",
    "source_file",
    "source_entry_index",
    "source_full_url"
]

# ==========================================================
# 5. LOAD ENCOUNTER STAGING RECORDS
# ==========================================================

def load_encounter_records(config):

    """
    Load Encounter staging records into dictionaries.

    Parameters:
        config (dict):
            Centralized validation configuration.

    Returns:
        list:
            Collection of Encounter record dictionaries.

    Raises:
        FileNotFoundError:
            If the Encounter staging file is missing.

        ValueError:
            If required staging columns are missing.
    """

    # ------------------------------------------------------
    # 1. Verify that the staging file exists
    # ------------------------------------------------------

    if not STAGING_PATH.exists():

        raise FileNotFoundError(
            f"Encounter staging file not found: {STAGING_PATH}"
        )

    # ------------------------------------------------------
    # 2. Load the staging dataset
    # ------------------------------------------------------

    # Read values as strings to prevent automatic
    # conversion of identifiers, dates and JSON fields.
    #
    # Preserve missing values as empty strings.

    df = pd.read_csv(
        STAGING_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 3. Retrieve validation configuration
    # ------------------------------------------------------

    encounter_rules = config["resources"]["Encounter"]

    general_rules = config["general_rules"]

    # ------------------------------------------------------
    # 4. Identify required staging columns
    # ------------------------------------------------------

    required_columns = set(
        encounter_rules["required_fields"]
    )

    # Include general source lineage fields.

    required_columns.update(
        general_rules["required_lineage_fields"]
    )

    # Include required reference columns.

    required_columns.update(
        encounter_rules["references"].keys()
    )

    # Include the resource classification column.

    required_columns.add("resourceType")

    # ------------------------------------------------------
    # 5. Verify source schema compatibility
    # ------------------------------------------------------

    missing_columns = required_columns - set(df.columns)

    if missing_columns:

        raise ValueError(
            f"Missing Encounter staging columns: "
            f"{sorted(missing_columns)}"
        )

    # ------------------------------------------------------
    # 6. Convert DataFrame rows into dictionaries
    # ------------------------------------------------------

    # Each Encounter becomes an individual dictionary
    # suitable for record-level validation.

    return df.to_dict(orient="records")

# ==========================================================
# 6. BUILD ACCEPTED PATIENT REFERENCE LOOKUP
# ==========================================================

def build_patient_lookup():

    """
    Build a reference lookup from accepted Silver Patients.

    Returns:
        dict:
            Dictionary mapping source reference keys
            to validated Patient UUIDs.

    Lookup structure:
        (source_file, source_full_url) -> patient_id

    Raises:
        FileNotFoundError:
            If the Silver Patient dataset is missing.

        ValueError:
            If required Patient fields are missing,
            invalid or ambiguous.
    """

    # ------------------------------------------------------
    # 1. Verify that the parent dataset exists
    # ------------------------------------------------------

    if not PATIENT_PATH.exists():

        raise FileNotFoundError(
            f"Silver Patient file not found: {PATIENT_PATH}"
        )

    # ------------------------------------------------------
    # 2. Load accepted Patient records
    # ------------------------------------------------------

    patients = pd.read_csv(
        PATIENT_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 3. Verify required parent columns
    # ------------------------------------------------------

    required_columns = {
        "patient_id",
        "source_file",
        "source_full_url"
    }

    missing_columns = (
        required_columns - set(patients.columns)
    )

    if missing_columns:

        raise ValueError(
            f"Missing Silver Patient columns: "
            f"{sorted(missing_columns)}"
        )

    # Prevent processing against an empty parent dataset.

    if patients.empty:

        raise ValueError(
            "Silver Patient dataset contains no records"
        )

    # ------------------------------------------------------
    # 4. Initialize lookup collections
    # ------------------------------------------------------

    # Store composite reference keys and Patient UUIDs.

    patient_lookup = {}

    # Track Patient IDs to detect unexpected duplicate
    # primary keys in the Silver dataset.

    seen_ids = set()

    # ------------------------------------------------------
    # 5. Process every accepted Patient
    # ------------------------------------------------------

    for record in patients.to_dict(orient="records"):

        patient_id = record["patient_id"]

        source_file = record["source_file"]

        full_url = record["source_full_url"]

        # Verify that the expected parent ID is valid.

        if not is_valid_uuid(patient_id):

            raise ValueError(
                "Invalid Patient ID detected in Silver"
            )

        # Verify that reference identity is complete.

        if is_missing(source_file) or is_missing(full_url):

            raise ValueError(
                "Incomplete Patient source lineage detected"
            )

        # Normalize Patient UUIDs into canonical format.

        patient_id = str(
            UUID(patient_id.strip())
        )

        # Check for unexpected duplicate Patient IDs.

        if patient_id in seen_ids:

            raise ValueError(
                "Duplicate Patient ID detected in Silver"
            )

        seen_ids.add(patient_id)

        # Construct the composite reference key.

        lookup_key = (
            source_file,
            full_url
        )

        # Prevent ambiguous reference resolution.

        if lookup_key in patient_lookup:

            raise ValueError(
                "Duplicate Patient reference key detected"
            )

        # Store the reference key and resolved Patient ID.

        patient_lookup[lookup_key] = patient_id

    # ------------------------------------------------------
    # 6. Return the completed lookup
    # ------------------------------------------------------

    return patient_lookup

# ==========================================================
# 7. ENCOUNTER PATIENT REFERENCE RESOLUTION
# ==========================================================

def resolve_patient_reference(record, patient_lookup):

    """
    Resolve an Encounter Patient reference.

    Parameters:
        record (dict):
            Source Encounter record.

        patient_lookup (dict):
            Lookup containing accepted Silver Patients.

    Returns:
        tuple:
            Resolved Patient UUID and validation issues.

            None is returned as the Patient ID when
            the reference cannot be resolved.
    """

    # Initialize validation issues.

    issues = []

    # ------------------------------------------------------
    # 1. Retrieve source reference information
    # ------------------------------------------------------

    source_file = record.get("_source_file")

    patient_reference = record.get("subject.reference")

    # ------------------------------------------------------
    # 2. Handle missing required reference fields
    # ------------------------------------------------------

    # Missing fields are reported by the common validator.
    # Do not generate duplicate missing-field errors here.

    if (
        is_missing(source_file)
        or is_missing(patient_reference)
    ):

        return None, issues

    # ------------------------------------------------------
    # 3. Construct the lookup key
    # ------------------------------------------------------

    # Preserve the original reference values because
    # they must match the accepted parent identity.

    lookup_key = (
        source_file,
        patient_reference
    )

    # ------------------------------------------------------
    # 4. Resolve the Patient reference
    # ------------------------------------------------------

    # Dictionary.get() returns None when the key
    # cannot be found.

    patient_id = patient_lookup.get(lookup_key)

    # ------------------------------------------------------
    # 5. Handle unresolved references
    # ------------------------------------------------------

    if patient_id is None:

        issues.append(
            ValidationIssue(
                code="UNRESOLVED_PATIENT_REFERENCE",
                field="subject.reference",
                message=(
                    "Patient reference does not resolve "
                    "to an accepted Silver Patient"
                )
            )
        )

    # Return the resolved identifier and validation issues.

    return patient_id, issues

# ==========================================================
# 8. ENCOUNTER STATUS NORMALIZATION
# ==========================================================

def normalize_status(value):

    """
    Standardize an Encounter status value.

    Parameters:
        value:
            Original Encounter status.

    Returns:
        str:
            Normalized lowercase status.

        None:
            Missing status value.
    """

    # Preserve missing values.

    if is_missing(value):
        return None

    # Remove surrounding whitespace and standardize
    # supported text values to lowercase.

    if isinstance(value, str):
        return value.strip().lower()

    # Preserve unexpected data types so the categorical
    # validator can detect and reject them.

    return value

# ==========================================================
# 9. ENCOUNTER STATUS VALIDATION
# ==========================================================

def validate_encounter_status(record, encounter_rules):

    """
    Validate the Encounter status against supported values
    and project-specific exclusion rules.

    Parameters:
        record (dict):
            Source Encounter record.

        encounter_rules (dict):
            Encounter-specific validation configuration.

    Returns:
        list:
            Encounter status validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # ------------------------------------------------------
    # 1. Normalize the source status
    # ------------------------------------------------------

    status = normalize_status(
        record.get("status")
    )

    # Create a temporary dictionary containing the
    # standardized status without modifying the source.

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
            encounter_rules["allowed_status"]
        )
    )

    # ------------------------------------------------------
    # 3. Apply project-specific exclusions
    # ------------------------------------------------------

    # Some supported FHIR statuses are intentionally
    # excluded from our Silver analytical dataset.

    issues.extend(
        validate_flagged_value(
            normalized_record,
            "status",
            encounter_rules["excluded_status"]
        )
    )

    # Return all detected status validation issues.

    return issues

# ==========================================================
# 10. ENCOUNTER CLASSIFICATION VALIDATION
# ==========================================================

def validate_encounter_class(record, encounter_rules):

    """
    Validate an Encounter classification code.

    Parameters:
        record (dict):
            Source Encounter record.

        encounter_rules (dict):
            Encounter-specific validation configuration.

    Returns:
        list:
            Encounter classification validation issues.
    """

    # Retrieve the classification codes observed
    # during previous source data profiling.

    observed_codes = encounter_rules[
        "observed_class_codes"
    ]

    # Retrieve the severity assigned to classifications
    # outside the observed list.

    severity = encounter_rules[
        "unobserved_class_severity"
    ]

    # Reuse the generic categorical validator.
    #
    # Missing mandatory class codes are handled
    # separately by common required field validation.
    #
    # Unobserved codes generate warnings under the
    # current project configuration.

    issues = validate_allowed_value(
        record,
        "class.code",
        observed_codes,
        severity=severity
    )

    return issues

# ==========================================================
# 11. ENCOUNTER PERIOD VALIDATION
# ==========================================================

def validate_encounter_period(record, encounter_rules):

    """
    Validate Encounter timestamps and chronological consistency.

    Parameters:
        record (dict):
            Source Encounter record.

        encounter_rules (dict):
            Encounter-specific validation configuration.

    Returns:
        list:
            Encounter date and period validation issues.
    """

    # Initialize validation issues.

    issues = []

    # ------------------------------------------------------
    # 1. Retrieve configured timestamp column names
    # ------------------------------------------------------

    start_field = encounter_rules["start_field"]

    end_field = encounter_rules["end_field"]

    # ------------------------------------------------------
    # 2. Validate start timestamp
    # ------------------------------------------------------

    # The required field validator handles missing
    # start timestamps.
    #
    # This function checks the format when populated.

    issues.extend(
        validate_timestamp(
            record,
            start_field
        )
    )

    # ------------------------------------------------------
    # 3. Validate end timestamp
    # ------------------------------------------------------

    # The end timestamp is optional.
    # Populated values must contain valid timestamps.

    issues.extend(
        validate_timestamp(
            record,
            end_field
        )
    )

    # ------------------------------------------------------
    # 4. Validate chronological consistency
    # ------------------------------------------------------

    # Reuse the general period validator to ensure
    # the end timestamp does not precede the start.

    issues.extend(
        validate_period(
            record,
            start_field,
            end_field
        )
    )

    # ------------------------------------------------------
    # 5. Check completed Encounter completeness
    # ------------------------------------------------------

    status = normalize_status(
        record.get("status")
    )

    end_value = record.get(end_field)

    # A finished Encounter without an end timestamp
    # requires investigation.
    #
    # Apply a warning rather than rejecting the record.

    if status == "finished" and is_missing(end_value):

        issues.append(
            ValidationIssue(
                code="FINISHED_ENCOUNTER_MISSING_END",
                field=end_field,
                message=(
                    "Finished Encounter is missing "
                    "its end timestamp"
                ),
                severity="WARNING"
            )
        )

    # Return every detected period-related issue.

    return issues

# ==========================================================
# 12. COMBINED ENCOUNTER VALIDATION
# ==========================================================

def validate_encounter_record(
    record,
    config,
    duplicate_ids,
    patient_lookup
):

    """
    Apply common and Encounter-specific validation rules.

    Parameters:
        record (dict):
            Individual Encounter staging record.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Known duplicate Encounter identifiers.

        patient_lookup (dict):
            Accepted Silver Patient reference lookup.

    Returns:
        tuple:
            Resolved Patient UUID and validation issues.
    """

    # Retrieve Encounter-specific configuration.

    encounter_rules = config["resources"]["Encounter"]

    # ------------------------------------------------------
    # 1. Apply common resource validation
    # ------------------------------------------------------

    # Validate required fields, UUID format, duplicate IDs,
    # resource type and source lineage.

    issues = validate_common_record(
        record,
        "Encounter",
        config,
        duplicate_ids
    )

    # ------------------------------------------------------
    # 2. Resolve the Patient foreign key
    # ------------------------------------------------------

    patient_id, reference_issues = resolve_patient_reference(
        record,
        patient_lookup
    )

    issues.extend(reference_issues)

    # ------------------------------------------------------
    # 3. Validate Encounter status
    # ------------------------------------------------------

    issues.extend(
        validate_encounter_status(
            record,
            encounter_rules
        )
    )

    # ------------------------------------------------------
    # 4. Validate Encounter classification
    # ------------------------------------------------------

    issues.extend(
        validate_encounter_class(
            record,
            encounter_rules
        )
    )

    # ------------------------------------------------------
    # 5. Validate Encounter timestamps and periods
    # ------------------------------------------------------

    issues.extend(
        validate_encounter_period(
            record,
            encounter_rules
        )
    )

    # ------------------------------------------------------
    # 6. Return combined validation results
    # ------------------------------------------------------

    # Return all detected issues rather than stopping
    # at the first validation failure.

    return patient_id, issues

# ==========================================================
# 13. JSON ARRAY PRESERVATION
# ==========================================================

def preserve_json_array(record, field):

    """
    Validate and preserve a JSON array from staging.

    Parameters:
        record (dict):
            Source Encounter record.

        field (str):
            Name of the source JSON array column.

    Returns:
        tuple:
            Validated JSON string and validation issues.

            None is returned when the source value
            is missing or invalid.
    """

    # ------------------------------------------------------
    # 1. Retrieve and parse the source JSON array
    # ------------------------------------------------------

    parsed_array, issues = parse_object_array(
        record,
        field
    )

    # ------------------------------------------------------
    # 2. Handle invalid JSON arrays
    # ------------------------------------------------------

    # The reusable parser has already generated
    # the appropriate validation issue.

    if parsed_array is None:

        return None, issues

    # ------------------------------------------------------
    # 3. Preserve missing optional values
    # ------------------------------------------------------

    value = record.get(field)

    # A missing field remains null.
    # Do not replace missing values with an empty array.

    if is_missing(value):

        return None, issues

    # ------------------------------------------------------
    # 4. Preserve the validated JSON string
    # ------------------------------------------------------

    # Keep the original JSON content after validating it.
    # This avoids unnecessary serialization and preserves
    # the original nested values.

    return value.strip(), issues

# ==========================================================
# 14. INDIVIDUAL ENCOUNTER TRANSFORMATION
# ==========================================================

def transform_encounter(
    record,
    config,
    duplicate_ids,
    patient_lookup
):

    """
    Validate and transform an individual Encounter record.

    Parameters:
        record (dict):
            Source Encounter staging record.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Known duplicate Encounter identifiers.

        patient_lookup (dict):
            Lookup containing accepted Silver Patients.

    Returns:
        tuple:
            Transformed Encounter dictionary and
            validation issues.

            If validation errors exist, the transformed
            record is returned as None.
    """

    # ------------------------------------------------------
    # 1. Apply combined Encounter validation
    # ------------------------------------------------------

    # This function validates:
    # - Required fields
    # - UUID format and uniqueness
    # - Patient foreign key
    # - Encounter status
    # - Encounter classification
    # - Timestamp formats
    # - Period chronology
    # - Source lineage

    patient_id, issues = validate_encounter_record(
        record,
        config,
        duplicate_ids,
        patient_lookup
    )

    # ------------------------------------------------------
    # 2. Validate and preserve Encounter type
    # ------------------------------------------------------

    encounter_type, type_issues = preserve_json_array(
        record,
        "type"
    )

    issues.extend(type_issues)

    # ------------------------------------------------------
    # 3. Validate and preserve Encounter reasons
    # ------------------------------------------------------

    reason_code, reason_issues = preserve_json_array(
        record,
        "reasonCode"
    )

    issues.extend(reason_issues)

    # ------------------------------------------------------
    # 4. Clean Encounter classification fields
    # ------------------------------------------------------

    # Preserve the classification code and its original
    # coding system while removing surrounding whitespace.

    class_code = clean_optional_text(
        record.get("class.code"),
        "class.code",
        issues
    )

    class_system = clean_optional_text(
        record.get("class.system"),
        "class.system",
        issues
    )

    # ------------------------------------------------------
    # 5. Clean provider reference
    # ------------------------------------------------------

    # Preserve the provider reference as text.
    #
    # Organization reference resolution is outside
    # our initial seven-resource Silver model.

    provider_reference = clean_optional_text(
        record.get("serviceProvider.reference"),
        "serviceProvider.reference",
        issues
    )

    # ------------------------------------------------------
    # 6. Extract discharge disposition
    # ------------------------------------------------------

    # Discharge disposition is optional.
    # Missing information remains null.

    discharge_disposition = clean_optional_text(
        record.get(
            "hospitalization.dischargeDisposition.text"
        ),
        "hospitalization.dischargeDisposition.text",
        issues
    )

    # ------------------------------------------------------
    # 7. Determine Encounter acceptance
    # ------------------------------------------------------

    # Reject the record when any validation issue
    # has ERROR severity.
    #
    # Warning-only records remain eligible for Silver.

    if has_errors(issues):

        return None, issues

    # ------------------------------------------------------
    # 8. Convert Encounter timestamps
    # ------------------------------------------------------

    # Convert validated timestamp strings into
    # timezone-aware Python datetime objects.

    start_datetime = parse_timestamp(
        record.get("period.start")
    )

    end_datetime = parse_timestamp(
        record.get("period.end")
    )

    # ------------------------------------------------------
    # 9. Construct the Silver Encounter record
    # ------------------------------------------------------

    transformed_record = {

        # Normalize the Encounter UUID.

        "encounter_id": str(
            UUID(record["id"].strip())
        ),

        # Store the resolved Silver Patient primary key
        # as the Encounter foreign key.

        "patient_id": patient_id,

        # Standardize Encounter status.

        "status": normalize_status(
            record.get("status")
        ),

        # Preserve Encounter classification information.

        "class_code": class_code,

        "class_system": class_system,

        # Serialize timezone-aware timestamps into
        # a consistent ISO format.

        "start_datetime": start_datetime.isoformat(),

        "end_datetime": (
            end_datetime.isoformat()
            if end_datetime is not None
            else None
        ),

        # Preserve validated nested JSON fields.

        "encounter_type": encounter_type,

        "reason_code": reason_code,

        # Preserve selected contextual references.

        "provider_reference": provider_reference,

        "discharge_disposition": discharge_disposition,

        # Preserve source lineage metadata.

        "source_file": record["_source_file"],

        "source_entry_index": parse_integer(
            record["_entry_index"]
        ),

        "source_full_url": record["_full_url"]
    }

    # ------------------------------------------------------
    # 10. Return the transformation result
    # ------------------------------------------------------

    return transformed_record, issues

# ==========================================================
# 15. MAIN ENCOUNTER TRANSFORMATION PIPELINE
# ==========================================================

def main():

    """
    Execute the complete Encounter transformation pipeline.

    Responsibilities:
        1. Load validation configuration.
        2. Load Encounter staging records.
        3. Build accepted Patient reference lookup.
        4. Identify duplicate Encounter IDs.
        5. Validate and transform Encounter records.
        6. Separate accepted and rejected records.
        7. Preserve validation warnings.
        8. Reconcile record counts.
        9. Generate Silver and Verify datasets.
        10. Display execution statistics.
    """

    # ------------------------------------------------------
    # 1. Load configuration and source records
    # ------------------------------------------------------

    print("--- Encounter Transformation Pipeline ---")

    config = load_validation_config()

    records = load_encounter_records(config)

    print("Source records:", len(records))

    # Prevent an unexpectedly empty source dataset
    # from overwriting previously generated outputs.

    if not records:

        raise ValueError(
            "Encounter staging dataset contains no records"
        )

    # ------------------------------------------------------
    # 2. Build Patient reference lookup
    # ------------------------------------------------------

    # Only accepted Silver Patients are available
    # for Encounter foreign key resolution.

    patient_lookup = build_patient_lookup()

    print(
        "Accepted Patient lookup keys:",
        len(patient_lookup)
    )

    # ------------------------------------------------------
    # 3. Identify duplicate Encounter identifiers
    # ------------------------------------------------------

    duplicate_ids = find_duplicate_ids(records)

    print(
        "Distinct duplicate IDs:",
        len(duplicate_ids)
    )

    # ------------------------------------------------------
    # 4. Initialize output record collections
    # ------------------------------------------------------

    # Accepted records will be written to Silver.

    accepted_records = []

    # Rejected records will be written to Verify.

    rejected_records = []

    # Warning-only records will be logged separately.

    warning_records = []

    # Track individual validation issues.

    total_errors = 0

    total_warnings = 0

    # ------------------------------------------------------
    # 5. Process every Encounter record
    # ------------------------------------------------------

    for record in records:

        # Execute the complete Encounter transformation.

        transformed, issues = transform_encounter(
            record,
            config,
            duplicate_ids,
            patient_lookup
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
        # 6. Handle rejected Encounter records
        # --------------------------------------------------

        if transformed is None:

            # Preserve the complete original staging record
            # for investigation and future reprocessing.

            rejected_record = record.copy()

            # Convert validation issues into JSON.
            # This preserves multiple rejection reasons
            # within a single CSV field.

            rejected_record["validation_issues"] = json.dumps(
                [
                    issue.to_dict()
                    for issue in issues
                ],
                ensure_ascii=False
            )

            rejected_records.append(
                rejected_record
            )

        # --------------------------------------------------
        # 7. Handle accepted Encounter records
        # --------------------------------------------------

        else:

            # Add the transformed record to the
            # accepted Silver collection.

            accepted_records.append(
                transformed
            )

            # Extract warning-only validation issues.

            warnings = [
                issue.to_dict()
                for issue in issues
                if issue.severity == "WARNING"
            ]

            # Preserve warnings without rejecting the
            # otherwise valid Encounter record.

            if warnings:

                warning_records.append({

                    "encounter_id": transformed[
                        "encounter_id"
                    ],

                    "patient_id": transformed[
                        "patient_id"
                    ],

                    "source_file": transformed[
                        "source_file"
                    ],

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
    # 8. Perform record reconciliation
    # ------------------------------------------------------

    # Every source Encounter must be classified as
    # either accepted or rejected.

    total_processed = (
        len(accepted_records)
        + len(rejected_records)
    )

    # Prevent writing outputs if reconciliation fails.

    if len(records) != total_processed:

        raise ValueError(
            "Encounter record reconciliation failed"
        )

    # ------------------------------------------------------
    # 9. Define rejected record schema
    # ------------------------------------------------------

    # Preserve every original staging column and add
    # a structured validation issue column.

    rejected_columns = list(records[0].keys())

    rejected_columns.append(
        "validation_issues"
    )

    # ------------------------------------------------------
    # 10. Define warning report schema
    # ------------------------------------------------------

    warning_columns = [
        "encounter_id",
        "patient_id",
        "source_file",
        "source_entry_index",
        "source_full_url",
        "validation_issues"
    ]

    # ------------------------------------------------------
    # 11. Write accepted Encounter records
    # ------------------------------------------------------

    write_csv(
        SILVER_PATH,
        accepted_records,
        TARGET_COLUMNS
    )

    # ------------------------------------------------------
    # 12. Write rejected Encounter records
    # ------------------------------------------------------

    write_csv(
        VERIFY_PATH,
        rejected_records,
        rejected_columns
    )

    # ------------------------------------------------------
    # 13. Write accepted-record warnings
    # ------------------------------------------------------

    write_csv(
        WARNINGS_PATH,
        warning_records,
        warning_columns
    )

    # ------------------------------------------------------
    # 14. Calculate acceptance rate
    # ------------------------------------------------------

    acceptance_rate = (
        len(accepted_records) / len(records)
    ) * 100

    # ------------------------------------------------------
    # 15. Display transformation execution summary
    # ------------------------------------------------------

    print("\n--- Encounter Transformation Summary ---")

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

    print("Reconciliation: PASSED")

    # ------------------------------------------------------
    # 16. Display generated output locations
    # ------------------------------------------------------

    print("\nSilver output:", SILVER_PATH)

    print("Rejected output:", VERIFY_PATH)

    print("Warning output:", WARNINGS_PATH)


# ==========================================================
# 16. SCRIPT ENTRY POINT
# ==========================================================

# Execute the pipeline only when this module is run
# as the main program.
#
# Importing functions from this module will not
# automatically execute the transformation.

if __name__ == "__main__":

    main()


