"""
Script: verify_database_schema.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Independently verify the PostgreSQL relational
    schema against the finalized data dictionary.

Responsibilities:
    1. Verify actual database tables.
    2. Verify column names and positions.
    3. Verify PostgreSQL data types.
    4. Verify column nullability.
    5. Verify numeric precision and currency lengths.
    6. Report database row counts.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import os
import argparse
import psycopg2
import re

from collections import Counter
from pathlib import Path
from getpass import getpass
from dotenv import load_dotenv
from psycopg2 import sql


# ==========================================================
# 2. CONFIGURE PROJECT PATHS
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DICTIONARY_PATH = (
    PROJECT_ROOT
    / "docs"
    / "data_dictionary.md"
)

ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(ENV_PATH)


# ==========================================================
# 3. DEFINE EXPECTED DATA DICTIONARY SECTIONS
# ==========================================================

SECTION_MAPPINGS = {
    "## 1. Patient Table": "patients",
    "## Encounter - Data Dictionary": "encounters",
    "## Observation - Data Dictionary": "observations",
    "## Observation Components - Data Dictionary":
        "observation_components",
    "## Condition - Data Dictionary": "conditions",
    "## Procedure - Data Dictionary": "procedures",
    "## Claim - Data Dictionary": "claims",
    "## ExplanationOfBenefit - Data Dictionary":
        "explanation_of_benefits"
}


# ==========================================================
# 4. MAP DATA TYPES TO POSTGRESQL CATALOG TYPES
# ==========================================================

TYPE_MAPPINGS = {
    "UUID": ("uuid", None),
    "DATE": ("date", None),
    "TIMESTAMPTZ": ("timestamp with time zone", None),
    "NUMERIC": ("numeric", None),
    "JSONB": ("jsonb", None),
    "BOOLEAN": ("boolean", None),
    "INTEGER": ("integer", None),
    "VARCHAR": ("character varying", None),
    "VARCHAR(3)": ("character varying", 3),
    "TEXT": ("text", None)
}


# ==========================================================
# 5. LOAD EXPECTED DATABASE SCHEMA
# ==========================================================

def load_expected_schema():
    """
    Extract expected column definitions from the
    finalized Markdown data dictionary.
    """

    schemas = {}

    current_table = None

    for line in DICTIONARY_PATH.read_text(
        encoding="utf-8-sig"
    ).splitlines():

        if line.startswith("## "):

            # Normalize different dash characters.
            heading = (
                line.strip()
                .replace("\u2014", "-")
                .replace("\u2013", "-")
            )

            current_table = SECTION_MAPPINGS.get(heading)

            if current_table:

                schemas[current_table] = []

        if current_table is None or not line.startswith("|"):

            continue

        cells = [
            cell.strip().strip("`")
            for cell in line.strip().strip("|").split("|")
        ]

        if len(cells) < 3:

            continue

        column_name = cells[0]

        documented_type = cells[1]

        nullable = cells[2].upper()

        if documented_type not in TYPE_MAPPINGS:

            continue

        actual_type, maximum_length = (
            TYPE_MAPPINGS[documented_type]
        )

        if nullable not in {"YES", "NO"}:

            raise ValueError(
                f"Invalid nullable definition: {column_name}"
            )

        schemas[current_table].append({
            "column_name": column_name,
            "data_type": actual_type,
            "is_nullable": nullable,
            "maximum_length": maximum_length
        })

    # Verify expected dictionary inventory.

    if set(schemas) != set(SECTION_MAPPINGS.values()):

        raise ValueError("Incomplete data dictionary schema")

    expected_columns = sum(
        len(columns)
        for columns in schemas.values()
    )

    if expected_columns != 134:

        raise ValueError(
            f"Unexpected dictionary column count: "
            f"{expected_columns}"
        )

    return schemas


# ==========================================================
# 6. ESTABLISH DATABASE CONNECTION
# ==========================================================

def connect_database():
    """
    Establish a PostgreSQL connection without
    hardcoding credentials.
    """

    password = getpass("Enter PostgreSQL password: ")

    connection = psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=password,
        connect_timeout=10
    )

    # Prevent accidental modification during verification.
    connection.set_session(readonly=True)

    return connection


# ==========================================================
# 7. VERIFY DATABASE TABLE INVENTORY
# ==========================================================

def verify_tables(cursor, schema, expected_schema):
    """
    Confirm that the expected relational tables exist.
    """

    cursor.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = %s
          AND table_type = 'BASE TABLE'
        ORDER BY table_name;
        """,
        (schema,)
    )

    actual_tables = {
        row[0]
        for row in cursor.fetchall()
    }

    expected_tables = set(expected_schema)

    missing_tables = expected_tables - actual_tables

    unexpected_tables = actual_tables - expected_tables

    print("\n--- Database Table Verification ---")

    print("Expected tables:", len(expected_tables))
    print("Actual tables:", len(actual_tables))
    print("Missing tables:", len(missing_tables))
    print("Unexpected tables:", len(unexpected_tables))

    if missing_tables or unexpected_tables:

        raise ValueError(
            f"Table inventory mismatch. "
            f"Missing: {sorted(missing_tables)}. "
            f"Unexpected: {sorted(unexpected_tables)}."
        )

    print("Table inventory verification: PASSED")


# ==========================================================
# 8. VERIFY TABLE COLUMN DEFINITIONS
# ==========================================================

def verify_columns(cursor, schema, expected_schema):
    """
    Compare actual PostgreSQL column definitions
    against the finalized data dictionary.
    """

    total_columns = 0

    print("\n--- Database Column Verification ---")

    for table, expected_columns in expected_schema.items():

        cursor.execute(
            """
            SELECT
                column_name,
                data_type,
                is_nullable,
                character_maximum_length,
                numeric_precision,
                numeric_scale
            FROM information_schema.columns
            WHERE table_schema = %s
              AND table_name = %s
            ORDER BY ordinal_position;
            """,
            (schema, table)
        )

        actual_columns = cursor.fetchall()

        if len(actual_columns) != len(expected_columns):

            raise ValueError(
                f"{table}: Column count mismatch"
            )

        # Compare column definitions in their
        # original table order.

        for expected, actual in zip(
            expected_columns,
            actual_columns
        ):

            (
                column_name,
                data_type,
                is_nullable,
                maximum_length,
                numeric_precision,
                numeric_scale
            ) = actual

            # Verify column identity and ordering.
            if column_name != expected["column_name"]:

                raise ValueError(
                    f"{table}: Column name or position mismatch"
                )

            # Verify PostgreSQL data type.
            if data_type != expected["data_type"]:

                raise ValueError(
                    f"{table}.{column_name}: Data type mismatch"
                )

            # Verify SQL nullability.
            if is_nullable != expected["is_nullable"]:

                raise ValueError(
                    f"{table}.{column_name}: Nullability mismatch"
                )

            # Verify VARCHAR length constraints.
            if maximum_length != expected["maximum_length"]:

                raise ValueError(
                    f"{table}.{column_name}: Length mismatch"
                )

            # Confirm NUMERIC has no fixed precision
            # or scale that could round source values.
            if data_type == "numeric":

                if (
                    numeric_precision is not None
                    or numeric_scale is not None
                ):

                    raise ValueError(
                        f"{table}.{column_name}: "
                        "Unexpected numeric precision constraint"
                    )

        total_columns += len(actual_columns)

        print(
            f"{table}: "
            f"{len(actual_columns)} columns - PASSED"
        )

    print("\nVerified database columns:", total_columns)

    return total_columns


# ==========================================================
# 9. VERIFY DATABASE RECORD COUNTS
# ==========================================================

def verify_record_counts(
    cursor,
    schema,
    expected_schema,
    expect_empty
):
    """
    Report current database record counts.

    During Day 16, the tables should remain empty
    because data loading begins on Day 17.
    """

    total_records = 0

    print("\n--- Current Database Record Counts ---")

    for table in expected_schema:

        # Safely construct dynamic SQL identifiers.
        query = sql.SQL(
            "SELECT COUNT(*) FROM {}.{}"
        ).format(
            sql.Identifier(schema),
            sql.Identifier(table)
        )

        cursor.execute(query)

        record_count = cursor.fetchone()[0]

        total_records += record_count

        print(f"{table}: {record_count:,}")

        if expect_empty and record_count != 0:

            raise ValueError(
                f"{table}: Expected an empty table"
            )

    print("Total database records:", total_records)

    if expect_empty:

        print("Empty table verification: PASSED")

    return total_records


# ==========================================================
# EXPECTED PRIMARY AND UNIQUE KEY DEFINITIONS
# ==========================================================

PRIMARY_KEYS = {
    "pk_patients": ("patients", ("patient_id",)),
    "pk_encounters": ("encounters", ("encounter_id",)),
    "pk_observations": (
        "observations",
        ("observation_id",)
    ),
    "pk_observation_components": (
        "observation_components",
        ("observation_id", "component_index")
    ),
    "pk_conditions": ("conditions", ("condition_id",)),
    "pk_procedures": ("procedures", ("procedure_id",)),
    "pk_claims": ("claims", ("claim_id",)),
    "pk_explanation_of_benefits": (
        "explanation_of_benefits",
        ("eob_id",)
    )
}

UNIQUE_KEYS = {
    "uq_encounters_patient": (
        "encounters",
        ("encounter_id", "patient_id")
    ),
    "uq_claims_patient": (
        "claims",
        ("claim_id", "patient_id")
    )
}


# ==========================================================
# EXPECTED FOREIGN KEY RELATIONSHIPS
# ==========================================================

# Structure:
# constraint_name: (
#     child_table,
#     child_columns,
#     parent_table,
#     parent_columns
# )

FOREIGN_KEYS = {
    "fk_encounters_patient": (
        "encounters",
        ("patient_id",),
        "patients",
        ("patient_id",)
    ),
    "fk_observations_patient": (
        "observations",
        ("patient_id",),
        "patients",
        ("patient_id",)
    ),
    "fk_observations_encounter_patient": (
        "observations",
        ("encounter_id", "patient_id"),
        "encounters",
        ("encounter_id", "patient_id")
    ),
    "fk_components_observation": (
        "observation_components",
        ("observation_id",),
        "observations",
        ("observation_id",)
    ),
    "fk_conditions_patient": (
        "conditions",
        ("patient_id",),
        "patients",
        ("patient_id",)
    ),
    "fk_conditions_encounter_patient": (
        "conditions",
        ("encounter_id", "patient_id"),
        "encounters",
        ("encounter_id", "patient_id")
    ),
    "fk_procedures_patient": (
        "procedures",
        ("patient_id",),
        "patients",
        ("patient_id",)
    ),
    "fk_procedures_encounter_patient": (
        "procedures",
        ("encounter_id", "patient_id"),
        "encounters",
        ("encounter_id", "patient_id")
    ),
    "fk_claims_patient": (
        "claims",
        ("patient_id",),
        "patients",
        ("patient_id",)
    ),
    "fk_eobs_patient": (
        "explanation_of_benefits",
        ("patient_id",),
        "patients",
        ("patient_id",)
    ),
    "fk_eobs_claim_patient": (
        "explanation_of_benefits",
        ("claim_id", "patient_id"),
        "claims",
        ("claim_id", "patient_id")
    )
}


# ==========================================================
# VERIFY POSTGRESQL CONSTRAINTS
# ==========================================================

def verify_constraints(cursor, schema):
    """
    Verify actual PostgreSQL constraints, including
    exact primary, unique and foreign key columns.
    """

    # Retrieve named check constraints declared in the DDL.
    ddl_path = PROJECT_ROOT / "sql" / "create_tables.sql"

    ddl_text = ddl_path.read_text(encoding="utf-8-sig")

    expected_checks = {}

    # Separate individual CREATE TABLE sections.
    table_sections = re.split(
        r"CREATE\s+TABLE\s+fhir\.(\w+)\s*\(",
        ddl_text,
        flags=re.IGNORECASE
    )

    for index in range(1, len(table_sections), 2):

        table = table_sections[index]

        definition = table_sections[index + 1]

        check_names = re.findall(
            r"\bCONSTRAINT\s+(\w+)\s+CHECK\b",
            definition,
            flags=re.IGNORECASE
        )

        for name in check_names:

            expected_checks[name] = table

    if len(expected_checks) != 69:

        raise ValueError(
            "Unexpected number of expected check constraints"
        )

    # Query pg_constraint instead of assuming that
    # successful DDL execution created the correct keys.
    cursor.execute(
        """
        SELECT
            t.relname,
            c.conname,
            c.contype,
            c.convalidated,
            c.condeferrable,

            ARRAY(
                SELECT a.attname::TEXT
                FROM UNNEST(c.conkey)
                    WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a
                    ON a.attrelid = c.conrelid
                    AND a.attnum = k.attnum
                ORDER BY k.ord
            ),

            pn.nspname,
            p.relname,

            ARRAY(
                SELECT a.attname::TEXT
                FROM UNNEST(c.confkey)
                    WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a
                    ON a.attrelid = c.confrelid
                    AND a.attnum = k.attnum
                ORDER BY k.ord
            ),

            c.confupdtype,
            c.confdeltype

        FROM pg_constraint c

        JOIN pg_class t
            ON t.oid = c.conrelid

        JOIN pg_namespace n
            ON n.oid = t.relnamespace

        LEFT JOIN pg_class p
            ON p.oid = c.confrelid

        LEFT JOIN pg_namespace pn
            ON pn.oid = p.relnamespace

        WHERE n.nspname = %s
          AND c.contype IN ('p', 'f', 'u', 'c')

        ORDER BY t.relname, c.conname;
        """,
        (schema,)
    )

    actual_constraints = cursor.fetchall()

    expected_names = (
        set(PRIMARY_KEYS)
        | set(UNIQUE_KEYS)
        | set(FOREIGN_KEYS)
        | set(expected_checks)
    )

    actual_names = {
        row[1]
        for row in actual_constraints
    }

    if actual_names != expected_names:

        raise ValueError(
            f"Constraint inventory mismatch. "
            f"Missing: {expected_names - actual_names}. "
            f"Unexpected: {actual_names - expected_names}."
        )

    counts = Counter()

    composite_foreign_keys = 0

    for row in actual_constraints:

        (
            table,
            name,
            constraint_type,
            validated,
            deferrable,
            columns,
            parent_schema,
            parent_table,
            parent_columns,
            update_action,
            delete_action
        ) = row

        if not validated:

            raise ValueError(
                f"Unvalidated constraint: {name}"
            )

        if deferrable:

            raise ValueError(
                f"Unexpected deferrable constraint: {name}"
            )

        # Check primary key definitions.
        if name in PRIMARY_KEYS:

            expected = PRIMARY_KEYS[name]

            if (
                constraint_type != "p"
                or (table, tuple(columns)) != expected
            ):

                raise ValueError(
                    f"Primary key mismatch: {name}"
                )

        # Check unique constraint definitions.
        elif name in UNIQUE_KEYS:

            expected = UNIQUE_KEYS[name]

            if (
                constraint_type != "u"
                or (table, tuple(columns)) != expected
            ):

                raise ValueError(
                    f"Unique constraint mismatch: {name}"
                )

        # Check exact parent-child foreign key relationships.
        elif name in FOREIGN_KEYS:

            expected = FOREIGN_KEYS[name]

            actual = (
                table,
                tuple(columns),
                parent_table,
                tuple(parent_columns)
            )

            if (
                constraint_type != "f"
                or actual != expected
                or parent_schema != schema
            ):

                raise ValueError(
                    f"Foreign key mismatch: {name}"
                )

            # PostgreSQL uses 'a' for NO ACTION.
            if update_action != "a" or delete_action != "a":

                raise ValueError(
                    f"Unexpected referential action: {name}"
                )

            if len(columns) > 1:

                composite_foreign_keys += 1

        # Verify check constraint names and owning tables.
        else:

            if (
                constraint_type != "c"
                or expected_checks[name] != table
            ):

                raise ValueError(
                    f"Check constraint mismatch: {name}"
                )

        counts[constraint_type] += 1

    print("\n--- PostgreSQL Constraint Verification ---")

    print("Primary keys:", counts["p"])
    print("Foreign keys:", counts["f"])
    print("Composite foreign keys:", composite_foreign_keys)
    print("Unique constraints:", counts["u"])
    print("Check constraints:", counts["c"])
    print("Total constraints:", sum(counts.values()))

    print("Constraint inventory verification: PASSED")
    print("Primary key definitions: PASSED")
    print("Foreign key definitions: PASSED")
    print("Constraint validation status: PASSED")

    return sum(counts.values())

# ==========================================================
# EXPECTED ADDITIONAL DATABASE INDEXES
# ==========================================================

ADDITIONAL_INDEXES = {
    "ix_encounters_patient_start": (
        "encounters",
        ("patient_id", "start_datetime")
    ),
    "ix_observations_patient_effective": (
        "observations",
        ("patient_id", "effective_datetime")
    ),
    "ix_observations_encounter_patient": (
        "observations",
        ("encounter_id", "patient_id")
    ),
    "ix_conditions_patient_onset": (
        "conditions",
        ("patient_id", "onset_datetime")
    ),
    "ix_conditions_encounter_patient": (
        "conditions",
        ("encounter_id", "patient_id")
    ),
    "ix_procedures_patient_start": (
        "procedures",
        ("patient_id", "start_datetime")
    ),
    "ix_procedures_encounter_patient": (
        "procedures",
        ("encounter_id", "patient_id")
    ),
    "ix_claims_patient_created": (
        "claims",
        ("patient_id", "created_datetime")
    ),
    "ix_eobs_patient_created": (
        "explanation_of_benefits",
        ("patient_id", "created_datetime")
    ),
    "ix_eobs_claim_patient": (
        "explanation_of_benefits",
        ("claim_id", "patient_id")
    )
}


# ==========================================================
# VERIFY POSTGRESQL DATABASE INDEXES
# ==========================================================

def verify_indexes(cursor, schema):
    """
    Verify index inventory, indexed columns,
    uniqueness and index validity.
    """

    expected_indexes = {
        **PRIMARY_KEYS,
        **UNIQUE_KEYS,
        **ADDITIONAL_INDEXES
    }

    cursor.execute(
        """
        SELECT
            t.relname,
            idx.relname,
            i.indisunique,
            i.indisprimary,
            i.indisvalid,
            i.indisready,
            am.amname,

            ARRAY(
                SELECT a.attname::TEXT
                FROM UNNEST(i.indkey::SMALLINT[])
                    WITH ORDINALITY AS k(attnum, ord)
                JOIN pg_attribute a
                    ON a.attrelid = t.oid
                    AND a.attnum = k.attnum
                ORDER BY k.ord
            ),

            i.indpred IS NULL,
            i.indexprs IS NULL,
            i.indnatts = i.indnkeyatts

        FROM pg_index i

        JOIN pg_class t
            ON t.oid = i.indrelid

        JOIN pg_class idx
            ON idx.oid = i.indexrelid

        JOIN pg_namespace n
            ON n.oid = t.relnamespace

        JOIN pg_am am
            ON am.oid = idx.relam

        WHERE n.nspname = %s

        ORDER BY t.relname, idx.relname;
        """,
        (schema,)
    )

    actual_indexes = cursor.fetchall()

    actual_names = {
        row[1]
        for row in actual_indexes
    }

    if actual_names != set(expected_indexes):

        raise ValueError("Database index inventory mismatch")

    for row in actual_indexes:

        (
            table,
            name,
            unique,
            primary,
            valid,
            ready,
            access_method,
            columns,
            non_partial,
            non_expression,
            no_included_columns
        ) = row

        expected = expected_indexes[name]

        if (table, tuple(columns)) != expected:

            raise ValueError(
                f"Index column mismatch: {name}"
            )

        expected_unique = (
            name in PRIMARY_KEYS
            or name in UNIQUE_KEYS
        )

        if unique != expected_unique:

            raise ValueError(
                f"Index uniqueness mismatch: {name}"
            )

        if primary != (name in PRIMARY_KEYS):

            raise ValueError(
                f"Primary index mismatch: {name}"
            )

        if not valid or not ready:

            raise ValueError(
                f"Invalid or incomplete index: {name}"
            )

        if (
            access_method != "btree"
            or not non_partial
            or not non_expression
            or not no_included_columns
        ):

            raise ValueError(
                f"Unexpected index definition: {name}"
            )

    print("\n--- PostgreSQL Index Verification ---")

    print("Primary key indexes:", len(PRIMARY_KEYS))
    print("Unique constraint indexes:", len(UNIQUE_KEYS))
    print("Additional indexes:", len(ADDITIONAL_INDEXES))
    print("Total indexes:", len(actual_indexes))

    print("Index column verification: PASSED")
    print("Index uniqueness verification: PASSED")
    print("Index validity verification: PASSED")
    print("Overall index verification: PASSED")

    return len(actual_indexes)

# ==========================================================
# 10. MAIN DATABASE VERIFICATION PIPELINE
# ==========================================================

def main():

    parser = argparse.ArgumentParser(
        description="Verify PostgreSQL relational schema"
    )

    parser.add_argument(
        "--expect-empty",
        action="store_true",
        help="Require all target tables to be empty"
    )

    args = parser.parse_args()

    expected_schema = load_expected_schema()

    schema = os.environ["DB_SCHEMA"]

    connection = None

    try:

        connection = connect_database()

        print("Database connection successful.")

        with connection.cursor() as cursor:

            verify_tables(
                cursor,
                schema,
                expected_schema
            )

            total_columns = verify_columns(
                cursor,
                schema,
                expected_schema
            )
            # Verify database constraints and supporting indexes.

            total_constraints = verify_constraints(
                cursor,
                schema
            )

            total_indexes = verify_indexes(
                cursor,
                schema
            )

            total_records = verify_record_counts(
                cursor,
                schema,
                expected_schema,
                args.expect_empty
            )

            print("\n--- Database Schema Summary ---")

            print("Database:", os.environ["DB_NAME"])
            print("Schema:", schema)
            print("Verified tables:", len(expected_schema))
            print("Verified columns:", total_columns)
            print("Current database records:", total_records)

            print("Verified constraints:", total_constraints)
            print("Verified indexes:", total_indexes)

            print("Data type verification: PASSED")
            print("Column ordering verification: PASSED")
            print("Nullability verification: PASSED")
            print("Numeric precision verification: PASSED")

            print("Overall database schema verification: PASSED")

    finally:

        if connection is not None:

            connection.close()

            print("Database connection closed.")


# ==========================================================
# 11. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    main()