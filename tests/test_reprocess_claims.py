"""
Healthcare FHIR Data Engineering Pipeline
Day 26: Rejected Claim Reprocessing Tests
"""

# ==========================================================
# 1. IMPORT LIBRARIES
# ==========================================================

import csv
import json
import pytest

from uuid import uuid4
from decimal import Decimal

from scripts import transform_claims as claims
from scripts import reprocess_claims as recovery


# ==========================================================
# 2. CREATE ISOLATED TEST FIXTURES
# ==========================================================

@pytest.fixture
def case_factory(tmp_path):

    def create_case(include_unresolved=True):

        case_dir = tmp_path / str(uuid4())

        case_dir.mkdir()

        # Read an existing valid source sample.

        with open(
            "data/staging/Claim.csv",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file)

            sample = next(reader)

            columns = reader.fieldnames

        # Create unique test records while preserving
        # the original source bundle context.

        def clone(entry_index):

            record = sample.copy()

            resource_id = str(uuid4())

            record["id"] = resource_id

            record["_full_url"] = f"urn:uuid:{resource_id}"

            record["_entry_index"] = str(entry_index)

            return record

        valid = clone(1)

        invalid = clone(2)

        original_amount = invalid["total.value"]

        invalid["total.value"] = "not-a-number"

        records = [valid, invalid]

        if include_unresolved:

            unresolved = clone(3)

            unresolved["patient.reference"] = (
                f"urn:uuid:{uuid4()}"
            )

            records.append(unresolved)

        recovery.write_csv(
            case_dir / "Claim.csv",
            columns,
            records
        )

        # Create an approved correction using the
        # original known monetary value.

        correction = {
            "id": invalid["id"],
            "_source_file": invalid["_source_file"],
            "_entry_index": invalid["_entry_index"],
            "_full_url": invalid["_full_url"],
            "field": "total.value",
            "old_value": "not-a-number",
            "new_value": original_amount,
            "approved_by": "QA_TEST",
            "reason": "Restore original amount"
        }

        save_corrections(case_dir, [correction])

        # Generate initial accepted and rejected records.

        claims.run_financial_pipeline(
            resource_type="Claim",
            load_records=lambda config: records,
            transform_record=claims.transform_claim,
            target_columns=claims.TARGET_COLUMNS,
            primary_key="claim_id",
            amount_column="total_amount",
            currency_column="currency",
            silver_path=case_dir / "initial_claims.csv",
            verify_path=case_dir / "initial_claims_rejected.csv",
            warnings_path=case_dir / "initial_claims_warnings.csv"
        )

        return case_dir, valid, correction

    return create_case


# ==========================================================
# 3. REUSABLE TEST HELPERS
# ==========================================================

def save_corrections(case_dir, corrections):

    with (case_dir / "corrections.json").open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(corrections, file, indent=4)


def run_attempt(case_dir):

    attempts_dir = case_dir / "attempts"

    before = set(attempts_dir.glob("*"))

    exit_code = recovery.reprocess_claims(case_dir)

    after = set(attempts_dir.glob("*"))

    new_attempts = after - before

    assert len(new_attempts) == 1

    attempt = new_attempts.pop()

    with (attempt / "reprocessing_audit.json").open(
        "r",
        encoding="utf-8"
    ) as file:

        audit = json.load(file)

    return exit_code, attempt, audit


# ==========================================================
# 4. TEST PARTIAL RECOVERY
# ==========================================================

def test_partial_recovery(case_factory):

    case_dir, valid, correction = case_factory()

    exit_code, attempt, audit = run_attempt(case_dir)

    assert exit_code == 2

    assert audit["status"] == "PARTIAL_RECOVERY"

    assert audit["recovered_records"] == 1

    assert audit["final_accepted"] == 2

    assert audit["remaining_rejected"] == 1

    # Verify the recovered financial amount.

    _, accepted = recovery.read_csv(
        attempt / "claims.csv"
    )

    recovered = next(
        record
        for record in accepted
        if record["claim_id"] == correction["id"]
    )

    assert Decimal(recovered["total_amount"]) == Decimal(
        correction["new_value"]
    )

    # Confirm the unresolved patient remains rejected.

    _, rejected = recovery.read_csv(
        attempt / "claims_rejected.csv"
    )

    issues = json.loads(
        rejected[0]["validation_issues"]
    )

    assert any(
        issue["code"] == "UNRESOLVED_PATIENT_REFERENCE"
        for issue in issues
    )


# ==========================================================
# 5. TEST COMPLETE RECOVERY
# ==========================================================

def test_complete_recovery(case_factory):

    case_dir, _, _ = case_factory(
        include_unresolved=False
    )

    exit_code, _, audit = run_attempt(case_dir)

    assert exit_code == 0

    assert audit["status"] == "COMPLETE_RECOVERY"

    assert audit["recovered_records"] == 1

    assert audit["remaining_rejected"] == 0

    assert audit["final_accepted"] == 2


# ==========================================================
# 6. TEST REPEATABLE REPROCESSING
# ==========================================================

def test_repeatable_reprocessing(case_factory):

    case_dir, _, _ = case_factory()

    first_code, first_attempt, first_audit = run_attempt(
        case_dir
    )

    second_code, second_attempt, second_audit = run_attempt(
        case_dir
    )

    assert first_code == second_code == 2

    assert first_audit["attempt_id"] != second_audit["attempt_id"]

    files = [
        "Claim.csv",
        "claims.csv",
        "claims_rejected.csv",
        "claims_warnings.csv"
    ]

    for filename in files:

        assert recovery.generate_hash(
            first_attempt / filename
        ) == recovery.generate_hash(
            second_attempt / filename
        )


# ==========================================================
# 7. TEST INVALID CORRECTION REQUESTS
# ==========================================================

@pytest.mark.parametrize(
    "scenario,expected_error",
    [
        (
            "accepted_record",
            "Correction does not target a rejected record"
        ),
        (
            "duplicate",
            "Duplicate correction request"
        ),
        (
            "stale_value",
            "Original value does not match correction"
        ),
        (
            "invalid_lineage",
            "Correction lineage mismatch"
        ),
        (
            "unsupported_field",
            "Unsupported correction field"
        ),
        (
            "missing_reviewer",
            "Correction reviewer is missing"
        )
    ]
)
def test_invalid_corrections(
    case_factory,
    scenario,
    expected_error
):

    case_dir, valid, correction = case_factory()

    corrections = [correction]

    if scenario == "accepted_record":

        correction["id"] = valid["id"]

    elif scenario == "duplicate":

        corrections.append(correction.copy())

    elif scenario == "stale_value":

        correction["old_value"] = "incorrect-original-value"

    elif scenario == "invalid_lineage":

        correction["_entry_index"] = "999999"

    elif scenario == "unsupported_field":

        correction["field"] = "patient.reference"

    elif scenario == "missing_reviewer":

        correction["approved_by"] = ""

    save_corrections(case_dir, corrections)

    # Invalid requests must fail before creating
    # a new reprocessing attempt.

    with pytest.raises(ValueError, match=expected_error):

        recovery.reprocess_claims(case_dir)

    assert not (case_dir / "attempts").exists()


# ==========================================================
# 8. TEST AN UNSUCCESSFUL DATA CORRECTION
# ==========================================================

def test_invalid_replacement_remains_rejected(
    case_factory
):

    case_dir, _, correction = case_factory()

    correction["new_value"] = "still-not-a-number"

    save_corrections(case_dir, [correction])

    exit_code, _, audit = run_attempt(case_dir)

    assert exit_code == 2

    assert audit["recovered_records"] == 0

    assert audit["remaining_rejected"] == 2

    assert audit["final_accepted"] == 1

    assert audit["corrections"][0]["status"] == "STILL_REJECTED"