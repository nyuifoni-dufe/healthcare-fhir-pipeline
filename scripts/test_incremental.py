"""
Healthcare FHIR Data Engineering Pipeline

Day 19: Incremental Ingestion Integration Testing

Tests:
    - Source file fingerprint generation.
    - New file classification.
    - Modified file classification.
    - Unchanged file classification.
    - Failed and interrupted processing recovery.
    - Missing file detection.
    - Processing attempt registration.
    - Successful checkpoint management.
    - Failed checkpoint preservation.
    - Stale attempt rejection.
    - Transaction rollback.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from scripts.database import get_connection

from scripts.incremental import (
    build_source_manifest,
    verify_source_manifest,
    load_tracking_records,
    classify_source_files,
    verify_classifications,
    select_pending_files,
    register_processing_attempt,
    register_pending_files,
    mark_processing_success,
    mark_processing_failure,
    mark_pending_files_success,
    mark_pending_files_failed,
)


# ============================================================
# Test Utilities
# ============================================================

def check(condition, description, passed_tests):
    """
    Verify a test condition and record successful results.
    """

    if not condition:
        raise RuntimeError(
            f"Integration test failed: {description}"
        )

    passed_tests.append(description)

    print(f"{description}: PASSED")


def expect_runtime_error(
    operation,
    description,
    passed_tests,
):
    """
    Confirm that an invalid operation raises RuntimeError.
    """

    try:
        operation()

    except RuntimeError:
        check(True, description, passed_tests)

    else:
        raise RuntimeError(
            f"Expected rejection did not occur: {description}"
        )


def write_test_file(file_path, content):
    """
    Write synthetic JSON content to a temporary test file.
    """

    file_path.write_text(
        content,
        encoding="utf-8",
    )


def get_test_tracking_records(cursor, prefix):
    """
    Retrieve only the tracking records belonging to the
    current synthetic test execution.
    """

    records = load_tracking_records(cursor)

    return {
        source_file: record
        for source_file, record in records.items()
        if source_file.startswith(prefix + "/")
    }


# ============================================================
# Incremental Integration Test Scenarios
# ============================================================

def run_incremental_tests(
    cursor,
    temporary_path,
    passed_tests,
):
    """
    Execute incremental ingestion test scenarios using
    synthetic files and an uncommitted database transaction.
    """

    # Generate a unique prefix to prevent conflicts with
    # existing production source file paths.
    prefix = f"test_incremental_{uuid4().hex}"

    test_directory = temporary_path / prefix

    test_directory.mkdir()

    # Define synthetic source file identifiers.
    unchanged_file = f"{prefix}/unchanged.json"
    modified_file = f"{prefix}/modified.json"
    failed_file = f"{prefix}/failed.json"
    interrupted_file = f"{prefix}/interrupted.json"
    missing_file = f"{prefix}/missing.json"
    new_file = f"{prefix}/new.json"

    print("\n--- Source File Fingerprint Tests ---")

    # Create five initial synthetic JSON documents.
    write_test_file(
        test_directory / "unchanged.json",
        '{"sample": 1}',
    )

    write_test_file(
        test_directory / "modified.json",
        '{"sample": 2}',
    )

    write_test_file(
        test_directory / "failed.json",
        '{"sample": 3}',
    )

    write_test_file(
        test_directory / "interrupted.json",
        '{"sample": 4}',
    )

    write_test_file(
        test_directory / "missing.json",
        '{"sample": 5}',
    )

    # Discover and fingerprint the initial source files.
    original_manifest = build_source_manifest(
        temporary_path
    )

    check(
        len(original_manifest) == 5,
        "Initial source file discovery",
        passed_tests,
    )

    check(
        len({
            fingerprint.file_hash
            for fingerprint in original_manifest.values()
        }) == 5,
        "Unique source fingerprints",
        passed_tests,
    )

    verify_source_manifest(
        original_manifest,
        temporary_path,
    )

    check(
        True,
        "Repeated manifest verification",
        passed_tests,
    )


    # ========================================================
    # Initial Classification
    # ========================================================

    print("\n--- Initial File Classification Tests ---")

    tracking_records = get_test_tracking_records(
        cursor,
        prefix,
    )

    classifications = classify_source_files(
        original_manifest,
        tracking_records,
    )

    verify_classifications(
        original_manifest,
        classifications,
    )

    check(
        len(classifications["NEW"]) == 5,
        "Initial new file classification",
        passed_tests,
    )

    pending_files = select_pending_files(
        original_manifest,
        classifications,
    )

    check(
        len(pending_files) == 5,
        "Initial pending file selection",
        passed_tests,
    )


    # ========================================================
    # Processing Attempt Registration
    # ========================================================

    print("\n--- Processing Registration Tests ---")

    registered_attempts = register_pending_files(
        cursor,
        pending_files,
    )

    records = get_test_tracking_records(
        cursor,
        prefix,
    )

    check(
        len(records) == 5,
        "Initial source tracking registration",
        passed_tests,
    )

    check(
        all(
            record.processing_status == "PROCESSING"
            and record.attempt_count == 1
            for record in records.values()
        ),
        "Initial processing status and attempt count",
        passed_tests,
    )


    # ========================================================
    # Successful Processing Checkpoints
    # ========================================================

    print("\n--- Successful Checkpoint Tests ---")

    # Simulate successful processing for three files.
    successful_names = (
        unchanged_file,
        modified_file,
        missing_file,
    )

    successful_files = {
        name: original_manifest[name]
        for name in successful_names
    }

    successful_attempts = {
        name: registered_attempts[name]
        for name in successful_names
    }

    successful_count = mark_pending_files_success(
        cursor,
        successful_files,
        successful_attempts,
    )

    records = get_test_tracking_records(
        cursor,
        prefix,
    )

    check(
        successful_count == 3
        and all(
            records[name].processing_status == "SUCCESS"
            and records[name].last_successful_hash
            == original_manifest[name].file_hash
            for name in successful_names
        ),
        "Successful checkpoint registration",
        passed_tests,
    )


    # ========================================================
    # Failed Processing Checkpoints
    # ========================================================

    print("\n--- Failure Management Tests ---")

    failed_count = mark_pending_files_failed(
        cursor,
        {
            failed_file: original_manifest[failed_file],
        },
        {
            failed_file: registered_attempts[failed_file],
        },
        failure_code="VALIDATION_FAILED",
    )

    records = get_test_tracking_records(
        cursor,
        prefix,
    )

    check(
        failed_count == 1
        and records[failed_file].processing_status == "FAILED"
        and records[failed_file].last_successful_hash is None,
        "Initial failed processing checkpoint",
        passed_tests,
    )

    # Leave another file in PROCESSING status to simulate
    # an interrupted pipeline execution.
    check(
        records[interrupted_file].processing_status
        == "PROCESSING",
        "Interrupted processing simulation",
        passed_tests,
    )


    # ========================================================
    # Source File Changes
    # ========================================================

    print("\n--- Source File Change Detection Tests ---")

    # Modify an existing file without changing its byte length.
    write_test_file(
        test_directory / "modified.json",
        '{"sample": 9}',
    )

    # Add a new synthetic source file.
    write_test_file(
        test_directory / "new.json",
        '{"sample": 6}',
    )

    # Remove one synthetic file to simulate a missing source.
    # This only affects the temporary test directory.
    (test_directory / "missing.json").unlink()

    current_manifest = build_source_manifest(
        temporary_path
    )

    check(
        current_manifest[modified_file].file_hash
        != original_manifest[modified_file].file_hash
        and current_manifest[modified_file].file_size
        == original_manifest[modified_file].file_size,
        "Same-size file content modification detection",
        passed_tests,
    )

    expect_runtime_error(
        lambda: verify_source_manifest(
            original_manifest,
            temporary_path,
        ),
        "Modified manifest rejection",
        passed_tests,
    )


    # ========================================================
    # Mixed Incremental File Classification
    # ========================================================

    print("\n--- Mixed Incremental Classification Tests ---")

    records = get_test_tracking_records(
        cursor,
        prefix,
    )

    classifications = classify_source_files(
        current_manifest,
        records,
    )

    verify_classifications(
        current_manifest,
        classifications,
    )

    check(
        classifications["NEW"] == [new_file],
        "New file detection",
        passed_tests,
    )

    check(
        classifications["MODIFIED"] == [modified_file],
        "Modified file detection",
        passed_tests,
    )

    check(
        classifications["UNCHANGED"] == [unchanged_file],
        "Unchanged file detection",
        passed_tests,
    )

    check(
        set(classifications["RETRY"]) == {
            failed_file,
            interrupted_file,
        },
        "Failed and interrupted file retry detection",
        passed_tests,
    )

    check(
        classifications["MISSING"] == [missing_file],
        "Missing file detection",
        passed_tests,
    )

    pending_files = select_pending_files(
        current_manifest,
        classifications,
    )

    check(
        set(pending_files) == {
            new_file,
            modified_file,
            failed_file,
            interrupted_file,
        },
        "Incremental pending file selection",
        passed_tests,
    )

    # Confirm that an unchanged successful file is rejected
    # when unnecessary registration is attempted.
    expect_runtime_error(
        lambda: register_processing_attempt(
            cursor,
            current_manifest[unchanged_file],
        ),
        "Unchanged file reprocessing rejection",
        passed_tests,
    )


    # ========================================================
    # Retry Registration
    # ========================================================

    print("\n--- Retry Registration Tests ---")

    registered_attempts = register_pending_files(
        cursor,
        pending_files,
    )

    records = get_test_tracking_records(
        cursor,
        prefix,
    )

    check(
        registered_attempts[new_file] == 1
        and registered_attempts[modified_file] == 2
        and registered_attempts[failed_file] == 2
        and registered_attempts[interrupted_file] == 2,
        "Processing attempt count management",
        passed_tests,
    )


    # ========================================================
    # Failed Checkpoint Preservation
    # ========================================================

    print("\n--- Checkpoint Preservation Tests ---")

    # Retain the previously successful fingerprint.
    previous_successful_hash = (
        records[modified_file].last_successful_hash
    )

    # Simulate failure during modified file processing.
    mark_processing_failure(
        cursor,
        current_manifest[modified_file],
        registered_attempts[modified_file],
        failure_code="LOAD_FAILED",
    )

    records = get_test_tracking_records(
        cursor,
        prefix,
    )

    check(
        records[modified_file].processing_status == "FAILED"
        and records[modified_file].last_successful_hash
        == previous_successful_hash,
        "Previous successful checkpoint preservation",
        passed_tests,
    )

    stale_attempt = registered_attempts[modified_file]

    # Register another processing attempt.
    registered_attempts[modified_file] = (
        register_processing_attempt(
            cursor,
            current_manifest[modified_file],
        )
    )

    check(
        registered_attempts[modified_file] == 3,
        "Failed modified file retry registration",
        passed_tests,
    )

    # A stale processing attempt must not be allowed
    # to overwrite the current checkpoint.
    expect_runtime_error(
        lambda: mark_processing_success(
            cursor,
            current_manifest[modified_file],
            stale_attempt,
        ),
        "Stale processing attempt rejection",
        passed_tests,
    )


    # ========================================================
    # Successful Retry Processing
    # ========================================================

    print("\n--- Successful Retry Tests ---")

    successful_count = mark_pending_files_success(
        cursor,
        pending_files,
        registered_attempts,
    )

    records = get_test_tracking_records(
        cursor,
        prefix,
    )

    check(
        successful_count == 4,
        "Successful incremental checkpoint completion",
        passed_tests,
    )

    check(
        records[modified_file].last_successful_hash
        == current_manifest[modified_file].file_hash,
        "Updated successful fingerprint verification",
        passed_tests,
    )

    # Reclassify source files after successful processing.
    classifications = classify_source_files(
        current_manifest,
        records,
    )

    verify_classifications(
        current_manifest,
        classifications,
    )

    check(
        len(classifications["UNCHANGED"]) == 5,
        "Post-processing unchanged classification",
        passed_tests,
    )

    check(
        classifications["MISSING"] == [missing_file]
        and missing_file in records,
        "Missing file tracking retention",
        passed_tests,
    )

    pending_files = select_pending_files(
        current_manifest,
        classifications,
    )

    check(
        len(pending_files) == 0,
        "Incremental repeat-run idempotency",
        passed_tests,
    )

    return prefix


# ============================================================
# Main Integration Test Execution
# ============================================================

def main():
    """
    Execute integration tests and roll back all synthetic
    PostgreSQL tracking records.
    """

    print("--- Incremental Ingestion Integration Testing ---")

    passed_tests = []

    # Establish a writable PostgreSQL connection.
    connection = get_connection(read_only=False)

    try:

        with connection.cursor() as cursor:

            # Capture tracking records before testing.
            original_records = load_tracking_records(cursor)

            # Create an isolated temporary source directory.
            with TemporaryDirectory() as temporary_directory:

                prefix = run_incremental_tests(
                    cursor,
                    Path(temporary_directory),
                    passed_tests,
                )

        # Roll back every synthetic tracking record.
        connection.rollback()

        print("\nTest transaction rolled back.")

        # Independently verify tracking records after rollback.
        with connection.cursor() as cursor:

            final_records = load_tracking_records(cursor)

            synthetic_records = get_test_tracking_records(
                cursor,
                prefix,
            )

        print("\n--- Transaction Rollback Verification ---")

        check(
            original_records == final_records,
            "Original tracking record preservation",
            passed_tests,
        )

        check(
            len(synthetic_records) == 0,
            "Synthetic tracking record cleanup",
            passed_tests,
        )

        # Display final integration testing results.
        print("\n--- Incremental Integration Test Summary ---")

        print(f"Integration tests passed: {len(passed_tests)}")
        print(f"Original tracking records: {len(original_records)}")
        print(f"Final tracking records: {len(final_records)}")
        print(f"Synthetic records retained: {len(synthetic_records)}")

        print(
            "Tracking record variance: "
            f"{len(final_records) - len(original_records)}"
        )

        print("Overall incremental integration testing: PASSED")

    finally:

        # Ensure that no test transaction remains uncommitted.
        try:
            connection.rollback()

        finally:
            connection.close()

        print("\nDatabase connection closed.")


if __name__ == "__main__":
    main()