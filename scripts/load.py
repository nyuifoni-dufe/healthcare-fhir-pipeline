"""
Script: load.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Load validated Silver healthcare datasets into
    PostgreSQL using parameterized bulk insertion.

Responsibilities:
    1. Load expected database column definitions.
    2. Read Silver CSV datasets.
    3. Verify column names and ordering.
    4. Convert values into PostgreSQL-compatible types.
    5. Preserve exact financial precision.
    6. Validate mandatory fields.
    7. Prepare records for transactional bulk loading.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import csv
import json

from pathlib import Path
from uuid import UUID, uuid4
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from psycopg2.extras import Json
import argparse
import hashlib
import psycopg2

from itertools import islice
from collections import defaultdict
from decimal import Inexact, localcontext

from psycopg2 import sql
from psycopg2.extras import execute_values

from scripts.database import (
    get_database_config,
    database_transaction
)

from scripts.verify_database_schema import (
    verify_tables,
    verify_columns,
    verify_constraints,
    verify_indexes,
    verify_record_counts,
)

from scripts.verify_database_schema import (
    load_expected_schema
)
from scripts.verify_database_schema import (
    PRIMARY_KEYS
)


# ==========================================================
# 2. CONFIGURE PROJECT PATHS
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

SILVER_PATH = PROJECT_ROOT / "data" / "silver"

# Allow large nested FHIR JSON structures.

csv.field_size_limit(100 * 1024 * 1024)


# ==========================================================
# 3. DEFINE TABLE LOADING ORDER
# ==========================================================

# Parent tables must be loaded before dependent children.

LOAD_ORDER = [
    "patients",
    "encounters",
    "observations",
    "observation_components",
    "conditions",
    "procedures",
    "claims",
    "explanation_of_benefits"
]


# ==========================================================
# 4. DEFINE JSON VALIDATION HELPER
# ==========================================================

def reject_json_constant(value):
    """
    Reject non-standard JSON constants such as
    NaN and Infinity.
    """

    raise ValueError(
        f"Invalid JSON numeric constant: {value}"
    )


# ==========================================================
# 5. CONVERT INDIVIDUAL CSV VALUES
# ==========================================================

def convert_value(value, column_definition):
    """
    Convert a CSV string into a PostgreSQL-compatible
    Python value.

    Parameters:
        value (str):
            Original Silver CSV value.

        column_definition (dict):
            Expected PostgreSQL data type and nullability.

    Returns:
        Converted Python value.
    """

    column_name = column_definition["column_name"]

    data_type = column_definition["data_type"]

    nullable = (
        column_definition["is_nullable"] == "YES"
    )

    maximum_length = column_definition["maximum_length"]

    # ------------------------------------------------------
    # 1. Handle missing values
    # ------------------------------------------------------

    if value is None or not value.strip():

        if not nullable:

            raise ValueError(
                f"Missing mandatory column: {column_name}"
            )

        # Psycopg2 converts Python None into SQL NULL.

        return None

    text = value.strip()

    # ------------------------------------------------------
    # 2. Convert UUID identifiers
    # ------------------------------------------------------

    if data_type == "uuid":

        return str(UUID(text))

    # ------------------------------------------------------
    # 3. Convert calendar dates
    # ------------------------------------------------------

    if data_type == "date":

        return date.fromisoformat(text)

    # ------------------------------------------------------
    # 4. Convert timezone-aware timestamps
    # ------------------------------------------------------

    if data_type == "timestamp with time zone":

        timestamp = datetime.fromisoformat(
            text.replace("Z", "+00:00")
        )

        if timestamp.utcoffset() is None:

            raise ValueError(
                f"Missing timezone: {column_name}"
            )

        return timestamp

    # ------------------------------------------------------
    # 5. Convert exact numeric values
    # ------------------------------------------------------

    if data_type == "numeric":

        number = Decimal(text)

        if not number.is_finite():

            raise ValueError(
                f"Non-finite numeric value: {column_name}"
            )

        return number

    # ------------------------------------------------------
    # 6. Convert nested JSON structures
    # ------------------------------------------------------

    if data_type == "jsonb":

        # Validate JSON without converting decimal
        # numbers into binary floating-point values.

        parsed = json.loads(
            text,
            parse_float=Decimal,
            parse_constant=reject_json_constant
        )

        # Current nested Silver structures use arrays.

        if not isinstance(parsed, list):

            raise ValueError(
                f"Expected JSON array: {column_name}"
            )

        # Pass the original validated JSON string to
        # PostgreSQL without reserializing its numbers.

        return Json(
            text,
            dumps=lambda raw_json: raw_json
        )

    # ------------------------------------------------------
    # 7. Convert Boolean values
    # ------------------------------------------------------

    if data_type == "boolean":

        normalized = text.lower()

        if normalized == "true":

            return True

        if normalized == "false":

            return False

        raise ValueError(
            f"Invalid Boolean value: {column_name}"
        )

    # ------------------------------------------------------
    # 8. Convert integer values
    # ------------------------------------------------------

    if data_type == "integer":

        number = int(text)

        # Verify PostgreSQL INTEGER range.

        if not -(2**31) <= number <= (2**31 - 1):

            raise ValueError(
                f"Integer out of range: {column_name}"
            )

        return number

    # ------------------------------------------------------
    # 9. Convert text values
    # ------------------------------------------------------

    if data_type in {"character varying", "text"}:

        # Preserve the original populated string.

        if "\x00" in value:

            raise ValueError(
                f"Invalid NUL character: {column_name}"
            )

        if (
            maximum_length is not None
            and len(value) > maximum_length
        ):

            raise ValueError(
                f"Maximum length exceeded: {column_name}"
            )

        return value

    # Prevent unsupported data types from entering
    # the database loading process.

    raise ValueError(
        f"Unsupported PostgreSQL data type: {data_type}"
    )


# ==========================================================
# 6. STREAM AND CONVERT SILVER RECORDS
# ==========================================================

def read_converted_rows(table, columns):
    """
    Read and convert Silver CSV records individually.

    Using a generator avoids loading the entire
    dataset into memory.

    Yields:
        tuple: Converted database-ready values.
    """

    path = SILVER_PATH / f"{table}.csv"

    if not path.exists():

        raise FileNotFoundError(
            f"Missing Silver dataset: {path.name}"
        )

    expected_columns = [
        column["column_name"]
        for column in columns
    ]

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(
            file,
            strict=True
        )

        # Verify exact column names and ordering.

        if reader.fieldnames != expected_columns:

            raise ValueError(
                f"Silver schema mismatch: {table}"
            )

        # Convert one resource record at a time.

        for record_number, record in enumerate(
            reader,
            start=1
        ):

            # Detect records with too many or too few
            # CSV fields.

            if (
                None in record
                or any(
                    value is None
                    for value in record.values()
                )
            ):

                raise ValueError(
                    f"{table}: Invalid CSV record width "
                    f"at record {record_number}"
                )

            converted = []

            for column in columns:

                column_name = column["column_name"]

                try:

                    converted_value = convert_value(
                        record[column_name],
                        column
                    )

                    converted.append(converted_value)

                except (
                    ValueError,
                    TypeError,
                    InvalidOperation,
                    OverflowError
                ):

                    # Report the location of an error
                    # without exposing the actual data.

                    raise ValueError(
                        f"{table}: Conversion failed "
                        f"at record {record_number}, "
                        f"column {column_name}"
                    ) from None

            yield tuple(converted)


# ==========================================================
# 7. IMPLEMENT PRE-LOAD VALIDATION
# ==========================================================

def validate_silver_datasets(expected_schema):
    """
    Convert every Silver record before database loading.

    Verify that the complete dataset is compatible
    with the finalized relational schema.
    """

    print("--- Silver Pre-Load Validation ---")

    if set(LOAD_ORDER) != set(expected_schema):

        raise ValueError(
            "Loading inventory does not match data dictionary"
        )

    record_counts = {}

    total_records = 0

    total_populated_values = 0

    total_null_values = 0

    for table in LOAD_ORDER:

        columns = expected_schema[table]

        record_count = 0

        populated_values = 0

        null_values = 0

        for record in read_converted_rows(
            table,
            columns
        ):

            record_count += 1

            populated_values += sum(
                value is not None
                for value in record
            )

            null_values += sum(
                value is None
                for value in record
            )

        # Prevent unexpectedly empty source datasets.

        if record_count == 0:

            raise ValueError(
                f"Unexpected empty Silver dataset: {table}"
            )

        record_counts[table] = record_count

        total_records += record_count

        total_populated_values += populated_values

        total_null_values += null_values

        print(f"\n--- {table.upper()} ---")

        print("Columns:", len(columns))

        print("Converted records:", record_count)

        print("Populated values:", populated_values)

        print("SQL NULL values:", null_values)

        print("Conversion status: PASSED")

    print("\n--- Pre-Load Validation Summary ---")

    print("Verified tables:", len(record_counts))

    print("Converted records:", total_records)

    print(
        "Converted populated values:",
        total_populated_values
    )

    print(
        "Converted SQL NULL values:",
        total_null_values
    )

    print("Overall pre-load validation: PASSED")

    return record_counts

# ==========================================================
# FINANCIAL COLUMN CONFIGURATION
# ==========================================================

FINANCIAL_COLUMNS = {
    "claims": (
        "total_amount",
        "currency"
    ),
    "explanation_of_benefits": (
        "payment_amount",
        "payment_currency"
    )
}


# ==========================================================
# GENERATE SOURCE FILE FINGERPRINTS
# ==========================================================

def get_source_fingerprints():
    """
    Generate SHA-256 hashes for all Silver datasets.

    This helps detect source file changes between
    pre-load validation and transaction completion.
    """

    fingerprints = {}

    for table in LOAD_ORDER:

        path = SILVER_PATH / f"{table}.csv"

        with path.open("rb") as file:

            fingerprints[table] = hashlib.file_digest(
                file,
                "sha256"
            ).hexdigest()

    return fingerprints


# ==========================================================
# GENERATE BATCHES OF CONVERTED RECORDS
# ==========================================================

def generate_batches(records, batch_size):
    """
    Divide a record iterator into bounded batches.

    Batching reduces database round trips without
    loading the complete dataset into memory.
    """

    if batch_size <= 0:

        raise ValueError(
            "Batch size must be greater than zero"
        )

    iterator = iter(records)

    while True:

        batch = list(
            islice(iterator, batch_size)
        )

        if not batch:

            break

        yield batch


# ==========================================================
# EXECUTE PARAMETERIZED BULK INSERTION
# ==========================================================

def load_table(
    cursor,
    schema,
    table,
    columns,
    batch_size
):
    """
    Load one Silver table using parameterized
    bulk insertion.

    Returns:
        tuple:
            Actual inserted record count and source
            financial totals by currency.
    """

    column_names = [
        column["column_name"]
        for column in columns
    ]

    # Safely construct SQL identifiers.
    # Data values are passed separately.

    insert_query = sql.SQL(
        """
        INSERT INTO {}.{} ({})
        VALUES %s
        RETURNING 1
        """
    ).format(
        sql.Identifier(schema),
        sql.Identifier(table),
        sql.SQL(", ").join(
            sql.Identifier(column)
            for column in column_names
        )
    )

    records = read_converted_rows(
        table,
        columns
    )

    inserted_count = 0

    batch_count = 0

    financial_totals = defaultdict(Decimal)

    # Identify financial column positions.

    amount_index = None

    currency_index = None

    if table in FINANCIAL_COLUMNS:

        amount_column, currency_column = (
            FINANCIAL_COLUMNS[table]
        )

        amount_index = column_names.index(
            amount_column
        )

        currency_index = column_names.index(
            currency_column
        )

    # Use sufficient decimal precision for the
    # current dataset and reject inexact arithmetic.

    with localcontext() as context:

        context.prec = 50

        context.traps[Inexact] = True

        for batch in generate_batches(
            records,
            batch_size
        ):

            batch_count += 1

            # Execute one multi-row INSERT.
            # RETURNING 1 reports each inserted row.

            inserted_rows = execute_values(
                cursor,
                insert_query,
                batch,
                page_size=len(batch),
                fetch=True
            )

            actual_batch_count = len(inserted_rows)

            # Confirm every submitted row was inserted.

            if actual_batch_count != len(batch):

                raise ValueError(
                    f"{table}: Batch insertion count mismatch"
                )

            inserted_count += actual_batch_count

            # Collect exact source financial totals
            # from the records actually submitted.

            if amount_index is not None:

                for record in batch:

                    amount = record[amount_index]

                    currency = record[currency_index]

                    if amount is not None:

                        financial_totals[currency] += amount

    print(f"\n--- {table.upper()} ---")

    print("Batches processed:", batch_count)

    print("Records inserted:", inserted_count)

    print("Bulk insertion: PASSED")

    return inserted_count, dict(financial_totals)


# ==========================================================
# VERIFY TRANSACTIONAL RECORD COUNTS
# ==========================================================

def reconcile_loaded_records(
    cursor,
    schema,
    source_counts,
    inserted_counts
):
    """
    Compare source, inserted and database record counts
    before committing the transaction.
    """

    print("\n--- Transactional Record Reconciliation ---")

    total_database_records = 0

    for table in LOAD_ORDER:

        count_query = sql.SQL(
            "SELECT COUNT(*) FROM {}.{}"
        ).format(
            sql.Identifier(schema),
            sql.Identifier(table)
        )

        cursor.execute(count_query)

        database_count = cursor.fetchone()[0]

        source_count = source_counts[table]

        inserted_count = inserted_counts[table]

        # All three record counts must agree.

        if not (
            source_count
            == inserted_count
            == database_count
        ):

            raise ValueError(
                f"{table}: Database reconciliation failed"
            )

        total_database_records += database_count

        print(
            f"{table}: "
            f"source={source_count:,}, "
            f"inserted={inserted_count:,}, "
            f"database={database_count:,} "
            "- PASSED"
        )

    print(
        "Total database records:",
        total_database_records
    )

    print("Record reconciliation: PASSED")

    return total_database_records


# ==========================================================
# VERIFY TRANSACTIONAL FINANCIAL TOTALS
# ==========================================================

def reconcile_financial_totals(
    cursor,
    schema,
    source_financial_totals
):
    """
    Independently calculate financial totals inside
    PostgreSQL and compare them with the submitted
    Silver amounts.

    Reconciliation occurs before commit.
    """

    print("\n--- Transactional Financial Reconciliation ---")

    for table, fields in FINANCIAL_COLUMNS.items():

        amount_column, currency_column = fields

        query = sql.SQL(
            """
            SELECT {}, SUM({})
            FROM {}.{}
            WHERE {} IS NOT NULL
            GROUP BY {}
            ORDER BY {};
            """
        ).format(
            sql.Identifier(currency_column),
            sql.Identifier(amount_column),
            sql.Identifier(schema),
            sql.Identifier(table),
            sql.Identifier(amount_column),
            sql.Identifier(currency_column),
            sql.Identifier(currency_column)
        )

        cursor.execute(query)

        database_totals = dict(
            cursor.fetchall()
        )

        source_totals = (
            source_financial_totals[table]
        )

        # Compare exact financial values by currency.

        if source_totals != database_totals:

            raise ValueError(
                f"{table}: Financial reconciliation failed"
            )

        print(f"\n{table.upper()}")

        for currency in sorted(source_totals):

            print(
                f"{currency} source total: "
                f"{source_totals[currency]}"
            )

            print(
                f"{currency} database total: "
                f"{database_totals[currency]}"
            )

            print(
                f"{currency} financial variance: 0"
            )

        print("Financial reconciliation: PASSED")


# ==========================================================
# IMPLEMENT ATOMIC DATABASE LOADING
# ==========================================================

def run_database_load(
    expected_schema,
    source_counts,
    source_fingerprints,
    batch_size
):
    """
    Load all eight relational tables within one
    database transaction.

    If any insertion or reconciliation fails,
    the complete transaction is rolled back.
    """

    config = get_database_config()

    schema = config["schema"]

    inserted_counts = {}

    financial_totals = {}

    print("\n--- PostgreSQL Bulk Loading Pipeline ---")

    print("Batch size:", batch_size)

    with database_transaction() as connection:

        with connection.cursor() as cursor:

            # Avoid waiting indefinitely for another
            # transaction holding conflicting locks.

            cursor.execute(
                "SET LOCAL lock_timeout = '10s'"
            )

            # Lock target tables against concurrent
            # modifications during the initial load.

            target_tables = sql.SQL(", ").join(
                sql.SQL("{}.{}").format(
                    sql.Identifier(schema),
                    sql.Identifier(table)
                )
                for table in LOAD_ORDER
            )

            cursor.execute(
                sql.SQL(
                    "LOCK TABLE {} "
                    "IN SHARE ROW EXCLUSIVE MODE"
                ).format(target_tables)
            )

            # Verify that the actual database schema
            # matches the finalized relational model.

            verify_tables(
                cursor,
                schema,
                expected_schema
            )

            verify_columns(
                cursor,
                schema,
                expected_schema
            )

            verify_constraints(
                cursor,
                schema
            )

            verify_indexes(
                cursor,
                schema
            )

            # Day 17 performs an initial empty-table load.
            # Prevent accidental loading into populated
            # tables until upsert support is implemented.

            verify_record_counts(
                cursor,
                schema,
                expected_schema,
                expect_empty=True
            )

            # Execute parent-first bulk loading.

            for table in LOAD_ORDER:

                inserted_count, totals = load_table(
                    cursor=cursor,
                    schema=schema,
                    table=table,
                    columns=expected_schema[table],
                    batch_size=batch_size
                )

                inserted_counts[table] = inserted_count

                financial_totals[table] = totals

            # Reconcile record counts before commit.

            total_records = reconcile_loaded_records(
                cursor,
                schema,
                source_counts,
                inserted_counts
            )

            # Reconcile exact financial amounts.

            reconcile_financial_totals(
                cursor,
                schema,
                financial_totals
            )

            # Verify that Silver files have not changed
            # during validation and database loading.

            if (
                get_source_fingerprints()
                != source_fingerprints
            ):

                raise ValueError(
                    "Silver source files changed during loading"
                )

            print("\nSource file integrity: PASSED")

            print("Pre-commit reconciliation: PASSED")

    # The transaction context has successfully committed
    # and closed the PostgreSQL connection.

    print("\n--- Database Loading Summary ---")

    print("Tables loaded:", len(inserted_counts))

    print("Records committed:", total_records)

    print("Database transaction: COMMITTED")

    print("Database connection closed.")

    print("Overall PostgreSQL bulk loading: PASSED")

    return inserted_counts

# ==========================================================
# UPSERT CONFLICT KEY CONFIGURATION
# ==========================================================

# Reuse independently verified primary key definitions.
# This also supports the Observation component
# composite primary key.

CONFLICT_KEYS = {
    table: columns
    for table, columns in PRIMARY_KEYS.values()
}


# ==========================================================
# CONSTRUCT QUALIFIED SQL COLUMN EXPRESSIONS
# ==========================================================

def qualified_columns(alias, columns):
    """
    Construct safely quoted SQL column expressions.

    Example:
        target.patient_id, target.gender
    """

    return sql.SQL(", ").join(
        sql.SQL("{}.{}").format(
            sql.Identifier(alias),
            sql.Identifier(column)
        )
        for column in columns
    )


def build_key_relationship(
    left_alias,
    right_alias,
    key_columns
):
    """
    Construct a primary key equality relationship.

    Supports both single-column and composite keys.
    """

    return sql.SQL(" AND ").join(
        sql.SQL("{}.{} = {}.{}").format(
            sql.Identifier(left_alias),
            sql.Identifier(column),
            sql.Identifier(right_alias),
            sql.Identifier(column)
        )
        for column in key_columns
    )

# ==========================================================
# CREATE TEMPORARY UPSERT STAGING TABLE
# ==========================================================

def create_upsert_staging_table(
    cursor,
    schema,
    table,
    key_columns
):
    """
    Create a temporary table matching the target
    PostgreSQL column definitions.

    A primary key prevents duplicate incoming
    resource identifiers.
    """

    # Generate a unique name for this loading operation.

    staging_table = (
        f"upsert_{table}_{uuid4().hex[:12]}"
    )

    target = sql.Identifier(
        schema,
        table
    )

    primary_key = sql.SQL(", ").join(
        sql.Identifier(column)
        for column in key_columns
    )

    query = sql.SQL(
        """
        CREATE TEMP TABLE {} (
            LIKE {},
            PRIMARY KEY ({})
        )
        ON COMMIT DROP;
        """
    ).format(
        sql.Identifier(staging_table),
        target,
        primary_key
    )

    cursor.execute(query)

    return staging_table


# ==========================================================
# BULK LOAD INCOMING RECORDS INTO TEMPORARY STAGING
# ==========================================================

def stage_upsert_records(
    cursor,
    staging_table,
    column_names,
    records,
    batch_size
):
    """
    Load incoming records into the temporary
    PostgreSQL staging table.

    Returns:
        int: Number of staged records.
    """

    staging_identifier = sql.Identifier(
        "pg_temp",
        staging_table
    )

    insert_query = sql.SQL(
        """
        INSERT INTO {} ({})
        VALUES %s
        RETURNING 1
        """
    ).format(
        staging_identifier,
        sql.SQL(", ").join(
            sql.Identifier(column)
            for column in column_names
        )
    )

    staged_count = 0

    for batch in generate_batches(
        records,
        batch_size
    ):

        results = execute_values(
            cursor,
            insert_query,
            batch,
            page_size=len(batch),
            fetch=True
        )

        actual_count = len(results)

        if actual_count != len(batch):

            raise ValueError(
                "Temporary staging record count mismatch"
            )

        staged_count += actual_count

    return staged_count

# ==========================================================
# CLASSIFY INCOMING UPSERT RECORDS
# ==========================================================

def classify_upsert_records(
    cursor,
    schema,
    table,
    staging_table,
    key_columns,
    update_columns
):
    """
    Independently classify incoming records as:

        New:
            Primary key does not exist.

        Changed:
            Primary key exists, but values differ.

        Unchanged:
            Primary key and all values match.
    """

    target = sql.Identifier(
        schema,
        table
    )

    staging = sql.Identifier(
        "pg_temp",
        staging_table
    )

    relationship = build_key_relationship(
        "target",
        "incoming",
        key_columns
    )

    # The first primary key column cannot be NULL
    # for an existing target record.

    target_key = sql.SQL("target.{}").format(
        sql.Identifier(key_columns[0])
    )

    target_values = qualified_columns(
        "target",
        update_columns
    )

    incoming_values = qualified_columns(
        "incoming",
        update_columns
    )

    # IS DISTINCT FROM provides NULL-safe comparison.
    # It treats two NULL values as equivalent.

    difference = sql.SQL(
        "ROW({}) IS DISTINCT FROM ROW({})"
    ).format(
        target_values,
        incoming_values
    )

    query = sql.SQL(
        """
        SELECT
            COUNT(*),

            COUNT(*) FILTER (
                WHERE {} IS NULL
            ),

            COUNT(*) FILTER (
                WHERE {} IS NOT NULL
                  AND ({})
            ),

            COUNT(*) FILTER (
                WHERE {} IS NOT NULL
                  AND NOT ({})
            )

        FROM {} AS incoming

        LEFT JOIN {} AS target
            ON {};
        """
    ).format(
        target_key,
        target_key,
        difference,
        target_key,
        difference,
        staging,
        target,
        relationship
    )

    cursor.execute(query)

    (
        source_count,
        inserted_count,
        updated_count,
        unchanged_count
    ) = cursor.fetchone()

    if source_count != (
        inserted_count
        + updated_count
        + unchanged_count
    ):

        raise ValueError(
            f"{table}: Upsert classification failed"
        )

    return {
        "source": source_count,
        "inserted": inserted_count,
        "updated": updated_count,
        "unchanged": unchanged_count
    }

# ==========================================================
# EXECUTE PARAMETERIZED POSTGRESQL UPSERT
# ==========================================================

def execute_upsert(
    cursor,
    schema,
    table,
    staging_table,
    column_names,
    key_columns,
    update_columns
):
    """
    Insert new records and update changed records.

    Identical existing records remain unchanged.
    """

    target = sql.Identifier(
        schema,
        table
    )

    staging = sql.Identifier(
        "pg_temp",
        staging_table
    )

    insert_columns = sql.SQL(", ").join(
        sql.Identifier(column)
        for column in column_names
    )

    incoming_columns = qualified_columns(
        "incoming",
        column_names
    )

    conflict_columns = sql.SQL(", ").join(
        sql.Identifier(column)
        for column in key_columns
    )

    # Primary key values are excluded from updates.

    assignments = sql.SQL(", ").join(
        sql.SQL("{} = EXCLUDED.{}").format(
            sql.Identifier(column),
            sql.Identifier(column)
        )
        for column in update_columns
    )

    target_values = qualified_columns(
        "target",
        update_columns
    )

    excluded_values = sql.SQL(", ").join(
        sql.SQL("EXCLUDED.{}").format(
            sql.Identifier(column)
        )
        for column in update_columns
    )

    query = sql.SQL(
        """
        WITH affected AS (

            INSERT INTO {} AS target ({})

            SELECT {}
            FROM {} AS incoming
            WHERE TRUE

            ON CONFLICT ({})
            DO UPDATE SET {}

            WHERE ROW({})
                IS DISTINCT FROM ROW({})

            RETURNING 1

        )

        SELECT COUNT(*)
        FROM affected;
        """
    ).format(
        target,
        insert_columns,
        incoming_columns,
        staging,
        conflict_columns,
        assignments,
        target_values,
        excluded_values
    )

    cursor.execute(query)

    # RETURNING includes inserted and updated rows.
    # Unchanged rows are not returned.

    affected_count = cursor.fetchone()[0]

    return affected_count

# ==========================================================
# VERIFY UPSERTED RECORD VALUES
# ==========================================================

def verify_upserted_records(
    cursor,
    schema,
    table,
    staging_table,
    key_columns,
    update_columns
):
    """
    Verify that all incoming records now exist
    in PostgreSQL with matching column values.
    """

    relationship = build_key_relationship(
        "target",
        "incoming",
        key_columns
    )

    target_values = qualified_columns(
        "target",
        update_columns
    )

    incoming_values = qualified_columns(
        "incoming",
        update_columns
    )

    query = sql.SQL(
        """
        SELECT COUNT(*)

        FROM {} AS incoming

        JOIN {} AS target
            ON {}

        WHERE ROW({})
            IS NOT DISTINCT FROM ROW({});
        """
    ).format(
        sql.Identifier("pg_temp", staging_table),
        sql.Identifier(schema, table),
        relationship,
        target_values,
        incoming_values
    )

    cursor.execute(query)

    return cursor.fetchone()[0]

# ==========================================================
# VERIFY UPSERT FINANCIAL TOTALS
# ==========================================================

def reconcile_upsert_financial_totals(
    cursor,
    schema,
    table,
    staging_table,
    key_columns
):
    """
    Compare incoming financial totals against the
    corresponding upserted database records.

    Reconciliation considers incoming records only,
    allowing unrelated existing records to be retained.
    """

    if table not in FINANCIAL_COLUMNS:

        return

    amount_column, currency_column = (
        FINANCIAL_COLUMNS[table]
    )

    staging = sql.Identifier(
        "pg_temp",
        staging_table
    )

    target = sql.Identifier(
        schema,
        table
    )

    # Calculate incoming monetary totals.

    source_query = sql.SQL(
        """
        SELECT {}, SUM({})
        FROM {}
        WHERE {} IS NOT NULL
        GROUP BY {};
        """
    ).format(
        sql.Identifier(currency_column),
        sql.Identifier(amount_column),
        staging,
        sql.Identifier(amount_column),
        sql.Identifier(currency_column)
    )

    cursor.execute(source_query)

    source_totals = dict(
        cursor.fetchall()
    )

    # Match the incoming primary keys to their
    # corresponding committed-target values.

    relationship = build_key_relationship(
        "target",
        "incoming",
        key_columns
    )

    target_query = sql.SQL(
        """
        SELECT
            target.{},
            SUM(target.{})

        FROM {} AS incoming

        JOIN {} AS target
            ON {}

        WHERE target.{} IS NOT NULL

        GROUP BY target.{};
        """
    ).format(
        sql.Identifier(currency_column),
        sql.Identifier(amount_column),
        staging,
        target,
        relationship,
        sql.Identifier(amount_column),
        sql.Identifier(currency_column)
    )

    cursor.execute(target_query)

    database_totals = dict(
        cursor.fetchall()
    )

    if source_totals != database_totals:

        raise ValueError(
            f"{table}: Upsert financial reconciliation failed"
        )

    print(f"\n--- {table.upper()} Financial Reconciliation ---")

    for currency in sorted(source_totals):

        print(
            f"{currency} incoming total: "
            f"{source_totals[currency]}"
        )

        print(
            f"{currency} database total: "
            f"{database_totals[currency]}"
        )

        print(
            f"{currency} financial variance: 0"
        )

    print("Upsert financial reconciliation: PASSED")

# ==========================================================
# REUSABLE TABLE UPSERT PIPELINE
# ==========================================================

def upsert_table(
    cursor,
    schema,
    table,
    columns,
    batch_size,
    records=None
):
    """
    Execute the complete upsert process for one table.

    Responsibilities:
        1. Lock the target table.
        2. Create temporary staging.
        3. Load incoming records.
        4. Classify record changes.
        5. Execute PostgreSQL upsert.
        6. Verify affected records.
        7. Reconcile final record counts.
    """

    if batch_size <= 0:

        raise ValueError(
            "Batch size must be greater than zero"
        )

    column_names = [
        column["column_name"]
        for column in columns
    ]

    key_columns = CONFLICT_KEYS[table]

    update_columns = [
        column
        for column in column_names
        if column not in key_columns
    ]

    # Prevent concurrent database writers from
    # changing the classification results.

    cursor.execute(
        sql.SQL(
            "LOCK TABLE {} "
            "IN SHARE ROW EXCLUSIVE MODE"
        ).format(
            sql.Identifier(schema, table)
        )
    )

    count_query = sql.SQL(
        "SELECT COUNT(*) FROM {}"
    ).format(
        sql.Identifier(schema, table)
    )

    cursor.execute(count_query)

    original_count = cursor.fetchone()[0]

    # Create temporary staging.

    staging_table = create_upsert_staging_table(
        cursor,
        schema,
        table,
        key_columns
    )

    # Use Silver records by default. An optional
    # record iterator supports isolated testing.

    if records is None:

        records = read_converted_rows(
            table,
            columns
        )

    staged_count = stage_upsert_records(
        cursor,
        staging_table,
        column_names,
        records,
        batch_size
    )

    # Classify incoming records before modification.

    statistics = classify_upsert_records(
        cursor,
        schema,
        table,
        staging_table,
        key_columns,
        update_columns
    )

    if staged_count != statistics["source"]:

        raise ValueError(
            f"{table}: Staging reconciliation failed"
        )

    # Insert new records and update changed records.

    affected_count = execute_upsert(
        cursor,
        schema,
        table,
        staging_table,
        column_names,
        key_columns,
        update_columns
    )

    expected_affected = (
        statistics["inserted"]
        + statistics["updated"]
    )

    if affected_count != expected_affected:

        raise ValueError(
            f"{table}: Affected record count mismatch"
        )

    # Verify every submitted record now matches
    # its corresponding database record.

    verified_count = verify_upserted_records(
        cursor,
        schema,
        table,
        staging_table,
        key_columns,
        update_columns
    )

    if verified_count != staged_count:

        raise ValueError(
            f"{table}: Post-upsert verification failed"
        )

    # Existing records are retained. Only inserted
    # records should increase the database count.

    cursor.execute(count_query)

    final_count = cursor.fetchone()[0]

    expected_final = (
        original_count
        + statistics["inserted"]
    )

    if final_count != expected_final:

        raise ValueError(
            f"{table}: Final database count mismatch"
        )

    statistics["original"] = original_count

    statistics["final"] = final_count

    statistics["verified"] = verified_count

    # Reconcile incoming financial values before removing
    # the temporary staging table.

    reconcile_upsert_financial_totals(
        cursor,
        schema,
        table,
        staging_table,
        key_columns
    )

    # Remove only the temporary staging table.
    # Permanent target tables are never dropped.

    cursor.execute(
        sql.SQL("DROP TABLE {}").format(
            sql.Identifier(
                "pg_temp",
                staging_table
            )
        )
    )

    print(f"\n--- {table.upper()} UPSERT ---")

    print("Source records:", statistics["source"])

    print("Inserted records:", statistics["inserted"])

    print("Updated records:", statistics["updated"])

    print("Unchanged records:", statistics["unchanged"])

    print("Affected records:", affected_count)

    print("Verified records:", verified_count)

    print("Final database records:", final_count)

    print("Table upsert reconciliation: PASSED")

    return statistics

# ==========================================================
# IMPLEMENT COMPLETE TRANSACTIONAL UPSERT PIPELINE
# ==========================================================

def run_database_upsert(
    expected_schema,
    source_counts,
    source_fingerprints,
    batch_size
):
    """
    Execute upserts across all eight healthcare tables.

    The complete operation is performed within
    one database transaction.
    """

    config = get_database_config()

    schema = config["schema"]

    upsert_results = {}

    print("\n--- PostgreSQL Upsert Pipeline ---")

    print("Batch size:", batch_size)

    print("Loading mode: UPSERT")

    with database_transaction() as connection:

        with connection.cursor() as cursor:

            # Prevent indefinite waiting for database locks.

            cursor.execute(
                "SET LOCAL lock_timeout = '10s'"
            )

            # Lock all target tables in dependency order.

            target_tables = sql.SQL(", ").join(
                sql.Identifier(schema, table)
                for table in LOAD_ORDER
            )

            cursor.execute(
                sql.SQL(
                    "LOCK TABLE {} "
                    "IN SHARE ROW EXCLUSIVE MODE"
                ).format(target_tables)
            )

            # Verify the existing database schema.

            verify_tables(
                cursor,
                schema,
                expected_schema
            )

            verify_columns(
                cursor,
                schema,
                expected_schema
            )

            verify_constraints(
                cursor,
                schema
            )

            verify_indexes(
                cursor,
                schema
            )

            # Execute parent-first upserts.

            for table in LOAD_ORDER:

                result = upsert_table(
                    cursor=cursor,
                    schema=schema,
                    table=table,
                    columns=expected_schema[table],
                    batch_size=batch_size
                )

                # Reconcile incoming records against
                # pre-load validation counts.

                if result["source"] != source_counts[table]:

                    raise ValueError(
                        f"{table}: Source count mismatch"
                    )

                upsert_results[table] = result

            # ----------------------------------------------
            # Calculate aggregate upsert statistics
            # ----------------------------------------------

            total_source = sum(
                result["source"]
                for result in upsert_results.values()
            )

            total_inserted = sum(
                result["inserted"]
                for result in upsert_results.values()
            )

            total_updated = sum(
                result["updated"]
                for result in upsert_results.values()
            )

            total_unchanged = sum(
                result["unchanged"]
                for result in upsert_results.values()
            )

            total_original = sum(
                result["original"]
                for result in upsert_results.values()
            )

            total_final = sum(
                result["final"]
                for result in upsert_results.values()
            )

            total_verified = sum(
                result["verified"]
                for result in upsert_results.values()
            )

            # Existing records absent from incoming
            # files are retained.

            total_retained = sum(
                result["original"]
                - result["updated"]
                - result["unchanged"]
                for result in upsert_results.values()
            )

            # ----------------------------------------------
            # Verify overall record classification
            # ----------------------------------------------

            if total_source != (
                total_inserted
                + total_updated
                + total_unchanged
            ):

                raise ValueError(
                    "Overall upsert classification mismatch"
                )

            if total_verified != total_source:

                raise ValueError(
                    "Overall upsert verification failed"
                )

            # Only newly inserted records increase
            # the committed database inventory.

            if total_final != (
                total_original + total_inserted
            ):

                raise ValueError(
                    "Overall database count mismatch"
                )

            # Verify incoming records plus retained
            # existing records equal final inventory.

            if total_final != (
                total_source + total_retained
            ):

                raise ValueError(
                    "Existing-record retention mismatch"
                )

            # ----------------------------------------------
            # Verify final database counts independently
            # ----------------------------------------------

            actual_database_count = verify_record_counts(
                cursor,
                schema,
                expected_schema,
                expect_empty=False
            )

            if actual_database_count != total_final:

                raise ValueError(
                    "Final database reconciliation failed"
                )

            # ----------------------------------------------
            # Verify Silver source file integrity
            # ----------------------------------------------

            if (
                get_source_fingerprints()
                != source_fingerprints
            ):

                raise ValueError(
                    "Silver files changed during upsert"
                )

            print("\nSource file integrity: PASSED")

            print("Pre-commit upsert reconciliation: PASSED")

    # The complete transaction has been committed.

    print("\n--- PostgreSQL Upsert Summary ---")

    print("Tables processed:", len(upsert_results))

    print("Incoming records:", total_source)

    print("Original database records:", total_original)

    print("Inserted records:", total_inserted)

    print("Updated records:", total_updated)

    print("Unchanged records:", total_unchanged)

    print("Retained existing records:", total_retained)

    print("Verified incoming records:", total_verified)

    print("Final database records:", total_final)

    print("Database transaction: COMMITTED")

    print("Database connection closed.")

    print("Overall PostgreSQL upsert: PASSED")

    return upsert_results

# ==========================================================
# MAIN PIPELINE
# ==========================================================

def main():
    """
    Execute one of three loading operations:

        Default:
            Pre-load validation only.

        --execute:
            Initial empty-table loading.

        --execute --upsert:
            Insert new and update changed records.
    """

    parser = argparse.ArgumentParser(
        description="Load Silver datasets into PostgreSQL"
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute actual PostgreSQL loading"
    )

    parser.add_argument(
        "--upsert",
        action="store_true",
        help="Enable idempotent upsert loading"
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Number of records per insertion batch"
    )

    args = parser.parse_args()

    # Validate command-line options.

    if args.batch_size <= 0:

        parser.error(
            "Batch size must be greater than zero"
        )

    if args.upsert and not args.execute:

        parser.error(
            "--upsert requires --execute"
        )

    expected_schema = load_expected_schema()

    # Capture source fingerprints before validation.

    fingerprints = (
        get_source_fingerprints()
        if args.execute
        else None
    )

    source_counts = validate_silver_datasets(
        expected_schema
    )

    # Default mode performs validation only.

    if not args.execute:

        print("\nPre-load validation complete.")

        print("No database records have been inserted.")

        return

    try:

        if args.upsert:

            # Execute idempotent upsert loading.

            run_database_upsert(
                expected_schema=expected_schema,
                source_counts=source_counts,
                source_fingerprints=fingerprints,
                batch_size=args.batch_size
            )

        else:

            # Preserve the original empty-table
            # initial loading functionality.

            run_database_load(
                expected_schema=expected_schema,
                source_counts=source_counts,
                source_fingerprints=fingerprints,
                batch_size=args.batch_size
            )

    except psycopg2.Error as error:

        raise RuntimeError(
            f"Database loading failed. "
            f"SQLSTATE: {error.pgcode}. "
            f"Constraint: {error.diag.constraint_name}"
        ) from None

if __name__ == "__main__":

    main()