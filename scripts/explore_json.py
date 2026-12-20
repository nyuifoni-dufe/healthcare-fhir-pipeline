import argparse
import csv
import json
from collections import Counter
from pathlib import Path

"""Global Variables """
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BRONZE_PATH = PROJECT_ROOT / "data" / "bronze"

CORE_RESOURCES = {
    "Patient",
    "Encounter",
    "Observation",
    "Condition",
    "Procedure",
    "Claim",
    "ExplanationOfBenefit",
}


def explore_file(file_path):
    """Count entries by resource type and collect distinct Patient IDs."""
    with file_path.open("r", encoding="utf-8") as file:
        fhir_data = json.load(file)

    if not isinstance(fhir_data, dict):
        raise ValueError("Expected a JSON object.")

    if fhir_data.get("resourceType") != "Bundle":
        raise ValueError("File is not a FHIR Bundle.")

    entries = fhir_data.get("entry", [])

    if not isinstance(entries, list):
        raise ValueError("Bundle entries must be a list.")

    resource_counts = Counter()
    patient_ids = set()

    for entry in entries:
        resource = entry.get("resource", {}) if isinstance(entry, dict) else {}

        if not isinstance(resource, dict):
            resource = {}

        resource_type = resource.get("resourceType")

        if not isinstance(resource_type, str) or not resource_type.strip():
            resource_type = "Unknown"

        resource_counts[resource_type] += 1

        if resource_type == "Patient":
            patient_id = resource.get("id")

            if isinstance(patient_id, str) and patient_id.strip():
                patient_ids.add(patient_id)

    return resource_counts, len(entries), patient_ids


def export_resource_inventory(resource_counts):
    """Write an aggregate CSV inventory to the project's docs directory."""
    report_path = PROJECT_ROOT / "docs" / "resource_inventory.csv"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    total_entries = sum(resource_counts.values())

    with report_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)

        writer.writerow([
            "resource_type",
            "record_count",
            "percentage",
            "core_resource",
        ])

        for resource_type, count in resource_counts.most_common():
            percentage = (
                round(count / total_entries * 100, 2)
                if total_entries else 0
            )

            writer.writerow([
                resource_type,
                count,
                percentage,
                resource_type in CORE_RESOURCES,
            ])

    print("\nResource inventory saved:", report_path)


def main():
    """Discover files, process the selected batch, reconcile and report."""
    parser = argparse.ArgumentParser(
        description="Explore Synthea FHIR JSON files."
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of JSON files to process.",
    )

    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be greater than zero.")

    json_files = sorted(
        path for path in BRONZE_PATH.glob("*.json") if path.is_file()
    )

    print("Available JSON files:", len(json_files))

    if args.limit is not None:
        json_files = json_files[:args.limit]

    if not json_files:
        print("No JSON files found in Bronze.")
        return 1

    print("Selected files:", len(json_files))

    total_counts = Counter()
    unique_patients = set()
    total_entries = 0
    successful_files = 0
    failed_files = 0

    for file_path in json_files:
        try:
            counts, entries, patient_ids = explore_file(file_path)

            total_counts.update(counts)
            unique_patients.update(patient_ids)

            total_entries += entries
            successful_files += 1

            print(f"Processed: {file_path.name} | Entries: {entries:,}")

        except (OSError, ValueError) as error:
            failed_files += 1
            print(f"Failed: {file_path.name} | {error}")

    print("\n--- FHIR Resource Inventory ---")

    for resource_type, count in total_counts.most_common():
        print(f"{resource_type:<25} {count:>10,}")

    counted_entries = sum(total_counts.values())
    unknown_entries = total_counts.get("Unknown", 0)
    distinct_types = len(total_counts) - int("Unknown" in total_counts)
    core_entries = sum(total_counts[resource] for resource in CORE_RESOURCES)

    print("\n--- Processing Summary ---")
    print("Files processed:", successful_files)
    print("Failed files:", failed_files)
    print(f"Total bundle entries: {total_entries:,}")
    print(f"Total counted entries: {counted_entries:,}")
    print("Distinct resource types:", distinct_types)
    print("Entries without a resource type:", unknown_entries)
    print("Unique patient IDs:", len(unique_patients))
    print(f"Core resource entries: {core_entries:,}")

    reconciliation_passed = (
        total_entries == counted_entries
        and successful_files == len(json_files)
        and failed_files == 0
    )

    if reconciliation_passed:
        print("Batch reconciliation: PASSED")
    else:
        print("Batch reconciliation: FAILED")
        return 1

    # A limited or failed run must not replace the full inventory report.
    if args.limit is None:
        export_resource_inventory(total_counts)
    else:
        print("Limited run: full inventory report not updated.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
