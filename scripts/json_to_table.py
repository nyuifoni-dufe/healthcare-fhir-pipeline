import argparse
import json
import csv
from contextlib import ExitStack
from tempfile import TemporaryDirectory
from collections import Counter, defaultdict
from pathlib import Path


# Project directories
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BRONZE_PATH = PROJECT_ROOT / "data" / "bronze"
STAGING_PATH = PROJECT_ROOT / "data" / "staging"


def flatten_dict(data, parent_key="", separator="."):
    """Flatten nested dictionaries; preserve arrays as JSON strings."""
    flattened = {}

    for key, value in data.items():
        # Build a column name using the parent and current keys.
        new_key = (
            f"{parent_key}{separator}{key}"
            if parent_key else key
        )

        if isinstance(value, dict) and value:
            # Recursively flatten non-empty nested dictionaries.
            flattened.update(
                flatten_dict(value, new_key, separator)
            )

        elif isinstance(value, (list, dict)):
            # Preserve arrays and empty dictionaries in a single cell.
            flattened[new_key] = json.dumps(value, ensure_ascii=False)

        else:
            # Preserve scalar values, including None.
            flattened[new_key] = value

    return flattened


def extract_bundle(file_path):
    """Extract and flatten the resources of one FHIR Bundle."""
    with file_path.open("r", encoding="utf-8") as file:
        fhir_data = json.load(file)

    # Check the outer structure of the bundle.
    if not isinstance(fhir_data, dict):
        raise ValueError("Expected a JSON object.")

    if fhir_data.get("resourceType") != "Bundle":
        raise ValueError("File is not a FHIR Bundle.")

    entries = fhir_data.get("entry", [])

    if not isinstance(entries, list):
        raise ValueError("Bundle entries must be a list.")

    # Group records into lists keyed by resource type.
    grouped_resources = defaultdict(list)

    for entry_index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"Invalid entry at index {entry_index}.")

        resource = entry.get("resource")

        if not isinstance(resource, dict):
            raise ValueError(f"Missing resource at index {entry_index}.")

        resource_type = resource.get("resourceType")

        if not isinstance(resource_type, str) or not resource_type.strip():
            raise ValueError(f"Missing resource type at index {entry_index}.")

        # Flatten each resource and attach its source lineage.
        flattened_resource = flatten_dict(resource)

        lineage = {
            "_source_file": file_path.name,
            "_entry_index": entry_index,
            "_full_url": entry.get("fullUrl"),
        }

        if any(key in flattened_resource for key in lineage):
            raise ValueError(f"Lineage column collision at index {entry_index}.")

        flattened_resource.update(lineage)
        grouped_resources[resource_type].append(flattened_resource)

    return grouped_resources, len(entries)


def discover_schema(json_files):
    """Find the union of columns and resource counts across selected bundles."""
    resource_schemas = defaultdict(set)
    resource_counts = Counter()
    total_source_entries = 0

    for file_path in json_files:
        # Extract a single bundle. Include the filename in errors.
        try:
            grouped_resources, source_entries = extract_bundle(file_path)
        except (OSError, ValueError) as error:
            raise ValueError(f"{file_path.name}: {error}") from error

        total_source_entries += source_entries

        for resource_type in grouped_resources:
            resource_counts[resource_type] += len(grouped_resources[resource_type])

            # Add every unique field name without retaining the data rows.
            resource_schemas[resource_type].update(
                column
                for record in grouped_resources[resource_type]
                for column in record.keys()
            )

        # Discard the current bundle's extracted groups before the next file.
        del grouped_resources

    return resource_schemas, resource_counts, total_source_entries


def write_staging_tables(
    json_files, schemas, expected_counts, output_dir
):

    output_dir.mkdir(parents=True, exist_ok=True)

    written_counts = Counter()

    # Create a temporary directory for the extraction
    with TemporaryDirectory(
        prefix="fhir_staging_",
        dir=output_dir
    ) as temp_dir:

        temp_path = Path(temp_dir)

        with ExitStack() as stack:

            writers = {}

            # Create one CSV writer per resource type
            for resource_type, columns in sorted(schemas.items()):

                file_path = temp_path / f"{resource_type}.csv"

                file = stack.enter_context(
                    file_path.open(
                        "w",
                        encoding="utf-8",
                        newline=""
                    )
                )

                writer = csv.DictWriter(
                    file,
                    fieldnames=sorted(columns)
                )

                writer.writeheader()

                writers[resource_type] = writer

            # Process source files one at a time
            for file_path in json_files:

                grouped_resources, _ = extract_bundle(file_path)

                for resource_type, records in grouped_resources.items():

                    writers[resource_type].writerows(records)

                    written_counts[resource_type] += len(records)

                del grouped_resources

        # Reconcile all resource counts before publishing
        if written_counts != expected_counts:

            raise ValueError(
                "Staging record counts do not match discovered counts."
            )

        # Move completed CSV files into their destination
        for file_path in temp_path.glob("*.csv"):

            file_path.replace(output_dir / file_path.name)

    return written_counts



def main():

    # Section 1: Configure command-line arguments
    parser = argparse.ArgumentParser(
        description="Extract FHIR resources into staging."
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of JSON files to process."
    )

    args = parser.parse_args()

    # Section 2: Validate command-line arguments
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be greater than zero.")

    # Section 3: Discover source JSON files
    json_files = sorted(
        path for path in BRONZE_PATH.glob("*.json")
        if path.is_file()
    )

    print("Available JSON files:", len(json_files))

    # Section 4: Apply the processing limit
    if args.limit is not None:
        json_files = json_files[:args.limit]

    if not json_files:
        print("No JSON files found in Bronze.")
        return 1

    print("Selected files:", len(json_files))

    # Section 5: Pass 1 - Discover resource schemas
    print("\nDiscovering resource schemas...")

    try:

        schemas, counts, source_entries = discover_schema(
            json_files
        )

    except (OSError, ValueError) as error:

        print("Schema discovery failed:", error)
        return 1

    # Section 6: Display the schema inventory
    print("\n--- Resource Schema Inventory ---")

    print(
        f"{'Resource Type':<25}"
        f"{'Records':>12}"
        f"{'Columns':>12}"
    )

    for resource_type, count in counts.most_common():

        column_count = len(schemas[resource_type])

        print(
            f"{resource_type:<25}"
            f"{count:>12,}"
            f"{column_count:>12}"
        )

    # Section 7: Reconcile discovered records
    counted_resources = sum(counts.values())

    print("\n--- Schema Discovery Summary ---")
    print("Files processed:", len(json_files))
    print("Resource types discovered:", len(schemas))
    print(f"Source entries: {source_entries:,}")
    print(f"Counted resources: {counted_resources:,}")

    if source_entries != counted_resources:

        print("Schema reconciliation: FAILED")
        return 1

    print("Schema reconciliation: PASSED")

    # Section 8: Determine the output directory
    if args.limit is None:

        output_dir = STAGING_PATH

    else:

        output_dir = STAGING_PATH / f"_sample_{args.limit}"

    # Section 9: Pass 2 - Generate staging CSV tables
    print("\n--- Writing Staging Tables ---")

    try:

        written_counts = write_staging_tables(
            json_files,
            schemas,
            counts,
            output_dir
        )

    except (OSError, ValueError, csv.Error) as error:

        print("Staging extraction failed:", error)
        return 1

    # Section 10: Display staging results
    print("\n--- Staging Summary ---")

    for resource_type, count in written_counts.most_common():

        print(f"{resource_type:<25} {count:>12,}")

    print("\nCSV files generated:", len(written_counts))
    print(f"Total records written: {sum(written_counts.values()):,}")
    print("Staging reconciliation: PASSED")
    print("Output directory:", output_dir)

    # Section 11: Return successful execution status
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
