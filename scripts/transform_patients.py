"""
Script: transform_patients.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Transform FHIR Patient staging records into a validated
    relational dataset for the Silver layer.

Responsibilities:
    1. Load Patient staging records.
    2. Load centralized validation rules.
    3. Validate resource identifiers and source lineage.
    4. Parse nested JSON arrays.
    5. Extract official Patient names and address information.
    6. Validate and standardize demographic information.
    7. Separate accepted and rejected records.
    8. Preserve validation warnings and rejection reasons.
    9. Reconcile source and output record counts.
    10. Generate Silver and Verify CSV files.

Input:
    data/staging/Patient.csv

Outputs:
    data/silver/patients.csv
    data/verify/patients_rejected.csv
    data/verify/patients_warnings.csv
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import json               # Parse and serialize JSON data
import csv                # Write CSV output files
import pandas as pd       # Load staging datasets

from pathlib import Path  # Manage filesystem paths
from datetime import date # Perform chronological validation
from uuid import UUID     # Normalize UUID identifiers


# ==========================================================
# 2. IMPORT REUSABLE VALIDATION FUNCTIONS
# ==========================================================

# Import the validation functions developed during Day 8.
#
# This prevents duplicated validation logic across different
# resource transformation scripts.

from scripts.validation_rules import (
    ValidationIssue,
    load_validation_config,
    is_missing,
    find_duplicate_ids,
    validate_common_record,
    validate_allowed_value,
    validate_date,
    validate_timestamp,
    validate_boolean,
    validate_integer,
    parse_date,
    parse_timestamp,
    parse_boolean,
    parse_integer,
    has_errors
)


# ==========================================================
# 3. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

# Resolve the absolute project root directory.
#
# parents[0] = scripts directory
# parents[1] = project root directory
#
# This avoids hardcoding a computer-specific absolute path.

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# Define the source Patient staging file.

STAGING_PATH = (
    PROJECT_ROOT
    / "data"
    / "staging"
    / "Patient.csv"
)


# Define the destination for accepted Patient records.

SILVER_PATH = (
    PROJECT_ROOT
    / "data"
    / "silver"
    / "patients.csv"
)


# Define the destination for rejected Patient records.

VERIFY_PATH = (
    PROJECT_ROOT
    / "data"
    / "verify"
    / "patients_rejected.csv"
)


# Define the destination for accepted records containing
# noncritical validation warnings.

WARNINGS_PATH = (
    PROJECT_ROOT
    / "data"
    / "verify"
    / "patients_warnings.csv"
)


# ==========================================================
# 4. DEFINE THE TARGET PATIENT SCHEMA
# ==========================================================

# Define the Silver output columns according to our
# source-to-target mapping and data dictionary.
#
# Explicit column ordering ensures consistent output even
# when the source staging column order changes.

TARGET_COLUMNS = [
    "patient_id",
    "given_name",
    "family_name",
    "gender",
    "birth_date",
    "deceased_datetime",
    "city",
    "state",
    "country",
    "multiple_birth_boolean",
    "multiple_birth_integer",
    "source_file",
    "source_entry_index",
    "source_full_url"
]


# ==========================================================
# 5. LOAD PATIENT STAGING RECORDS
# ==========================================================

def load_patient_records(config):

    """
    Load Patient staging records into Python dictionaries.

    Parameters:
        config (dict):
            Centralized validation configuration.

    Returns:
        list:
            Collection of Patient record dictionaries.

    Raises:
        FileNotFoundError:
            If the staging file does not exist.

        ValueError:
            If required staging columns are missing.
    """

    # ------------------------------------------------------
    # 1. Verify that the staging file exists
    # ------------------------------------------------------

    if not STAGING_PATH.exists():

        raise FileNotFoundError(
            f"Patient staging file not found: {STAGING_PATH}"
        )

    # ------------------------------------------------------
    # 2. Load the staging CSV file
    # ------------------------------------------------------

    # dtype="string":
    # Prevents automatic conversion of source values into
    # integers, floats, dates or Boolean values.
    #
    # keep_default_na=False:
    # Preserves empty strings instead of converting them
    # into missing-value markers such as NaN.
    #
    # encoding="utf-8-sig":
    # Supports UTF-8 files with or without a byte order mark.

    df = pd.read_csv(
        STAGING_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 3. Retrieve required column configuration
    # ------------------------------------------------------

    patient_rules = config["resources"]["Patient"]

    general_rules = config["general_rules"]

    # Convert required fields into a set.
    # Sets prevent duplicate field names.

    required_columns = set(
        patient_rules["required_fields"]
    )

    # Add required source lineage fields.

    required_columns.update(
        general_rules["required_lineage_fields"]
    )

    # Add the resource classification field.

    required_columns.add("resourceType")

    # ------------------------------------------------------
    # 4. Validate staging schema compatibility
    # ------------------------------------------------------

    # Set difference identifies required columns that
    # do not exist in the source DataFrame.

    missing_columns = (
        required_columns - set(df.columns)
    )

    if missing_columns:

        raise ValueError(
            f"Missing Patient staging columns: "
            f"{sorted(missing_columns)}"
        )

    # ------------------------------------------------------
    # 5. Convert DataFrame rows into dictionaries
    # ------------------------------------------------------

    # orient="records" converts each DataFrame row into
    # an individual dictionary.
    #
    # This matches the format expected by our reusable
    # validation functions.

    records = df.to_dict(
        orient="records"
    )

    return records


# ==========================================================
# 6. NESTED JSON ARRAY PARSING
# ==========================================================

def reject_json_constant(value):

    """
    Reject nonstandard JSON numeric constants.

    Python's JSON parser accepts values such as NaN and
    Infinity by default, although these are not valid
    standard JSON numeric constants.

    Raises:
        ValueError
    """

    raise ValueError(
        "Unsupported JSON numeric constant"
    )


def parse_object_array(record, field):

    """
    Parse a staging field containing a JSON array of objects.

    Parameters:
        record (dict):
            Individual Patient staging record.

        field (str):
            Name of the JSON array column.

    Returns:
        tuple:
            Parsed array and validation issue list.

            []   = missing optional array
            None = invalid JSON or invalid structure
    """

    # Initialize the validation issue collection.

    issues = []

    # Retrieve the JSON string from the staging record.

    value = record.get(field)

    # ------------------------------------------------------
    # 1. Handle missing optional values
    # ------------------------------------------------------

    if is_missing(value):

        return [], issues

    # ------------------------------------------------------
    # 2. Parse the JSON string
    # ------------------------------------------------------

    try:

        # json.loads() converts a JSON string into a
        # corresponding Python object.

        parsed_value = json.loads(
            value,
            parse_constant=reject_json_constant
        )

    except (ValueError, TypeError):

        # Record invalid JSON without terminating
        # the entire transformation pipeline.

        issues.append(
            ValidationIssue(
                code="INVALID_JSON",
                field=field,
                message=f"{field} must contain valid JSON"
            )
        )

        return None, issues

    # ------------------------------------------------------
    # 3. Verify that the parsed object is an array
    # ------------------------------------------------------

    # JSON arrays become Python lists.

    if not isinstance(parsed_value, list):

        issues.append(
            ValidationIssue(
                code="INVALID_JSON_ARRAY",
                field=field,
                message=f"{field} must contain a JSON array"
            )
        )

        return None, issues

    # ------------------------------------------------------
    # 4. Validate array elements
    # ------------------------------------------------------

    # Each element must be a JSON object, which becomes
    # a dictionary after parsing.
    #
    # all() returns True only when every element satisfies
    # the specified condition.

    if not all(
        isinstance(item, dict)
        for item in parsed_value
    ):

        issues.append(
            ValidationIssue(
                code="INVALID_ARRAY_ELEMENT",
                field=field,
                message=f"{field} must contain JSON objects"
            )
        )

        return None, issues

    # Return the successfully parsed array.

    return parsed_value, issues


# ==========================================================
# 7. OPTIONAL TEXT CLEANING
# ==========================================================

def clean_optional_text(value, field, issues):

    """
    Validate and clean an optional text field.

    Parameters:
        value:
            Source value being evaluated.

        field (str):
            Name of the source field.

        issues (list):
            Existing validation issue collection.

    Returns:
        str:
            Cleaned text.

        None:
            Missing or invalid text.
    """

    # Preserve missing optional values as None.

    if is_missing(value):

        return None

    # Ensure populated text fields contain strings.

    if not isinstance(value, str):

        issues.append(
            ValidationIssue(
                code="INVALID_TEXT",
                field=field,
                message=f"{field} must contain a string"
            )
        )

        return None

    # Remove surrounding whitespace.
    #
    # Preserve original capitalization and spelling
    # rather than arbitrarily changing Patient names.

    return value.strip()


# ==========================================================
# 8. OFFICIAL PATIENT NAME EXTRACTION
# ==========================================================

def extract_official_name(names):

    """
    Extract the first official given name and family name.

    Parameters:
        names (list):
            Previously parsed Patient name array.

    Returns:
        tuple:
            Dictionary containing transformed names
            and validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # Initialize target fields as null.
    #
    # These fields remain null if an unambiguous official
    # name cannot be selected.

    result = {
        "given_name": None,
        "family_name": None
    }

    # ------------------------------------------------------
    # 1. Handle invalid name arrays
    # ------------------------------------------------------

    if names is None:

        # JSON parsing has already generated an error.

        return result, issues

    # ------------------------------------------------------
    # 2. Identify official names
    # ------------------------------------------------------

    # Select only name objects containing use="official".

    official_names = [
        name
        for name in names
        if name.get("use") == "official"
    ]

    # ------------------------------------------------------
    # 3. Check for a missing official name
    # ------------------------------------------------------

    if len(official_names) == 0:

        issues.append(
            ValidationIssue(
                code="OFFICIAL_NAME_MISSING",
                field="name",
                message="No official Patient name found",
                severity="WARNING"
            )
        )

        return result, issues

    # ------------------------------------------------------
    # 4. Check for ambiguous official names
    # ------------------------------------------------------

    if len(official_names) > 1:

        issues.append(
            ValidationIssue(
                code="AMBIGUOUS_OFFICIAL_NAME",
                field="name",
                message="Multiple official Patient names found",
                severity="WARNING"
            )
        )

        return result, issues

    # Exactly one official name is available.

    official_name = official_names[0]

    # ------------------------------------------------------
    # 5. Extract the first given name
    # ------------------------------------------------------

    # The given field is itself a nested array.

    given_names = official_name.get("given")

    if not is_missing(given_names):

        # Verify that given names are stored as an array
        # containing strings.

        if not isinstance(given_names, list) or not all(
            isinstance(name, str)
            for name in given_names
        ):

            issues.append(
                ValidationIssue(
                    code="INVALID_GIVEN_NAME",
                    field="name.given",
                    message=(
                        "Given names must contain "
                        "an array of strings"
                    )
                )
            )

        elif given_names:

            # Index 0 retrieves the first given name.
            # Additional given names are not included in
            # the current Silver mapping.

            result["given_name"] = clean_optional_text(
                given_names[0],
                "name.given",
                issues
            )

    # ------------------------------------------------------
    # 6. Extract the family name
    # ------------------------------------------------------

    result["family_name"] = clean_optional_text(
        official_name.get("family"),
        "name.family",
        issues
    )

    # ------------------------------------------------------
    # 7. Validate name completeness
    # ------------------------------------------------------

    # Missing names are warnings because the Silver
    # given_name and family_name columns are nullable.

    if not has_errors(issues):

        if (
            is_missing(result["given_name"])
            or is_missing(result["family_name"])
        ):

            issues.append(
                ValidationIssue(
                    code="INCOMPLETE_OFFICIAL_NAME",
                    field="name",
                    message=(
                        "Official given or family "
                        "name is missing"
                    ),
                    severity="WARNING"
                )
            )

    return result, issues


# ==========================================================
# 9. PATIENT ADDRESS EXTRACTION
# ==========================================================

def extract_address(addresses):

    """
    Extract selected geographic information.

    Parameters:
        addresses (list):
            Previously parsed Patient address array.

    Returns:
        tuple:
            Transformed address fields and validation issues.
    """

    # Initialize validation issues.

    issues = []

    # Initialize optional geographic fields.

    result = {
        "city": None,
        "state": None,
        "country": None
    }

    # ------------------------------------------------------
    # 1. Handle missing or invalid arrays
    # ------------------------------------------------------

    if addresses is None or len(addresses) == 0:

        return result, issues

    # ------------------------------------------------------
    # 2. Select an address
    # ------------------------------------------------------

    # If only one address exists, select that address.

    if len(addresses) == 1:

        selected_address = addresses[0]

    else:

        # If multiple addresses exist, identify those
        # classified as home addresses.

        home_addresses = [
            address
            for address in addresses
            if address.get("use") == "home"
        ]

        # Select the home address only when it is unique.

        if len(home_addresses) == 1:

            selected_address = home_addresses[0]

        else:

            # Do not arbitrarily select an address.

            issues.append(
                ValidationIssue(
                    code="AMBIGUOUS_ADDRESS",
                    field="address",
                    message=(
                        "Unable to select a unique "
                        "Patient address"
                    ),
                    severity="WARNING"
                )
            )

            return result, issues

    # ------------------------------------------------------
    # 3. Extract selected address fields
    # ------------------------------------------------------

    # Only retain city, state and country.
    #
    # Detailed street information and postal codes are
    # not needed in the current Silver Patient schema.

    for field in ["city", "state", "country"]:

        result[field] = clean_optional_text(
            selected_address.get(field),
            f"address.{field}",
            issues
        )

    return result, issues


# ==========================================================
# 10. PATIENT DATE VALIDATION
# ==========================================================

def validate_patient_dates(
    record,
    patient_rules,
    assessment_date
):

    """
    Validate Patient birth and deceased dates.

    Parameters:
        record (dict):
            Source Patient record.

        patient_rules (dict):
            Patient-specific validation configuration.

        assessment_date (date):
            Reference date used to detect future birth dates.

    Returns:
        list:
            Date-related validation issues.
    """

    # Initialize validation issues.

    issues = []

    # ------------------------------------------------------
    # 1. Validate individual date formats
    # ------------------------------------------------------

    issues.extend(
        validate_date(
            record,
            "birthDate"
        )
    )

    issues.extend(
        validate_timestamp(
            record,
            "deceasedDateTime"
        )
    )

    # ------------------------------------------------------
    # 2. Convert source values into Python date objects
    # ------------------------------------------------------

    birth_date = parse_date(
        record.get("birthDate")
    )

    deceased_datetime = parse_timestamp(
        record.get("deceasedDateTime")
    )

    # ------------------------------------------------------
    # 3. Check for future birth dates
    # ------------------------------------------------------

    # Perform the comparison only when the birth date
    # was successfully parsed.

    if birth_date is not None:

        if not patient_rules["allow_future_birth_date"]:

            if birth_date > assessment_date:

                issues.append(
                    ValidationIssue(
                        code="FUTURE_BIRTH_DATE",
                        field="birthDate",
                        message=(
                            "Birth date must not exceed "
                            "the assessment date"
                        )
                    )
                )

    # ------------------------------------------------------
    # 4. Check deceased date chronology
    # ------------------------------------------------------

    # Compare calendar dates rather than comparing a
    # date object directly with a datetime object.
    #
    # The deceased date uses the timezone offset
    # provided by the source timestamp.

    if (
        birth_date is not None
        and deceased_datetime is not None
    ):

        if deceased_datetime.date() < birth_date:

            issues.append(
                ValidationIssue(
                    code="DEATH_BEFORE_BIRTH",
                    field="deceasedDateTime",
                    message=(
                        "Deceased date must not "
                        "precede birth date"
                    )
                )
            )

    return issues


# ==========================================================
# 11. MULTIPLE-BIRTH VALIDATION
# ==========================================================

def validate_multiple_birth(
    record,
    patient_rules
):

    """
    Validate mutually exclusive Patient multiple-birth fields.

    Parameters:
        record (dict):
            Source Patient record.

        patient_rules (dict):
            Patient-specific validation configuration.

    Returns:
        list:
            Multiple-birth validation issues.
    """

    # Initialize validation issues.

    issues = []

    # ------------------------------------------------------
    # 1. Retrieve configured field names
    # ------------------------------------------------------

    boolean_field, integer_field = patient_rules[
        "multiple_birth_fields"
    ]

    boolean_value = record.get(boolean_field)

    integer_value = record.get(integer_field)

    # ------------------------------------------------------
    # 2. Determine field presence
    # ------------------------------------------------------

    # A Boolean False value is considered populated.

    boolean_present = not is_missing(boolean_value)

    integer_present = not is_missing(integer_value)

    # ------------------------------------------------------
    # 3. Validate mutually exclusive fields
    # ------------------------------------------------------

    # Both representations must not be populated
    # simultaneously.

    if boolean_present and integer_present:

        issues.append(
            ValidationIssue(
                code="MULTIPLE_BIRTH_CONFLICT",
                field="multipleBirth",
                message=(
                    "Boolean and integer multiple-birth "
                    "fields must not both be populated"
                )
            )
        )

    # ------------------------------------------------------
    # 4. Validate the Boolean representation
    # ------------------------------------------------------

    issues.extend(
        validate_boolean(
            record,
            boolean_field
        )
    )

    # ------------------------------------------------------
    # 5. Validate the integer representation
    # ------------------------------------------------------

    # Multiple-birth order must be a positive integer.

    issues.extend(
        validate_integer(
            record,
            integer_field,
            minimum=1
        )
    )

    # Both fields being missing is permitted because
    # they are optional fields.

    return issues


# ==========================================================
# 12. GENDER NORMALIZATION
# ==========================================================

def normalize_gender(value):

    """
    Standardize a Patient gender value.

    Parameters:
        value:
            Original source gender value.

    Returns:
        str:
            Normalized lowercase gender value.

        None:
            Missing gender value.

        Other unexpected data types are preserved
        so the categorical validator can reject them.
    """

    # Preserve missing values.

    if is_missing(value):

        return None

    # Standardize capitalization and surrounding whitespace.

    if isinstance(value, str):

        return value.strip().lower()

    # Preserve unexpected data types for validation.

    return value


# ==========================================================
# 13. INDIVIDUAL PATIENT RECORD TRANSFORMATION
# ==========================================================

def transform_patient(
    record,
    config,
    duplicate_ids,
    assessment_date
):

    """
    Validate and transform one Patient staging record.

    Parameters:
        record (dict):
            Individual source Patient record.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Known duplicate Patient identifiers.

        assessment_date (date):
            Reference date used for chronological validation.

    Returns:
        tuple:
            Transformed Patient dictionary and validation issues.

            If validation errors exist, the transformed
            record is returned as None.
    """

    # Retrieve Patient-specific validation configuration.

    patient_rules = config["resources"]["Patient"]

    # ------------------------------------------------------
    # 1. Apply common resource validation
    # ------------------------------------------------------

    # This validates:
    # - Required fields
    # - UUID format
    # - Duplicate IDs
    # - Resource type
    # - Source lineage presence
    # - Source entry index

    issues = validate_common_record(
        record,
        "Patient",
        config,
        duplicate_ids
    )

    # ------------------------------------------------------
    # 2. Validate Patient dates
    # ------------------------------------------------------

    issues.extend(
        validate_patient_dates(
            record,
            patient_rules,
            assessment_date
        )
    )

    # ------------------------------------------------------
    # 3. Normalize and validate gender
    # ------------------------------------------------------

    normalized_gender = normalize_gender(
        record.get("gender")
    )

    # Validate the normalized value against the
    # configured approved gender codes.

    issues.extend(
        validate_allowed_value(
            {"gender": normalized_gender},
            "gender",
            patient_rules["allowed_gender"]
        )
    )

    # ------------------------------------------------------
    # 4. Validate multiple-birth fields
    # ------------------------------------------------------

    issues.extend(
        validate_multiple_birth(
            record,
            patient_rules
        )
    )

    # ------------------------------------------------------
    # 5. Parse configured nested JSON arrays
    # ------------------------------------------------------

    # Store parsed arrays in a dictionary so the same
    # JSON field does not need to be parsed repeatedly.

    parsed_arrays = {}

    for field in patient_rules["json_array_fields"]:

        parsed_value, array_issues = parse_object_array(
            record,
            field
        )

        parsed_arrays[field] = parsed_value

        issues.extend(array_issues)

    # ------------------------------------------------------
    # 6. Extract official Patient names
    # ------------------------------------------------------

    name_result, name_issues = extract_official_name(
        parsed_arrays["name"]
    )

    issues.extend(name_issues)

    # ------------------------------------------------------
    # 7. Extract Patient address information
    # ------------------------------------------------------

    address_result, address_issues = extract_address(
        parsed_arrays["address"]
    )

    issues.extend(address_issues)

    # ------------------------------------------------------
    # 8. Determine record acceptance
    # ------------------------------------------------------

    # Reject records containing at least one ERROR.
    #
    # Records containing only WARNING issues are
    # still eligible for Silver.

    if has_errors(issues):

        return None, issues

    # ------------------------------------------------------
    # 9. Convert validated date fields
    # ------------------------------------------------------

    birth_date = parse_date(
        record.get("birthDate")
    )

    deceased_datetime = parse_timestamp(
        record.get("deceasedDateTime")
    )

    # ------------------------------------------------------
    # 10. Construct the Silver Patient record
    # ------------------------------------------------------

    transformed_record = {

        # Convert the identifier into standard UUID format.

        "patient_id": str(
            UUID(record["id"].strip())
        ),

        # Populate extracted demographic information.

        "given_name": name_result["given_name"],

        "family_name": name_result["family_name"],

        "gender": normalized_gender,

        # Serialize dates using consistent ISO formats.

        "birth_date": birth_date.isoformat(),

        "deceased_datetime": (
            deceased_datetime.isoformat()
            if deceased_datetime is not None
            else None
        ),

        # Populate selected geographic information.

        "city": address_result["city"],

        "state": address_result["state"],

        "country": address_result["country"],

        # Convert multiple-birth source values into
        # their corresponding Python data types.

        "multiple_birth_boolean": parse_boolean(
            record.get("multipleBirthBoolean")
        ),

        "multiple_birth_integer": parse_integer(
            record.get("multipleBirthInteger")
        ),

        # Preserve source lineage for future auditing,
        # debugging and reference resolution.

        "source_file": record["_source_file"],

        "source_entry_index": parse_integer(
            record["_entry_index"]
        ),

        "source_full_url": record["_full_url"]
    }

    # Return the transformed record and any warnings.

    return transformed_record, issues


# ==========================================================
# 14. CSV OUTPUT GENERATION
# ==========================================================

def write_csv(output_path, records, columns):

    """
    Write records into a CSV file.

    Parameters:
        output_path (Path):
            Destination CSV file.

        records (list):
            Collection of dictionaries to write.

        columns (list):
            Expected output column names.

    Returns:
        None
    """

    # ------------------------------------------------------
    # 1. Create the destination directory if necessary
    # ------------------------------------------------------

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # ------------------------------------------------------
    # 2. Open the output file
    # ------------------------------------------------------

    # "w" mode replaces existing output files instead
    # of appending records during repeated execution.
    #
    # newline="" allows the CSV library to manage line endings.
    #
    # None values will be written as empty CSV fields.

    with output_path.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as file:

        # Create a dictionary-based CSV writer.

        writer = csv.DictWriter(
            file,
            fieldnames=columns
        )

        # Write column headers even if the output
        # contains zero records.

        writer.writeheader()

        # Write all records using the defined schema.

        writer.writerows(records)


# ==========================================================
# 15. MAIN PATIENT TRANSFORMATION PIPELINE
# ==========================================================

def main():

    """
    Execute the complete Patient transformation pipeline.

    Processing stages:
        1. Load centralized configuration.
        2. Load staging records.
        3. Identify duplicate identifiers.
        4. Validate and transform every Patient.
        5. Separate accepted and rejected records.
        6. Preserve warnings.
        7. Reconcile record counts.
        8. Generate output files.
        9. Display execution statistics.
    """

    # ------------------------------------------------------
    # 1. Load configuration and staging records
    # ------------------------------------------------------

    print("--- Patient Transformation Pipeline ---")

    config = load_validation_config()

    records = load_patient_records(config)

    # Use one assessment date for all records
    # in the current pipeline execution.

    assessment_date = date.today()

    print("Assessment date:", assessment_date)
    print("Source records:", len(records))

    # Prevent an unexpectedly empty staging dataset
    # from overwriting previously generated outputs.

    if not records:

        raise ValueError(
            "Patient staging dataset contains no records"
        )

    # ------------------------------------------------------
    # 2. Identify duplicate Patient identifiers
    # ------------------------------------------------------

    # Duplicate detection is performed before individual
    # record validation so every duplicated record can
    # be flagged consistently.

    duplicate_ids = find_duplicate_ids(records)

    print(
        "Distinct duplicate IDs:",
        len(duplicate_ids)
    )

    # ------------------------------------------------------
    # 3. Initialize output record collections
    # ------------------------------------------------------

    # Accepted records will be written to Silver.

    accepted_records = []

    # Rejected records will be written to Verify.

    rejected_records = []

    # Accepted-record warnings will be stored separately.

    warning_records = []

    # Initialize counters for individual validation issues.

    total_errors = 0

    total_warnings = 0

    # ------------------------------------------------------
    # 4. Process each Patient staging record
    # ------------------------------------------------------

    for record in records:

        # Execute all Patient validation and
        # transformation functions.

        transformed_record, issues = transform_patient(
            record,
            config,
            duplicate_ids,
            assessment_date
        )

        # Convert ValidationIssue objects into dictionaries.
        #
        # Dictionary representations can be serialized
        # into JSON for storage inside CSV fields.

        issue_details = [
            issue.to_dict()
            for issue in issues
        ]

        # Count individual errors.

        total_errors += sum(
            issue.severity == "ERROR"
            for issue in issues
        )

        # Count individual warnings.

        total_warnings += sum(
            issue.severity == "WARNING"
            for issue in issues
        )

        # --------------------------------------------------
        # 5. Handle rejected records
        # --------------------------------------------------

        if transformed_record is None:

            # Preserve the complete original staging record.
            #
            # This supports investigation, correction and
            # future rejected-record reprocessing.

            rejected_record = record.copy()

            # Store all validation issues as a JSON string.

            rejected_record["validation_issues"] = json.dumps(
                issue_details,
                ensure_ascii=False
            )

            # Add the rejected record to the Verify collection.

            rejected_records.append(
                rejected_record
            )

        # --------------------------------------------------
        # 6. Handle accepted records
        # --------------------------------------------------

        else:

            # Add validated Patient data to the
            # Silver record collection.

            accepted_records.append(
                transformed_record
            )

            # Retrieve any warnings associated with
            # the accepted record.

            warnings = [
                issue.to_dict()
                for issue in issues
                if issue.severity == "WARNING"
            ]

            # Preserve warnings without rejecting
            # the accepted Patient record.

            if warnings:

                warning_records.append({

                    "patient_id": transformed_record[
                        "patient_id"
                    ],

                    "source_file": transformed_record[
                        "source_file"
                    ],

                    "source_entry_index": transformed_record[
                        "source_entry_index"
                    ],

                    "source_full_url": transformed_record[
                        "source_full_url"
                    ],

                    "validation_issues": json.dumps(
                        warnings,
                        ensure_ascii=False
                    )
                })

    # ------------------------------------------------------
    # 7. Perform source record reconciliation
    # ------------------------------------------------------

    # Every source record must be classified as
    # either accepted or rejected.

    total_processed = (
        len(accepted_records)
        + len(rejected_records)
    )

    # Stop the pipeline before writing output files
    # if the source and processed record counts differ.

    if len(records) != total_processed:

        raise ValueError(
            "Patient record reconciliation failed"
        )

    # ------------------------------------------------------
    # 8. Define the rejected record schema
    # ------------------------------------------------------

    # Preserve all original staging columns.

    rejected_columns = list(
        records[0].keys()
    )

    # Add a column containing structured validation issues.

    rejected_columns.append(
        "validation_issues"
    )

    # ------------------------------------------------------
    # 9. Define the warning report schema
    # ------------------------------------------------------

    warning_columns = [
        "patient_id",
        "source_file",
        "source_entry_index",
        "source_full_url",
        "validation_issues"
    ]

    # ------------------------------------------------------
    # 10. Write accepted records to Silver
    # ------------------------------------------------------

    write_csv(
        SILVER_PATH,
        accepted_records,
        TARGET_COLUMNS
    )

    # ------------------------------------------------------
    # 11. Write rejected records to Verify
    # ------------------------------------------------------

    write_csv(
        VERIFY_PATH,
        rejected_records,
        rejected_columns
    )

    # ------------------------------------------------------
    # 12. Write accepted-record warnings
    # ------------------------------------------------------

    write_csv(
        WARNINGS_PATH,
        warning_records,
        warning_columns
    )

    # ------------------------------------------------------
    # 13. Calculate transformation acceptance rate
    # ------------------------------------------------------

    acceptance_rate = (
        len(accepted_records) / len(records)
    ) * 100

    # ------------------------------------------------------
    # 14. Display transformation execution summary
    # ------------------------------------------------------

    print("\n--- Patient Transformation Summary ---")

    print(
        "Source records:",
        len(records)
    )

    print(
        "Accepted records:",
        len(accepted_records)
    )

    print(
        "Rejected records:",
        len(rejected_records)
    )

    print(
        "Accepted records with warnings:",
        len(warning_records)
    )

    print(
        "Validation errors:",
        total_errors
    )

    print(
        "Validation warnings:",
        total_warnings
    )

    print(
        f"Acceptance rate: {acceptance_rate:.2f}%"
    )

    print(
        "Reconciliation: PASSED"
    )

    # ------------------------------------------------------
    # 15. Display output locations
    # ------------------------------------------------------

    print("\nSilver output:", SILVER_PATH)

    print("Rejected output:", VERIFY_PATH)

    print("Warning output:", WARNINGS_PATH)


# ==========================================================
# 16. SCRIPT ENTRY POINT
# ==========================================================

# The __name__ condition ensures that main() executes
# only when this module is run as the main program.
#
# If another Python script imports transform_patient()
# or any other function, the pipeline will not execute
# automatically.

if __name__ == "__main__":

    main()
