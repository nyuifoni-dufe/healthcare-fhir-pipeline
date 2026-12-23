"""
Script: validation_rules.py

Purpose:
    Provide reusable data quality validation functions
    for the Healthcare FHIR Data Engineering Pipeline.

    These functions will be imported by resource-specific
    transformation scripts to validate staging records
    before accepting them into the Silver layer.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import json     # Read JSON configuration files
import re       # Validate date and timestamp text patterns
from pathlib import Path                 # Manage filesystem paths
from uuid import UUID                    # Validate resource identifiers
from collections import Counter          # Detect duplicate values
from datetime import date, datetime      # Validate dates and timestamps
from decimal import Decimal, InvalidOperation  # Validate decimal values
from dataclasses import dataclass, asdict       # Structure validation issues


# ==========================================================
# 2. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

# Resolve the absolute path of the project root directory.
# parents[0] represents the scripts directory.
# parents[1] represents the project root directory.

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Construct the path to the centralized validation
# configuration without hardcoding an absolute Windows path.

CONFIG_PATH = (
    PROJECT_ROOT
    / "config"
    / "validation_rules.json"
)


# ==========================================================
# 3. LOAD VALIDATION CONFIGURATION
# ==========================================================

def load_validation_config():

    """
    Load the centralized JSON validation configuration.

    Returns:
        dict: Configuration containing general rules,
              validation policies and resource-specific rules.
    """

    # Open the configuration file in read mode.
    # UTF-8 supports a wide range of text characters.
    # The with statement automatically closes the file.

    with CONFIG_PATH.open(
        "r",
        encoding="utf-8"
    ) as file:

        # Convert the JSON file contents into a Python
        # dictionary so other functions can access its rules.

        config = json.load(file)

    # Return the configuration to the calling function.

    return config


# ==========================================================
# 4. STRUCTURED VALIDATION ISSUE
# ==========================================================

@dataclass
class ValidationIssue:

    """
    Represent an individual data quality issue.

    Attributes:
        code: Machine-readable validation error code.

        field: Source column associated with the issue.

        message: Human-readable explanation of the issue.

        severity: Determines whether the issue represents
                  an ERROR or WARNING.
    """

    # Define the attributes that every validation
    # issue must contain.

    code: str
    field: str
    message: str

    # Assign ERROR as the default severity.
    # A calling function can override this with WARNING.

    severity: str = "ERROR"

    def to_dict(self):

        """
        Convert the validation issue into a dictionary.

        Returns:
            dict: Structured validation issue suitable
                  for reporting or serialization.
        """

        # asdict() converts all dataclass attributes
        # into dictionary key-value pairs.

        return asdict(self)


# ==========================================================
# 5. MISSING VALUE VALIDATION
# ==========================================================

def is_missing(value):

    """
    Determine whether a staging field contains a missing value.

    Parameters:
        value: The value being evaluated.

    Returns:
        bool: True if the value is missing.
              False if the value is present.

    Note:
        This function expects staging values represented
        as strings or Python None for missing values.
        Numeric zero and Boolean False are valid values.
    """

    # Check whether the value is Python None.

    if value is None:
        return True

    # Check whether the value is a string before
    # attempting any string operations.

    if isinstance(value, str):

        # Remove surrounding whitespace and determine
        # whether the remaining string is empty.

        return value.strip() == ""

    # All other values are treated as present.
    # This prevents zero and False from being
    # incorrectly classified as missing.

    return False


# ==========================================================
# 6. REQUIRED FIELD VALIDATION
# ==========================================================

def validate_required_fields(record, required_fields):

    """
    Validate that all required fields contain values.

    Parameters:
        record (dict):
            Dictionary representing one staging resource.

        required_fields (list):
            Collection of mandatory field names.

    Returns:
        list:
            ValidationIssue objects describing all
            missing required fields.

            An empty list indicates that the record
            passed the required field validation.
    """

    # Initialize an empty list to collect validation issues.

    issues = []

    # Iterate through every field defined as required.

    for field in required_fields:

        # Retrieve the field value using dictionary.get().
        # If the field does not exist, get() returns None
        # instead of raising a KeyError.

        value = record.get(field)

        # Call the reusable missing-value validator
        # to determine whether the field is populated.

        if is_missing(value):

            # Create a structured validation issue and
            # append it to the list of detected problems.

            issues.append(
                ValidationIssue(
                    code="REQUIRED_FIELD_MISSING",
                    field=field,
                    message=f"{field} is required"
                )
            )

    # Return every detected issue rather than stopping
    # after the first validation failure.

    return issues

# ==========================================================
# 7. UUID FORMAT VALIDATION
# ==========================================================

def is_valid_uuid(value):

    """
    Determine whether a value is a valid UUID.

    Parameters:
        value: Resource identifier to validate.

    Returns:
        bool: True if the value is a valid hyphenated UUID.
              False otherwise.
    """

    # Missing values cannot be valid UUIDs.

    if is_missing(value):
        return False

    # Resource identifiers are expected to be strings.

    if not isinstance(value, str):
        return False

    # Remove surrounding whitespace.

    value = value.strip()

    try:

        # Attempt to convert the string into a UUID object.
        # Invalid UUID strings raise a ValueError.

        parsed_uuid = UUID(value)

        # Convert the UUID object back into its standard
        # hyphenated string representation.
        # Convert the input to lowercase so uppercase
        # hexadecimal characters are also accepted.

        return str(parsed_uuid) == value.lower()

    except ValueError:

        # Return False when UUID conversion fails.

        return False


def validate_uuid(record, field="id"):

    """
    Validate a UUID field within a source record.

    Parameters:
        record (dict): Source resource record.
        field (str): Name of the UUID column.

    Returns:
        list: Validation issues detected for the UUID field.
    """

    # Initialize the validation issue list.

    issues = []

    # Retrieve the resource identifier.

    value = record.get(field)

    # Required field validation handles missing identifiers.
    # Skip this check to avoid recording duplicate reasons
    # for the same missing value.

    if is_missing(value):
        return issues

    # Call the reusable UUID format validation function.

    if not is_valid_uuid(value):

        # Record a structured issue when the identifier
        # does not satisfy the project UUID format.

        issues.append(
            ValidationIssue(
                code="INVALID_UUID",
                field=field,
                message=f"{field} must contain a valid UUID"
            )
        )

    return issues


# ==========================================================
# 8. DUPLICATE RESOURCE ID DETECTION
# ==========================================================

def find_duplicate_ids(records, field="id"):

    """
    Identify duplicate UUIDs within a resource dataset.

    Parameters:
        records: Collection of source record dictionaries.
        field (str): Identifier column to examine.

    Returns:
        set: UUIDs appearing more than once.
    """

    # Initialize an empty list to store valid identifiers.

    valid_ids = []

    # Iterate through every source record.

    for record in records:

        # Retrieve the identifier from the current record.

        value = record.get(field)

        # Only valid UUIDs participate in duplicate checking.
        # Missing and invalid IDs are handled separately.

        if is_valid_uuid(value):

            # Normalize the identifier to lowercase,
            # standard UUID format.
            # This prevents uppercase and lowercase
            # representations from being treated differently.

            normalized_id = str(UUID(value.strip()))

            valid_ids.append(normalized_id)

    # Counter calculates how many times each UUID appears.

    id_counts = Counter(valid_ids)

    # Use a set comprehension to retain only identifiers
    # appearing more than once.

    duplicate_ids = {
        resource_id
        for resource_id, count in id_counts.items()
        if count > 1
    }

    # Return the collection of duplicate identifiers.

    return duplicate_ids


def validate_unique_id(record, duplicate_ids, field="id"):

    """
    Check whether a resource identifier is duplicated.

    Parameters:
        record (dict): Source resource record.
        duplicate_ids (set): Known duplicate UUIDs.
        field (str): Identifier column to check.

    Returns:
        list: Duplicate identifier validation issues.
    """

    # Initialize an empty list for validation issues.

    issues = []

    # Retrieve the source identifier.

    value = record.get(field)

    # Missing and malformed identifiers are handled
    # by the required field and UUID validators.

    if not is_valid_uuid(value):
        return issues

    # Normalize the identifier before checking membership.

    normalized_id = str(UUID(value.strip()))

    # Check whether the identifier exists in the set
    # of known duplicate identifiers.

    if normalized_id in duplicate_ids:

        # Record a structured duplicate ID issue.

        issues.append(
            ValidationIssue(
                code="DUPLICATE_ID",
                field=field,
                message=f"{field} must be unique"
            )
        )

    return issues


# ==========================================================
# 9. DATE FORMAT VALIDATION
# ==========================================================

def parse_date(value):

    """
    Convert a date string into a Python date object.

    Parameters:
        value: Date value expected in YYYY-MM-DD format.

    Returns:
        date: A valid Python date object.
        None: If the value is missing or invalid.
    """

    # Check whether the date is missing or is not a string.

    if is_missing(value) or not isinstance(value, str):
        return None

    # Remove surrounding whitespace.

    value = value.strip()

    try:

        # Convert the string into a Python date object.
        # Invalid calendar dates raise a ValueError.

        parsed_date = date.fromisoformat(value)

        # Enforce the project's YYYY-MM-DD format.
        # This also prevents alternative ISO date formats
        # from being accepted unintentionally.

        if parsed_date.isoformat() != value:
            return None

        return parsed_date

    except ValueError:

        # Return None instead of terminating the pipeline
        # when an invalid date is encountered.

        return None

def validate_date(record, field):

    """
    Validate a populated date field within a record.

    Parameters:
        record (dict): Source resource record.
        field (str): Date column to validate.

    Returns:
        list: Detected date validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # Retrieve the source date value.

    value = record.get(field)

    # Missing required values are handled by the
    # required field validator.

    if is_missing(value):
        return issues

    # Attempt to convert the value into a date object.

    parsed_date = parse_date(value)

    # Record an issue if date conversion fails.

    if parsed_date is None:

        issues.append(
            ValidationIssue(
                code="INVALID_DATE",
                field=field,
                message=f"{field} must contain a valid YYYY-MM-DD date"
            )
        )

    return issues

# ==========================================================
# 10. TIMESTAMP FORMAT VALIDATION
# ==========================================================

def parse_timestamp(value):

    """
    Convert a timezone-aware timestamp into a datetime object.

    Parameters:
        value: Timestamp string.

    Returns:
        datetime: Valid timezone-aware datetime object.
        None: If the timestamp is missing or invalid.
    """

    # Reject missing values and unsupported data types.

    if is_missing(value) or not isinstance(value, str):
        return None

    # Remove surrounding whitespace.

    value = value.strip()

    # Define the project's supported timestamp format.
    #
    # YYYY-MM-DD       : Calendar date
    # T                : Date and time separator
    # HH:MM:SS         : Time
    # Optional decimal : Fractional seconds
    # Z or UTC offset  : Timezone information

    pattern = (
        r"\d{4}-\d{2}-\d{2}T"
        r"\d{2}:\d{2}:\d{2}"
        r"(?:\.\d{1,6})?"
        r"(?:Z|[+-]\d{2}:[0-5]\d)"
    )

    # Reject values that do not match the complete pattern.

    if re.fullmatch(pattern, value) is None:
        return None

    # Normalize the UTC designator Z to an explicit
    # UTC offset before parsing.

    if value.endswith("Z"):
        value = value[:-1] + "+00:00"

    try:

        # Convert the formatted string into a datetime object.

        timestamp = datetime.fromisoformat(value)

        # Confirm that timezone information is available.

        if timestamp.utcoffset() is None:
            return None

        return timestamp

    except ValueError:

        # Handle invalid calendar dates, times and offsets.

        return None

def validate_timestamp(record, field):

    """
    Validate a populated timestamp field.

    Parameters:
        record (dict): Source resource record.
        field (str): Timestamp column to validate.

    Returns:
        list: Detected timestamp validation issues.
    """

    # Initialize validation issues.

    issues = []

    # Retrieve the timestamp from the record.

    value = record.get(field)

    # Allow missing optional fields.
    # Mandatory fields are validated separately.

    if is_missing(value):
        return issues

    # Attempt to parse the timestamp.

    timestamp = parse_timestamp(value)

    # Record a validation issue when parsing fails.

    if timestamp is None:

        issues.append(
            ValidationIssue(
                code="INVALID_TIMESTAMP",
                field=field,
                message=f"{field} must contain a valid timezone-aware timestamp"
            )
        )

    return issues


# ==========================================================
# 11. PERIOD CHRONOLOGY VALIDATION
# ==========================================================

def validate_period(record, start_field, end_field):

    """
    Verify that the end of a period does not precede its start.

    Parameters:
        record (dict): Source resource record.
        start_field (str): Start timestamp column.
        end_field (str): End timestamp column.

    Returns:
        list: Detected chronological validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # Retrieve and parse both timestamps.

    start_timestamp = parse_timestamp(
        record.get(start_field)
    )

    end_timestamp = parse_timestamp(
        record.get(end_field)
    )

    # Chronological comparison is only possible when
    # both timestamps are present and valid.
    #
    # Invalid timestamps are handled separately by
    # the timestamp validator.

    if start_timestamp is None or end_timestamp is None:
        return issues

    # Compare the timezone-aware timestamps.
    # Python accounts for their respective UTC offsets.

    if end_timestamp < start_timestamp:

        # Record a chronological validation error.

        issues.append(
            ValidationIssue(
                code="INVALID_PERIOD",
                field=end_field,
                message=(
                    f"{end_field} must not precede "
                    f"{start_field}"
                )
            )
        )

    return issues

# ==========================================================
# 12. CATEGORICAL VALUE VALIDATION
# ==========================================================

def validate_allowed_value(
    record,
    field,
    allowed_values,
    severity="ERROR"
):

    """
    Verify that a categorical field contains a supported value.

    Parameters:
        record (dict):
            Source resource record.

        field (str):
            Name of the categorical field.

        allowed_values (list):
            Collection of supported categorical values.

        severity (str):
            Severity assigned to an unsupported value.

    Returns:
        list:
            Detected categorical validation issues.
    """

    # Initialize an empty list to collect validation issues.

    issues = []

    # Retrieve the field value from the source record.

    value = record.get(field)

    # Skip missing values because required field validation
    # is responsible for identifying mandatory missing fields.

    if is_missing(value):
        return issues

    # Remove surrounding whitespace from string values.
    # Preserve case because our configured codes are
    # case-sensitive.

    if isinstance(value, str):
        value = value.strip()

    # Check whether the value exists in the collection
    # of configured supported values.

    if value not in allowed_values:

        # Create a structured validation issue whenever
        # an unsupported categorical value is detected.

        issues.append(
            ValidationIssue(
                code="UNSUPPORTED_VALUE",
                field=field,
                message=f"{field} contains an unsupported value",
                severity=severity
            )
        )

    # Return all detected categorical validation issues.

    return issues

# ==========================================================
# 13. FLAGGED CATEGORICAL VALUE VALIDATION
# ==========================================================

def validate_flagged_value(
    record,
    field,
    flagged_values,
    severity="ERROR",
    code="EXCLUDED_VALUE"
):

    """
    Detect categorical values that require rejection
    or additional investigation.

    Parameters:
        record (dict):
            Source resource record.

        field (str):
            Name of the categorical field.

        flagged_values (list):
            Values that trigger a validation issue.

        severity (str):
            ERROR or WARNING.

        code (str):
            Machine-readable validation issue code.

    Returns:
        list:
            Detected validation issues.
    """

    # Initialize the list of validation issues.

    issues = []

    # Retrieve the field value.

    value = record.get(field)

    # Missing values are validated separately.

    if is_missing(value):
        return issues

    # Standardize surrounding whitespace without
    # changing the original categorical case.

    if isinstance(value, str):
        value = value.strip()

    # Determine whether the value belongs to the
    # collection of flagged values.

    if value in flagged_values:

        # Generate a message based on the severity
        # assigned by the calling function.

        if severity == "ERROR":

            message = (
                f"{field} contains a value excluded "
                "by project rules"
            )

        else:

            message = (
                f"{field} contains a value that "
                "requires investigation"
            )

        # Store the structured validation issue.

        issues.append(
            ValidationIssue(
                code=code,
                field=field,
                message=message,
                severity=severity
            )
        )

    # Return all detected issues.

    return issues

# ==========================================================
# 14. RECORD ACCEPTANCE DECISION
# ==========================================================

def has_errors(issues):

    """
    Determine whether a record contains validation errors.

    Parameters:
        issues (list):
            Collection of ValidationIssue objects.

    Returns:
        bool:
            True if at least one ERROR exists.
            False if only warnings or no issues exist.
    """

    # Iterate through the collected validation issues.
    # The any() function returns True immediately when
    # it encounters an issue with ERROR severity.

    return any(
        issue.severity == "ERROR"
        for issue in issues
    )

# ==========================================================
# 15. INTEGER FORMAT VALIDATION
# ==========================================================

def parse_integer(value):

    """
    Convert a valid integer value into a Python integer.

    Parameters:
        value: Source value to convert.

    Returns:
        int: Valid integer value.
        None: Missing or invalid integer value.
    """

    # Reject missing values.

    if is_missing(value):
        return None

    # Python treats Boolean values as a subclass of int.
    # Reject them explicitly because True and False
    # should not be treated as numeric integers.

    if isinstance(value, bool):
        return None

    # Return values that are already integers.

    if isinstance(value, int):
        return value

    # Reject unsupported input data types.

    if not isinstance(value, str):
        return None

    # Remove surrounding whitespace.

    value = value.strip()

    # Check for an optional sign followed by digits.
    # This prevents decimal strings such as "3.5"
    # from being converted into integers.

    if re.fullmatch(r"[+-]?[0-9]+", value) is None:
        return None

    try:

        # Convert the validated string into an integer.

        return int(value)

    except ValueError:

        # Return None if integer conversion fails.

        return None

def validate_integer(record, field, minimum=None, maximum=None):

    """
    Validate an integer field and its optional range.

    Parameters:
        record (dict): Source resource record.
        field (str): Integer field to validate.
        minimum (int): Optional minimum allowed value.
        maximum (int): Optional maximum allowed value.

    Returns:
        list: Detected integer validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # Retrieve the source field value.

    value = record.get(field)

    # Missing required fields are validated separately.

    if is_missing(value):
        return issues

    # Attempt to convert the source value into an integer.

    parsed_value = parse_integer(value)

    # Reject values that are not valid integers.

    if parsed_value is None:

        issues.append(
            ValidationIssue(
                code="INVALID_INTEGER",
                field=field,
                message=f"{field} must contain a valid integer"
            )
        )

        # Range validation cannot continue without
        # a successfully parsed integer.

        return issues

    # Check the minimum boundary when one is configured.

    if minimum is not None and parsed_value < minimum:

        issues.append(
            ValidationIssue(
                code="INTEGER_BELOW_MINIMUM",
                field=field,
                message=f"{field} must be at least {minimum}"
            )
        )

    # Check the maximum boundary when one is configured.

    if maximum is not None and parsed_value > maximum:

        issues.append(
            ValidationIssue(
                code="INTEGER_ABOVE_MAXIMUM",
                field=field,
                message=f"{field} must not exceed {maximum}"
            )
        )

    return issues

# ==========================================================
# 16. BOOLEAN FORMAT VALIDATION
# ==========================================================

def parse_boolean(value):

    """
    Convert a supported Boolean representation into bool.

    Parameters:
        value: Source Boolean value.

    Returns:
        bool: True or False.
        None: Missing or unsupported Boolean value.
    """

    # Check for missing values.

    if is_missing(value):
        return None

    # Preserve values that are already Boolean.

    if isinstance(value, bool):
        return value

    # Reject unsupported input types.

    if not isinstance(value, str):
        return None

    # Standardize capitalization and surrounding whitespace.
    # This supports both JSON-style lowercase values and
    # Python Boolean strings written into staging CSVs.

    value = value.strip().lower()

    # Convert supported string representations explicitly.

    if value == "true":
        return True

    if value == "false":
        return False

    # Reject unsupported Boolean representations.

    return None


def validate_boolean(record, field):

    """
    Validate a populated Boolean field.

    Parameters:
        record (dict): Source resource record.
        field (str): Boolean field to validate.

    Returns:
        list: Detected Boolean validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # Retrieve the source Boolean value.

    value = record.get(field)

    # Allow missing optional Boolean fields.

    if is_missing(value):
        return issues

    # Attempt to convert the value into a Python Boolean.

    parsed_value = parse_boolean(value)

    # Use "is None" rather than "not parsed_value".
    # False is a valid Boolean and must not be rejected.

    if parsed_value is None:

        issues.append(
            ValidationIssue(
                code="INVALID_BOOLEAN",
                field=field,
                message=f"{field} must contain a valid Boolean"
            )
        )

    return issues

# ==========================================================
# 17. DECIMAL FORMAT VALIDATION
# ==========================================================

def parse_decimal(value):

    """
    Convert a supported numeric value into a Decimal object.

    Parameters:
        value: Source numeric value.

    Returns:
        Decimal: Valid finite decimal value.
        None: Missing or invalid numeric value.
    """

    # Reject missing values.

    if is_missing(value):
        return None

    # Reject Boolean values even though Python treats
    # them as numeric subclasses.

    if isinstance(value, bool):
        return None

    # Accept exact numeric input types only.
    # Staging numeric values are normally read as strings.
    # Float inputs are excluded to avoid carrying forward
    # binary floating-point rounding errors.

    if not isinstance(value, (str, int, Decimal)):
        return None

    # Convert the input into a cleaned string.

    value = str(value).strip()

    # Define supported decimal formats, including
    # optional signs and scientific notation.

    pattern = (
        r"[+-]?"
        r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)"
        r"(?:[eE][+-]?[0-9]+)?"
    )

    # Reject unsupported numeric representations.

    if re.fullmatch(pattern, value) is None:
        return None

    try:

        # Convert the string directly into Decimal.

        parsed_value = Decimal(value)

        # Reject non-finite numeric values.

        if not parsed_value.is_finite():
            return None

        return parsed_value

    except InvalidOperation:

        # Handle unsuccessful decimal conversion.

        return None

def validate_decimal(record, field):

    """
    Validate a populated decimal field.

    Parameters:
        record (dict): Source resource record.
        field (str): Decimal field to validate.

    Returns:
        list: Detected decimal validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # Retrieve the source numeric value.

    value = record.get(field)

    # Missing required fields are validated separately.

    if is_missing(value):
        return issues

    # Attempt to convert the value into a finite decimal.

    parsed_value = parse_decimal(value)

    # Reject invalid numeric values.
    # Zero is valid, so the comparison must use None.

    if parsed_value is None:

        issues.append(
            ValidationIssue(
                code="INVALID_DECIMAL",
                field=field,
                message=f"{field} must contain a finite decimal"
            )
        )

    return issues

# ==========================================================
# 18. MONETARY VALUE VALIDATION
# ==========================================================

def validate_money(
    record,
    amount_field,
    currency_field,
    financial_rules,
    zero_amount_severity=None
):

    """
    Validate a monetary amount and its currency.

    Parameters:
        record (dict):
            Source financial record.

        amount_field (str):
            Column containing the monetary amount.

        currency_field (str):
            Column containing the currency code.

        financial_rules (dict):
            Centralized financial validation configuration.

        zero_amount_severity (str or None):
            Optional severity for zero amounts.
            None means zero amounts are permitted.

    Returns:
        list:
            Detected monetary validation issues.
    """

    # Initialize the validation issue collection.

    issues = []

    # Retrieve the amount and currency.

    amount = record.get(amount_field)
    currency = record.get(currency_field)

    # Determine whether each monetary field is missing.

    amount_missing = is_missing(amount)
    currency_missing = is_missing(currency)

    # ------------------------------------------------------
    # Check amount-currency completeness
    # ------------------------------------------------------

    # An incomplete pair exists when one field is missing
    # while the other field contains a value.

    if amount_missing != currency_missing:

        issues.append(
            ValidationIssue(
                code="INCOMPLETE_MONEY_PAIR",
                field=amount_field,
                message=(
                    f"{amount_field} and {currency_field} "
                    "must be populated together"
                ),
                severity=financial_rules[
                    "incomplete_currency_pair_severity"
                ]
            )
        )

    # ------------------------------------------------------
    # Validate currency
    # ------------------------------------------------------

    if not currency_missing:

        issues.extend(
            validate_allowed_value(
                record,
                currency_field,
                financial_rules["allowed_currencies"]
            )
        )

    # ------------------------------------------------------
    # Validate monetary amount
    # ------------------------------------------------------

    # Both monetary fields are optional under this function.
    # Mandatory fields must be enforced separately.

    if amount_missing:
        return issues

    # Attempt to parse the amount into Decimal.

    parsed_amount = parse_decimal(amount)

    # Reject invalid monetary amounts.

    if parsed_amount is None:

        issues.append(
            ValidationIssue(
                code="INVALID_MONETARY_AMOUNT",
                field=amount_field,
                message="Monetary amount must be a finite decimal"
            )
        )

        return issues

    # ------------------------------------------------------
    # Validate negative amounts
    # ------------------------------------------------------

    # Negative monetary amounts may represent adjustments.
    # Apply the configured severity instead of
    # automatically rejecting them.

    if parsed_amount < 0:

        issues.append(
            ValidationIssue(
                code="NEGATIVE_AMOUNT",
                field=amount_field,
                message="Negative monetary amount requires investigation",
                severity=financial_rules[
                    "negative_amount_severity"
                ]
            )
        )

    # ------------------------------------------------------
    # Validate zero amounts
    # ------------------------------------------------------

    # Only flag zero amounts when a severity is provided.
    # Claim totals can generate a warning, while zero
    # EOB payments can be accepted without a warning.

    if parsed_amount == 0 and zero_amount_severity is not None:

        issues.append(
            ValidationIssue(
                code="ZERO_AMOUNT",
                field=amount_field,
                message="Zero monetary amount requires investigation",
                severity=zero_amount_severity
            )
        )

    # Return all detected monetary validation issues.

    return issues

# ==========================================================
# 19. COMMON RESOURCE VALIDATION
# ==========================================================

def validate_common_record(
    record,
    resource_type,
    config,
    duplicate_ids
):

    """
    Apply common validation rules to a FHIR staging record.

    Parameters:
        record (dict):
            Individual source resource record.

        resource_type (str):
            Expected FHIR resource type.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Duplicate resource identifiers previously
            identified within the current resource table.

    Returns:
        list:
            Combined validation issues detected by
            the common validation functions.
    """

    # Initialize the collection of validation issues.

    issues = []

    # ------------------------------------------------------
    # 1. Retrieve general and resource-specific rules
    # ------------------------------------------------------

    general_rules = config["general_rules"]

    resource_rules = config["resources"][resource_type]

    # Identify the configured resource ID column.

    id_field = general_rules["resource_id_field"]

    # ------------------------------------------------------
    # 2. Build the required field collection
    # ------------------------------------------------------

    # Start with resource-specific mandatory fields.

    required_fields = set(
        resource_rules["required_fields"]
    )

    # Include the configured resource identifier.

    required_fields.add(id_field)

    # Add the general source lineage fields.

    required_fields.update(
        general_rules["required_lineage_fields"]
    )

    # Include required reference fields.
    # This checks their presence, not whether their
    # referenced parent records actually exist.

    required_fields.update(
        resource_rules.get("references", {}).keys()
    )

    # Require resourceType when resource type
    # validation is enabled.

    if general_rules["validate_resource_type"]:
        required_fields.add("resourceType")

    # ------------------------------------------------------
    # 3. Validate required fields
    # ------------------------------------------------------

    # Sort the required fields so validation issues
    # are generated in a consistent order.

    issues.extend(
        validate_required_fields(
            record,
            sorted(required_fields)
        )
    )

    # ------------------------------------------------------
    # 4. Validate UUID format
    # ------------------------------------------------------

    # Execute UUID validation only when enabled
    # in the centralized configuration.

    if general_rules["require_uuid"]:

        issues.extend(
            validate_uuid(
                record,
                field=id_field
            )
        )

    # ------------------------------------------------------
    # 5. Validate resource ID uniqueness
    # ------------------------------------------------------

    # Check whether the current resource identifier
    # is included in the previously identified duplicate IDs.

    if general_rules["require_unique_id_within_resource"]:

        issues.extend(
            validate_unique_id(
                record,
                duplicate_ids,
                field=id_field
            )
        )

    # ------------------------------------------------------
    # 6. Validate the expected resource type
    # ------------------------------------------------------

    # Ensure that the resource belongs to the expected
    # staging table.

    if general_rules["validate_resource_type"]:

        issues.extend(
            validate_allowed_value(
                record,
                "resourceType",
                [resource_type]
            )
        )

    # ------------------------------------------------------
    # 7. Validate source entry index
    # ------------------------------------------------------

    # Source entry indexes must be nonnegative integers
    # to preserve valid positions within Bronze bundles.

    issues.extend(
        validate_integer(
            record,
            "_entry_index",
            minimum=general_rules["minimum_entry_index"]
        )
    )

    # ------------------------------------------------------
    # 8. Return combined validation issues
    # ------------------------------------------------------

    # All detected issues are returned to the transformation
    # script, which will determine record acceptance.

    return issues

