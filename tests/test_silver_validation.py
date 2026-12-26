"""
Script: test_silver_validation.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Verify that Silver transformation pipelines correctly
    detect, reject and report deliberately invalid records.

Responsibilities:
    1. Test invalid records across all core resources.
    2. Verify warning-only record acceptance.
    3. Verify valid zero-payment handling.
    4. Test rejection and warning report generation.
    5. Protect existing staging and Silver datasets.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import json
import pytest

from datetime import date
from uuid import uuid4
from contextlib import closing

from scripts import transform_patients as patients
from scripts import transform_encounters as encounters
from scripts import transform_observations as observations
from scripts import transform_conditions as conditions
from scripts import transform_procedures as procedures
from scripts import transform_claims as claims
from scripts import transform_explanation_of_benefits as eobs

from scripts.validation_rules import load_validation_config

from scripts.verify_silver import (
    STAGING_PATH,
    PRIMARY_KEYS,
    iter_csv_records
)


# ==========================================================
# 2. DEFINE REUSABLE TEST FIXTURES
# ==========================================================

@pytest.fixture(scope="session")
def config():
    """
    Load centralized validation rules once for the
    entire automated test session.
    """

    return load_validation_config()


@pytest.fixture(scope="session")
def reference_lookups():
    """
    Build accepted parent reference lookups from
    the existing Silver datasets.

    These datasets are read without modification.
    """

    patient_lookup = encounters.build_patient_lookup()

    encounter_lookup = observations.build_encounter_lookup(
        patient_lookup
    )

    claim_lookup = eobs.build_claim_lookup(
        patient_lookup
    )

    return {
        "patient": patient_lookup,
        "encounter": encounter_lookup,
        "claim": claim_lookup
    }


# ==========================================================
# 3. LOAD A VALID SOURCE SAMPLE
# ==========================================================

def get_sample_record(resource):
    """
    Read one original staging record.

    Only an in-memory copy will be modified during testing.
    """

    path = STAGING_PATH / f"{resource}.csv"

    with closing(iter_csv_records(path)) as records:

        return next(records).copy()


# ==========================================================
# 4. EXECUTE RESOURCE-SPECIFIC TRANSFORMATIONS
# ==========================================================

def execute_transformation(
    resource,
    record,
    config,
    lookups
):
    """
    Execute the appropriate transformation function
    for the supplied FHIR resource.
    """

    duplicate_ids = set()

    patient_lookup = lookups["patient"]
    encounter_lookup = lookups["encounter"]
    claim_lookup = lookups["claim"]

    if resource == "Patient":

        return patients.transform_patient(
            record,
            config,
            duplicate_ids,
            date.today()
        )

    if resource == "Encounter":

        return encounters.transform_encounter(
            record,
            config,
            duplicate_ids,
            patient_lookup
        )

    if resource == "Observation":

        return observations.transform_observation(
            record,
            config,
            duplicate_ids,
            patient_lookup,
            encounter_lookup
        )

    if resource == "Condition":

        return conditions.transform_condition(
            record,
            config,
            duplicate_ids,
            patient_lookup,
            encounter_lookup
        )

    if resource == "Procedure":

        return procedures.transform_procedure(
            record,
            config,
            duplicate_ids,
            patient_lookup,
            encounter_lookup
        )

    if resource == "Claim":

        return claims.transform_claim(
            record,
            config,
            duplicate_ids,
            patient_lookup
        )

    if resource == "ExplanationOfBenefit":

        return eobs.transform_eob(
            record,
            config,
            duplicate_ids,
            patient_lookup,
            claim_lookup
        )

    raise ValueError(f"Unsupported resource: {resource}")


# ==========================================================
# 5. TEST INVALID CORE RESOURCE RECORDS
# ==========================================================

# Parameterization allows one test function to test
# multiple resources and validation scenarios.

@pytest.mark.parametrize(
    "resource,field,invalid_value,expected_code",
    [
        (
            "Patient",
            "id",
            "not-a-uuid",
            "INVALID_UUID"
        ),
        (
            "Encounter",
            "subject.reference",
            f"urn:uuid:{uuid4()}",
            "UNRESOLVED_PATIENT_REFERENCE"
        ),
        (
            "Observation",
            "component",
            "not-json",
            "INVALID_JSON"
        ),
        (
            "Condition",
            "code.coding",
            "[]",
            "MISSING_CLINICAL_CODE"
        ),
        (
            "Procedure",
            "performedPeriod.end",
            "1900-01-01T00:00:00Z",
            "INVALID_PERIOD"
        ),
        (
            "Claim",
            "total.value",
            "not-a-number",
            "INVALID_MONETARY_AMOUNT"
        ),
        (
            "ExplanationOfBenefit",
            "claim.reference",
            f"urn:uuid:{uuid4()}",
            "UNRESOLVED_CLAIM_REFERENCE"
        )
    ]
)
def test_invalid_resource(
    resource,
    field,
    invalid_value,
    expected_code,
    config,
    reference_lookups
):
    """
    Verify that deliberately invalid records are rejected
    with the expected validation error.
    """

    original = get_sample_record(resource)

    # Verify that the original source sample is valid.
    original_result = execute_transformation(
        resource,
        original,
        config,
        reference_lookups
    )

    assert original_result[0] is not None

    # Modify only the in-memory copy.
    invalid_record = original.copy()

    invalid_record[field] = invalid_value

    result = execute_transformation(
        resource,
        invalid_record,
        config,
        reference_lookups
    )

    transformed = result[0]

    issues = result[-1]

    # Invalid resources must not enter Silver.
    assert transformed is None

    # Verify that the intended error was generated.
    assert any(
        issue.code == expected_code
        and issue.severity == "ERROR"
        for issue in issues
    )

    # Rejected Observations must not produce child records.
    if resource == "Observation":

        assert result[1] == []


# ==========================================================
# 6. TEST WARNING-ONLY RECORDS AND VALID ZERO PAYMENTS
# ==========================================================

@pytest.mark.parametrize(
    "resource,field,value,expected_warning",
    [
        (
            "Procedure",
            "performedPeriod.end",
            "",
            "MISSING_PROCEDURE_END"
        ),
        (
            "Claim",
            "total.value",
            "0",
            "ZERO_AMOUNT"
        ),
        (
            "ExplanationOfBenefit",
            "payment.amount.value",
            "0",
            None
        )
    ]
)
def test_accepted_warning_records(
    resource,
    field,
    value,
    expected_warning,
    config,
    reference_lookups
):
    """
    Verify that warning-only records remain accepted
    and valid EOB zero payments do not produce warnings.
    """

    record = get_sample_record(resource)

    record[field] = value

    result = execute_transformation(
        resource,
        record,
        config,
        reference_lookups
    )

    transformed = result[0]

    issues = result[-1]

    # The record must remain eligible for Silver.
    assert transformed is not None

    # No validation errors should exist.
    assert not any(
        issue.severity == "ERROR"
        for issue in issues
    )

    if expected_warning is not None:

        assert any(
            issue.code == expected_warning
            and issue.severity == "WARNING"
            for issue in issues
        )

    else:

        # Valid EOB zero payments require no warning.
        assert not issues


# ==========================================================
# 7. CREATE ISOLATED TEST RECORDS
# ==========================================================

def clone_test_record(record, field, value, offset):
    """
    Create an independent test resource with a new UUID
    and unique source lineage.

    All other original source fields are preserved.
    """

    cloned = record.copy()

    resource_id = str(uuid4())

    cloned["id"] = resource_id

    cloned["_full_url"] = f"urn:uuid:{resource_id}"

    cloned["_entry_index"] = str(
        int(record["_entry_index"]) + offset
    )

    cloned[field] = value

    return cloned


# ==========================================================
# 8. TEST END-TO-END RECORD DISPOSITION
# ==========================================================

@pytest.mark.parametrize(
    "resource,invalid_field,invalid_value,error_code,"
    "warning_field,warning_value,warning_code",
    [
        (
            "Claim",
            "total.value",
            "not-a-number",
            "INVALID_MONETARY_AMOUNT",
            "total.value",
            "0",
            "ZERO_AMOUNT"
        ),
        (
            "Procedure",
            "performedPeriod.end",
            "1900-01-01T00:00:00Z",
            "INVALID_PERIOD",
            "performedPeriod.end",
            "",
            "MISSING_PROCEDURE_END"
        )
    ]
)
def test_pipeline_record_disposition(
    resource,
    invalid_field,
    invalid_value,
    error_code,
    warning_field,
    warning_value,
    warning_code,
    tmp_path
):
    """
    Execute the actual reusable transformation pipeline
    using three isolated test records.

    Expected results:
        2 accepted records.
        1 rejected record.
        1 accepted-record warning.

    Pytest provides a temporary output directory.
    Existing production CSV files are not modified.
    """

    valid_record = get_sample_record(resource)

    rejected_record = clone_test_record(
        valid_record,
        invalid_field,
        invalid_value,
        1
    )

    warning_record = clone_test_record(
        valid_record,
        warning_field,
        warning_value,
        2
    )

    test_records = [
        valid_record,
        rejected_record,
        warning_record
    ]

    # Define isolated output destinations.
    silver_path = tmp_path / "silver.csv"

    rejected_path = tmp_path / "rejected.csv"

    warnings_path = tmp_path / "warnings.csv"

    # Execute the actual resource pipeline.
    if resource == "Claim":

        claims.run_financial_pipeline(
            resource_type="Claim",
            load_records=lambda config: test_records,
            transform_record=claims.transform_claim,
            target_columns=claims.TARGET_COLUMNS,
            primary_key="claim_id",
            amount_column="total_amount",
            currency_column="currency",
            silver_path=silver_path,
            verify_path=rejected_path,
            warnings_path=warnings_path
        )

    else:

        conditions.run_clinical_pipeline(
            resource_type="Procedure",
            load_records=lambda config: test_records,
            transform_record=procedures.transform_procedure,
            target_columns=procedures.TARGET_COLUMNS,
            silver_path=silver_path,
            verify_path=rejected_path,
            warnings_path=warnings_path
        )

    # Read the generated test output files.
    accepted = list(iter_csv_records(silver_path))

    rejected = list(iter_csv_records(rejected_path))

    warnings = list(iter_csv_records(warnings_path))

    # Verify record disposition counts.
    assert len(accepted) == 2
    assert len(rejected) == 1
    assert len(warnings) == 1

    assert len(accepted) + len(rejected) == len(test_records)

    primary_key = PRIMARY_KEYS[resource]

    accepted_ids = {
        record[primary_key]
        for record in accepted
    }

    # Verify that only the valid and warning records
    # entered the temporary Silver dataset.
    assert accepted_ids == {
        valid_record["id"],
        warning_record["id"]
    }

    # Verify that the rejected record retains its
    # original source identifier and lineage.
    for field in (
        "id",
        "_source_file",
        "_entry_index",
        "_full_url",
        invalid_field
    ):

        assert rejected[0][field] == rejected_record[field]

    rejection_issues = json.loads(
        rejected[0]["validation_issues"]
    )

    assert any(
        issue["code"] == error_code
        and issue["severity"] == "ERROR"
        for issue in rejection_issues
    )

    # Verify that the warning report references
    # an accepted Silver resource.
    assert warnings[0][primary_key] == warning_record["id"]

    warning_issues = json.loads(
        warnings[0]["validation_issues"]
    )

    assert any(
        issue["code"] == warning_code
        and issue["severity"] == "WARNING"
        for issue in warning_issues
    )