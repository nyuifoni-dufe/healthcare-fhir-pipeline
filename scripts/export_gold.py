"""
Script: export_gold.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Export validated PostgreSQL Gold tables to CSV files.

Responsibilities:
    1. Read all 12 Gold tables.
    2. Preserve monetary precision.
    3. Verify CSV headers and record counts.
    4. Reconcile financial totals.
    5. Generate SHA-256 file fingerprints.
    6. Publish validated CSV files.
"""

# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import csv
import hashlib
import json

from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal, localcontext, Inexact
from tempfile import TemporaryDirectory

from psycopg2 import sql
from scripts.database import database_transaction


# ==========================================================
# 2. CONFIGURE PROJECT PATHS
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

GOLD_PATH = PROJECT_ROOT / "data" / "gold"

GOLD_SCHEMA = "fhir_gold"


# ==========================================================
# 3. DEFINE GOLD TABLES AND PRIMARY KEYS
# ==========================================================

GOLD_TABLES = {

    "dim_patient": ["patient_key"],

    "dim_date": ["date_key"],

    "dim_encounter_type": ["encounter_type_key"],

    "dim_clinical_code": ["clinical_code_key"],

    "dim_claim_type": ["claim_type_key"],

    "fact_encounters": ["encounter_id"],

    "fact_observations": ["observation_id"],

    "fact_observation_components": [
        "observation_id",
        "component_index"
    ],

    "fact_conditions": ["condition_id"],

    "fact_procedures": ["procedure_id"],

    "fact_claims": ["claim_id"],

    "fact_eob": ["eob_id"]

}


# Financial columns requiring additional reconciliation.

FINANCIAL_TABLES = {

    "fact_claims": ("total_amount", "currency"),

    "fact_eob": ("payment_amount", "payment_currency")

}


# ==========================================================
# 4. GENERATE FILE FINGERPRINT
# ==========================================================

def generate_file_hash(file_path):
    """
    Generate a SHA-256 fingerprint for the exported file.
    """

    with file_path.open("rb") as file:

        return hashlib.file_digest(
            file,
            "sha256"
        ).hexdigest()


# ==========================================================
# 5. EXPORT A GOLD TABLE
# ==========================================================

def export_table(cursor, table_name, primary_keys, export_path):
    """
    Export a PostgreSQL table in primary key order.

    Using COPY preserves PostgreSQL numeric representations
    without converting monetary amounts to Python floats.
    """

    table_identifier = sql.Identifier(
        GOLD_SCHEMA,
        table_name
    )

    order_columns = sql.SQL(", ").join(
        sql.Identifier(column)
        for column in primary_keys
    )

    # Retrieve the expected column names.

    cursor.execute(
        sql.SQL("SELECT * FROM {} LIMIT 0").format(
            table_identifier
        )
    )

    expected_columns = [
        column.name
        for column in cursor.description
    ]

    # Retrieve the expected database record count.

    cursor.execute(
        sql.SQL("SELECT COUNT(*) FROM {}").format(
            table_identifier
        )
    )

    expected_count = cursor.fetchone()[0]

    # Build the PostgreSQL CSV export statement.

    copy_query = sql.SQL("""
        COPY (
            SELECT *
            FROM {}
            ORDER BY {}
        )
        TO STDOUT
        WITH (
            FORMAT CSV,
            HEADER TRUE,
            ENCODING 'UTF8'
        )
    """).format(
        table_identifier,
        order_columns
    )

    # Write the CSV directly from PostgreSQL.

    with export_path.open("wb") as file:

        cursor.copy_expert(
            copy_query.as_string(cursor.connection),
            file
        )

    return expected_columns, expected_count


# ==========================================================
# 6. VERIFY CSV STRUCTURE AND RECORD COUNT
# ==========================================================

def verify_csv(file_path, expected_columns, expected_count):
    """
    Verify CSV headers, row widths and total record count.
    """

    actual_count = 0

    with file_path.open(
        "r",
        encoding="utf-8",
        newline=""
    ) as file:

        reader = csv.reader(file, strict=True)

        header = next(reader, None)

        if header != expected_columns:

            raise RuntimeError(
                f"CSV header mismatch: {file_path.name}"
            )

        for row in reader:

            if len(row) != len(expected_columns):

                raise RuntimeError(
                    f"Invalid column count: {file_path.name}"
                )

            actual_count += 1

    if actual_count != expected_count:

        raise RuntimeError(
            f"Record count mismatch: {file_path.name}. "
            f"Expected {expected_count}, found {actual_count}."
        )

    return actual_count


# ==========================================================
# 7. VERIFY FINANCIAL TOTALS
# ==========================================================

def verify_financial_totals(cursor, table_name, file_path):
    """
    Independently reconcile CSV and database monetary totals
    by currency using exact decimal arithmetic.
    """

    amount_column, currency_column = FINANCIAL_TABLES[
        table_name
    ]

    cursor.execute(
        sql.SQL("""
            SELECT
                {},
                SUM({})
            FROM {}
            WHERE {} IS NOT NULL
            GROUP BY {}
        """).format(
            sql.Identifier(currency_column),
            sql.Identifier(amount_column),
            sql.Identifier(GOLD_SCHEMA, table_name),
            sql.Identifier(amount_column),
            sql.Identifier(currency_column)
        )
    )

    database_totals = dict(cursor.fetchall())

    csv_totals = {}

    with localcontext() as context:

        # Sufficient precision for the current dataset.
        # Raise an exception rather than silently rounding.

        context.prec = 100
        context.traps[Inexact] = True

        with file_path.open(
            "r",
            encoding="utf-8",
            newline=""
        ) as file:

            reader = csv.DictReader(file)

            for row in reader:

                amount = row[amount_column]
                currency = row[currency_column]

                # Preserve missing monetary values.

                if amount == "":

                    if currency != "":
                        raise RuntimeError(
                            "Incomplete monetary pair."
                        )

                    continue

                value = Decimal(amount)

                if not currency or not value.is_finite():

                    raise RuntimeError(
                        "Invalid monetary value."
                    )

                csv_totals[currency] = (
                    csv_totals.get(currency, Decimal("0"))
                    + value
                )

    if database_totals != csv_totals:

        raise RuntimeError(
            f"Financial reconciliation failed: {table_name}"
        )

    for currency, total in csv_totals.items():

        print(
            f"  {currency} financial total: {total}"
        )

    print("  Financial reconciliation: PASSED")


# ==========================================================
# 8. MAIN EXPORT WORKFLOW
# ==========================================================

def main():

    GOLD_PATH.mkdir(
        parents=True,
        exist_ok=True
    )

    csv.field_size_limit(100 * 1024 * 1024)

    export_results = []

    total_records = 0

    print("--- Gold CSV Export ---")

    # Stage every CSV before replacing existing exports.

    with TemporaryDirectory(
        prefix=".gold_export_",
        dir=GOLD_PATH
    ) as temporary_directory:

        staging_path = Path(temporary_directory)

        # Read all tables from one consistent database snapshot.

        with database_transaction(
            read_only=True
        ) as connection:

            connection.set_session(
                isolation_level="REPEATABLE READ",
                readonly=True
            )

            with connection.cursor() as cursor:

                cursor.execute(
                    "SELECT current_database()"
                )

                database_name = cursor.fetchone()[0]

                print(f"Database: {database_name}")
                print(f"Schema: {GOLD_SCHEMA}")

                for table_name, primary_keys in GOLD_TABLES.items():

                    file_name = f"{table_name}.csv"

                    file_path = staging_path / file_name

                    columns, expected_count = export_table(
                        cursor,
                        table_name,
                        primary_keys,
                        file_path
                    )

                    actual_count = verify_csv(
                        file_path,
                        columns,
                        expected_count
                    )

                    print(
                        f"{table_name}: "
                        f"{actual_count} records - PASSED"
                    )

                    if table_name in FINANCIAL_TABLES:

                        verify_financial_totals(
                            cursor,
                            table_name,
                            file_path
                        )

                    export_results.append({

                        "table": table_name,

                        "file": file_name,

                        "records": actual_count,

                        "columns": len(columns),

                        "sha256": generate_file_hash(file_path)

                    })

                    total_records += actual_count

        # Generate the export manifest.

        manifest = {

            "exported_at": datetime.now(
                timezone.utc
            ).isoformat(),

            "database": database_name,

            "schema": GOLD_SCHEMA,

            "tables_exported": len(export_results),

            "total_records": total_records,

            "tables": export_results

        }

        manifest_path = (
            staging_path / "gold_export_manifest.json"
        )

        with manifest_path.open(
            "w",
            encoding="utf-8"
        ) as file:

            json.dump(
                manifest,
                file,
                indent=4
            )

        # Publish files only after all checks have passed.

        for result in export_results:

            source_file = staging_path / result["file"]

            target_file = GOLD_PATH / result["file"]

            source_file.replace(target_file)

        # Publish the manifest last.

        manifest_path.replace(
            GOLD_PATH / manifest_path.name
        )

    print("\n--- Gold Export Summary ---")

    print("Tables exported:", len(export_results))

    print("Total records:", total_records)

    print("Output directory:", GOLD_PATH)

    print("Database records modified: 0")

    print("Overall Gold CSV export: PASSED")


# ==========================================================
# 9. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    main()