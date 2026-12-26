"""
Script: transform_explanation_of_benefits.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Transform FHIR ExplanationOfBenefit staging records
    into validated relational Silver financial datasets.

Responsibilities:
    1. Load EOB staging records.
    2. Validate EOB identifiers.
    3. Resolve accepted Patient and Claim references.
    4. Verify Patient-Claim relationship consistency.
    5. Validate status, use and adjudication outcome.
    6. Validate creation dates and billing periods.
    7. Validate payment amounts and currencies.
    8. Preserve exact monetary precision.
    9. Preserve nested benefit and adjudication information.
    10. Preserve source lineage.
    11. Generate Silver and Verify datasets.
    12. Reconcile financial amounts and record counts.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import pandas as pd         # Read staging and Silver datasets

from pathlib import Path    # Manage filesystem paths
from uuid import UUID       # Normalize resource identifiers


# ==========================================================
# 2. IMPORT REUSABLE VALIDATION FUNCTIONS
# ==========================================================

from scripts.validation_rules import (
    ValidationIssue,
    load_validation_config,
    is_missing,
    is_valid_uuid,
    find_duplicate_ids,
    validate_common_record,
    validate_allowed_value,
    validate_flagged_value,
    parse_timestamp,
    parse_integer,
    has_errors
)


# ==========================================================
# 3. IMPORT SHARED TRANSFORMATION FUNCTIONS
# ==========================================================

from scripts.transform_patients import (
    clean_optional_text
)

from scripts.transform_encounters import (
    build_patient_lookup,
    preserve_json_array
)

from scripts.transform_conditions import (
    validate_clinical_coding
)

# Reuse the financial validation and execution functions
# developed during Claim transformation.

from scripts.transform_claims import (
    resolve_financial_patient_reference,
    validate_financial_status_and_use,
    validate_financial_dates,
    validate_financial_amount,
    run_financial_pipeline
)


# ==========================================================
# 4. PROJECT DIRECTORY CONFIGURATION
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Original EOB staging dataset.

STAGING_PATH = (
    PROJECT_ROOT
    / "data"
    / "staging"
    / "ExplanationOfBenefit.csv"
)

# Accepted Silver Claim dataset.

CLAIM_PATH = (
    PROJECT_ROOT / "data" / "silver" / "claims.csv"
)

# Accepted Silver EOB dataset.

SILVER_PATH = (
    PROJECT_ROOT
    / "data"
    / "silver"
    / "explanation_of_benefits.csv"
)

# Rejected EOB records.

VERIFY_PATH = (
    PROJECT_ROOT
    / "data"
    / "verify"
    / "explanation_of_benefits_rejected.csv"
)

# Accepted-record warning report.

WARNINGS_PATH = (
    PROJECT_ROOT
    / "data"
    / "verify"
    / "explanation_of_benefits_warnings.csv"
)


# ==========================================================
# 5. DEFINE THE EOB TARGET SCHEMA
# ==========================================================

# Each Silver record represents one individual
# FHIR ExplanationOfBenefit resource.

TARGET_COLUMNS = [
    "eob_id",
    "patient_id",
    "claim_id",
    "status",
    "claim_type",
    "claim_use",
    "outcome",
    "created_datetime",
    "billing_start",
    "billing_end",
    "provider_reference",
    "facility_reference",
    "insurer_name",
    "insurance",
    "diagnoses",
    "care_team",
    "claim_items",
    "contained_resources",
    "benefit_totals",
    "payment_amount",
    "payment_currency",
    "source_file",
    "source_entry_index",
    "source_full_url"
]


# ==========================================================
# 6. LOAD EOB STAGING RECORDS
# ==========================================================

def load_eob_records(config):

    """
    Load ExplanationOfBenefit staging records
    into individual dictionaries.
    """

    # Verify that the staging dataset exists.

    if not STAGING_PATH.exists():

        raise FileNotFoundError(
            f"EOB staging file not found: {STAGING_PATH}"
        )

    # Read values as strings to preserve monetary
    # precision, identifiers and nested JSON structures.

    df = pd.read_csv(
        STAGING_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # Retrieve centralized EOB validation rules.

    eob_rules = config["resources"]["ExplanationOfBenefit"]

    general_rules = config["general_rules"]

    # Identify required source columns.

    required_columns = set(
        eob_rules["required_fields"]
    )

    required_columns.update(
        general_rules["required_lineage_fields"]
    )

    required_columns.update(
        eob_rules["references"].keys()
    )

    required_columns.add("resourceType")

    # Include additional mapped source columns.
    #
    # Individual optional values may be missing,
    # but their columns must exist in the source schema.

    required_columns.update([
        "billablePeriod.start",
        "billablePeriod.end",
        "provider.reference",
        "facility.reference",
        "insurer.display",
        "insurance",
        "diagnosis",
        "careTeam",
        "item",
        "contained",
        "total",
        "payment.amount.value",
        "payment.amount.currency"
    ])

    missing_columns = (
        required_columns - set(df.columns)
    )

    if missing_columns:

        raise ValueError(
            "Missing EOB staging columns: "
            f"{sorted(missing_columns)}"
        )

    return df.to_dict(orient="records")


# ==========================================================
# 7. BUILD ACCEPTED CLAIM REFERENCE LOOKUP
# ==========================================================

def build_claim_lookup(patient_lookup):

    """
    Build a lookup containing accepted Silver Claims
    and their associated Patient identifiers.

    Lookup structure:
        (source_file, source_full_url):
            (claim_id, patient_id)
    """

    # ------------------------------------------------------
    # 1. Verify the accepted Claim dataset exists
    # ------------------------------------------------------

    if not CLAIM_PATH.exists():

        raise FileNotFoundError(
            f"Silver Claim dataset not found: {CLAIM_PATH}"
        )

    # Load the accepted Claim dataset.

    df = pd.read_csv(
        CLAIM_PATH,
        dtype="string",
        keep_default_na=False,
        encoding="utf-8-sig"
    )

    # ------------------------------------------------------
    # 2. Verify the required Claim lookup columns
    # ------------------------------------------------------

    required_columns = {
        "claim_id",
        "patient_id",
        "source_file",
        "source_full_url"
    }

    missing_columns = (
        required_columns - set(df.columns)
    )

    if missing_columns:

        raise ValueError(
            "Missing Silver Claim columns: "
            f"{sorted(missing_columns)}"
        )

    if df.empty:

        raise ValueError("Silver Claim dataset is empty")

    # ------------------------------------------------------
    # 3. Initialize reference lookup collections
    # ------------------------------------------------------

    accepted_patient_ids = set(
        patient_lookup.values()
    )

    claim_lookup = {}

    claim_ids = set()

    # ------------------------------------------------------
    # 4. Build the accepted Claim relationship lookup
    # ------------------------------------------------------

    for record in df.to_dict(orient="records"):

        claim_id = record["claim_id"]

        patient_id = record["patient_id"]

        source_file = record["source_file"]

        source_full_url = record["source_full_url"]

        # Verify the accepted Claim identifier.

        if not is_valid_uuid(claim_id):

            raise ValueError(
                "Invalid identifier in Silver Claim dataset"
            )

        claim_id = str(UUID(claim_id))

        # Detect duplicate Claim identifiers.

        if claim_id in claim_ids:

            raise ValueError(
                "Duplicate identifier in Silver Claim dataset"
            )

        claim_ids.add(claim_id)

        # Verify that each Claim references an accepted Patient.

        if patient_id not in accepted_patient_ids:

            raise ValueError(
                "Silver Claim references an unknown Patient"
            )

        # Verify required source lineage.

        if (
            is_missing(source_file)
            or is_missing(source_full_url)
        ):

            raise ValueError(
                "Silver Claim has incomplete source lineage"
            )

        # Construct the bundle-specific Claim reference key.

        lookup_key = (
            source_file,
            source_full_url
        )

        if lookup_key in claim_lookup:

            raise ValueError(
                "Duplicate Silver Claim reference key"
            )

        # Preserve both Claim and Patient identifiers
        # for subsequent relationship consistency validation.

        claim_lookup[lookup_key] = (
            claim_id,
            patient_id
        )

    return claim_lookup


# ==========================================================
# 8. EOB PATIENT AND CLAIM REFERENCE RESOLUTION
# ==========================================================

def resolve_eob_references(
    record,
    patient_lookup,
    claim_lookup
):

    """
    Resolve EOB Patient and Claim references and verify
    that both resources belong to the same Patient.

    Returns:
        tuple:
            Patient identifier,
            Claim identifier,
            validation issues.
    """

    # Resolve the Patient using the shared financial resolver.

    patient_id, issues = (
        resolve_financial_patient_reference(
            record,
            patient_lookup
        )
    )

    claim_id = None

    # Retrieve the original Claim reference information.

    source_file = record.get("_source_file")

    claim_reference = record.get("claim.reference")

    # Missing required fields will be reported
    # by the common validator.

    if (
        is_missing(source_file)
        or is_missing(claim_reference)
    ):

        return patient_id, claim_id, issues

    # Construct the bundle-specific Claim reference.

    lookup_key = (
        source_file,
        claim_reference
    )

    claim_details = claim_lookup.get(lookup_key)

    # Reject unresolved Claim references.

    if claim_details is None:

        issues.append(
            ValidationIssue(
                code="UNRESOLVED_CLAIM_REFERENCE",
                field="claim.reference",
                message=(
                    "Claim reference does not resolve "
                    "to an accepted Silver Claim"
                )
            )
        )

        return patient_id, claim_id, issues

    # Extract the Claim identifier and its associated Patient.

    claim_id, claim_patient_id = claim_details

    # Verify that the Claim belongs to the same Patient
    # as the ExplanationOfBenefit record.

    if patient_id is not None:

        if patient_id != claim_patient_id:

            issues.append(
                ValidationIssue(
                    code="PATIENT_CLAIM_MISMATCH",
                    field="claim.reference",
                    message=(
                        "Referenced Claim belongs "
                        "to a different Patient"
                    )
                )
            )

    return patient_id, claim_id, issues


# ==========================================================
# 9. EOB ADJUDICATION OUTCOME VALIDATION
# ==========================================================

def validate_eob_outcome(
    record,
    eob_rules
):

    """
    Validate the ExplanationOfBenefit processing outcome.
    """

    issues = []

    # Verify that the outcome belongs to the allowed
    # project outcome values.

    issues.extend(
        validate_allowed_value(
            record,
            "outcome",
            eob_rules["allowed_outcome"]
        )
    )

    # An error processing outcome requires investigation,
    # but generates a warning rather than automatic rejection.

    issues.extend(
        validate_flagged_value(
            record,
            "outcome",
            eob_rules["warning_outcome"],
            severity="WARNING",
            code="EOB_OUTCOME_REQUIRES_REVIEW"
        )
    )

    outcome = clean_optional_text(
        record.get("outcome"),
        "outcome",
        issues
    )

    return outcome, issues


# ==========================================================
# 10. INDIVIDUAL EOB TRANSFORMATION
# ==========================================================

def transform_eob(
    record,
    config,
    duplicate_ids,
    patient_lookup,
    claim_lookup
):

    """
    Validate and transform an individual
    ExplanationOfBenefit resource.

    Returns:
        tuple:
            Transformed EOB record and validation issues.

        Invalid records return None and their issues.
    """

    # ------------------------------------------------------
    # 1. Retrieve EOB and financial validation rules
    # ------------------------------------------------------

    eob_rules = config["resources"]["ExplanationOfBenefit"]

    financial_rules = config["financial_rules"]

    # ------------------------------------------------------
    # 2. Apply common resource validation
    # ------------------------------------------------------

    issues = validate_common_record(
        record,
        "ExplanationOfBenefit",
        config,
        duplicate_ids
    )

    # ------------------------------------------------------
    # 3. Resolve Patient and Claim references
    # ------------------------------------------------------

    patient_id, claim_id, reference_issues = (
        resolve_eob_references(
            record,
            patient_lookup,
            claim_lookup
        )
    )

    issues.extend(reference_issues)

    # ------------------------------------------------------
    # 4. Validate financial status and use
    # ------------------------------------------------------

    status, claim_use, status_issues = (
        validate_financial_status_and_use(
            record,
            eob_rules
        )
    )

    issues.extend(status_issues)

    # ------------------------------------------------------
    # 5. Validate adjudication outcome
    # ------------------------------------------------------

    outcome, outcome_issues = validate_eob_outcome(
        record,
        eob_rules
    )

    issues.extend(outcome_issues)

    # ------------------------------------------------------
    # 6. Validate creation and billing timestamps
    # ------------------------------------------------------

    issues.extend(
        validate_financial_dates(
            record,
            eob_rules
        )
    )

    # ------------------------------------------------------
    # 7. Validate payment amount and currency
    # ------------------------------------------------------

    # Zero EOB payments are permitted.
    #
    # Decimal preserves the exact staged monetary value
    # without rounding to two decimal places.

    payment_amount, payment_currency, money_issues = (
        validate_financial_amount(
            record,
            eob_rules,
            financial_rules
        )
    )

    issues.extend(money_issues)

    # ------------------------------------------------------
    # 8. Validate and preserve Claim type coding
    # ------------------------------------------------------

    claim_type, type_issues = validate_clinical_coding(
        record,
        "type.coding"
    )

    issues.extend(type_issues)

    # ------------------------------------------------------
    # 9. Preserve Provider reference
    # ------------------------------------------------------

    provider_reference = clean_optional_text(
        record.get("provider.reference"),
        "provider.reference",
        issues
    )

    # ------------------------------------------------------
    # 10. Preserve Facility reference
    # ------------------------------------------------------

    facility_reference = clean_optional_text(
        record.get("facility.reference"),
        "facility.reference",
        issues
    )

    # ------------------------------------------------------
    # 11. Preserve insurer name
    # ------------------------------------------------------

    insurer_name = clean_optional_text(
        record.get("insurer.display"),
        "insurer.display",
        issues
    )

    # ------------------------------------------------------
    # 12. Validate and preserve nested EOB JSON arrays
    # ------------------------------------------------------

    # Map original JSON fields to their Silver columns.
    #
    # Preserve original JSON content to retain nested
    # clinical, financial and adjudication details.

    json_field_mapping = {
        "insurance": "insurance",
        "diagnosis": "diagnoses",
        "careTeam": "care_team",
        "item": "claim_items",
        "contained": "contained_resources",
        "total": "benefit_totals"
    }

    preserved_arrays = {}

    # Process each nested JSON field using the same
    # reusable preservation function.

    for source_field, target_field in json_field_mapping.items():

        json_value, json_issues = preserve_json_array(
            record,
            source_field
        )

        issues.extend(json_issues)

        preserved_arrays[target_field] = json_value

    # ------------------------------------------------------
    # 13. Determine final EOB acceptance
    # ------------------------------------------------------

    # Reject the entire EOB when any validation issue
    # contains ERROR severity.

    if has_errors(issues):

        return None, issues

    # ------------------------------------------------------
    # 14. Normalize the EOB identifier
    # ------------------------------------------------------

    eob_id = str(
        UUID(record["id"].strip())
    )

    # ------------------------------------------------------
    # 15. Convert financial timestamps
    # ------------------------------------------------------

    created_datetime = parse_timestamp(
        record.get("created")
    )

    billing_start = parse_timestamp(
        record.get(eob_rules["start_field"])
    )

    billing_end = parse_timestamp(
        record.get(eob_rules["end_field"])
    )

    # ------------------------------------------------------
    # 16. Construct the Silver EOB record
    # ------------------------------------------------------

    transformed_record = {

        # Primary key and financial foreign keys.

        "eob_id": eob_id,

        "patient_id": patient_id,

        "claim_id": claim_id,

        # Financial resource classification.

        "status": status,

        "claim_type": claim_type,

        "claim_use": claim_use,

        "outcome": outcome,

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

        # External references and insurer information.

        "provider_reference": provider_reference,

        "facility_reference": facility_reference,

        "insurer_name": insurer_name,

        # Nested clinical and financial information.

        "insurance": preserved_arrays["insurance"],

        "diagnoses": preserved_arrays["diagnoses"],

        "care_team": preserved_arrays["care_team"],

        "claim_items": preserved_arrays["claim_items"],

        "contained_resources": preserved_arrays[
            "contained_resources"
        ],

        "benefit_totals": preserved_arrays["benefit_totals"],

        # Payment amount is separate from categorized
        # benefit totals and original Claim charges.

        "payment_amount": payment_amount,

        "payment_currency": payment_currency,

        # Preserve source lineage.

        "source_file": record["_source_file"],

        "source_entry_index": parse_integer(
            record["_entry_index"]
        ),

        "source_full_url": record["_full_url"]

    }

    # ------------------------------------------------------
    # 17. Return transformation results
    # ------------------------------------------------------

    return transformed_record, issues


# ==========================================================
# 11. MAIN EXPLANATIONOFBENEFIT TRANSFORMATION PIPELINE
# ==========================================================

def main():

    """
    Execute the complete EOB transformation using the
    reusable financial resource pipeline.
    """

    # Supply the Claim lookup builder because EOB records
    # depend on accepted Silver Claims.

    run_financial_pipeline(
        resource_type="ExplanationOfBenefit",
        load_records=load_eob_records,
        transform_record=transform_eob,
        target_columns=TARGET_COLUMNS,
        primary_key="eob_id",
        amount_column="payment_amount",
        currency_column="payment_currency",
        silver_path=SILVER_PATH,
        verify_path=VERIFY_PATH,
        warnings_path=WARNINGS_PATH,
        claim_lookup_builder=build_claim_lookup
    )


# ==========================================================
# 12. SCRIPT ENTRY POINT
# ==========================================================

# Execute the pipeline only when the module is run
# directly as the main program.

if __name__ == "__main__":

    main()