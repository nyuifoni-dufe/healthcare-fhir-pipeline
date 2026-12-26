"""
Script: transform_claims.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Transform FHIR Claim staging records into
    validated relational Silver financial datasets.

Responsibilities:
    1. Load Claim staging records.
    2. Validate Claim identifiers.
    3. Resolve Patient references.
    4. Validate Claim status and use.
    5. Validate creation timestamps and billing periods.
    6. Validate financial amounts and currencies.
    7. Preserve exact monetary precision.
    8. Preserve nested insurance and clinical information.
    9. Preserve source lineage.
    10. Generate Silver and Verify datasets.
    11. Reconcile source and target records.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import json                 # Parse and serialize JSON
import pandas as pd         # Read staging datasets

from pathlib import Path    # Manage filesystem paths
from uuid import UUID       # Normalize resource identifiers
from decimal import Decimal # Preserve monetary precision


# ==========================================================
# 2. IMPORT REUSABLE VALIDATION FUNCTIONS
# ==========================================================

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
    validate_money,
    parse_timestamp,
    parse_integer,
    parse_decimal,
    has_errors
)


# ==========================================================
# 3. IMPORT SHARED TRANSFORMATION FUNCTIONS
# ==========================================================

# Reuse JSON parsing, optional text cleaning
# and CSV writing functions.

from scripts.transform_patients import (
    parse_object_array,
    clean_optional_text,
    write_csv
)

# Reuse accepted Patient lookups, JSON preservation
# and status normalization functions.

from scripts.transform_encounters import (
    build_patient_lookup,
    preserve_json_array,
    normalize_status
)

# Reuse clinical coding array validation developed
# during Condition transformation.

from scripts.transform_conditions import (
    validate_clinical_coding
)


# ==========================================================
# 4. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Source Claim staging dataset.

STAGING_PATH = (
    PROJECT_ROOT / "data" / "staging" / "Claim.csv"
)

# Accepted Silver Claim records.

SILVER_PATH = (
    PROJECT_ROOT / "data" / "silver" / "claims.csv"
)

# Rejected Claim records.

VERIFY_PATH = (
    PROJECT_ROOT / "data" / "verify" / "claims_rejected.csv"
)

# Accepted-record warnings.

WARNINGS_PATH = (
    PROJECT_ROOT / "data" / "verify" / "claims_warnings.csv"
)


# ==========================================================
# 5. DEFINE THE CLAIM TARGET SCHEMA
# ==========================================================

# Each Silver row represents one FHIR Claim resource.

TARGET_COLUMNS = [
    "claim_id",
    "patient_id",
    "status",
    "claim_type",
    "claim_use",
    "created_datetime",
    "billing_start",
    "billing_end",
    "provider_reference",
    "facility_reference",
    "prescription_reference",
    "priority",
    "insurance",
    "diagnoses",
    "procedures",
    "claim_items",
    "supporting_info",
    "total_amount",
    "currency",
    "source_file",
    "source_entry_index",
    "source_full_url"
]


# ==========================================================
# 6. LOAD CLAIM STAGING RECORDS
# ==========================================================

def load_claim_records(config):

    """
    Load Claim staging records into dictionaries.

    Parameters:
        config (dict):
            Centralized validation configuration.

    Returns:
        list:
            Collection of Claim staging records.
    """

    # Verify the source file exists.

    if not STAGING_PATH.exists():

        raise FileNotFoundError(
            f"Claim staging file not found: {STAGING_PATH}"
        )

    # Read source values as strings to preserve monetary
    # precision, identifiers and nested JSON structures.

    df = pd.read_csv(
        STAGING_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 1. Retrieve configured validation rules
    # ------------------------------------------------------

    claim_rules = config["resources"]["Claim"]

    general_rules = config["general_rules"]

    # ------------------------------------------------------
    # 2. Identify required source columns
    # ------------------------------------------------------

    required_columns = set(
        claim_rules["required_fields"]
    )

    required_columns.update(
        general_rules["required_lineage_fields"]
    )

    required_columns.update(
        claim_rules["references"].keys()
    )

    required_columns.add("resourceType")

    # ------------------------------------------------------
    # 3. Verify additional mapped source columns
    # ------------------------------------------------------

    # Optional values may be missing, but their staging
    # columns must exist under the current mapped schema.

    required_columns.update([
        "billablePeriod.start",
        "billablePeriod.end",
        "provider.reference",
        "facility.reference",
        "prescription.reference",
        "priority.coding",
        "insurance",
        "diagnosis",
        "procedure",
        "item",
        "supportingInfo",
        "total.value",
        "total.currency"
    ])

    missing_columns = (
        required_columns - set(df.columns)
    )

    if missing_columns:

        raise ValueError(
            "Missing Claim staging columns: "
            f"{sorted(missing_columns)}"
        )

    # ------------------------------------------------------
    # 4. Return individual staging records
    # ------------------------------------------------------

    return df.to_dict(orient="records")

# ==========================================================
# 7. FINANCIAL RESOURCE PATIENT REFERENCE RESOLUTION
# ==========================================================

def resolve_financial_patient_reference(
    record,
    patient_lookup
):

    """
    Resolve Patient references for financial FHIR resources.

    Parameters:
        record (dict):
            Source Claim or ExplanationOfBenefit record.

        patient_lookup (dict):
            Accepted Silver Patient reference lookup.

    Returns:
        tuple:
            Resolved Patient identifier and validation issues.
    """

    issues = []

    # ------------------------------------------------------
    # 1. Retrieve original source reference information
    # ------------------------------------------------------

    source_file = record.get("_source_file")

    patient_reference = record.get("patient.reference")

    # Missing required fields are reported by the
    # common resource validator.

    if (
        is_missing(source_file)
        or is_missing(patient_reference)
    ):

        return None, issues

    # ------------------------------------------------------
    # 2. Construct the Patient lookup key
    # ------------------------------------------------------

    # Preserve source bundle context during
    # reference resolution.

    lookup_key = (
        source_file,
        patient_reference
    )

    # ------------------------------------------------------
    # 3. Resolve the accepted Patient identifier
    # ------------------------------------------------------

    patient_id = patient_lookup.get(lookup_key)

    # ------------------------------------------------------
    # 4. Handle unresolved references
    # ------------------------------------------------------

    if patient_id is None:

        issues.append(
            ValidationIssue(
                code="UNRESOLVED_PATIENT_REFERENCE",
                field="patient.reference",
                message=(
                    "Patient reference does not resolve "
                    "to an accepted Silver Patient"
                )
            )
        )

    # ------------------------------------------------------
    # 5. Return reference resolution results
    # ------------------------------------------------------

    return patient_id, issues

# ==========================================================
# 8. FINANCIAL STATUS AND USE VALIDATION
# ==========================================================

def validate_financial_status_and_use(
    record,
    resource_rules
):

    """
    Validate financial resource status and use.

    Returns:
        tuple:
            Normalized status,
            claim use,
            validation issues.
    """

    issues = []

    # ------------------------------------------------------
    # 1. Normalize the resource status
    # ------------------------------------------------------

    status = normalize_status(
        record.get("status")
    )

    status_record = {
        "status": status
    }

    # ------------------------------------------------------
    # 2. Validate allowed statuses
    # ------------------------------------------------------

    issues.extend(
        validate_allowed_value(
            status_record,
            "status",
            resource_rules["allowed_status"]
        )
    )

    # ------------------------------------------------------
    # 3. Detect excluded statuses
    # ------------------------------------------------------

    issues.extend(
        validate_flagged_value(
            status_record,
            "status",
            resource_rules["excluded_status"],
            severity="ERROR"
        )
    )

    # ------------------------------------------------------
    # 4. Validate Claim use
    # ------------------------------------------------------

    issues.extend(
        validate_allowed_value(
            record,
            "use",
            resource_rules["allowed_use"]
        )
    )

    claim_use = clean_optional_text(
        record.get("use"),
        "use",
        issues
    )

    return status, claim_use, issues

# ==========================================================
# 9. FINANCIAL DATE AND BILLING PERIOD VALIDATION
# ==========================================================

def validate_financial_dates(
    record,
    resource_rules
):

    """
    Validate resource creation timestamps and
    billing period chronology.

    Returns:
        list:
            Detected timestamp validation issues.
    """

    issues = []

    # Retrieve configured billing period fields.

    start_field = resource_rules["start_field"]

    end_field = resource_rules["end_field"]

    # ------------------------------------------------------
    # 1. Validate the creation timestamp
    # ------------------------------------------------------

    issues.extend(
        validate_timestamp(
            record,
            "created"
        )
    )

    # ------------------------------------------------------
    # 2. Validate the billing start timestamp
    # ------------------------------------------------------

    issues.extend(
        validate_timestamp(
            record,
            start_field
        )
    )

    # ------------------------------------------------------
    # 3. Validate the billing end timestamp
    # ------------------------------------------------------

    issues.extend(
        validate_timestamp(
            record,
            end_field
        )
    )

    # ------------------------------------------------------
    # 4. Validate billing period chronology
    # ------------------------------------------------------

    # The billing end must not precede its start.

    issues.extend(
        validate_period(
            record,
            start_field,
            end_field
        )
    )

    return issues

# ==========================================================
# 10. FINANCIAL AMOUNT AND CURRENCY VALIDATION
# ==========================================================

def validate_financial_amount(
    record,
    resource_rules,
    financial_rules
):

    """
    Validate financial amounts using the reusable
    monetary validation framework developed on Day 8.

    Returns:
        tuple:
            Exact Decimal amount,
            currency,
            validation issues.
    """

    # ------------------------------------------------------
    # 1. Retrieve configured monetary source fields
    # ------------------------------------------------------

    amount_field = resource_rules["amount_field"]

    currency_field = resource_rules["currency_field"]

    # Claim zero amounts generate warnings.
    #
    # ExplanationOfBenefit zero payments are permitted
    # under the current configuration.

    zero_severity = resource_rules.get(
        "zero_amount_severity"
    )

    # ------------------------------------------------------
    # 2. Apply reusable monetary validation
    # ------------------------------------------------------

    issues = validate_money(
        record,
        amount_field,
        currency_field,
        financial_rules,
        zero_amount_severity=zero_severity
    )

    # ------------------------------------------------------
    # 3. Convert the monetary amount into Decimal
    # ------------------------------------------------------

    # Never use float for financial values.
    # Missing amounts remain None rather than zero.

    amount = parse_decimal(
        record.get(amount_field)
    )

    # ------------------------------------------------------
    # 4. Preserve the currency code
    # ------------------------------------------------------

    currency = clean_optional_text(
        record.get(currency_field),
        currency_field,
        issues
    )

    # ------------------------------------------------------
    # 5. Return monetary transformation results
    # ------------------------------------------------------

    return amount, currency, issues

# ==========================================================
# 11. INDIVIDUAL CLAIM TRANSFORMATION
# ==========================================================

def transform_claim(
    record,
    config,
    duplicate_ids,
    patient_lookup
):

    """
    Validate and transform an individual FHIR Claim into
    a relational Silver financial record.

    Parameters:
        record (dict):
            Source Claim staging record.

        config (dict):
            Centralized validation configuration.

        duplicate_ids (set):
            Known duplicate Claim identifiers.

        patient_lookup (dict):
            Accepted Silver Patient reference lookup.

    Returns:
        tuple:
            Transformed Claim record and validation issues.

        Invalid records return None and validation issues.
    """

    # ------------------------------------------------------
    # 1. Retrieve financial and Claim-specific validation rules
    # ------------------------------------------------------

    claim_rules = config["resources"]["Claim"]

    financial_rules = config["financial_rules"]

    # ------------------------------------------------------
    # 2. Apply common FHIR resource validation
    # ------------------------------------------------------

    # Validate required fields, UUIDs, duplicate identifiers,
    # resource classification and source lineage.

    issues = validate_common_record(
        record,
        "Claim",
        config,
        duplicate_ids
    )

    # ------------------------------------------------------
    # 3. Resolve the Patient reference
    # ------------------------------------------------------

    # Financial resources reference Patients through
    # patient.reference rather than subject.reference.

    patient_id, reference_issues = (
        resolve_financial_patient_reference(
            record,
            patient_lookup
        )
    )

    issues.extend(reference_issues)

    # ------------------------------------------------------
    # 4. Validate Claim status and use
    # ------------------------------------------------------

    status, claim_use, status_issues = (
        validate_financial_status_and_use(
            record,
            claim_rules
        )
    )

    issues.extend(status_issues)

    # ------------------------------------------------------
    # 5. Validate creation dates and billing periods
    # ------------------------------------------------------

    issues.extend(
        validate_financial_dates(
            record,
            claim_rules
        )
    )

    # ------------------------------------------------------
    # 6. Validate Claim monetary amount and currency
    # ------------------------------------------------------

    # The amount is converted using Decimal rather than
    # float to preserve exact monetary precision.

    total_amount, currency, money_issues = (
        validate_financial_amount(
            record,
            claim_rules,
            financial_rules
        )
    )

    issues.extend(money_issues)

    # ------------------------------------------------------
    # 7. Validate and preserve Claim type coding
    # ------------------------------------------------------

    # Reuse the coding array validator to ensure
    # that Claim type contains a populated code.

    claim_type, type_issues = validate_clinical_coding(
        record,
        "type.coding"
    )

    issues.extend(type_issues)

    # ------------------------------------------------------
    # 8. Extract Provider reference
    # ------------------------------------------------------

    # Provider references are preserved as text because
    # Provider resources are outside the current core model.

    provider_reference = clean_optional_text(
        record.get("provider.reference"),
        "provider.reference",
        issues
    )

    # ------------------------------------------------------
    # 9. Extract Facility reference
    # ------------------------------------------------------

    facility_reference = clean_optional_text(
        record.get("facility.reference"),
        "facility.reference",
        issues
    )

    # ------------------------------------------------------
    # 10. Extract Prescription reference
    # ------------------------------------------------------

    # Prescription references distinguish the observed
    # prescription and non-prescription Claim populations.

    prescription_reference = clean_optional_text(
        record.get("prescription.reference"),
        "prescription.reference",
        issues
    )

    # ------------------------------------------------------
    # 11. Validate and preserve Claim priority
    # ------------------------------------------------------

    priority, priority_issues = preserve_json_array(
        record,
        "priority.coding"
    )

    issues.extend(priority_issues)

    # ------------------------------------------------------
    # 12. Validate and preserve insurance information
    # ------------------------------------------------------

    insurance, insurance_issues = preserve_json_array(
        record,
        "insurance"
    )

    issues.extend(insurance_issues)

    # ------------------------------------------------------
    # 13. Validate and preserve Claim diagnoses
    # ------------------------------------------------------

    diagnoses, diagnosis_issues = preserve_json_array(
        record,
        "diagnosis"
    )

    issues.extend(diagnosis_issues)

    # ------------------------------------------------------
    # 14. Validate and preserve Claim procedures
    # ------------------------------------------------------

    procedures, procedure_issues = preserve_json_array(
        record,
        "procedure"
    )

    issues.extend(procedure_issues)

    # ------------------------------------------------------
    # 15. Validate and preserve Claim items
    # ------------------------------------------------------

    # Claim items contain nested details about billed
    # healthcare services and financial information.
    #
    # Preserve the original JSON to avoid discarding
    # nested information or changing monetary precision.

    claim_items, item_issues = preserve_json_array(
        record,
        "item"
    )

    issues.extend(item_issues)

    # ------------------------------------------------------
    # 16. Validate and preserve supporting information
    # ------------------------------------------------------

    supporting_info, supporting_issues = (
        preserve_json_array(
            record,
            "supportingInfo"
        )
    )

    issues.extend(supporting_issues)

    # ------------------------------------------------------
    # 17. Determine final Claim acceptance
    # ------------------------------------------------------

    # Reject Claims containing validation errors.
    #
    # Warning-only Claims remain eligible for Silver.
    # Negative or zero amounts are preserved for review.

    if has_errors(issues):

        return None, issues

    # ------------------------------------------------------
    # 18. Normalize the Claim identifier
    # ------------------------------------------------------

    claim_id = str(
        UUID(record["id"].strip())
    )

    # ------------------------------------------------------
    # 19. Convert financial timestamps
    # ------------------------------------------------------

    created_datetime = parse_timestamp(
        record.get("created")
    )

    billing_start = parse_timestamp(
        record.get(claim_rules["start_field"])
    )

    billing_end = parse_timestamp(
        record.get(claim_rules["end_field"])
    )

    # ------------------------------------------------------
    # 20. Construct the Silver Claim record
    # ------------------------------------------------------

    transformed_record = {

        # Primary key and Patient foreign key.

        "claim_id": claim_id,

        "patient_id": patient_id,

        # Claim classification.

        "status": status,

        "claim_type": claim_type,

        "claim_use": claim_use,

        # Financial timestamps.

        "created_datetime": (
            created_datetime.isoformat()
            if created_datetime is not None
            else None
        ),

        "billing_start": (
            billing_start.isoformat()
            if billing_start is not None
            else None
        ),

        "billing_end": (
            billing_end.isoformat()
            if billing_end is not None
            else None
        ),

        # External resource references.

        "provider_reference": provider_reference,

        "facility_reference": facility_reference,

        "prescription_reference": prescription_reference,

        # Nested Claim information.

        "priority": priority,

        "insurance": insurance,

        "diagnoses": diagnoses,

        "procedures": procedures,

        "claim_items": claim_items,

        "supporting_info": supporting_info,

        # Exact monetary amount and currency.

        "total_amount": total_amount,

        "currency": currency,

        # Original source lineage.

        "source_file": record["_source_file"],

        "source_entry_index": parse_integer(
            record["_entry_index"]
        ),

        "source_full_url": record["_full_url"]

    }

    # ------------------------------------------------------
    # 21. Return the completed transformation
    # ------------------------------------------------------

    return transformed_record, issues

# ==========================================================
# 12. REUSABLE FINANCIAL TRANSFORMATION PIPELINE
# ==========================================================

def run_financial_pipeline(
    resource_type,
    load_records,
    transform_record,
    target_columns,
    primary_key,
    amount_column,
    currency_column,
    silver_path,
    verify_path,
    warnings_path,
    claim_lookup_builder=None
):

    """
    Execute a reusable financial transformation pipeline
    for Claim and ExplanationOfBenefit resources.

    Parameters:
        resource_type (str):
            Name of the FHIR financial resource.

        load_records (function):
            Resource-specific staging loader.

        transform_record (function):
            Resource-specific transformation function.

        target_columns (list):
            Expected Silver target schema.

        primary_key (str):
            Resource-specific primary key column.

        amount_column (str):
            Target monetary amount column.

        currency_column (str):
            Target currency column.

        silver_path (Path):
            Accepted Silver output location.

        verify_path (Path):
            Rejected record output location.

        warnings_path (Path):
            Accepted-record warning output location.

        claim_lookup_builder (function or None):
            Optional function for building accepted Claim
            relationships during ExplanationOfBenefit processing.
    """

    # ------------------------------------------------------
    # 1. Load configuration and staging records
    # ------------------------------------------------------

    print(f"--- {resource_type} Transformation Pipeline ---")

    config = load_validation_config()

    records = load_records(config)

    print("Source records:", len(records))

    # Prevent an unexpectedly empty staging dataset
    # from overwriting existing Silver outputs.

    if not records:

        raise ValueError(
            f"{resource_type} staging dataset is empty"
        )

    resource_rules = config["resources"][resource_type]

    # ------------------------------------------------------
    # 2. Build accepted Patient reference lookup
    # ------------------------------------------------------

    patient_lookup = build_patient_lookup()

    print(
        "Accepted Patient lookup keys:",
        len(patient_lookup)
    )

    # ------------------------------------------------------
    # 3. Build optional accepted Claim lookup
    # ------------------------------------------------------

    # Claim transformation requires only accepted Patients.
    #
    # ExplanationOfBenefit transformation requires both
    # accepted Patients and accepted Claims.

    claim_lookup = None

    if claim_lookup_builder is not None:

        claim_lookup = claim_lookup_builder(
            patient_lookup
        )

        print(
            "Accepted Claim lookup keys:",
            len(claim_lookup)
        )

    # ------------------------------------------------------
    # 4. Identify duplicate financial resource identifiers
    # ------------------------------------------------------

    duplicate_ids = find_duplicate_ids(records)

    print(
        "Distinct duplicate IDs:",
        len(duplicate_ids)
    )

    # ------------------------------------------------------
    # 5. Initialize output record collections
    # ------------------------------------------------------

    accepted_records = []

    rejected_records = []

    warning_records = []

    total_errors = 0

    total_warnings = 0

    # Maintain monetary totals separately by currency.

    expected_financial_totals = {}

    actual_financial_totals = {}

    # Retrieve the original financial source fields.

    source_amount_field = resource_rules["amount_field"]

    source_currency_field = resource_rules["currency_field"]

    # ------------------------------------------------------
    # 6. Process every financial resource
    # ------------------------------------------------------

    for record in records:

        # Execute the appropriate transformation function.
        #
        # ExplanationOfBenefit receives the additional
        # accepted Claim lookup.

        if claim_lookup is None:

            transformed, issues = transform_record(
                record,
                config,
                duplicate_ids,
                patient_lookup
            )

        else:

            transformed, issues = transform_record(
                record,
                config,
                duplicate_ids,
                patient_lookup,
                claim_lookup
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
        # 7. Preserve rejected financial records
        # --------------------------------------------------

        if transformed is None:

            # Retain the entire original staging record
            # for investigation and reprocessing.

            rejected_record = record.copy()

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
        # 8. Verify monetary transformation accuracy
        # --------------------------------------------------

        # Compare the original source amount with the
        # transformed amount for every accepted resource.

        source_amount = parse_decimal(
            record.get(source_amount_field)
        )

        source_currency = record.get(
            source_currency_field
        )

        if is_missing(source_currency):

            source_currency = None

        else:

            source_currency = source_currency.strip()

        transformed_amount = transformed[amount_column]

        transformed_currency = transformed[currency_column]

        # Verify that monetary values were not changed.

        if source_amount != transformed_amount:

            raise ValueError(
                f"{resource_type} monetary amount mismatch"
            )

        # Verify that currency information was preserved.

        if source_currency != transformed_currency:

            raise ValueError(
                f"{resource_type} currency mismatch"
            )

        # --------------------------------------------------
        # 9. Aggregate accepted monetary amounts
        # --------------------------------------------------

        # Missing monetary amounts are not treated as zero.

        if source_amount is not None:

            if not isinstance(transformed_amount, Decimal):

                raise ValueError(
                    "Transformed financial amount "
                    "must contain a Decimal value"
                )

            expected_financial_totals[source_currency] = (
                expected_financial_totals.get(
                    source_currency,
                    Decimal("0")
                )
                + source_amount
            )

            actual_financial_totals[transformed_currency] = (
                actual_financial_totals.get(
                    transformed_currency,
                    Decimal("0")
                )
                + transformed_amount
            )

        # --------------------------------------------------
        # 10. Collect accepted financial records
        # --------------------------------------------------

        accepted_records.append(transformed)

        # --------------------------------------------------
        # 11. Preserve accepted-record warnings
        # --------------------------------------------------

        warnings = [
            issue.to_dict()
            for issue in issues
            if issue.severity == "WARNING"
        ]

        if warnings:

            warning_record = {

                primary_key: transformed[primary_key],

                "patient_id": transformed["patient_id"]

            }

            # ExplanationOfBenefit warnings must also
            # preserve the associated Claim identifier.

            if primary_key == "eob_id":

                warning_record["claim_id"] = (
                    transformed["claim_id"]
                )

            # Preserve source lineage.

            warning_record.update({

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

            warning_records.append(warning_record)

    # ------------------------------------------------------
    # 12. Perform source-to-target record reconciliation
    # ------------------------------------------------------

    total_processed = (
        len(accepted_records)
        + len(rejected_records)
    )

    if len(records) != total_processed:

        raise ValueError(
            f"{resource_type} record reconciliation failed"
        )

    # ------------------------------------------------------
    # 13. Perform financial reconciliation
    # ------------------------------------------------------

    # Compare financial totals separately by currency.
    #
    # Different currencies must never be combined without
    # a documented currency conversion process.

    if expected_financial_totals != actual_financial_totals:

        raise ValueError(
            f"{resource_type} financial reconciliation failed"
        )

    # ------------------------------------------------------
    # 14. Verify target schema compatibility
    # ------------------------------------------------------

    if any(
        list(row.keys()) != target_columns
        for row in accepted_records
    ):

        raise ValueError(
            f"{resource_type} target schema mismatch"
        )

    # ------------------------------------------------------
    # 15. Verify primary key uniqueness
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
    # 16. Verify accepted Patient foreign keys
    # ------------------------------------------------------

    accepted_patient_ids = set(
        patient_lookup.values()
    )

    orphaned_patients = sum(

        row["patient_id"] not in accepted_patient_ids

        for row in accepted_records

    )

    if orphaned_patients:

        raise ValueError(
            f"{resource_type} contains orphaned Patients"
        )

    # ------------------------------------------------------
    # 17. Verify optional Claim foreign keys
    # ------------------------------------------------------

    orphaned_claims = 0

    relationship_mismatches = 0

    if claim_lookup is not None:

        # Map accepted Claim identifiers to their
        # associated Patient identifiers.

        claim_patients = {

            claim_id: patient_id

            for claim_id, patient_id
            in claim_lookup.values()

        }

        for row in accepted_records:

            claim_id = row["claim_id"]

            if claim_id not in claim_patients:

                orphaned_claims += 1

            elif claim_patients[claim_id] != row["patient_id"]:

                relationship_mismatches += 1

        # Prevent invalid financial relationships
        # from entering Silver.

        if orphaned_claims or relationship_mismatches:

            raise ValueError(
                "Claim referential integrity failed"
            )

    # ------------------------------------------------------
    # 18. Define rejected and warning record schemas
    # ------------------------------------------------------

    rejected_columns = list(
        records[0].keys()
    )

    rejected_columns.append("validation_issues")

    warning_columns = [
        primary_key,
        "patient_id"
    ]

    if primary_key == "eob_id":

        warning_columns.append("claim_id")

    warning_columns.extend([
        "source_file",
        "source_entry_index",
        "source_full_url",
        "validation_issues"
    ])

    # ------------------------------------------------------
    # 19. Generate accepted Silver dataset
    # ------------------------------------------------------

    write_csv(
        silver_path,
        accepted_records,
        target_columns
    )

    # ------------------------------------------------------
    # 20. Generate rejected record dataset
    # ------------------------------------------------------

    write_csv(
        verify_path,
        rejected_records,
        rejected_columns
    )

    # ------------------------------------------------------
    # 21. Generate accepted warning dataset
    # ------------------------------------------------------

    write_csv(
        warnings_path,
        warning_records,
        warning_columns
    )

    # ------------------------------------------------------
    # 22. Calculate acceptance rate
    # ------------------------------------------------------

    acceptance_rate = (
        len(accepted_records) / len(records)
    ) * 100

    # ------------------------------------------------------
    # 23. Display transformation summary
    # ------------------------------------------------------

    print(
        f"\n--- {resource_type} Transformation Summary ---"
    )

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
    # 24. Display financial reconciliation results
    # ------------------------------------------------------

    print("\n--- Financial Reconciliation Summary ---")

    for currency, amount in actual_financial_totals.items():

        print(f"{currency} source accepted total:",
              expected_financial_totals[currency])

        print(f"{currency} Silver total:", amount)

    print("Financial reconciliation: PASSED")

    # ------------------------------------------------------
    # 25. Display referential integrity results
    # ------------------------------------------------------

    print("\n--- Resource Reconciliation Summary ---")

    print("Unique resource IDs:", len(resource_ids))

    print("Orphaned Patient references:", orphaned_patients)

    if claim_lookup is not None:

        print("Orphaned Claim references:", orphaned_claims)

        print(
            "Patient-Claim relationship mismatches:",
            relationship_mismatches
        )

    print("Record reconciliation: PASSED")

    print("Target schema verification: PASSED")

    print("Referential integrity: PASSED")

    # ------------------------------------------------------
    # 26. Display generated output files
    # ------------------------------------------------------

    print("\nSilver output:", silver_path)

    print("Rejected output:", verify_path)

    print("Warning output:", warnings_path)

# ==========================================================
# 13. MAIN CLAIM TRANSFORMATION PIPELINE
# ==========================================================

def main():

    """
    Execute Claim transformation using the reusable
    financial resource pipeline.
    """

    run_financial_pipeline(
        resource_type="Claim",
        load_records=load_claim_records,
        transform_record=transform_claim,
        target_columns=TARGET_COLUMNS,
        primary_key="claim_id",
        amount_column="total_amount",
        currency_column="currency",
        silver_path=SILVER_PATH,
        verify_path=VERIFY_PATH,
        warnings_path=WARNINGS_PATH
    )


# ==========================================================
# 14. SCRIPT ENTRY POINT
# ==========================================================

# Execute Claim transformation only when this module
# is run directly as the main program.
#
# Importing reusable functions into the EOB transformation
# will not automatically execute the Claim pipeline.

if __name__ == "__main__":

    main()