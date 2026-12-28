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
from contextlib import nullcontext

from scripts.pipeline_logging import PipelineRun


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
def stage_context(run, stage_name):
    """
    Provide structured stage logging when a PipelineRun
    instance is supplied.

    Otherwise, provide an ordinary context manager to
    preserve compatibility with standalone execution.
    """

    if run is None:
        return nullcontext({})

    return run.stage(stage_name)

# ============================================================
# Pipeline Stage Execution
# ============================================================

def run_pipeline_stage(
    module_name,
    *arguments,
    run=None,
):
    """
    Execute an existing pipeline module and record its
    execution status and duration.
    """

    stage_name = module_name.rsplit(".", 1)[-1]

    with stage_context(run, stage_name):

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

def refresh_source_snapshot(run=None):
    """
    Refresh the complete source snapshot and log
    individual processing stages.
    """

    # Validate the current Bronze source structure.
    with stage_context(
        run,
        "source_structure_validation",
    ):

        load_expected_lineage()

    # Execute Bronze-to-Staging extraction.
    run_pipeline_stage(
        "scripts.json_to_table",
        run=run,
    )

    # Verify live staging records.
    run_pipeline_stage(
        "scripts.verify_incremental_staging",
        run=run,
    )

    # Execute and log each Silver transformation.
    for module_name in TRANSFORMATION_MODULES:

        run_pipeline_stage(
            module_name,
            run=run,
        )

    # Independently verify Silver data.
    run_pipeline_stage(
        "scripts.verify_silver",
        run=run,
    )

    print("\nSnapshot refresh: PASSED")

# ============================================================
# Skipped Processing Stages
# ============================================================

def log_skipped_processing(run):
    """
    Record all processing stages that were skipped because
    no source files required processing.
    """

    if run is None:
        return

    processing_stages = (
        "checkpoint_registration",
        "source_structure_validation",
        "json_to_table",
        "verify_incremental_staging",
        *(
            module_name.rsplit(".", 1)[-1]
            for module_name in TRANSFORMATION_MODULES
        ),
        "verify_silver",
        "existing_key_preservation",
        "pre_load_integrity",
        "load",
        "verify_database_data",
        "post_load_integrity",
        "checkpoint_completion",
    )

    for stage_name in processing_stages:

        run.skip_stage(
            stage_name,
            reason_code="NO_PENDING_FILES",
        )


# ============================================================
# Incremental Pipeline Execution
# ============================================================

def execute_incremental_pipeline(
    batch_size,
    run=None,
):
    """
    Execute incremental processing with optional structured
    pipeline logging and stage-level execution metrics.
    """

    connection = None

    try:

        # ====================================================
        # Database Connection
        # ====================================================

        with stage_context(
            run,
            "database_connection",
        ):

            connection = get_connection(
                read_only=False
            )


        # ====================================================
        # Pipeline Execution Lock
        # ====================================================

        with stage_context(
            run,
            "execution_lock",
        ):

            acquire_pipeline_lock(connection)


        # ====================================================
        # Incremental Source Assessment
        # ====================================================

        with stage_context(
            run,
            "source_assessment",
        ) as metrics:

            # Discover and fingerprint source files.
            manifest = build_source_manifest()

            report_source_manifest(manifest)

            # Retrieve PostgreSQL source checkpoints.
            with connection:

                with connection.cursor() as cursor:

                    tracking_records = (
                        load_tracking_records(cursor)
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

            # Record operational source metrics.
            metrics.update({
                "source_files": len(manifest),
                "tracked_files": len(tracking_records),
                "new_files": len(classifications["NEW"]),
                "modified_files": len(classifications["MODIFIED"]),
                "unchanged_files": len(classifications["UNCHANGED"]),
                "retry_files": len(classifications["RETRY"]),
                "missing_files": len(classifications["MISSING"]),
                "pending_files": len(pending_files),
            })

            if run is not None:

                run.metrics.update(metrics)

            # Missing files require investigation.
            if classifications["MISSING"]:
                raise RuntimeError(
                    "Missing source files require investigation."
                )

            # Preserve existing extractor compatibility.
            if any("/" in name for name in manifest):
                raise RuntimeError(
                    "Nested Bronze source files are not supported."
                )


        # ====================================================
        # Source Manifest Verification
        # ====================================================

        with stage_context(
            run,
            "source_manifest_verification",
        ):

            verify_source_manifest(manifest)


        # ====================================================
        # Unchanged Dataset Handling
        # ====================================================

        if not pending_files:

            log_skipped_processing(run)

            if run is not None:

                run.metrics.update({
                    "checkpointed_files": 0,
                    "skipped_files": len(manifest),
                    "snapshot_refreshed": False,
                })

                run.set_outcome("SKIPPED")

            print("\n--- Incremental Execution Summary ---")
            print("Files requiring processing: 0")
            print(f"Files skipped: {len(manifest)}")
            print("Snapshot refresh: SKIPPED")
            print("PostgreSQL upsert: SKIPPED")
            print("Overall incremental execution: PASSED")

            return


        # ====================================================
        # Processing Lifecycle
        # ====================================================

        registered_attempts = {}

        registration_committed = False

        checkpoints_committed = False

        failure_code = "PROCESSING_FAILED"

        try:

            # ================================================
            # Register Processing Attempts
            # ================================================

            with stage_context(
                run,
                "checkpoint_registration",
            ) as metrics:

                with connection:

                    with connection.cursor() as cursor:

                        registered_attempts = (
                            register_pending_files(
                                cursor,
                                pending_files,
                            )
                        )

                registration_committed = True

                metrics["registered_attempts"] = len(
                    registered_attempts
                )

            print(
                f"\nProcessing attempts registered: "
                f"{len(registered_attempts)}"
            )


            # ================================================
            # Snapshot Refresh
            # ================================================

            failure_code = "VALIDATION_FAILED"

            refresh_source_snapshot(run=run)


            # ================================================
            # Existing Database Key Preservation
            # ================================================

            with stage_context(
                run,
                "existing_key_preservation",
            ):

                verify_existing_keys_retained(
                    connection
                )


            # ================================================
            # Pre-Load Integrity Verification
            # ================================================

            failure_code = "SOURCE_CHANGED"

            with stage_context(
                run,
                "pre_load_integrity",
            ):

                silver_fingerprints = (
                    get_source_fingerprints()
                )

                verify_source_manifest(manifest)


            # ================================================
            # Transactional PostgreSQL Upsert
            # ================================================

            failure_code = "LOAD_FAILED"

            run_pipeline_stage(
                "scripts.load",
                "--execute",
                "--upsert",
                "--batch-size",
                str(batch_size),
                run=run,
            )


            # ================================================
            # Independent Database Reconciliation
            # ================================================

            failure_code = "RECONCILIATION_FAILED"

            run_pipeline_stage(
                "scripts.verify_database_data",
                run=run,
            )


            # ================================================
            # Post-Load Source Integrity
            # ================================================

            failure_code = "SOURCE_CHANGED"

            with stage_context(
                run,
                "post_load_integrity",
            ):

                if (
                    get_source_fingerprints()
                    != silver_fingerprints
                ):
                    raise RuntimeError(
                        "Silver source files changed "
                        "during processing."
                    )

                verify_source_manifest(manifest)


            # ================================================
            # Successful Checkpoint Completion
            # ================================================

            failure_code = "PROCESSING_FAILED"

            with stage_context(
                run,
                "checkpoint_completion",
            ) as metrics:

                with connection:

                    with connection.cursor() as cursor:

                        successful_count = (
                            mark_pending_files_success(
                                cursor,
                                pending_files,
                                registered_attempts,
                            )
                        )

                checkpoints_committed = True

                metrics["successful_checkpoints"] = (
                    successful_count
                )

                if run is not None:

                    run.metrics.update({
                        "checkpointed_files": successful_count,
                        "snapshot_refreshed": True,
                    })


        # ====================================================
        # Failure Recovery
        # ====================================================

        except BaseException:

            # Mark failures only when processing registration
            # was committed and successful checkpoints have
            # not already been committed.
            if (
                registration_committed
                and not checkpoints_committed
            ):

                try:

                    with connection:

                        with connection.cursor() as cursor:

                            failed_count = (
                                mark_pending_files_failed(
                                    cursor,
                                    pending_files,
                                    registered_attempts,
                                    failure_code,
                                )
                            )

                    print(
                        f"Failed processing attempts recorded: "
                        f"{failed_count}"
                    )

                    if run is not None:

                        run.metrics["failed_checkpoints"] = (
                            failed_count
                        )

                except Exception:

                    print(
                        "Failure checkpoint could not be "
                        "recorded. Inspect processing statuses."
                    )

            print(f"Failure category: {failure_code}")

            print(
                "Healthcare loading may have committed. "
                "Use reconciliation and idempotent retry "
                "to recover safely."
            )

            raise


        # ====================================================
        # Successful Execution Summary
        # ====================================================

        print("\n--- Incremental Execution Summary ---")

        print(
            f"Discovered source files: "
            f"{len(manifest)}"
        )

        print(
            f"Files requiring processing: "
            f"{len(pending_files)}"
        )

        print(
            f"Unchanged files not requiring new checkpoints: "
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

        if connection is not None:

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

    with PipelineRun(mode="EXECUTE") as run:

        execute_incremental_pipeline(
            args.batch_size,
            run=run,
    )


if __name__ == "__main__":
    main()