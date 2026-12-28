"""
Script: test_database_upserts.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Verify PostgreSQL upsert behavior, idempotency,
    composite key handling and transaction isolation.

All synthetic test records are rolled back.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

from uuid import uuid4
from datetime import date, datetime, timezone
from decimal import Decimal
from getpass import getpass

from psycopg2 import sql
from psycopg2.extras import Json
from psycopg2.errors import UniqueViolation

from scripts.database import (
    get_database_config,
    database_transaction
)

from scripts.load import upsert_table

from scripts.verify_database_schema import (
    load_expected_schema
)

from scripts.test_database_loading import (
    get_record_counts
)


# ==========================================================
# 2. DEFINE CONTROLLED ROLLBACK EXCEPTION
# ==========================================================

class RollbackUpsertTests(Exception):
    """
    Intentionally roll back a successful test transaction
    rather than committing synthetic records.
    """

    pass


# ==========================================================
# 3. DEFINE SOURCE LINEAGE HELPER
# ==========================================================

def lineage(resource_id, entry_index):
    """
    Generate synthetic source lineage metadata.
    """

    return {
        "source_file": "upsert_test.json",
        "source_entry_index": entry_index,
        "source_full_url": f"urn:uuid:{resource_id}"
    }


# ==========================================================
# 4. CREATE SYNTHETIC PATIENT RECORDS
# ==========================================================

def create_patient(patient_id, entry_index, given_name):

    return {
        "patient_id": patient_id,
        "given_name": given_name,
        "family_name": "Synthetic",
        "gender": "male",
        "birth_date": date(1980, 1, 1),
        **lineage(patient_id, entry_index)
    }


# ==========================================================
# 5. EXECUTE AND VERIFY AN UPSERT SCENARIO
# ==========================================================

def test_upsert(
    cursor,
    schema,
    expected_schema,
    table,
    records,
    description,
    expected_inserted,
    expected_updated,
    expected_unchanged
):
    """
    Execute the actual reusable upsert function and
    verify record classification and reconciliation.
    """

    columns = expected_schema[table]

    # Convert synthetic record dictionaries into
    # database column ordering.

    converted_records = [
        tuple(
            record.get(column["column_name"])
            for column in columns
        )
        for record in records
    ]

    results = upsert_table(
        cursor=cursor,
        schema=schema,
        table=table,
        columns=columns,
        batch_size=2,
        records=iter(converted_records)
    )

    expected = (
        expected_inserted,
        expected_updated,
        expected_unchanged
    )

    actual = (
        results["inserted"],
        results["updated"],
        results["unchanged"]
    )

    if actual != expected:

        raise AssertionError(
            f"{description}: "
            f"Expected {expected}, received {actual}"
        )

    if results["verified"] != len(records):

        raise AssertionError(
            f"{description}: Record verification failed"
        )

    print(f"{description}: PASSED")

    return results


# ==========================================================
# 6. TEST DUPLICATE INCOMING RECORD REJECTION
# ==========================================================

def test_duplicate_incoming_records(
    cursor,
    schema,
    expected_schema,
    patient
):
    """
    Verify duplicate incoming primary keys are rejected.

    A savepoint isolates the expected staging failure.
    """

    columns = expected_schema["patients"]

    values = tuple(
        patient.get(column["column_name"])
        for column in columns
    )

    cursor.execute(
        "SAVEPOINT duplicate_upsert_test"
    )

    try:

        upsert_table(
            cursor=cursor,
            schema=schema,
            table="patients",
            columns=columns,
            batch_size=2,
            records=iter([values, values])
        )

    except UniqueViolation as error:

        cursor.execute(
            "ROLLBACK TO SAVEPOINT duplicate_upsert_test"
        )

        cursor.execute(
            "RELEASE SAVEPOINT duplicate_upsert_test"
        )

        if error.pgcode != "23505":

            raise AssertionError(
                "Unexpected duplicate record error"
            )

        print("Duplicate incoming record rejection: PASSED")

        return

    cursor.execute(
        "ROLLBACK TO SAVEPOINT duplicate_upsert_test"
    )

    cursor.execute(
        "RELEASE SAVEPOINT duplicate_upsert_test"
    )

    raise AssertionError(
        "Duplicate incoming records were accepted"
    )


# ==========================================================
# 7. MAIN UPSERT INTEGRATION TESTS
# ==========================================================

def main():

    config = get_database_config()

    schema = config["schema"]

    expected_schema = load_expected_schema()

    password = getpass(
        "Enter PostgreSQL password: "
    )

    before = get_record_counts(
        schema,
        password
    )

    print("--- Initial Database Inventory ---")

    print(
        "Original committed records:",
        sum(before.values())
    )

    # Generate independent synthetic identifiers.

    patient_id_1 = str(uuid4())

    patient_id_2 = str(uuid4())

    patient_id_3 = str(uuid4())

    encounter_id = str(uuid4())

    observation_id = str(uuid4())

    patient_1 = create_patient(
        patient_id_1,
        0,
        "TestOne"
    )

    patient_2 = create_patient(
        patient_id_2,
        1,
        "TestTwo"
    )

    patient_3 = create_patient(
        patient_id_3,
        2,
        "TestThree"
    )

    updated_patient_1 = {
        **patient_1,
        "city": "Test City"
    }

    encounter = {
        "encounter_id": encounter_id,
        "patient_id": patient_id_1,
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
        **lineage(encounter_id, 3)
    }

    coding = Json([
        {
            "system": "urn:example:upsert-test",
            "code": "TEST-CODE"
        }
    ])

    observation = {
        "observation_id": observation_id,
        "patient_id": patient_id_1,
        "encounter_id": encounter_id,
        "status": "final",
        "code_coding": coding,
        "effective_datetime": datetime(
            2020, 1, 1, 9, 30,
            tzinfo=timezone.utc
        ),
        **lineage(observation_id, 4)
    }

    component_0 = {
        "observation_id": observation_id,
        "component_index": 0,
        "code_coding": coding,
        "numeric_value": Decimal("10.1255")
    }

    component_1 = {
        "observation_id": observation_id,
        "component_index": 1,
        "code_coding": coding,
        "numeric_value": Decimal("20.1255")
    }

    component_2 = {
        "observation_id": observation_id,
        "component_index": 2,
        "code_coding": coding,
        "numeric_value": Decimal("30.1255")
    }

    updated_component_0 = {
        **component_0,
        "numeric_value": Decimal("15.12345678")
    }

    # Define the nine expected upsert scenarios.

    scenarios = [
        (
            "patients",
            [patient_1, patient_2],
            "Initial Patient insertion",
            2, 0, 0
        ),
        (
            "patients",
            [patient_1, patient_2],
            "Repeated Patient submission",
            0, 0, 2
        ),
        (
            "patients",
            [
                updated_patient_1,
                patient_2,
                patient_3
            ],
            "Mixed Patient submission",
            1, 1, 1
        ),
        (
            "patients",
            [updated_patient_1],
            "Partial Patient submission",
            0, 0, 1
        ),
        (
            "encounters",
            [encounter],
            "Initial Encounter insertion",
            1, 0, 0
        ),
        (
            "observations",
            [observation],
            "Initial Observation insertion",
            1, 0, 0
        ),
        (
            "observation_components",
            [component_0, component_1],
            "Initial composite key insertion",
            2, 0, 0
        ),
        (
            "observation_components",
            [
                updated_component_0,
                component_1,
                component_2
            ],
            "Mixed composite key submission",
            1, 1, 1
        ),
        (
            "observation_components",
            [
                updated_component_0,
                component_1,
                component_2
            ],
            "Repeated composite key submission",
            0, 0, 3
        )
    ]

    passed_scenarios = 0

    try:

        with database_transaction(
            password=password
        ) as connection:

            with connection.cursor() as cursor:

                # Execute all upsert scenarios inside
                # one isolated transaction.

                for scenario in scenarios:

                    test_upsert(
                        cursor,
                        schema,
                        expected_schema,
                        *scenario
                    )

                    passed_scenarios += 1

                # Verify that all three synthetic Patients
                # were retained during partial submission.

                cursor.execute(
                    sql.SQL(
                        """
                        SELECT COUNT(*)
                        FROM {}.patients
                        WHERE patient_id IN (%s, %s, %s)
                        """
                    ).format(
                        sql.Identifier(schema)
                    ),
                    (
                        patient_id_1,
                        patient_id_2,
                        patient_id_3
                    )
                )

                if cursor.fetchone()[0] != 3:

                    raise AssertionError(
                        "Existing Patient retention failed"
                    )

                print("Existing record retention: PASSED")

                # Verify the updated Patient value.

                cursor.execute(
                    sql.SQL(
                        """
                        SELECT city
                        FROM {}.patients
                        WHERE patient_id = %s
                        """
                    ).format(
                        sql.Identifier(schema)
                    ),
                    (patient_id_1,)
                )

                if cursor.fetchone()[0] != "Test City":

                    raise AssertionError(
                        "Patient update verification failed"
                    )

                print("Patient value update: PASSED")

                # Verify exact updated component precision.

                cursor.execute(
                    sql.SQL(
                        """
                        SELECT numeric_value
                        FROM {}.observation_components
                        WHERE observation_id = %s
                          AND component_index = 0
                        """
                    ).format(
                        sql.Identifier(schema)
                    ),
                    (observation_id,)
                )

                actual_value = cursor.fetchone()[0]

                if actual_value != Decimal("15.12345678"):

                    raise AssertionError(
                        "Component numeric precision lost"
                    )

                print("Component value update: PASSED")

                # Test duplicate source primary keys.

                test_duplicate_incoming_records(
                    cursor,
                    schema,
                    expected_schema,
                    updated_patient_1
                )

                # Never commit the synthetic records.

                raise RollbackUpsertTests()

    except RollbackUpsertTests:

        print("\nSynthetic upsert transaction rolled back.")

    # ======================================================
    # VERIFY ORIGINAL DATABASE PRESERVATION
    # ======================================================

    after = get_record_counts(
        schema,
        password
    )

    if before != after:

        raise AssertionError(
            "Committed database inventory changed"
        )

    # Independently verify that synthetic resource keys
    # are absent from all affected database tables.

    synthetic_keys = {
        "patients": (
            "patient_id",
            [
                patient_id_1,
                patient_id_2,
                patient_id_3
            ]
        ),
        "encounters": (
            "encounter_id",
            [encounter_id]
        ),
        "observations": (
            "observation_id",
            [observation_id]
        ),
        "observation_components": (
            "observation_id",
            [observation_id]
        )
    }

    with database_transaction(
        password=password,
        read_only=True
    ) as connection:

        with connection.cursor() as cursor:

            for table, fields in synthetic_keys.items():

                key_column, identifiers = fields

                query = sql.SQL(
                    """
                    SELECT COUNT(*)
                    FROM {}
                    WHERE {} = ANY(%s::UUID[])
                    """
                ).format(
                    sql.Identifier(schema, table),
                    sql.Identifier(key_column)
                )

                cursor.execute(
                    query,
                    (identifiers,)
                )

                if cursor.fetchone()[0] != 0:

                    raise AssertionError(
                        f"{table}: Synthetic records retained"
                    )

    print("\n--- Upsert Testing Summary ---")

    print("Upsert scenarios passed:", passed_scenarios)

    print("Existing record retention: PASSED")

    print("Patient value update: PASSED")

    print("Component value update: PASSED")

    print("Duplicate incoming record rejection: PASSED")

    print("Original committed records:", sum(before.values()))

    print("Final committed records:", sum(after.values()))

    print("Database record variance: 0")

    print("Synthetic records retained: 0")

    print("Overall upsert integration testing: PASSED")


# ==========================================================
# 8. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    main()