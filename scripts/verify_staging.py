
import csv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

STAGING_PATH = PROJECT_ROOT / "data" / "staging"

INVENTORY_PATH = (
    PROJECT_ROOT / "docs" / "resource_inventory.csv"
)

# Support large FHIR fields stored inside CSV cells
csv.field_size_limit(100 * 1024 * 1024)


def load_expected_counts():

    expected_counts = {}

    with INVENTORY_PATH.open(
        "r", encoding="utf-8", newline=""
    ) as file:

        reader = csv.DictReader(file)

        for row in reader:

            expected_counts[row["resource_type"]] = int(
                row["record_count"]
            )

    return expected_counts


def count_csv_records(file_path):

    with file_path.open(
        "r", encoding="utf-8", newline=""
    ) as file:

        reader = csv.reader(file, strict=True)

        # Read the CSV header
        header = next(reader, None)

        if not header:
            raise ValueError(f"Missing header: {file_path.name}")

        column_count = len(header)
        record_count = 0

        for row in reader:

            # Verify that every row matches the header width
            if len(row) != column_count:

                raise ValueError(
                    f"Invalid column count in {file_path.name}"
                )

            record_count += 1

    return record_count


def main():

    expected_counts = load_expected_counts()

    actual_counts = {}

    csv_files = sorted(STAGING_PATH.glob("*.csv"))

    for file_path in csv_files:

        resource_type = file_path.stem

        actual_counts[resource_type] = count_csv_records(
            file_path
        )

    print("\n--- Staging Reconciliation Report ---")

    print(
        f"{'Resource Type':<25}"
        f"{'Expected':>12}"
        f"{'Actual':>12}"
        f"{'Difference':>12}"
        f"{'Status':>10}"
    )

    all_passed = True

    resource_types = sorted(
        set(expected_counts) | set(actual_counts)
    )

    for resource_type in resource_types:

        expected = expected_counts.get(resource_type, 0)
        actual = actual_counts.get(resource_type, 0)

        difference = actual - expected

        passed = (
            difference == 0
            and resource_type in expected_counts
            and resource_type in actual_counts
        )

        status = "PASS" if passed else "FAIL"

        if not passed:
            all_passed = False

        print(
            f"{resource_type:<25}"
            f"{expected:>12,}"
            f"{actual:>12,}"
            f"{difference:>12,}"
            f"{status:>10}"
        )

    print("\nExpected tables:", len(expected_counts))
    print("Actual tables:", len(actual_counts))

    print("Expected records:", sum(expected_counts.values()))
    print("Actual records:", sum(actual_counts.values()))

    if all_passed:

        print("Independent reconciliation: PASSED")
        return 0

    print("Independent reconciliation: FAILED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
