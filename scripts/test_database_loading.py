"""
Script: test_database_loading.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Verify transactional bulk loading and rollback
    behavior using isolated synthetic records.

Existing committed database records are preserved.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

from uuid import uuid4
from datetime import date, datetime, timezone
from getpass import getpass
from unittest.mock import patch

from psycopg2 import sql
from psycopg2.errors import ForeignKeyViolation

from scripts.database import (
    get_database_config,
    database_transaction
)

from scripts.load import (
    LOAD_ORDER,
    load_table
)

from scripts.verify_database_schema import (
    load_expected_schema
)


# ==========================================================
# 2. DEFINE APPLICATION FAILURE EXCEPTION
# ==========================================================

class SimulatedLoadFailure(Exception):
    """
    Represent an unexpected application failure
    during a database loading transaction.
    """

    pass


# ==========================================================
# 3. CAPTURE DATABASE RECORD COUNTS
# ==========================================================

def get_record_counts(schema, password):
    """
    Capture committed record counts for all
    eight database tables.
    """

    counts = {}

    with database_transaction(
        password=password,
        read_only=True
    ) as connection:

        with connection.cursor() as cursor:

            for table in LOAD_ORDER:

                query = sql.SQL(
                    "SELECT COUNT(*) FROM {}.{}"
                ).format(
                    sql.Identifier(schema),
                    sql.Identifier(table)
                )

                cursor.execute(query)

                counts[table] = cursor.fetchone()[0]

    return counts


# ==========================================================
# 4. CREATE SYNTHETIC TEST RECORDS
# ==========================================================

def create_patient(patient_id):

    return {
        "patient_id": patient_id,
        "gender": "male",
        "birth_date": date(1980, 1, 1),
        "source_file": "rollback_test.json",
        "source_entry_index": 0,
        "source_full_url": f"urn:uuid:{patient_id}"
    }


def create_encounter(encounter_id, patient_id):

    return {
        "encounter_id": encounter_id,
        "patient_id": patient_id,
        "status": "finished",
        "class_code": "AMB",
        "start_datetime": datetime(
            2020, 1, 1, 9, 0,
            tzinfo=timezone.utc
        ),
        "end_datetime": datetime(
            2020, 1, 1, 10, 0,
            tzinfo=timezone.utc
        ),
        "source_file": "rollback_test.json",
        "source_entry_index": 1,
        "source_full_url": f"urn:uuid:{encounter_id}"
    }


# ==========================================================
# 5. EXECUTE REAL BULK LOADING WITH TEST DATA
# ==========================================================

def load_test_record(
    cursor,
    schema,
    table,
    definition,
    record
):
    """
    Execute the actual bulk loading function using
    an isolated in-memory synthetic record.

    The real Silver CSV files are never modified.
    """

    values = tuple(
        record.get(column["column_name"])
        for column in definition
    )

    # Temporarily replace only the source record reader.

    with patch(
        "scripts.load.read_converted_rows",
        return_value=iter([values])
    ):

        inserted_count, totals = load_table(
            cursor=cursor,
            schema=schema,
            table=table,
            columns=definition,
            batch_size=1
        )

    if inserted_count != 1:

        raise AssertionError(
            "Expected one test record to be inserted"
        )


# ==========================================================
# 6. TEST DATABASE CONSTRAINT FAILURE ROLLBACK
# ==========================================================

def test_database_failure_rollback(
    schema,
    expected_schema,
    password
):
    """
    Insert valid parent and child records, then
    deliberately cause a foreign key violation.

    The entire transaction must be rolled back.
    """

    patient_id = str(uuid4())

    encounter_id = str(uuid4())

    invalid_encounter_id = str(uuid4())

    nonexistent_patient_id = str(uuid4())

    patient = create_patient(patient_id)

    encounter = create_encounter(
        encounter_id,
        patient_id
    )

    invalid_encounter = create_encounter(
        invalid_encounter_id,
        nonexistent_patient_id
    )

    print("\n--- Database Failure Rollback Test ---")

    try:

        with database_transaction(
            password=password
        ) as connection:

            with connection.cursor() as cursor:

                # Insert a valid Patient.

                load_test_record(
                    cursor,
                    schema,
                    "patients",
                    expected_schema["patients"],
                    patient
                )

                # Insert a valid dependent Encounter.

                load_test_record(
                    cursor,
                    schema,
                    "encounters",
                    expected_schema["encounters"],
                    encounter
                )

                # Attempt to insert an orphaned Encounter.

                load_test_record(
                    cursor,
                    schema,
                    "encounters",
                    expected_schema["encounters"],
                    invalid_encounter
                )

                # If the invalid insert succeeds,
                # force rollback and fail the test.

                raise AssertionError(
                    "Invalid Encounter was accepted"
                )

    except ForeignKeyViolation as error:

        # Confirm that the intended database
        # constraint caused the failure.

        if (
            error.pgcode != "23503"
            or error.diag.constraint_name
            != "fk_encounters_patient"
        ):

            raise AssertionError(
                "Unexpected foreign key violation"
            ) from None

        print("Expected SQLSTATE: 23503")

        print("Foreign key rejection: PASSED")

    # The transaction context has exited.
    # Verify the absence of all synthetic records
    # in a separate database transaction.

    with database_transaction(
        password=password,
        read_only=True
    ) as connection:

        with connection.cursor() as cursor:

            cursor.execute(
                sql.SQL(
                    """
                    SELECT COUNT(*)
                    FROM {}.patients
                    WHERE patient_id = %s
                    """
                ).format(
                    sql.Identifier(schema)
                ),
                (patient_id,)
            )

            if cursor.fetchone()[0] != 0:

                raise AssertionError(
                    "Test Patient was not rolled back"
                )

            cursor.execute(
                sql.SQL(
                    """
                    SELECT COUNT(*)
                    FROM {}.encounters
                    WHERE encounter_id IN (%s, %s)
                    """
                ).format(
                    sql.Identifier(schema)
                ),
                (
                    encounter_id,
                    invalid_encounter_id
                )
            )

            if cursor.fetchone()[0] != 0:

                raise AssertionError(
                    "Test Encounter was not rolled back"
                )

    print("Parent record rollback: PASSED")

    print("Child record rollback: PASSED")

    print("Database failure rollback: PASSED")


# ==========================================================
# 7. TEST APPLICATION FAILURE ROLLBACK
# ==========================================================

def test_application_failure_rollback(
    schema,
    expected_schema,
    password
):
    """
    Simulate a Python failure after a successful
    database insertion.
    """

    patient_id = str(uuid4())

    patient = create_patient(patient_id)

    print("\n--- Application Failure Rollback Test ---")

    try:

        with database_transaction(
            password=password
        ) as connection:

            with connection.cursor() as cursor:

                # Successfully insert a synthetic Patient.

                load_test_record(
                    cursor,
                    schema,
                    "patients",
                    expected_schema["patients"],
                    patient
                )

                # Simulate an unexpected application error.

                raise SimulatedLoadFailure(
                    "Simulated application failure"
                )

    except SimulatedLoadFailure:

        print("Application failure detected: PASSED")

    # Verify the inserted record was rolled back.

    with database_transaction(
        password=password,
        read_only=True
    ) as connection:

        with connection.cursor() as cursor:

            cursor.execute(
                sql.SQL(
                    """
                    SELECT COUNT(*)
                    FROM {}.patients
                    WHERE patient_id = %s
                    """
                ).format(
                    sql.Identifier(schema)
                ),
                (patient_id,)
            )

            if cursor.fetchone()[0] != 0:

                raise AssertionError(
                    "Application failure rollback failed"
                )

    print("Application failure rollback: PASSED")


# ==========================================================
# 8. MAIN TRANSACTION TEST PIPELINE
# ==========================================================

def main():

    config = get_database_config()

    schema = config["schema"]

    expected_schema = load_expected_schema()

    # Request the password once for all test transactions.

    password = getpass(
        "Enter PostgreSQL password: "
    )

    # Capture the initial committed database state.

    before = get_record_counts(
        schema,
        password
    )

    print("--- Initial Database Inventory ---")

    print(
        "Original committed records:",
        sum(before.values())
    )

    # Execute both rollback scenarios.

    test_database_failure_rollback(
        schema,
        expected_schema,
        password
    )

    test_application_failure_rollback(
        schema,
        expected_schema,
        password
    )

    # Independently verify that the original committed
    # database record counts remain unchanged.

    after = get_record_counts(
        schema,
        password
    )

    if before != after:

        raise AssertionError(
            "Committed database record counts changed"
        )

    print("\n--- Transaction Rollback Summary ---")

    print("Rollback scenarios passed: 2")

    print("Original committed records:", sum(before.values()))

    print("Final committed records:", sum(after.values()))

    print("Database record variance: 0")

    print("Synthetic test records retained: 0")

    print("Overall transaction rollback testing: PASSED")


# ==========================================================
# 9. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    main()