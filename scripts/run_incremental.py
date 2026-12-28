"""
Healthcare FHIR Data Engineering Pipeline

Day 19: Incremental Pipeline Execution

Responsibilities:
    - Acquire an exclusive incremental execution lock.
    - Detect pending source files.
    - Register processing attempts.
    - Refresh staging and Silver datasets when required.
    - Execute transactional PostgreSQL upserts.
    - Perform independent data reconciliation.
    - Register successful or failed processing checkpoints.
    - Skip unchanged source datasets.
"""

import argparse
import csv
import subprocess
import sys

from psycopg2 import sql

from scripts.database import (
    get_connection,
    get_database_config,
)

from scripts.incremental import (
    PROJECT_ROOT,
    build_source_manifest,
    verify_source_manifest,
    load_tracking_records,
    classify_source_files,
    verify_classifications,
    select_pending_files,
    report_source_manifest,
    report_incremental_assessment,
    register_pending_files,
    mark_pending_files_success,
    mark_pending_files_failed,
)

from scripts.verify_incremental_staging import (
    load_expected_lineage,
)

from scripts.verify_database_data import (
    TABLE_PRIMARY_KEYS,
    SILVER_PATH,
)

from scripts.load import get_source_fingerprints


# ============================================================
# Pipeline Configuration
# ============================================================

# PostgreSQL advisory lock identifier reserved for the
# incremental pipeline runner.
INCREMENTAL_LOCK_ID = 1902026

# Preserve parent-to-child transformation dependencies.
TRANSFORMATION_MODULES = (
    "scripts.transform_patients",
    "scripts.transform_encounters",
    "scripts.transform_observations",
    "scripts.transform_conditions",
    "scripts.transform_procedures",
    "scripts.transform_claims",
    "scripts.transform_explanation_of_benefits",
)

# Support large FHIR fields stored inside CSV cells.
csv.field_size_limit(100 * 1024 * 1024)


# ============================================================
# Pipeline Execution Lock
# ============================================================

def acquire_pipeline_lock(connection):
    """
    Acquire a session-level PostgreSQL advisory lock.

    The lock remains active across transaction commits and
    is released when the database connection closes.
    """

    with connection:

        with connection.cursor() as cursor:

            cursor.execute(
                """
                SELECT pg_try_advisory_lock(%s::bigint)
                """,
                (INCREMENTAL_LOCK_ID,),
            )

            lock_acquired = cursor.fetchone()[0]

    if not lock_acquired:
        raise RuntimeError(
            "Another incremental pipeline execution is active."
        )

    print("Incremental execution lock: ACQUIRED")


# ============================================================
# Pipeline Stage Execution
# ============================================================

def run_pipeline_stage(module_name, *arguments):
    """
    Execute an existing pipeline module using the current
    Python virtual environment.

    Stop processing if the module returns a non-zero
    execution status.
    """

    print(
        f"\n--- Executing {module_name} ---",
        flush=True,
    )

    command = [
        sys.executable,
        "-m",
        module_name,
        *arguments,
    ]

    subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        check=True,
    )

    print(f"{module_name}: PASSED")


# ============================================================
# Existing Database Key Preservation
# ============================================================

def verify_existing_keys_retained(connection):
    """
    Confirm that every existing database primary key is
    still represented in the refreshed Silver datasets.

    The current pipeline does not implement record deletion
    or deactivation. Therefore, incompatible source snapshots
    must be rejected before database loading.
    """

    schema = get_database_config()["schema"]

    total_verified_keys = 0

    print("\n--- Existing Database Key Preservation ---")

    with connection:

        with connection.cursor() as cursor:

            for table, primary_keys in TABLE_PRIMARY_KEYS.items():

                source_keys = set()

                silver_file = SILVER_PATH / f"{table}.csv"

                # Collect Silver primary keys.
                with silver_file.open(
                    "r",
                    encoding="utf-8-sig",
                    newline="",
                ) as source_file:

                    reader = csv.DictReader(
                        source_file,
                        strict=True,
                    )

                    if not reader.fieldnames:
                        raise ValueError(
                            "Silver dataset header is missing."
                        )

                    if not set(primary_keys).issubset(
                        reader.fieldnames
                    ):
                        raise ValueError(
                            "Silver primary key columns are missing."
                        )

                    for record in reader:

                        key = tuple(
                            record[column]
                            for column in primary_keys
                        )

                        if any(
                            value is None or value == ""
                            for value in key
                        ):
                            raise ValueError(
                                "Invalid Silver primary key."
                            )

                        if key in source_keys:
                            raise ValueError(
                                "Duplicate Silver primary key."
                            )

                        source_keys.add(key)

                # Retrieve existing PostgreSQL primary keys.
                selected_columns = sql.SQL(", ").join(
                    sql.SQL("{}::TEXT").format(
                        sql.Identifier(column)
                    )
                    for column in primary_keys
                )

                query = sql.SQL(
                    "SELECT {} FROM {}.{}"
                ).format(
                    selected_columns,
                    sql.Identifier(schema),
                    sql.Identifier(table),
                )

                cursor.execute(query)

                verified_keys = 0
                missing_keys = 0

                while True:

                    records = cursor.fetchmany(1000)

                    if not records:
                        break

                    for key in records:

                        verified_keys += 1

                        if tuple(key) not in source_keys:
                            missing_keys += 1

                print(
                    f"{table}: {verified_keys} existing keys, "
                    f"{missing_keys} missing"
                )

                if missing_keys:
                    raise RuntimeError(
                        "Existing database keys are absent "
                        "from the refreshed Silver dataset."
                    )

                total_verified_keys += verified_keys

    print(f"Total existing keys verified: {total_verified_keys}")
    print("Existing database key preservation: PASSED")


# ============================================================
# Complete Snapshot Refresh
# ============================================================

def refresh_source_snapshot():
    """
    Refresh the complete source snapshot when incremental
    processing is required.

    Complete refreshes preserve cross-file resource
    dependencies and the existing relational model.
    """

    # Validate the current Bronze file structure.
    load_expected_lineage()

    # Refresh Bronze-to-Staging extraction.
    run_pipeline_stage(
        "scripts.json_to_table"
    )

    # Independently verify the current staging dataset.
    run_pipeline_stage(
        "scripts.verify_incremental_staging"
    )

    # Execute Silver transformations in dependency order.
    for module_name in TRANSFORMATION_MODULES:

        run_pipeline_stage(module_name)

    # Independently reconcile Silver data.
    run_pipeline_stage(
        "scripts.verify_silver"
    )

    print("\nSnapshot refresh: PASSED")


# ============================================================
# Incremental Pipeline Execution
# ============================================================

def execute_incremental_pipeline(batch_size):
    """
    Identify pending files and execute the incremental
    processing lifecycle.
    """

    connection = get_connection(read_only=False)

    try:

        # Prevent overlapping incremental pipeline executions.
        acquire_pipeline_lock(connection)

        # Discover current source files.
        manifest = build_source_manifest()

        report_source_manifest(manifest)

        # Retrieve existing source processing checkpoints.
        with connection:

            with connection.cursor() as cursor:

                tracking_records = load_tracking_records(
                    cursor
                )

        # Classify current source files.
        classifications = classify_source_files(
            manifest,
            tracking_records,
        )

        verify_classifications(
            manifest,
            classifications,
        )

        pending_files = select_pending_files(
            manifest,
            classifications,
        )

        report_incremental_assessment(
            manifest,
            tracking_records,
            classifications,
            pending_files,
        )

        # Missing source files require investigation because
        # the current pipeline does not implement deletions.
        if classifications["MISSING"]:
            raise RuntimeError(
                "Missing source files require investigation."
            )

        # Preserve compatibility with the existing extractor,
        # which processes top-level Bronze files only.
        if any("/" in name for name in manifest):
            raise RuntimeError(
                "Nested Bronze source files are not supported."
            )

        # Skip processing when every source file is unchanged.
        if not pending_files:

            verify_source_manifest(manifest)

            print("\n--- Incremental Execution Summary ---")
            print("Files requiring processing: 0")
            print(
                f"Files skipped: "
                f"{len(classifications['UNCHANGED'])}"
            )
            print("Snapshot refresh: SKIPPED")
            print("PostgreSQL upsert: SKIPPED")
            print("Overall incremental execution: PASSED")

            return

        # Register processing attempts in a committed transaction.
        with connection:

            with connection.cursor() as cursor:

                registered_attempts = register_pending_files(
                    cursor,
                    pending_files,
                )

        print(
            f"\nProcessing attempts registered: "
            f"{len(registered_attempts)}"
        )

        failure_code = "PROCESSING_FAILED"

        try:

            # Verify that source files remain stable before
            # starting extraction and transformation.
            failure_code = "SOURCE_CHANGED"

            verify_source_manifest(manifest)

            # Refresh staging and Silver datasets.
            failure_code = "VALIDATION_FAILED"

            refresh_source_snapshot()

            # Preserve previously committed database keys.
            verify_existing_keys_retained(connection)

            # Capture Silver fingerprints before database loading.
            silver_fingerprints = get_source_fingerprints()

            # Recheck the original Bronze source manifest.
            failure_code = "SOURCE_CHANGED"

            verify_source_manifest(manifest)

            # Execute the existing transactional upsert loader.
            failure_code = "LOAD_FAILED"

            run_pipeline_stage(
                "scripts.load",
                "--execute",
                "--upsert",
                "--batch-size",
                str(batch_size),
            )

            # Independently reconcile committed PostgreSQL data.
            failure_code = "RECONCILIATION_FAILED"

            run_pipeline_stage(
                "scripts.verify_database_data"
            )

            # Confirm that Silver files remained unchanged.
            failure_code = "SOURCE_CHANGED"

            if get_source_fingerprints() != silver_fingerprints:
                raise RuntimeError(
                    "Silver source files changed during processing."
                )

            # Perform final Bronze source integrity verification.
            verify_source_manifest(manifest)

            # Only now register successful source checkpoints.
            failure_code = "PROCESSING_FAILED"

            with connection:

                with connection.cursor() as cursor:

                    successful_count = mark_pending_files_success(
                        cursor,
                        pending_files,
                        registered_attempts,
                    )

        except BaseException:

            # Record failed processing attempts if possible.
            # Previously successful checkpoints are preserved.
            try:

                with connection:

                    with connection.cursor() as cursor:

                        failed_count = mark_pending_files_failed(
                            cursor,
                            pending_files,
                            registered_attempts,
                            failure_code,
                        )

                print(
                    f"\nFailed processing attempts recorded: "
                    f"{failed_count}"
                )

            except Exception:

                print(
                    "Failure checkpoint could not be recorded. "
                    "Inspect processing statuses before retrying."
                )

            print(f"Failure category: {failure_code}")

            print(
                "Healthcare loading may already have committed. "
                "Use reconciliation and idempotent retry "
                "to recover safely."
            )

            raise

        # Successful checkpoints have now been committed.
        print("\n--- Incremental Execution Summary ---")

        print(f"Discovered source files: {len(manifest)}")
        print(f"Files requiring processing: {len(pending_files)}")
        print(
            f"Files skipped: "
            f"{len(classifications['UNCHANGED'])}"
        )

        print(f"Successful source files: {successful_count}")
        print("Failed source files: 0")
        print("Snapshot refresh: PASSED")
        print("PostgreSQL upsert: PASSED")
        print("Independent reconciliation: PASSED")
        print("Source checkpoint transaction: COMMITTED")
        print("Overall incremental execution: PASSED")

    finally:

        # Closing the connection also releases the session lock.
        connection.close()

        print("\nDatabase connection closed.")
        print("Incremental execution lock session closed.")


# ============================================================
# Command-Line Interface
# ============================================================

def main():
    """
    Configure and execute incremental ingestion.
    """

    parser = argparse.ArgumentParser(
        description="Healthcare FHIR incremental execution."
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute actual incremental processing.",
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="PostgreSQL upsert batch size.",
    )

    args = parser.parse_args()

    if not args.execute:
        parser.error(
            "--execute is required. "
            "Use scripts.incremental for read-only assessment."
        )

    if args.batch_size <= 0:
        parser.error(
            "Batch size must be greater than zero."
        )

    execute_incremental_pipeline(
        args.batch_size
    )


if __name__ == "__main__":
    main()