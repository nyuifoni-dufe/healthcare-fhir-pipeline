"""
Healthcare FHIR Data Engineering Pipeline

Day 19: Incremental Ingestion and Source File Tracking

Responsibilities:
    - Discover Bronze source files.
    - Generate SHA-256 fingerprints.
    - Verify source file integrity.
    - Retrieve PostgreSQL source tracking records.
    - Classify new, modified, unchanged, retry, and missing files.
    - Select files requiring incremental processing.
    - Reconcile source file classifications.
"""

import argparse
import hashlib
import os

from dataclasses import dataclass
from pathlib import Path

from scripts.database import database_transaction


# ============================================================
# Project Configuration
# ============================================================

# Determine the project root directory.
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Define the Bronze source directory.
BRONZE_PATH = PROJECT_ROOT / "data" / "bronze"

# Read files in 1 MiB chunks to limit memory consumption.
HASH_CHUNK_SIZE = 1024 * 1024


# ============================================================
# Incremental Processing Configuration
# ============================================================

FILE_CLASSIFICATIONS = (
    "NEW",
    "MODIFIED",
    "UNCHANGED",
    "RETRY",
    "MISSING",
)

# Classifications that require processing.
PROCESSING_REQUIRED = (
    "NEW",
    "MODIFIED",
    "RETRY",
)


# ============================================================
# Source File Metadata Models
# ============================================================

@dataclass(frozen=True)
class FileFingerprint:
    """
    Represents the fingerprint of an individual source file.

    The frozen configuration prevents accidental modification
    after the fingerprint has been generated.
    """

    source_file: str
    file_hash: str
    file_size: int


@dataclass(frozen=True)
class TrackedFile:
    """
    Represents an existing PostgreSQL source file checkpoint.
    """

    source_file: str
    file_hash: str
    file_size: int
    processing_status: str
    last_successful_hash: str | None
    attempt_count: int


# ============================================================
# Source File Discovery
# ============================================================

def raise_walk_error(error):
    """
    Prevent inaccessible directories from being silently ignored.
    """

    raise error


def discover_source_files(bronze_path=BRONZE_PATH):
    """
    Recursively discover JSON files within the Bronze directory.

    Returns:
        A sorted list of discovered source file paths.
    """

    bronze_path = Path(bronze_path).resolve(strict=True)

    # Confirm that the Bronze directory exists.
    if not bronze_path.is_dir():
        raise ValueError("Bronze directory is not valid.")

    source_files = []

    # Recursively inspect the Bronze directory.
    for directory, subdirectories, filenames in os.walk(
        bronze_path,
        onerror=raise_walk_error,
        followlinks=False,
    ):

        directory_path = Path(directory)

        # Reject linked directories and Windows junctions.
        for name in subdirectories:

            subdirectory = directory_path / name

            if (
                subdirectory.is_symlink()
                or subdirectory.is_junction()
            ):
                raise ValueError(
                    "Linked directories are not supported."
                )

        # Discover FHIR JSON source documents.
        for filename in filenames:

            file_path = directory_path / filename

            if file_path.suffix.lower() != ".json":
                continue

            # Reject invalid files and symbolic links.
            if file_path.is_symlink() or not file_path.is_file():
                raise ValueError(
                    "Invalid source file detected."
                )

            source_files.append(file_path)

    # Prevent an empty source directory from being silently accepted.
    if not source_files:
        raise ValueError(
            "No Bronze JSON source files were discovered."
        )

    # Ensure deterministic processing order.
    return sorted(source_files)


# ============================================================
# File Metadata Verification
# ============================================================

def get_file_signature(file_stat):
    """
    Return filesystem metadata used to detect changes
    while a source file is being read.
    """

    return (
        file_stat.st_dev,
        file_stat.st_ino,
        file_stat.st_size,
        file_stat.st_mtime_ns,
        file_stat.st_ctime_ns,
    )


# ============================================================
# SHA-256 Fingerprinting
# ============================================================

def generate_file_fingerprint(
    file_path,
    bronze_path=BRONZE_PATH,
):
    """
    Generate a SHA-256 fingerprint for a Bronze source file.

    Uses separate path-based and file-handle-based metadata
    comparisons to support Windows filesystem behavior.

    Returns:
        FileFingerprint containing the relative file path,
        SHA-256 hash, and file size.
    """

    file_path = Path(file_path).absolute()
    bronze_path = Path(bronze_path).resolve(strict=True)

    # Capture path-based metadata before reading.
    initial_stat = file_path.stat()

    # Initialize the SHA-256 hashing object.
    sha256_hash = hashlib.sha256()

    total_bytes_read = 0

    # Open the source file in read-only binary mode.
    with file_path.open("rb") as source_file:

        # Capture file-handle-based metadata before reading.
        opened_stat = os.fstat(source_file.fileno())

        # Compare file sizes instead of potentially incompatible
        # Windows filesystem identifiers.
        if initial_stat.st_size != opened_stat.st_size:
            raise RuntimeError(
                "Source file size changed before fingerprinting."
            )

        # Read and hash the source file in manageable chunks.
        while True:

            chunk = source_file.read(HASH_CHUNK_SIZE)

            if not chunk:
                break

            sha256_hash.update(chunk)

            total_bytes_read += len(chunk)

        # Capture file-handle metadata after reading.
        final_opened_stat = os.fstat(source_file.fileno())

    # Capture path metadata after reading.
    final_stat = file_path.stat()

    # Compare path metadata using the same metadata method.
    if get_file_signature(initial_stat) != get_file_signature(
        final_stat
    ):
        raise RuntimeError(
            "Source file path metadata changed during fingerprinting."
        )

    # Compare file-handle metadata using the same method.
    if get_file_signature(opened_stat) != get_file_signature(
        final_opened_stat
    ):
        raise RuntimeError(
            "Source file handle metadata changed during fingerprinting."
        )

    # Confirm that the complete source file was read.
    if not (
        total_bytes_read
        == initial_stat.st_size
        == opened_stat.st_size
        == final_opened_stat.st_size
        == final_stat.st_size
    ):
        raise RuntimeError(
            "Source file size verification failed."
        )

    # Generate a platform-independent relative source path.
    relative_path = file_path.relative_to(
        bronze_path
    ).as_posix()

    # Return the source fingerprint.
    return FileFingerprint(
        source_file=relative_path,
        file_hash=sha256_hash.hexdigest(),
        file_size=total_bytes_read,
    )


# ============================================================
# Source File Manifest
# ============================================================

def build_source_manifest(bronze_path=BRONZE_PATH):
    """
    Generate fingerprints for every Bronze source file.

    Returns:
        A dictionary indexed by relative source file path.
    """

    bronze_path = Path(bronze_path).resolve(strict=True)

    source_files = discover_source_files(bronze_path)

    manifest = {}

    for file_path in source_files:

        fingerprint = generate_file_fingerprint(
            file_path,
            bronze_path,
        )

        # Prevent duplicate source file identifiers.
        if fingerprint.source_file in manifest:
            raise ValueError(
                "Duplicate source file path detected."
            )

        manifest[fingerprint.source_file] = fingerprint

    return manifest


# ============================================================
# Source File Integrity Verification
# ============================================================

def verify_source_manifest(
    original_manifest,
    bronze_path=BRONZE_PATH,
):
    """
    Rebuild and compare the current source file manifest
    against the original manifest.

    Detects:
        - Newly added source files.
        - Removed source files.
        - Modified source file contents.
        - File size changes.
    """

    current_manifest = build_source_manifest(bronze_path)

    if original_manifest != current_manifest:
        raise RuntimeError(
            "Source file manifest integrity verification failed."
        )


# ============================================================
# Source Manifest Reporting
# ============================================================

def report_source_manifest(manifest):
    """
    Display aggregate source file fingerprint statistics.
    """

    total_files = len(manifest)

    total_bytes = sum(
        fingerprint.file_size
        for fingerprint in manifest.values()
    )

    distinct_hashes = len({
        fingerprint.file_hash
        for fingerprint in manifest.values()
    })

    print("\n--- Source File Fingerprint Summary ---")

    print(f"Discovered source files: {total_files}")
    print(f"Generated fingerprints: {total_files}")
    print(f"Distinct fingerprints: {distinct_hashes}")
    print(f"Total source size (bytes): {total_bytes}")

    print(
        f"Total source size (MiB): "
        f"{total_bytes / 1024**2:.2f}"
    )


# ============================================================
# PostgreSQL Source File Tracking
# ============================================================

def load_tracking_records(cursor):
    """
    Retrieve existing source file processing checkpoints
    from PostgreSQL.

    This operation does not modify database records.

    Returns:
        A dictionary indexed by relative source file path.
    """

    cursor.execute(
        """
        SELECT
            source_file,
            file_hash,
            file_size,
            processing_status,
            last_successful_hash,
            attempt_count
        FROM fhir_metadata.source_files
        ORDER BY source_file
        """
    )

    tracking_records = {}

    # Convert PostgreSQL query results into TrackedFile objects.
    for row in cursor.fetchall():

        tracked_file = TrackedFile(
            source_file=row[0],
            file_hash=row[1],
            file_size=row[2],
            processing_status=row[3],
            last_successful_hash=row[4],
            attempt_count=row[5],
        )

        tracking_records[
            tracked_file.source_file
        ] = tracked_file

    return tracking_records


# ============================================================
# Incremental File Classification
# ============================================================

def classify_source_files(manifest, tracking_records):
    """
    Compare the current Bronze manifest against previously
    registered source file checkpoints.

    Classifications:
        NEW       - Source file has never been registered.
        MODIFIED  - Source differs from a successful checkpoint.
        UNCHANGED - Source matches a successful checkpoint.
        RETRY     - Previous attempt failed or was interrupted.
        MISSING   - Previously registered source is now absent.

    Returns:
        A dictionary containing file paths by classification.
    """

    # Initialize all supported classification categories.
    classifications = {
        classification: []
        for classification in FILE_CLASSIFICATIONS
    }

    # Compare discovered source files with tracking records.
    for source_file, fingerprint in manifest.items():

        tracked_file = tracking_records.get(source_file)

        # No previous tracking record exists.
        if tracked_file is None:

            classifications["NEW"].append(source_file)

            continue

        # Failed or interrupted attempts are eligible for retry.
        # This takes priority over fingerprint comparison.
        if tracked_file.processing_status in (
            "FAILED",
            "PROCESSING",
        ):

            classifications["RETRY"].append(source_file)

            continue

        # Reject unexpected database processing statuses.
        if tracked_file.processing_status != "SUCCESS":
            raise ValueError(
                "Unsupported source file processing status."
            )

        # Compare the current fingerprint against the last
        # successfully processed fingerprint.
        if (
            fingerprint.file_hash
            == tracked_file.last_successful_hash
            and fingerprint.file_size
            == tracked_file.file_size
        ):

            classifications["UNCHANGED"].append(source_file)

        else:

            classifications["MODIFIED"].append(source_file)

    # Detect previously registered files that are no longer present.
    for source_file in tracking_records:

        if source_file not in manifest:

            classifications["MISSING"].append(source_file)

    # Ensure deterministic ordering within each category.
    for classification in classifications:

        classifications[classification].sort()

    return classifications


# ============================================================
# Incremental Processing Selection
# ============================================================

def select_pending_files(manifest, classifications):
    """
    Select source files requiring incremental processing.

    Included:
        - New files.
        - Modified files.
        - Retry files.

    Excluded:
        - Unchanged files.
        - Missing files.

    Returns:
        A dictionary containing pending source fingerprints.
    """

    pending_files = {}

    for classification in PROCESSING_REQUIRED:

        for source_file in classifications[classification]:

            pending_files[source_file] = manifest[source_file]

    return pending_files


# ============================================================
# Classification Reconciliation
# ============================================================

def verify_classifications(manifest, classifications):
    """
    Confirm that every discovered source file has been
    classified exactly once.

    Missing files are excluded from the current manifest.
    """

    classified_current_files = []

    # Collect classifications associated with existing files.
    for classification in (
        "NEW",
        "MODIFIED",
        "UNCHANGED",
        "RETRY",
    ):

        classified_current_files.extend(
            classifications[classification]
        )

    # Detect duplicate classifications.
    if len(classified_current_files) != len(
        set(classified_current_files)
    ):
        raise RuntimeError(
            "Duplicate source file classification detected."
        )

    # Confirm that every discovered source file was classified.
    if set(classified_current_files) != set(manifest):
        raise RuntimeError(
            "Source file classification reconciliation failed."
        )

    # Missing files must not exist in the current manifest.
    if set(classifications["MISSING"]) & set(manifest):
        raise RuntimeError(
            "Invalid missing file classification."
        )


# ============================================================
# Incremental Assessment Reporting
# ============================================================

def report_incremental_assessment(
    manifest,
    tracking_records,
    classifications,
    pending_files,
):
    """
    Display incremental processing statistics.
    """

    print("\n--- Incremental File Assessment ---")

    print(
        f"Discovered source files: "
        f"{len(manifest)}"
    )

    print(
        f"Previously tracked files: "
        f"{len(tracking_records)}"
    )

    print(
        f"New files: "
        f"{len(classifications['NEW'])}"
    )

    print(
        f"Modified files: "
        f"{len(classifications['MODIFIED'])}"
    )

    print(
        f"Unchanged files: "
        f"{len(classifications['UNCHANGED'])}"
    )

    print(
        f"Retry files: "
        f"{len(classifications['RETRY'])}"
    )

    print(
        f"Missing files: "
        f"{len(classifications['MISSING'])}"
    )

    print(
        f"Files requiring processing: "
        f"{len(pending_files)}"
    )

    print(
        f"Files eligible to skip: "
        f"{len(classifications['UNCHANGED'])}"
    )

    print("File classification reconciliation: PASSED")
    print("Overall incremental assessment: PASSED")


# ============================================================
# Source File Processing Status Management
# ============================================================

ALLOWED_FAILURE_CODES = {
    "SOURCE_CHANGED",
    "VALIDATION_FAILED",
    "LOAD_FAILED",
    "RECONCILIATION_FAILED",
    "PROCESSING_FAILED",
    "RECOVERY_REQUIRED",
}


def register_processing_attempt(cursor, fingerprint):
    """
    Register a new source file processing attempt.

    New files:
        Create a tracking record with PROCESSING status.

    Existing files:
        Update the latest attempted fingerprint.
        Increment the attempt count.
        Preserve the last successful checkpoint.

    Returns:
        The processing attempt number.

    The caller is responsible for transaction management
    and preventing concurrent pipeline execution.
    """

    cursor.execute(
        """
        INSERT INTO fhir_metadata.source_files AS tracked (
            source_file,
            file_hash,
            file_size,
            processing_status,
            attempt_count,
            last_attempt_at,
            error_message
        )
        VALUES (
            %s,
            %s,
            %s,
            'PROCESSING',
            1,
            clock_timestamp(),
            NULL
        )
        ON CONFLICT (source_file)
        DO UPDATE SET
            file_hash = EXCLUDED.file_hash,
            file_size = EXCLUDED.file_size,
            processing_status = 'PROCESSING',
            attempt_count = tracked.attempt_count + 1,
            last_attempt_at = clock_timestamp(),
            error_message = NULL
        WHERE
            tracked.processing_status <> 'SUCCESS'
            OR tracked.last_successful_hash
                IS DISTINCT FROM EXCLUDED.file_hash
            OR tracked.file_size
                IS DISTINCT FROM EXCLUDED.file_size
        RETURNING attempt_count
        """,
        (
            fingerprint.source_file,
            fingerprint.file_hash,
            fingerprint.file_size,
        ),
    )

    result = cursor.fetchone()

    # An unchanged successful checkpoint must not be
    # unnecessarily registered for another attempt.
    if result is None:
        raise RuntimeError(
            "Source file does not require another processing attempt."
        )

    return result[0]


# ============================================================
# Batch Processing Registration
# ============================================================

def register_pending_files(cursor, pending_files):
    """
    Register all source files requiring processing.

    Returns:
        A dictionary mapping source paths to attempt numbers.
    """

    registered_attempts = {}

    for source_file, fingerprint in pending_files.items():

        attempt_number = register_processing_attempt(
            cursor,
            fingerprint,
        )

        registered_attempts[source_file] = attempt_number

    # Verify that every pending source file was registered.
    if set(registered_attempts) != set(pending_files):
        raise RuntimeError(
            "Processing attempt registration reconciliation failed."
        )

    return registered_attempts


# ============================================================
# Successful Processing Checkpoints
# ============================================================

def mark_processing_success(
    cursor,
    fingerprint,
    attempt_number,
):
    """
    Record a successful source file processing checkpoint.

    This function must only be called after successful
    pipeline processing and reconciliation, with the
    required database transaction guarantees.
    """

    cursor.execute(
        """
        UPDATE fhir_metadata.source_files
        SET
            processing_status = 'SUCCESS',
            last_successful_hash = file_hash,
            last_successful_at = GREATEST(
                clock_timestamp(),
                last_attempt_at
            ),
            error_message = NULL
        WHERE source_file = %s
          AND file_hash = %s
          AND file_size = %s
          AND attempt_count = %s
          AND processing_status = 'PROCESSING'
        """,
        (
            fingerprint.source_file,
            fingerprint.file_hash,
            fingerprint.file_size,
            attempt_number,
        ),
    )

    # Prevent stale or invalid processing attempts from
    # overwriting the current processing checkpoint.
    if cursor.rowcount != 1:
        raise RuntimeError(
            "Successful processing checkpoint update failed."
        )


def mark_pending_files_success(
    cursor,
    pending_files,
    registered_attempts,
):
    """
    Record successful checkpoints for all processed files.

    The caller must ensure that the associated healthcare
    data has been successfully processed and reconciled.
    """

    if set(pending_files) != set(registered_attempts):
        raise RuntimeError(
            "Successful checkpoint registration mismatch."
        )

    successful_files = 0

    for source_file, fingerprint in pending_files.items():

        mark_processing_success(
            cursor,
            fingerprint,
            registered_attempts[source_file],
        )

        successful_files += 1

    if successful_files != len(pending_files):
        raise RuntimeError(
            "Successful checkpoint reconciliation failed."
        )

    return successful_files


# ============================================================
# Failed Processing Management
# ============================================================

def mark_processing_failure(
    cursor,
    fingerprint,
    attempt_number,
    failure_code="PROCESSING_FAILED",
):
    """
    Record a failed processing attempt.

    Important:
        The previous successful fingerprint and timestamp
        are deliberately preserved.

    Only predefined failure codes are stored to avoid
    exposing sensitive source information in error messages.
    """

    if failure_code not in ALLOWED_FAILURE_CODES:
        raise ValueError(
            "Unsupported processing failure code."
        )

    cursor.execute(
        """
        UPDATE fhir_metadata.source_files
        SET
            processing_status = 'FAILED',
            error_message = %s
        WHERE source_file = %s
          AND file_hash = %s
          AND file_size = %s
          AND attempt_count = %s
          AND processing_status = 'PROCESSING'
        """,
        (
            failure_code,
            fingerprint.source_file,
            fingerprint.file_hash,
            fingerprint.file_size,
            attempt_number,
        ),
    )

    if cursor.rowcount != 1:
        raise RuntimeError(
            "Failed processing status update failed."
        )


def mark_pending_files_failed(
    cursor,
    pending_files,
    registered_attempts,
    failure_code="PROCESSING_FAILED",
):
    """
    Record failed processing statuses for all affected files.

    Returns:
        The number of failed processing attempts recorded.
    """

    if set(pending_files) != set(registered_attempts):
        raise RuntimeError(
            "Failed checkpoint registration mismatch."
        )

    failed_files = 0

    for source_file, fingerprint in pending_files.items():

        mark_processing_failure(
            cursor,
            fingerprint,
            registered_attempts[source_file],
            failure_code,
        )

        failed_files += 1

    if failed_files != len(pending_files):
        raise RuntimeError(
            "Failed processing reconciliation failed."
        )

    return failed_files

# ============================================================
# Main Execution
# ============================================================

def main():
    """
    Execute source fingerprinting and read-only incremental
    processing assessment.

    No healthcare or tracking records are modified.
    """

    # Configure supported command-line arguments.
    parser = argparse.ArgumentParser(
        description=(
            "Healthcare FHIR incremental ingestion assessment."
        )
    )

    parser.add_argument(
        "--fingerprints-only",
        action="store_true",
        help=(
            "Generate fingerprints without connecting "
            "to PostgreSQL."
        ),
    )

    args = parser.parse_args()

    print("--- Bronze Source File Assessment ---")

    # Step 1: Discover and fingerprint Bronze source files.
    manifest = build_source_manifest()

    # Step 2: Display source fingerprint statistics.
    report_source_manifest(manifest)

    # Step 3: Independently rebuild and verify the manifest.
    verify_source_manifest(manifest)

    print("Source manifest comparison: PASSED")
    print("Source file integrity: PASSED")
    print("Overall source fingerprinting: PASSED")

    # Step 4: Allow fingerprint-only execution.
    if args.fingerprints_only:

        print("\nFingerprint assessment complete.")
        print("No database connection was required.")

        return

    # Step 5: Establish a read-only database transaction.
    with database_transaction(
        read_only=True
    ) as connection:

        with connection.cursor() as cursor:

            # Retrieve existing source file checkpoints.
            tracking_records = load_tracking_records(
                cursor
            )

    print("\nDatabase connection closed.")

    # Step 6: Classify discovered source files.
    classifications = classify_source_files(
        manifest,
        tracking_records,
    )

    # Step 7: Reconcile source file classifications.
    verify_classifications(
        manifest,
        classifications,
    )

    # Step 8: Identify source files requiring processing.
    pending_files = select_pending_files(
        manifest,
        classifications,
    )

    # Step 9: Display incremental assessment results.
    report_incremental_assessment(
        manifest,
        tracking_records,
        classifications,
        pending_files,
    )

    print("\nIncremental assessment complete.")
    print("No source files have been modified.")
    print("No tracking records have been inserted.")
    print("No healthcare records have been modified.")


# ============================================================
# Script Entry Point
# ============================================================

if __name__ == "__main__":
    main()