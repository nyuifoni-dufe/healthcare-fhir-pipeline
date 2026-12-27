"""
Script: verify_database_data.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Independently reconcile committed PostgreSQL
    records against validated Silver CSV datasets.

Responsibilities:
    1. Verify database record counts.
    2. Verify primary key completeness.
    3. Verify individual column values.
    4. Verify nested JSON accuracy.
    5. Verify exact monetary precision.
    6. Detect missing or unexpected database records.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import csv
import json
import hashlib

from pathlib import Path
from uuid import UUID
from datetime import date, datetime, timezone
from decimal import Decimal, Inexact, localcontext
from collections import defaultdict

from psycopg2 import sql

from scripts.database import (
    get_database_config,
    database_transaction
)

from scripts.verify_database_schema import (
    load_expected_schema,
    PRIMARY_KEYS
)


# ==========================================================
# 2. CONFIGURE PROJECT PATHS
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SILVER_PATH = PROJECT_ROOT / "data" / "silver"

csv.field_size_limit(100 * 1024 * 1024)


# ==========================================================
# 3. DEFINE PRIMARY KEY MAPPINGS
# ==========================================================

# Reuse the independently verified database primary
# key definitions.

TABLE_PRIMARY_KEYS = {
    table: columns
    for table, columns in PRIMARY_KEYS.values()
}


# ==========================================================
# 4. DEFINE EXACT DECIMAL NORMALIZATION
# ==========================================================

def normalize_decimal(value):
    """
    Normalize numeric values without rounding.

    Numerically equivalent representations such as
    10.50 and 10.500 are treated as equal.
    """

    number = Decimal(value)

    if not number.is_finite():

        raise ValueError(
            "Non-finite numeric value"
        )

    if number == 0:

        return "0"

    result = format(number, "f")

    # Remove insignificant trailing decimal zeros.

    if "." in result:

        result = result.rstrip("0").rstrip(".")

    return result


# ==========================================================
# 5. NORMALIZE NESTED JSON STRUCTURES
# ==========================================================

def reject_json_constant(value):
    """
    Reject non-standard JSON numeric constants.
    """

    raise ValueError(
        "Invalid JSON numeric constant"
    )


def normalize_json_object(value):
    """
    Normalize JSON recursively.

    Object key ordering is ignored, but array element
    ordering and numeric precision are preserved.
    """

    if isinstance(value, dict):

        return [
            "object",
            [
                [key, normalize_json_object(value[key])]
                for key in sorted(value)
            ]
        ]

    if isinstance(value, list):

        return [
            "array",
            [
                normalize_json_object(item)
                for item in value
            ]
        ]

    if isinstance(value, Decimal):

        return [
            "number",
            normalize_decimal(value)
        ]

    if isinstance(value, bool):

        return ["boolean", value]

    if isinstance(value, str):

        return ["string", value]

    if value is None:

        return ["null"]

    raise ValueError("Unexpected JSON value type")


# ==========================================================
# 6. NORMALIZE INDIVIDUAL COLUMN VALUES
# ==========================================================

def normalize_value(value, definition, source=False):
    """
    Normalize Silver and PostgreSQL values for an
    independent semantic comparison.
    """

    data_type = definition["data_type"]

    # Database NULL is represented by Python None.

    if value is None:

        return None

    # Empty source CSV fields represent SQL NULL.

    if source and not value.strip():

        return None

    if data_type == "uuid":

        return str(UUID(value.strip()))

    if data_type == "date":

        return date.fromisoformat(
            value.strip()
        ).isoformat()

    if data_type == "timestamp with time zone":

        timestamp = datetime.fromisoformat(
            value.strip().replace("Z", "+00:00")
        )

        if timestamp.utcoffset() is None:

            raise ValueError("Missing timestamp timezone")

        # Compare timestamps as UTC instants.

        return timestamp.astimezone(
            timezone.utc
        ).isoformat()

    if data_type == "numeric":

        return normalize_decimal(value)

    if data_type == "jsonb":

        parsed = json.loads(
            value,
            parse_float=Decimal,
            parse_int=Decimal,
            parse_constant=reject_json_constant
        )

        return normalize_json_object(parsed)

    if data_type == "boolean":

        normalized = value.strip().lower()

        if normalized not in {"true", "false"}:

            raise ValueError("Invalid Boolean value")

        return normalized == "true"

    if data_type == "integer":

        return int(value)

    if data_type in {"character varying", "text"}:

        # Preserve populated textual values exactly.

        return value

    raise ValueError(
        f"Unsupported data type: {data_type}"
    )


# ==========================================================
# 7. GENERATE INDEPENDENT ROW FINGERPRINTS
# ==========================================================

def generate_row_fingerprint(
    values,
    columns,
    source=False
):
    """
    Generate a SHA-256 fingerprint from normalized
    individual column values.
    """

    normalized_values = [
        normalize_value(
            value,
            definition,
            source=source
        )
        for value, definition in zip(
            values,
            columns
        )
    ]

    serialized = json.dumps(
        normalized_values,
        ensure_ascii=True,
        separators=(",", ":")
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


# ==========================================================
# 8. BUILD SOURCE RECORD LOOKUP
# ==========================================================

def build_source_lookup(table, columns):
    """
    Build a lookup containing source primary keys
    and row fingerprints.

    Only identifiers and fingerprints are retained
    in memory rather than complete resource records.
    """

    path = SILVER_PATH / f"{table}.csv"

    column_names = [
        column["column_name"]
        for column in columns
    ]

    primary_key = TABLE_PRIMARY_KEYS[table]

    source_lookup = {}

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(
            file,
            strict=True
        )

        if reader.fieldnames != column_names:

            raise ValueError(
                f"{table}: Source schema mismatch"
            )

        for record in reader:

            if (
                None in record
                or any(value is None for value in record.values())
            ):

                raise ValueError(
                    f"{table}: Invalid source record width"
                )

            # Construct the resource primary key.

            key = tuple(
                record[column]
                for column in primary_key
            )

            if key in source_lookup:

                raise ValueError(
                    f"{table}: Duplicate source primary key"
                )

            values = [
                record[column]
                for column in column_names
            ]

            source_lookup[key] = (
                generate_row_fingerprint(
                    values,
                    columns,
                    source=True
                )
            )

    return source_lookup


# ==========================================================
# 9. VERIFY INDIVIDUAL DATABASE RECORDS
# ==========================================================

def verify_table_records(
    connection,
    schema,
    table,
    columns
):
    """
    Compare every committed database record against
    its corresponding Silver resource.
    """

    source_lookup = build_source_lookup(
        table,
        columns
    )

    source_count = len(source_lookup)

    column_names = [
        column["column_name"]
        for column in columns
    ]

    primary_key = TABLE_PRIMARY_KEYS[table]

    key_positions = [
        column_names.index(column)
        for column in primary_key
    ]

    # Retrieve PostgreSQL values as text to perform
    # independent comparisons without floating-point
    # conversion by the database driver.

    selected_columns = sql.SQL(", ").join(
        sql.SQL("{}::TEXT").format(
            sql.Identifier(column)
        )
        for column in column_names
    )

    query = sql.SQL(
        "SELECT {} FROM {}.{}"
    ).format(
        selected_columns,
        sql.Identifier(schema),
        sql.Identifier(table)
    )

    database_count = 0

    matched_records = 0

    unexpected_records = 0

    mismatched_records = 0

    # Use a server-side cursor to stream records
    # rather than fetching the entire table at once.

    with connection.cursor(
        name=f"verify_{table}"
    ) as cursor:

        cursor.itersize = 500

        cursor.execute(query)

        for record in cursor:

            database_count += 1

            key = tuple(
                record[position]
                for position in key_positions
            )

            expected_fingerprint = source_lookup.pop(
                key,
                None
            )

            if expected_fingerprint is None:

                unexpected_records += 1

                continue

            actual_fingerprint = (
                generate_row_fingerprint(
                    record,
                    columns
                )
            )

            if actual_fingerprint == expected_fingerprint:

                matched_records += 1

            else:

                mismatched_records += 1

    # Unmatched source keys indicate missing records.

    missing_records = len(source_lookup)

    print(f"\n--- {table.upper()} ---")

    print("Silver records:", source_count)

    print("Database records:", database_count)

    print("Matching records:", matched_records)

    print("Missing database records:", missing_records)

    print("Unexpected database records:", unexpected_records)

    print("Mismatched records:", mismatched_records)

    if (
        source_count != database_count
        or missing_records
        or unexpected_records
        or mismatched_records
    ):

        raise ValueError(
            f"{table}: Database data reconciliation failed"
        )

    print("Record and column reconciliation: PASSED")

    return {
        "source": source_count,
        "database": database_count,
        "matched": matched_records
    }


# ==========================================================
# 10. VERIFY DATABASE FINANCIAL TOTALS
# ==========================================================

def verify_financial_totals(connection, schema):
    """
    Independently calculate monetary totals from
    Silver files and the committed database.
    """

    financial_columns = {
        "claims": (
            "total_amount",
            "currency"
        ),
        "explanation_of_benefits": (
            "payment_amount",
            "payment_currency"
        )
    }

    print("\n--- Independent Financial Reconciliation ---")

    with localcontext() as context:

        context.prec = 50

        context.traps[Inexact] = True

        for table, fields in financial_columns.items():

            amount_column, currency_column = fields

            source_totals = defaultdict(Decimal)

            path = SILVER_PATH / f"{table}.csv"

            # Independently read original Silver
            # financial values.

            with path.open(
                "r",
                encoding="utf-8-sig",
                newline=""
            ) as file:

                reader = csv.DictReader(file)

                for record in reader:

                    amount = record[amount_column].strip()

                    currency = record[currency_column].strip()

                    if bool(amount) != bool(currency):

                        raise ValueError(
                            f"{table}: Incomplete monetary pair"
                        )

                    if amount:

                        source_totals[currency] += (
                            Decimal(amount)
                        )

            # Compare against PostgreSQL SUM results.

            query = sql.SQL(
                """
                SELECT {}, SUM({})
                FROM {}.{}
                WHERE {} IS NOT NULL
                GROUP BY {};
                """
            ).format(
                sql.Identifier(currency_column),
                sql.Identifier(amount_column),
                sql.Identifier(schema),
                sql.Identifier(table),
                sql.Identifier(amount_column),
                sql.Identifier(currency_column)
            )

            with connection.cursor() as cursor:

                cursor.execute(query)

                database_totals = dict(
                    cursor.fetchall()
                )

            if dict(source_totals) != database_totals:

                raise ValueError(
                    f"{table}: Financial totals mismatch"
                )

            print(f"\n{table.upper()}")

            for currency in sorted(source_totals):

                source_total = source_totals[currency]

                database_total = database_totals[currency]

                variance = database_total - source_total

                print(
                    f"{currency} Silver total: "
                    f"{source_total}"
                )

                print(
                    f"{currency} database total: "
                    f"{database_total}"
                )

                print(
                    f"{currency} financial variance: "
                    f"{variance}"
                )

            print("Financial reconciliation: PASSED")


# ==========================================================
# 11. MAIN VERIFICATION PIPELINE
# ==========================================================

def main():

    config = get_database_config()

    schema = config["schema"]

    expected_schema = load_expected_schema()

    total_source = 0

    total_database = 0

    total_matched = 0

    print("--- Independent PostgreSQL Data Verification ---")

    with database_transaction(
        read_only=True
    ) as connection:

        # Use one consistent database snapshot for
        # all independent reconciliation queries.

        with connection.cursor() as cursor:

            cursor.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )

            cursor.execute(
                "SET LOCAL TIME ZONE 'UTC'"
            )

            cursor.execute(
                "SET LOCAL DateStyle = 'ISO, YMD'"
            )

        for table, columns in expected_schema.items():

            results = verify_table_records(
                connection,
                schema,
                table,
                columns
            )

            total_source += results["source"]

            total_database += results["database"]

            total_matched += results["matched"]

        verify_financial_totals(
            connection,
            schema
        )

    print("\n--- Overall PostgreSQL Data Reconciliation ---")

    print("Verified tables:", len(expected_schema))

    print("Silver records:", total_source)

    print("Database records:", total_database)

    print("Matching records:", total_matched)

    print("Missing records: 0")

    print("Unexpected records: 0")

    print("Mismatched records: 0")

    print("Financial reconciliation: PASSED")

    print("Overall PostgreSQL data reconciliation: PASSED")

    print("Database connection closed.")


# ==========================================================
# 12. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    main()