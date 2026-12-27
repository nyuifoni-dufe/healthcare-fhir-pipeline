"""
Script: test_database_constraints.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Verify actual PostgreSQL constraint enforcement
    using isolated synthetic test records.

All test records are rolled back at the end.
No test records are permanently committed.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import os
import psycopg2

from pathlib import Path
from uuid import uuid4
from itertools import count
from decimal import Decimal
from getpass import getpass
from dotenv import load_dotenv

from psycopg2 import sql
from psycopg2.extras import Json


# ==========================================================
# 2. CONFIGURE DATABASE CONNECTION
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

load_dotenv(PROJECT_ROOT / ".env")

SCHEMA = os.environ["DB_SCHEMA"]

ENTRY_INDEX = count()


def connect_database():
    """
    Establish a database connection.

    Autocommit remains disabled so that all test
    records can be rolled back.
    """

    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=getpass("Enter PostgreSQL password: "),
        connect_timeout=10
    )


# ==========================================================
# 3. DEFINE PARAMETERIZED INSERT FUNCTION
# ==========================================================

def insert_record(cursor, table, record):
    """
    Insert a test record using safely composed SQL
    identifiers and parameterized values.
    """

    query = sql.SQL(
        "INSERT INTO {}.{} ({}) VALUES ({})"
    ).format(
        sql.Identifier(SCHEMA),
        sql.Identifier(table),
        sql.SQL(", ").join(
            sql.Identifier(column)
            for column in record
        ),
        sql.SQL(", ").join(
            sql.Placeholder()
            for _ in record
        )
    )

    cursor.execute(
        query,
        tuple(record.values())
    )


# ==========================================================
# 4. DEFINE TEST RECORD HELPERS
# ==========================================================

def lineage(resource_id):
    """
    Create synthetic source lineage metadata.
    """

    return {
        "source_file": "constraint_test.json",
        "source_entry_index": next(ENTRY_INDEX),
        "source_full_url": f"urn:uuid:{resource_id}"
    }


def variant(record, primary_key, **changes):
    """
    Create a new resource from an existing test record.

    A new UUID prevents unrelated primary key
    violations from interfering with the intended test.
    """

    new_record = record.copy()

    new_id = str(uuid4())

    new_record[primary_key] = new_id

    new_record.update(lineage(new_id))

    new_record.update(changes)

    return new_record


# ==========================================================
# 5. DEFINE EXPECTED CONSTRAINT VIOLATION TEST
# ==========================================================

def expect_violation(
    cursor,
    description,
    table,
    record,
    expected_code,
    expected_constraint=None,
    expected_column=None
):
    """
    Attempt an invalid insert inside a savepoint.

    Verify the PostgreSQL SQLSTATE error code and,
    where applicable, the responsible constraint.
    """

    cursor.execute("SAVEPOINT constraint_test")

    try:

        insert_record(cursor, table, record)

    except psycopg2.Error as error:

        actual_code = error.pgcode

        actual_constraint = error.diag.constraint_name

        actual_column = error.diag.column_name

        # Restore the transaction so subsequent
        # test cases can continue.
        cursor.execute(
            "ROLLBACK TO SAVEPOINT constraint_test"
        )

        cursor.execute(
            "RELEASE SAVEPOINT constraint_test"
        )

        if actual_code != expected_code:

            raise AssertionError(
                f"{description}: Expected SQLSTATE "
                f"{expected_code}, received {actual_code}"
            )

        if (
            expected_constraint is not None
            and actual_constraint != expected_constraint
        ):

            raise AssertionError(
                f"{description}: Unexpected constraint "
                f"{actual_constraint}"
            )

        if (
            expected_column is not None
            and actual_column != expected_column
        ):

            raise AssertionError(
                f"{description}: Unexpected column "
                f"{actual_column}"
            )

        print(f"{description}: PASSED")

        return

    # If the invalid record was accepted, roll it back
    # and mark the test as failed.
    cursor.execute(
        "ROLLBACK TO SAVEPOINT constraint_test"
    )

    cursor.execute(
        "RELEASE SAVEPOINT constraint_test"
    )

    raise AssertionError(
        f"{description}: Invalid record was accepted"
    )


# ==========================================================
# 6. BUILD VALID SYNTHETIC TEST RECORDS
# ==========================================================

def create_test_records():
    """
    Construct valid test records in dependency order.
    """

    patient_id = str(uuid4())

    second_patient_id = str(uuid4())

    encounter_id = str(uuid4())

    observation_id = str(uuid4())

    condition_id = str(uuid4())

    procedure_id = str(uuid4())

    claim_id = str(uuid4())

    eob_id = str(uuid4())

    coding = Json([
        {
            "system": "urn:example:constraint-test",
            "code": "TEST-CODE"
        }
    ])

    patient = {
        "patient_id": patient_id,
        "gender": "male",
        "birth_date": "1980-01-01",
        **lineage(patient_id)
    }

    second_patient = {
        "patient_id": second_patient_id,
        "gender": "female",
        "birth_date": "1985-01-01",
        **lineage(second_patient_id)
    }

    encounter = {
        "encounter_id": encounter_id,
        "patient_id": patient_id,
        "status": "finished",
        "class_code": "AMB",
        "start_datetime": "2020-01-01T09:00:00+00:00",
        "end_datetime": "2020-01-01T10:00:00+00:00",
        **lineage(encounter_id)
    }

    observation = {
        "observation_id": observation_id,
        "patient_id": patient_id,
        "encounter_id": encounter_id,
        "status": "final",
        "code_coding": coding,
        "effective_datetime": "2020-01-01T09:30:00+00:00",
        "numeric_value": Decimal("12.345678"),
        **lineage(observation_id)
    }

    component = {
        "observation_id": observation_id,
        "component_index": 0,
        "code_coding": coding,
        "numeric_value": Decimal("10.1255")
    }

    condition = {
        "condition_id": condition_id,
        "patient_id": patient_id,
        "encounter_id": encounter_id,
        "code_coding": coding,
        "onset_datetime": "2020-01-01T09:00:00+00:00",
        "abatement_datetime": "2020-01-02T09:00:00+00:00",
        **lineage(condition_id)
    }

    procedure = {
        "procedure_id": procedure_id,
        "patient_id": patient_id,
        "encounter_id": encounter_id,
        "status": "completed",
        "code_coding": coding,
        "start_datetime": "2020-01-01T09:00:00+00:00",
        "end_datetime": "2020-01-01T10:00:00+00:00",
        **lineage(procedure_id)
    }

    claim = {
        "claim_id": claim_id,
        "patient_id": patient_id,
        "status": "active",
        "claim_type": coding,
        "claim_use": "claim",
        "created_datetime": "2020-01-01T12:00:00+00:00",
        "total_amount": Decimal("123.12345678901234"),
        "currency": "USD",
        **lineage(claim_id)
    }

    eob = {
        "eob_id": eob_id,
        "patient_id": patient_id,
        "claim_id": claim_id,
        "status": "active",
        "claim_type": coding,
        "claim_use": "claim",
        "outcome": "complete",
        "created_datetime": "2020-01-02T12:00:00+00:00",
        "payment_amount": Decimal("0"),
        "payment_currency": "USD",
        **lineage(eob_id)
    }

    return {
        "patients": patient,
        "second_patient": second_patient,
        "encounters": encounter,
        "observations": observation,
        "observation_components": component,
        "conditions": condition,
        "procedures": procedure,
        "claims": claim,
        "explanation_of_benefits": eob
    }


# ==========================================================
# 7. EXECUTE DATABASE CONSTRAINT TESTS
# ==========================================================

def run_constraint_tests(cursor, records):

    patient = records["patients"]

    second_patient = records["second_patient"]

    encounter = records["encounters"]

    observation = records["observations"]

    component = records["observation_components"]

    condition = records["conditions"]

    procedure = records["procedures"]

    claim = records["claims"]

    eob = records["explanation_of_benefits"]

    # Define expected rejection scenarios.
    tests = [

        # 1. Duplicate primary key.
        (
            "Duplicate Patient primary key",
            "patients",
            patient,
            "23505",
            "pk_patients"
        ),

        # 2. Invalid categorical value.
        (
            "Invalid Patient gender",
            "patients",
            variant(patient, "patient_id", gender="invalid"),
            "23514",
            "ck_patients_gender"
        ),

        # 3. Invalid source lineage index.
        (
            "Negative source entry index",
            "patients",
            variant(
                patient,
                "patient_id",
                source_entry_index=-1
            ),
            "23514",
            "ck_patients_entry_index"
        ),

        # 4. Unresolved foreign key.
        (
            "Orphaned Encounter Patient",
            "encounters",
            variant(
                encounter,
                "encounter_id",
                patient_id=str(uuid4())
            ),
            "23503",
            "fk_encounters_patient"
        ),

        # 5. Invalid chronological period.
        (
            "Invalid Encounter period",
            "encounters",
            variant(
                encounter,
                "encounter_id",
                end_datetime="2019-01-01T00:00:00+00:00"
            ),
            "23514",
            "ck_encounters_period"
        ),

        # 6. Composite foreign key violation.
        (
            "Observation Patient-Encounter mismatch",
            "observations",
            variant(
                observation,
                "observation_id",
                patient_id=second_patient["patient_id"]
            ),
            "23503",
            "fk_observations_encounter_patient"
        ),

        # 7. Multiple result representations.
        (
            "Multiple Observation result types",
            "observations",
            variant(
                observation,
                "observation_id",
                string_value="Unexpected second result"
            ),
            "23514",
            "ck_observations_result_type"
        ),

        # 8. Invalid JSON structure.
        (
            "Invalid Observation coding JSON",
            "observations",
            variant(
                observation,
                "observation_id",
                code_coding=Json({"code": "TEST"})
            ),
            "23514",
            "ck_observations_coding_json"
        ),

        # 9. Duplicate composite primary key.
        (
            "Duplicate Observation component",
            "observation_components",
            component,
            "23505",
            "pk_observation_components"
        ),

        # 10. Invalid component position.
        (
            "Negative component index",
            "observation_components",
            {**component, "component_index": -1},
            "23514",
            "ck_components_index"
        ),

        # 11. Invalid Condition chronology.
        (
            "Invalid Condition period",
            "conditions",
            variant(
                condition,
                "condition_id",
                abatement_datetime="2019-01-01T00:00:00+00:00"
            ),
            "23514",
            "ck_conditions_period"
        ),

        # 12. Excluded Procedure status.
        (
            "Invalid Procedure status",
            "procedures",
            variant(
                procedure,
                "procedure_id",
                status="entered-in-error"
            ),
            "23514",
            "ck_procedures_status"
        ),

        # 13. Incomplete monetary pair.
        (
            "Incomplete Claim monetary pair",
            "claims",
            variant(claim, "claim_id", currency=None),
            "23514",
            "ck_claims_money_pair"
        ),

        # 14. Unsupported currency.
        (
            "Unsupported Claim currency",
            "claims",
            variant(claim, "claim_id", currency="EUR"),
            "23514",
            "ck_claims_currency"
        ),

        # 15. Non-finite monetary value.
        (
            "Non-finite Claim amount",
            "claims",
            variant(
                claim,
                "claim_id",
                total_amount=Decimal("NaN")
            ),
            "23514",
            "ck_claims_finite_amount"
        ),

        # 16. Composite Patient-Claim relationship violation.
        (
            "EOB Patient-Claim mismatch",
            "explanation_of_benefits",
            variant(
                eob,
                "eob_id",
                patient_id=second_patient["patient_id"]
            ),
            "23503",
            "fk_eobs_claim_patient"
        ),

        # 17. Invalid EOB outcome.
        (
            "Invalid EOB outcome",
            "explanation_of_benefits",
            variant(eob, "eob_id", outcome="invalid"),
            "23514",
            "ck_eobs_outcome"
        )
    ]

    print("\n--- Database Constraint Rejection Tests ---")

    for test in tests:

        expect_violation(cursor, *test)

    # 18. Verify mandatory column enforcement.
    expect_violation(
        cursor,
        "Missing mandatory Patient gender",
        "patients",
        variant(
            patient,
            "patient_id",
            gender=None
        ),
        "23502",
        expected_column="gender"
    )

    return len(tests) + 1


# ==========================================================
# 8. VERIFY FINANCIAL PRECISION
# ==========================================================

def verify_financial_values(cursor, records):
    """
    Confirm that PostgreSQL preserves exact decimal
    values and accepts valid zero EOB payments.
    """

    cursor.execute(
        sql.SQL(
            "SELECT total_amount FROM {}.claims "
            "WHERE claim_id = %s"
        ).format(sql.Identifier(SCHEMA)),
        (records["claims"]["claim_id"],)
    )

    actual_amount = cursor.fetchone()[0]

    if actual_amount != records["claims"]["total_amount"]:

        raise AssertionError("Claim decimal precision lost")

    print("Exact Claim monetary precision: PASSED")

    cursor.execute(
        sql.SQL(
            "SELECT payment_amount FROM "
            "{}.explanation_of_benefits WHERE eob_id = %s"
        ).format(sql.Identifier(SCHEMA)),
        (records["explanation_of_benefits"]["eob_id"],)
    )

    payment = cursor.fetchone()[0]

    if payment != Decimal("0"):

        raise AssertionError("EOB zero payment mismatch")

    print("Valid EOB zero payment: PASSED")


# ==========================================================
# 9. MAIN TEST PIPELINE
# ==========================================================

def main():

    connection = None

    try:

        connection = connect_database()

        records = create_test_records()

        with connection.cursor() as cursor:

            print("--- Valid Database Test Records ---")

            # Insert valid records in parent-first order.
            inserted = 0

            for table, record in records.items():

                target_table = (
                    "patients"
                    if table == "second_patient"
                    else table
                )

                insert_record(
                    cursor,
                    target_table,
                    record
                )

                inserted += 1

                print(f"{table}: PASSED")

            print("Valid test records inserted:", inserted)

            # Execute expected rejection tests.
            passed = run_constraint_tests(
                cursor,
                records
            )

            print("\n--- Financial Acceptance Tests ---")

            verify_financial_values(
                cursor,
                records
            )

            print("\n--- Database Test Summary ---")

            print("Valid test records:", inserted)

            print("Constraint rejection tests passed:", passed)

            print("Financial acceptance tests passed: 2")

            print("Overall database constraint testing: PASSED")

    finally:

        if connection is not None:

            # Roll back every test record, even if a
            # test fails unexpectedly.
            try:

                connection.rollback()

                print("\nTest transaction rolled back.")

            finally:

                connection.close()

                print("Database connection closed.")


# ==========================================================
# 10. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    main()