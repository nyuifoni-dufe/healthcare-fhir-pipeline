"""
Healthcare FHIR Data Engineering Pipeline

Day 19: Live Source-to-Staging Verification

Responsibilities:
    - Discover current Bronze source files.
    - Independently inspect FHIR Bundle entries.
    - Build expected source lineage records.
    - Verify current staging table inventory.
    - Verify source file and entry identifiers.
    - Detect missing, unexpected, or mismatched records.
"""

import csv
import json

from collections import defaultdict
from pathlib import Path

from scripts.incremental import (
    PROJECT_ROOT,
    BRONZE_PATH,
    discover_source_files,
)


# ============================================================
# Configuration
# ============================================================

STAGING_PATH = PROJECT_ROOT / "data" / "staging"

# Support large FHIR fields stored inside CSV cells.
csv.field_size_limit(100 * 1024 * 1024)


# ============================================================
# Source Identifier Normalization
# ============================================================

def normalize_optional_text(value):
    """
    Normalize optional source identifiers.

    Missing values are represented as empty CSV fields.
    """

    if value is None:
        return ""

    if not isinstance(value, str):
        raise ValueError(
            "Invalid source identifier data type."
        )

    return value


# ============================================================
# Independent Bronze Source Assessment
# ============================================================

def load_expected_lineage(bronze_path=BRONZE_PATH):
    """
    Independently inspect current Bronze FHIR Bundle entries.

    Returns:
        Expected resource lineage records and source file count.
    """

    bronze_path = Path(bronze_path).resolve(strict=True)

    source_files = discover_source_files(bronze_path)

    expected_lineage = defaultdict(dict)

    for file_path in source_files:

        # The current extractor processes top-level files and
        # stores the filename rather than the full relative path.
        # Reject nested files until that extractor is extended.
        if file_path.parent != bronze_path:
            raise ValueError(
                "Nested Bronze files are not supported "
                "by the current staging extractor."
            )

        # Read the original FHIR Bundle independently.
        with file_path.open(
            "r",
            encoding="utf-8",
        ) as source_file:

            bundle = json.load(source_file)

        if not isinstance(bundle, dict):
            raise ValueError(
                "Invalid FHIR Bundle structure."
            )

        if bundle.get("resourceType") != "Bundle":
            raise ValueError(
                "Source document is not a FHIR Bundle."
            )

        entries = bundle.get("entry", [])

        if not isinstance(entries, list):
            raise ValueError(
                "Invalid FHIR Bundle entries."
            )

        # Inspect every resource entry in the current Bundle.
        for entry_index, entry in enumerate(entries):

            if not isinstance(entry, dict):
                raise ValueError(
                    "Invalid FHIR Bundle entry."
                )

            resource = entry.get("resource")

            if not isinstance(resource, dict):
                raise ValueError(
                    "FHIR resource is missing."
                )

            resource_type = resource.get("resourceType")

            if (
                not isinstance(resource_type, str)
                or not resource_type.isascii()
                or not resource_type.isalpha()
            ):
                raise ValueError(
                    "Invalid FHIR resource type."
                )

            # Build the source lineage key.
            lineage_key = (
                file_path.name,
                entry_index,
            )

            # Preserve the original resource identifier
            # and Bundle fullUrl.
            resource_identity = (
                normalize_optional_text(
                    resource.get("id")
                ),
                normalize_optional_text(
                    entry.get("fullUrl")
                ),
            )

            # Prevent duplicate source lineage identifiers.
            if lineage_key in expected_lineage[resource_type]:
                raise ValueError(
                    "Duplicate source lineage key detected."
                )

            expected_lineage[resource_type][
                lineage_key
            ] = resource_identity

    return dict(expected_lineage), len(source_files)


# ============================================================
# Staging Table Inventory Verification
# ============================================================

def verify_staging_inventory(
    expected_lineage,
    staging_path=STAGING_PATH,
):
    """
    Verify that the current staging table inventory matches
    the resource types discovered in Bronze.
    """

    staging_path = Path(staging_path)

    expected_tables = set(expected_lineage)

    actual_tables = {
        path.stem
        for path in staging_path.glob("*.csv")
        if path.is_file()
    }

    missing_tables = expected_tables - actual_tables

    unexpected_tables = actual_tables - expected_tables

    print("\n--- Live Staging Table Inventory ---")

    print(f"Expected tables: {len(expected_tables)}")
    print(f"Actual tables: {len(actual_tables)}")
    print(f"Missing tables: {len(missing_tables)}")
    print(f"Unexpected tables: {len(unexpected_tables)}")

    if missing_tables or unexpected_tables:
        raise RuntimeError(
            "Live staging table inventory verification failed."
        )

    print("Live staging table inventory: PASSED")


# ============================================================
# Individual Staging Table Verification
# ============================================================

def verify_staging_table(
    resource_type,
    expected_records,
    staging_path=STAGING_PATH,
):
    """
    Verify staging records against independently discovered
    Bronze source lineage.

    Returns:
        Total verified staging records.
    """

    file_path = Path(staging_path) / f"{resource_type}.csv"

    seen_keys = set()

    unexpected_records = 0
    mismatched_records = 0
    duplicate_records = 0

    actual_records = 0

    with file_path.open(
        "r",
        encoding="utf-8",
        newline="",
    ) as staging_file:

        reader = csv.DictReader(
            staging_file,
            strict=True,
        )

        required_columns = {
            "_source_file",
            "_entry_index",
            "_full_url",
        }

        if not reader.fieldnames:
            raise ValueError(
                "Staging file does not contain a header."
            )

        if len(reader.fieldnames) != len(
            set(reader.fieldnames)
        ):
            raise ValueError(
                "Duplicate staging columns detected."
            )

        if not required_columns.issubset(
            reader.fieldnames
        ):
            raise ValueError(
                "Required staging lineage columns are missing."
            )

        for record in reader:

            actual_records += 1

            # Verify the CSV record has the correct width.
            if (
                None in record
                or any(
                    value is None
                    for value in record.values()
                )
            ):
                raise ValueError(
                    "Invalid staging record structure."
                )

            lineage_key = (
                record["_source_file"],
                int(record["_entry_index"]),
            )

            if lineage_key in seen_keys:

                duplicate_records += 1

                continue

            seen_keys.add(lineage_key)

            expected_identity = expected_records.get(
                lineage_key
            )

            # Detect staging records absent from Bronze.
            if expected_identity is None:

                unexpected_records += 1

                continue

            actual_identity = (
                record.get("id", ""),
                record["_full_url"],
            )

            # Compare source resource identifiers.
            if actual_identity != expected_identity:

                mismatched_records += 1

    missing_records = len(
        set(expected_records) - seen_keys
    )

    passed = (
        actual_records == len(expected_records)
        and missing_records == 0
        and unexpected_records == 0
        and mismatched_records == 0
        and duplicate_records == 0
    )

    print(f"\n--- {resource_type} ---")
    print(f"Expected records: {len(expected_records)}")
    print(f"Actual records: {actual_records}")
    print(f"Missing records: {missing_records}")
    print(f"Unexpected records: {unexpected_records}")
    print(f"Mismatched records: {mismatched_records}")
    print(f"Duplicate lineage records: {duplicate_records}")

    if not passed:
        raise RuntimeError(
            f"Live staging reconciliation failed: {resource_type}"
        )

    print("Live staging reconciliation: PASSED")

    return actual_records


# ============================================================
# Main Verification Pipeline
# ============================================================

def main():
    """
    Execute independent live Bronze-to-Staging reconciliation.
    """

    print("--- Independent Live Staging Verification ---")

    # Discover expected records directly from current Bronze.
    expected_lineage, source_file_count = (
        load_expected_lineage()
    )

    verify_staging_inventory(expected_lineage)

    total_expected = sum(
        len(records)
        for records in expected_lineage.values()
    )

    total_verified = 0

    # Verify every discovered resource table.
    for resource_type in sorted(expected_lineage):

        verified_count = verify_staging_table(
            resource_type,
            expected_lineage[resource_type],
        )

        total_verified += verified_count

    if total_expected != total_verified:
        raise RuntimeError(
            "Overall live staging record reconciliation failed."
        )

    print("\n--- Overall Live Staging Reconciliation ---")

    print(f"Verified source files: {source_file_count}")
    print(f"Verified staging tables: {len(expected_lineage)}")
    print(f"Expected source records: {total_expected}")
    print(f"Verified staging records: {total_verified}")

    print("Missing records: 0")
    print("Unexpected records: 0")
    print("Mismatched records: 0")
    print("Duplicate lineage records: 0")
    print("Overall live staging reconciliation: PASSED")


if __name__ == "__main__":
    main()