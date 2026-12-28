"""
Healthcare FHIR Data Engineering Pipeline

Day 20: Centralized Pipeline Orchestration

Execution modes:
    assess  - Perform read-only incremental source assessment.
    execute - Execute the incremental ingestion pipeline.
    verify  - Perform independent end-to-end reconciliation.

Responsibilities:
    - Provide a centralized command-line interface.
    - Initialize structured pipeline logging.
    - Coordinate existing pipeline components.
    - Track execution status and operational metrics.
    - Return appropriate process exit codes.
"""

import argparse
import sys

from scripts.database import database_transaction

from scripts.pipeline_logging import PipelineRun

from scripts.incremental import (
    build_source_manifest,
    verify_source_manifest,
    report_source_manifest,
    load_tracking_records,
    classify_source_files,
    verify_classifications,
    select_pending_files,
    report_incremental_assessment,
)

from scripts.run_incremental import (
    execute_incremental_pipeline,
    run_pipeline_stage,
)

from scripts.load import get_source_fingerprints


# ============================================================
# Read-Only Incremental Assessment
# ============================================================

def run_assessment(run):
    """
    Discover and classify Bronze source files without
    modifying healthcare or source tracking records.
    """

    # ========================================================
    # Source File Fingerprinting
    # ========================================================

    with run.stage(
        "source_fingerprinting"
    ) as metrics:

        manifest = build_source_manifest()

        report_source_manifest(manifest)

        verify_source_manifest(manifest)

        metrics.update({
            "source_files": len(manifest),
            "source_bytes": sum(
                fingerprint.file_size
                for fingerprint in manifest.values()
            ),
            "distinct_fingerprints": len({
                fingerprint.file_hash
                for fingerprint in manifest.values()
            }),
        })

        run.metrics.update(metrics)


    # ========================================================
    # Read-Only Checkpoint Retrieval
    # ========================================================

    with run.stage(
        "tracking_record_retrieval"
    ) as metrics:

        with database_transaction(
            read_only=True
        ) as connection:

            with connection.cursor() as cursor:

                tracking_records = (
                    load_tracking_records(cursor)
                )

        metrics["tracked_files"] = len(
            tracking_records
        )

        run.metrics.update(metrics)


    # ========================================================
    # Incremental File Classification
    # ========================================================

    with run.stage(
        "source_classification"
    ) as metrics:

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

        metrics.update({
            "new_files": len(classifications["NEW"]),
            "modified_files": len(classifications["MODIFIED"]),
            "unchanged_files": len(classifications["UNCHANGED"]),
            "retry_files": len(classifications["RETRY"]),
            "missing_files": len(classifications["MISSING"]),
            "pending_files": len(pending_files),
        })

        run.metrics.update(metrics)

    print("\nRead-only pipeline assessment: PASSED")
    print("No database records have been modified.")


# ============================================================
# Incremental Pipeline Execution
# ============================================================

def run_execution(run, batch_size):
    """
    Execute the existing incremental runner.

    The incremental runner manages:
        - Processing checkpoints.
        - Advisory locking.
        - Source assessment.
        - Snapshot refresh.
        - PostgreSQL upserts.
        - Data reconciliation.
        - Failure recovery.
    """

    execute_incremental_pipeline(
        batch_size=batch_size,
        run=run,
    )


# ============================================================
# Independent Pipeline Verification
# ============================================================

def run_verification(run):
    """
    Perform independent verification of the existing
    Bronze, Staging, Silver, and PostgreSQL datasets.

    No source files or database records are modified.
    """

    # ========================================================
    # Initial Source Integrity Assessment
    # ========================================================

    with run.stage(
        "initial_source_integrity"
    ) as metrics:

        bronze_manifest = build_source_manifest()

        silver_fingerprints = get_source_fingerprints()

        metrics.update({
            "bronze_files": len(bronze_manifest),
            "silver_files": len(silver_fingerprints),
        })

        run.metrics.update(metrics)


    # ========================================================
    # Bronze-to-Staging Verification
    # ========================================================

    run_pipeline_stage(
        "scripts.verify_incremental_staging",
        run=run,
    )


    # ========================================================
    # Staging-to-Silver Verification
    # ========================================================

    run_pipeline_stage(
        "scripts.verify_silver",
        run=run,
    )


    # ========================================================
    # PostgreSQL Schema Verification
    # ========================================================

    run_pipeline_stage(
        "scripts.verify_database_schema",
        run=run,
    )


    # ========================================================
    # PostgreSQL Data Reconciliation
    # ========================================================

    run_pipeline_stage(
        "scripts.verify_database_data",
        run=run,
    )


    # ========================================================
    # Final Source Integrity Assessment
    # ========================================================

    with run.stage(
        "final_source_integrity"
    ) as metrics:

        # Confirm that Bronze files remained unchanged.
        verify_source_manifest(bronze_manifest)

        # Confirm that Silver files remained unchanged.
        if get_source_fingerprints() != silver_fingerprints:
            raise RuntimeError(
                "Silver source integrity verification failed."
            )

        metrics["bronze_integrity_passed"] = True
        metrics["silver_integrity_passed"] = True

        run.metrics.update(metrics)

    print("\nIndependent pipeline verification: PASSED")
    print("No source or database records have been modified.")


# ============================================================
# Command-Line Configuration
# ============================================================

def parse_arguments(argv=None):
    """
    Define and validate supported pipeline arguments.
    """

    parser = argparse.ArgumentParser(
        description=(
            "Healthcare FHIR Data Engineering Pipeline"
        )
    )

    parser.add_argument(
        "--mode",
        choices=(
            "assess",
            "execute",
            "verify",
        ),
        default="assess",
        help=(
            "Pipeline operation. "
            "Default: read-only assessment."
        ),
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="PostgreSQL upsert batch size.",
    )

    args = parser.parse_args(argv)

    if args.batch_size <= 0:

        parser.error(
            "--batch-size must be greater than zero."
        )

    return args


# ============================================================
# Main Pipeline Orchestration
# ============================================================

def main(argv=None):
    """
    Initialize a pipeline run and execute the requested mode.

    Exit codes:
        0   - Successful or skipped execution.
        1   - Processing failure.
        2   - Invalid command-line arguments.
        130 - User-interrupted execution.
    """

    args = parse_arguments(argv)

    print("--- Healthcare FHIR Pipeline Orchestrator ---")

    try:

        # Initialize one structured log per execution.
        with PipelineRun(
            mode=args.mode.upper()
        ) as run:

            if args.mode == "assess":

                run_assessment(run)

            elif args.mode == "execute":

                run_execution(
                    run,
                    args.batch_size,
                )

            elif args.mode == "verify":

                run_verification(run)

        # Successful and skipped executions both return zero.
        return 0

    except KeyboardInterrupt:

        print(
            "\nPipeline execution interrupted.",
            file=sys.stderr,
        )

        return 130

    except Exception as error:

        # Report the exception type without exposing
        # potentially sensitive exception contents.
        print(
            f"\nPipeline execution failed: "
            f"{type(error).__name__}",
            file=sys.stderr,
        )

        return 1


# ============================================================
# Script Entry Point
# ============================================================

if __name__ == "__main__":
    raise SystemExit(main())