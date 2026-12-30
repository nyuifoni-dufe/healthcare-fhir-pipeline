"""
Healthcare FHIR Data Engineering Pipeline
Day 25: Independent Gold CSV Verification

Validate previously exported CSV files against
the export manifest and current PostgreSQL data.
"""

# ==========================================================
# 1. IMPORT LIBRARIES
# ==========================================================

import argparse
import csv
import hashlib
import io
import json

from pathlib import Path

from psycopg2 import sql

from scripts.database import database_transaction

from scripts.export_gold import (
    GOLD_PATH,
    GOLD_SCHEMA,
    GOLD_TABLES,
)


# ==========================================================
# 2. DEFINE QUALITY VALIDATION EXCEPTION
# ==========================================================

class QualityError(Exception):
    """Raised when a CSV quality check fails."""

    pass


# ==========================================================
# 3. VALIDATE THE EXPORT MANIFEST
# ==========================================================

def load_manifest(export_path):

    manifest_path = export_path / "gold_export_manifest.json"

    if not manifest_path.is_file():
        raise QualityError("Export manifest is missing.")

    with manifest_path.open("r", encoding="utf-8") as file:
        manifest = json.load(file)

    if not isinstance(manifest, dict):
        raise QualityError("Invalid manifest structure.")

    if manifest.get("schema") != GOLD_SCHEMA:
        raise QualityError("Incorrect Gold schema.")

    entries = manifest.get("tables")

    if not isinstance(entries, list):
        raise QualityError("Invalid manifest table list.")

    if len(entries) != len(GOLD_TABLES):
        raise QualityError("Incorrect number of manifest tables.")

    if manifest.get("tables_exported") != len(GOLD_TABLES):
        raise QualityError("Incorrect manifest table count.")

    # Build a lookup dictionary while detecting duplicate
    # and unexpected table entries.

    tables = {}

    for entry in entries:

        if not isinstance(entry, dict):
            raise QualityError("Invalid manifest entry.")

        table_name = entry.get("table")

        if not isinstance(table_name, str):
            raise QualityError("Invalid manifest table name.")

        if table_name not in GOLD_TABLES:
            raise QualityError("Unexpected manifest table.")

        if table_name in tables:
            raise QualityError("Duplicate manifest table.")

        if entry.get("file") != f"{table_name}.csv":
            raise QualityError("Incorrect manifest filename.")

        tables[table_name] = entry

    # Check that all expected CSV files are present
    # and that no unexpected CSV files exist.

    expected_files = {
        f"{name}.csv"
        for name in GOLD_TABLES
    }

    actual_files = {
        path.name
        for path in export_path.glob("*.csv")
    }

    if actual_files != expected_files:
        raise QualityError("CSV file inventory mismatch.")

    return manifest, tables


# ==========================================================
# 4. VERIFY INDIVIDUAL CSV FILES
# ==========================================================

def verify_table(cursor, table_name, entry, export_path):

    file_path = export_path / f"{table_name}.csv"

    # Read the previously exported file without modifying it.

    file_data = file_path.read_bytes()

    actual_hash = hashlib.sha256(file_data).hexdigest()

    # Compare the actual file fingerprint against the
    # fingerprint recorded in the export manifest.

    if actual_hash != entry.get("sha256"):
        raise QualityError(
            f"{table_name}: SHA-256 mismatch."
        )

    table_identifier = sql.Identifier(
        GOLD_SCHEMA,
        table_name
    )

    # Retrieve expected column names from PostgreSQL.

    cursor.execute(
        sql.SQL("SELECT * FROM {} LIMIT 0").format(
            table_identifier
        )
    )

    expected_columns = [
        column.name
        for column in cursor.description
    ]

    # Retrieve the current database record count.

    cursor.execute(
        sql.SQL("SELECT COUNT(*) FROM {}").format(
            table_identifier
        )
    )

    database_count = cursor.fetchone()[0]

    # Validate CSV headers, row widths and record counts.

    actual_count = 0

    with io.StringIO(
        file_data.decode("utf-8"),
        newline=""
    ) as file:

        reader = csv.reader(file, strict=True)

        header = next(reader, None)

        if header != expected_columns:
            raise QualityError(
                f"{table_name}: CSV header mismatch."
            )

        for row in reader:

            if len(row) != len(expected_columns):
                raise QualityError(
                    f"{table_name}: Invalid row width."
                )

            actual_count += 1

    if actual_count != database_count:
        raise QualityError(
            f"{table_name}: Database record count mismatch."
        )

    if actual_count != entry.get("records"):
        raise QualityError(
            f"{table_name}: Manifest record count mismatch."
        )

    if len(expected_columns) != entry.get("columns"):
        raise QualityError(
            f"{table_name}: Manifest column count mismatch."
        )

    # ======================================================
    # Compare the entire exported file with a fresh
    # PostgreSQL result in primary key order.
    # ======================================================

    order_columns = sql.SQL(", ").join(
        sql.Identifier(column)
        for column in GOLD_TABLES[table_name]
    )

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

    # Keep the reference export in memory.
    # Do not overwrite the original CSV file.

    with io.BytesIO() as reference_file:

        cursor.copy_expert(
            copy_query.as_string(cursor.connection),
            reference_file
        )

        database_hash = hashlib.sha256(
            reference_file.getbuffer()
        ).hexdigest()

    if actual_hash != database_hash:
        raise QualityError(
            f"{table_name}: CSV content differs from PostgreSQL."
        )

    print(
        f"{table_name}: "
        f"{actual_count:,} records - PASSED"
    )

    return actual_count


# ==========================================================
# 5. MAIN VERIFICATION WORKFLOW
# ==========================================================

def verify_exports(export_path):

    manifest, tables = load_manifest(export_path)

    total_records = 0

    csv.field_size_limit(100 * 1024 * 1024)

    print("--- Gold CSV Quality Verification ---")

    with database_transaction(
        read_only=True
    ) as connection:

        # Use one consistent database snapshot
        # throughout the verification process.

        connection.set_session(
            isolation_level="REPEATABLE READ",
            readonly=True
        )

        with connection.cursor() as cursor:

            cursor.execute("SELECT current_database()")

            database_name = cursor.fetchone()[0]

            if manifest.get("database") != database_name:
                raise QualityError(
                    "Manifest database mismatch."
                )

            for table_name in GOLD_TABLES:

                record_count = verify_table(
                    cursor,
                    table_name,
                    tables[table_name],
                    export_path
                )

                total_records += record_count

            if total_records != manifest.get("total_records"):
                raise QualityError(
                    "Total manifest record count mismatch."
                )

    print("\n--- Verification Summary ---")

    print("Tables verified:", len(GOLD_TABLES))
    print(f"Records verified: {total_records:,}")
    print("CSV manifest verification: PASSED")
    print("CSV integrity verification: PASSED")
    print("PostgreSQL content verification: PASSED")
    print("Database records modified: 0")
    print("Overall Gold CSV quality: PASSED")


# ==========================================================
# 6. COMMAND-LINE INTERFACE
# ==========================================================

def main():

    parser = argparse.ArgumentParser(
        description="Verify existing Gold CSV exports."
    )

    parser.add_argument(
        "--export-dir",
        type=Path,
        default=GOLD_PATH,
        help="Directory containing exported Gold CSV files."
    )

    args = parser.parse_args()

    try:

        verify_exports(args.export_dir)

    except QualityError as error:

        print(f"Quality check FAILED: {error}")

        return 1

    except Exception as error:

        # Avoid exposing raw data or connection credentials
        # through unexpected error messages.

        print(
            f"Verification FAILED: {type(error).__name__}"
        )

        return 1

    return 0


# ==========================================================
# 7. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":
    raise SystemExit(main())