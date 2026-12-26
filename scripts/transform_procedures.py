"""
Script: transform_procedures.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Transform FHIR Procedure staging records into
    validated relational Silver datasets.

Responsibilities:
    1. Load Procedure staging records.
    2. Validate Procedure identifiers.
    3. Resolve Patient and Encounter references.
    4. Validate clinical relationship consistency.
    5. Validate Procedure statuses.
    6. Validate Procedure timestamps and chronology.
    7. Preserve clinical coding and descriptions.
    8. Preserve optional clinical reasons and locations.
    9. Preserve source lineage.
    10. Generate Silver and Verify datasets.
    11. Reconcile source and target record counts.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import pandas as pd         # Read staging CSV datasets

from pathlib import Path    # Manage filesystem paths
from uuid import UUID       # Normalize resource identifiers


# ==========================================================
# 2. IMPORT REUSABLE VALIDATION FUNCTIONS
# ==========================================================

# Reuse the centralized validation framework
# developed on Day 8.

from scripts.validation_rules import (
    ValidationIssue,
    load_validation_config,
    is_missing,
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
# 3. IMPORT SHARED TRANSFORMATION FUNCTIONS
# ==========================================================

# Reuse optional text cleaning from Patient transformation.

from scripts.transform_patients import (
    clean_optional_text
)

# Reuse JSON preservation, status normalization
# and accepted Patient reference lookups.

from scripts.transform_encounters import (
    preserve_json_array,
    normalize_status,
    build_patient_lookup
)

# Reuse the accepted Encounter reference lookup.

from scripts.transform_observations import (
    build_encounter_lookup
)

# Reuse the clinical transformation functions
# developed during Condition processing.

from scripts.transform_conditions import (
    resolve_clinical_references,
    validate_clinical_coding,
    run_clinical_pipeline
)


# ==========================================================
# 4. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

# Resolve the project root directory.

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Define the source Procedure staging dataset.

STAGING_PATH = (
    PROJECT_ROOT / "data" / "staging" / "Procedure.csv"
)

# Define the accepted Silver Procedure dataset.

SILVER_PATH = (
    PROJECT_ROOT / "data" / "silver" / "procedures.csv"
)

# Define the rejected Procedure dataset.

VERIFY_PATH = (
    PROJECT_ROOT / "data" / "verify" / "procedures_rejected.csv"
)

# Define the accepted-record warning dataset.

WARNINGS_PATH = (
    PROJECT_ROOT / "data" / "verify" / "procedures_warnings.csv"
)


# ==========================================================
# 5. DEFINE THE PROCEDURE TARGET SCHEMA
# ==========================================================

# Follow the source-to-target mapping developed on Day 5.
#
# Each relational record represents one individual
# FHIR Procedure resource.

TARGET_COLUMNS = [
    "procedure_id",
    "patient_id",
    "encounter_id",
    "status",
    "code_coding",
    "code_text",
    "start_datetime",
    "end_datetime",
    "location_reference",
    "location_name",
    "reason_code",
    "reason_reference",
    "source_file",
    "source_entry_index",
    "source_full_url"
]


# ==========================================================
# 6. LOAD PROCEDURE STAGING RECORDS
# ==========================================================

def load_procedure_records(config):

    """
    Load Procedure staging records into dictionaries.

    Parameters:
        config (dict):
            Centralized validation configuration.

    Returns:
        list:
            Collection of Procedure staging records.
    """

    # ------------------------------------------------------
    # 1. Verify that the source file exists
    # ------------------------------------------------------

    if not STAGING_PATH.exists():

        raise FileNotFoundError(
            f"Procedure staging file not found: {STAGING_PATH}"
        )

    # ------------------------------------------------------
    # 2. Load staging records
    # ------------------------------------------------------

    # Read values as strings to preserve identifiers,
    # timestamps and nested JSON structures.

    df = pd.read_csv(
        STAGING_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 3. Retrieve configuration rules
    # ------------------------------------------------------

    procedure_rules = config["resources"]["Procedure"]

    general_rules = config["general_rules"]

    # ------------------------------------------------------
    # 4. Identify required staging columns
    # ------------------------------------------------------

    required_columns = set(
        procedure_rules["required_fields"]
    )

    # Add required source lineage columns.

    required_columns.update(
        general_rules["required_lineage_fields"]
    )

    # Add Patient and Encounter reference columns.

    required_columns.update(
        procedure_rules["references"].keys()
    )

    required_columns.add("resourceType")

    # ------------------------------------------------------
    # 5. Verify mapped source columns
    # ------------------------------------------------------

    # Optional field values may be missing, but the
    # mapped staging columns must exist.

    required_columns.update([
        "code.text",
        "performedPeriod.end",
        "location.reference",
        "location.display",
        "reasonCode",
        "reasonReference"
    ])

    missing_columns = (
        required_columns - set(df.columns)
    )

    if missing_columns:

        raise ValueError(
            "Missing Procedure staging columns: "
            f"{sorted(missing_columns)}"
        )

    # ------------------------------------------------------
    # 6. Convert rows into dictionaries
    # ------------------------------------------------------

    return df.to_dict(orient="records")


# ==========================================================
# 7. PROCEDURE STATUS VALIDATION
# ==========================================================

def validate_procedure_status(record, procedure_rules):

    """
    Validate Procedure status using the allowed and
    excluded values in the centralized configuration.

    Returns:
        tuple:
            Normalized status and validation issues.
    """

    issues = []

    # ------------------------------------------------------
    # 1. Normalize the Procedure status
    # ------------------------------------------------------

    status = normalize_status(
        record.get("status")
    )

    # Create a temporary record so the original staging
    # value remains unchanged.

    status_record = {
        "status": status
    }

    # ------------------------------------------------------
    # 2. Validate allowed status values
    # ------------------------------------------------------

    issues.extend(
        validate_allowed_value(
            status_record,
            "status",
            procedure_rules["allowed_status"]
        )
    )

    # ------------------------------------------------------
    # 3. Detect excluded statuses
    # ------------------------------------------------------

    # Procedures entered in error must not be accepted
    # into the analytical Silver dataset.

    issues.extend(
        validate_flagged_value(
            status_record,
            "status",
            procedure_rules["excluded_status"],
            severity="ERROR"
        )
    )

    return status, issues


# ==========================================================
# 8. PROCEDURE TIMESTAMP AND PERIOD VALIDATION
# ==========================================================

def validate_procedure_dates(
    record,
    procedure_rules,
    status
):

    """
    Validate Procedure start and end timestamps,
    chronological relationships and completion rules.

    Returns:
        list: Detected validation issues.
    """

    issues = []

    # ------------------------------------------------------
    # 1. Retrieve configured timestamp fields
    # ------------------------------------------------------

    start_field = procedure_rules["start_field"]

    end_field = procedure_rules["end_field"]

    # ------------------------------------------------------
    # 2. Validate Procedure start timestamp
    # ------------------------------------------------------

    issues.extend(
        validate_timestamp(
            record,
            start_field
        )
    )

    # ------------------------------------------------------
    # 3. Validate Procedure end timestamp
    # ------------------------------------------------------

    # The end timestamp is optional under the
    # current project schema.

    issues.extend(
        validate_timestamp(
            record,
            end_field
        )
    )

    # ------------------------------------------------------
    # 4. Validate Procedure chronology
    # ------------------------------------------------------

    # The end timestamp must not precede the start.
    # Equal start and end timestamps are permitted.

    issues.extend(
        validate_period(
            record,
            start_field,
            end_field
        )
    )

    # ------------------------------------------------------
    # 5. Validate completed Procedure end timestamps
    # ------------------------------------------------------

    # Completed procedures without an end timestamp
    # generate a warning under project rule PRO-013.

    if status == "completed":

        if is_missing(record.get(end_field)):

            issues.append(
                ValidationIssue(
                    code="MISSING_PROCEDURE_END",
                    field=end_field,
                    message=(
                        "Completed Procedure has no "
                        "end timestamp"
                    ),
                    severity="WARNING"
                )
            )

    return issues


# ==========================================================
# 9. INDIVIDUAL PROCEDURE TRANSFORMATION
# ==========================================================

def transform_procedure(
    record,
    config,
    duplicate_ids,
    patient_lookup,
    encounter_lookup
):

    """
    Validate and transform an individual FHIR Procedure
    into a relational Silver record.

    Returns:
        tuple:
            Transformed Procedure record and validation issues.

        Invalid records return None and their issues.
    """

    # ------------------------------------------------------
    # 1. Retrieve Procedure-specific rules
    # ------------------------------------------------------

    procedure_rules = config["resources"]["Procedure"]

    # ------------------------------------------------------
    # 2. Apply common FHIR resource validation
    # ------------------------------------------------------

    # Validate required fields, UUIDs, duplicate identifiers,
    # resource classification and source lineage.

    issues = validate_common_record(
        record,
        "Procedure",
        config,
        duplicate_ids
    )

    # ------------------------------------------------------
    # 3. Resolve Patient and Encounter references
    # ------------------------------------------------------

    # Reuse the clinical reference resolver
    # developed during Condition transformation.

    patient_id, encounter_id, reference_issues = (
        resolve_clinical_references(
            record,
            patient_lookup,
            encounter_lookup
        )
    )

    issues.extend(reference_issues)

    # ------------------------------------------------------
    # 4. Validate Procedure status
    # ------------------------------------------------------

    status, status_issues = validate_procedure_status(
        record,
        procedure_rules
    )

    issues.extend(status_issues)

    # ------------------------------------------------------
    # 5. Validate Procedure timestamps
    # ------------------------------------------------------

    issues.extend(
        validate_procedure_dates(
            record,
            procedure_rules,
            status
        )
    )

    # ------------------------------------------------------
    # 6. Validate and preserve clinical coding
    # ------------------------------------------------------

    code_coding, coding_issues = validate_clinical_coding(
        record,
        "code.coding"
    )

    issues.extend(coding_issues)

    # ------------------------------------------------------
    # 7. Extract the Procedure description
    # ------------------------------------------------------

    code_text = clean_optional_text(
        record.get("code.text"),
        "code.text",
        issues
    )

    # ------------------------------------------------------
    # 8. Preserve Procedure location information
    # ------------------------------------------------------

    # Preserve location references as text because Location
    # is outside the current core relational model.

    location_reference = clean_optional_text(
        record.get("location.reference"),
        "location.reference",
        issues
    )

    location_name = clean_optional_text(
        record.get("location.display"),
        "location.display",
        issues
    )

    # ------------------------------------------------------
    # 9. Validate and preserve Procedure reason codes
    # ------------------------------------------------------

    # Missing optional reason information remains None.
    # Preserve complete nested JSON structures when present.

    reason_code, reason_code_issues = preserve_json_array(
        record,
        "reasonCode"
    )

    issues.extend(reason_code_issues)

    # ------------------------------------------------------
    # 10. Validate and preserve Procedure reason references
    # ------------------------------------------------------

    # Preserve the original clinical reason references.
    # Resolving individual reason targets is outside
    # the current transformation scope.

    reason_reference, reference_array_issues = (
        preserve_json_array(
            record,
            "reasonReference"
        )
    )

    issues.extend(reference_array_issues)

    # ------------------------------------------------------
    # 11. Determine final Procedure acceptance
    # ------------------------------------------------------

    # Reject the entire Procedure when any validation
    # issue has ERROR severity.

    if has_errors(issues):

        return None, issues

    # ------------------------------------------------------
    # 12. Normalize the Procedure identifier
    # ------------------------------------------------------

    procedure_id = str(
        UUID(record["id"].strip())
    )

    # ------------------------------------------------------
    # 13. Convert Procedure timestamps
    # ------------------------------------------------------

    start_datetime = parse_timestamp(
        record.get(procedure_rules["start_field"])
    )

    end_datetime = parse_timestamp(
        record.get(procedure_rules["end_field"])
    )

    # ------------------------------------------------------
    # 14. Construct the Silver Procedure record
    # ------------------------------------------------------

    transformed_record = {

        # Primary key and foreign keys.

        "procedure_id": procedure_id,

        "patient_id": patient_id,

        "encounter_id": encounter_id,

        # Procedure classification.

        "status": status,

        # Clinical coding information.

        "code_coding": code_coding,

        "code_text": code_text,

        # Procedure timestamps.

        "start_datetime": (
            start_datetime.isoformat()
            if start_datetime is not None
            else None
        ),

        "end_datetime": (
            end_datetime.isoformat()
            if end_datetime is not None
            else None
        ),

        # Location information.

        "location_reference": location_reference,

        "location_name": location_name,

        # Optional clinical reasons.

        "reason_code": reason_code,

        "reason_reference": reason_reference,

        # Source lineage.

        "source_file": record["_source_file"],

        "source_entry_index": parse_integer(
            record["_entry_index"]
        ),

        "source_full_url": record["_full_url"]

    }

    # ------------------------------------------------------
    # 15. Return transformation results
    # ------------------------------------------------------

    return transformed_record, issues


# ==========================================================
# 10. MAIN PROCEDURE TRANSFORMATION PIPELINE
# ==========================================================

def main():

    """
    Execute the complete Procedure transformation using
    the reusable clinical resource pipeline.
    """

    run_clinical_pipeline(
        resource_type="Procedure",
        load_records=load_procedure_records,
        transform_record=transform_procedure,
        target_columns=TARGET_COLUMNS,
        silver_path=SILVER_PATH,
        verify_path=VERIFY_PATH,
        warnings_path=WARNINGS_PATH
    )


# ==========================================================
# 11. SCRIPT ENTRY POINT
# ==========================================================

# Execute the Procedure pipeline only when this module
# is run directly as the main program.

if __name__ == "__main__":

    main()