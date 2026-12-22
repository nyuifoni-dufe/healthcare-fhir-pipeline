import pandas as pd
import json
import re
import argparse
from datetime import date, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

STAGING_PATH = PROJECT_ROOT / "data" / "staging"
DOCS_PATH = PROJECT_ROOT / "docs"

def load_table(file_path):

    df = pd.read_csv(
        file_path,
        dtype="string",
        keep_default_na=False
    )

    return df


def profile_columns(df, resource_type):

    profile_results = []

    total_records = len(df)

    for column in df.columns:

        # Retrieve the current column
        series = df[column]

        # Identify missing and blank values
        missing_mask = (
            series.isna()
            | series.str.strip().eq("").fillna(False)
        )

        # Calculate counts
        missing_count = int(missing_mask.sum())

        non_missing_count = total_records - missing_count

        # Calculate percentages
        missing_percentage = (
            round(missing_count / total_records * 100, 2)
            if total_records else 0
        )

        completeness_percentage = (
            round(non_missing_count / total_records * 100, 2)
            if total_records else 0
        )

        # Count distinct non-missing values
        unique_count = series[~missing_mask].nunique()

        # Store column statistics
        profile_results.append({
            "resource_type": resource_type,
            "column_name": column,
            "total_records": total_records,
            "missing_count": missing_count,
            "non_missing_count": non_missing_count,
            "missing_percentage": missing_percentage,
            "completeness_percentage": completeness_percentage,
            "unique_count": unique_count
        })

    return pd.DataFrame(profile_results)


def profile_resource_ids(df, resource_type):

    total_records = len(df)

    # Check whether the ID column exists
    if "id" not in df.columns:

        return {
            "resource_type": resource_type,
            "total_records": total_records,
            "id_column_present": False,
            "missing_ids": total_records,
            "unique_ids": 0,
            "duplicate_ids": 0,
            "duplicate_rows": 0,
            "excess_duplicate_rows": 0
        }

    # Retrieve the ID column
    ids = df["id"]

    # Identify missing IDs
    missing_mask = (
        ids.isna()
        | ids.str.strip().eq("").fillna(False)
    )

    missing_ids = int(missing_mask.sum())

    # Exclude missing IDs from duplicate analysis
    valid_ids = ids[~missing_mask]

    # Identify repeated IDs
    duplicate_mask = valid_ids.duplicated(keep=False)

    # Count distinct duplicated IDs
    duplicate_ids = valid_ids[duplicate_mask].nunique()

    # Count all rows involved in duplication
    duplicate_rows = int(duplicate_mask.sum())

    # Count repetitions beyond the first occurrence
    excess_duplicate_rows = int(
        valid_ids.duplicated(keep="first").sum()
    )

    return {
        "resource_type": resource_type,
        "total_records": total_records,
        "id_column_present": True,
        "missing_ids": missing_ids,
        "unique_ids": valid_ids.nunique(),
        "duplicate_ids": duplicate_ids,
        "duplicate_rows": duplicate_rows,
        "excess_duplicate_rows": excess_duplicate_rows
    }


def classify_value(value):

    value = str(value).strip()

    # Identify Boolean values
    if value.lower() in {"true", "false"}:

        return "boolean"

    # Identify JSON arrays and objects
    if value.startswith(("[", "{")):

        try:
            parsed = json.loads(value)

            if isinstance(parsed, list):
                return "json_array"

            if isinstance(parsed, dict):
                return "json_object"

        except json.JSONDecodeError:
            pass

    # Identify integer values
    if re.fullmatch(r"[+-]?\d+", value):

        return "integer"

    # Identify decimal and scientific notation
    if re.fullmatch(
        r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?",
        value
    ):

        return "decimal"

    # Identify date values
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):

        try:
            date.fromisoformat(value)

            return "date"

        except ValueError:
            pass

    # Identify datetime values
    if "T" in value:

        try:
            datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

            return "datetime"

        except ValueError:
            pass

    # Default classification
    return "string"


def profile_data_types(df, resource_type):

    results = []

    for column in df.columns:

        series = df[column]

        # Identify missing values
        missing_mask = (
            series.isna()
            | series.str.strip().eq("").fillna(False)
        )

        # Select populated values
        non_missing = series[~missing_mask]

        if non_missing.empty:

            inferred_type = "empty"
            observed_types = ""

        else:

            # Classify every populated value
            detected_types = non_missing.map(classify_value)

            type_counts = detected_types.value_counts()

            types = set(type_counts.index)

            observed_types = ", ".join(sorted(types))

            # Determine the suggested column type
            if len(types) == 1:

                inferred_type = next(iter(types))

            elif types.issubset({"integer", "decimal"}):

                inferred_type = "decimal"

            else:

                inferred_type = "mixed"

        results.append({
            "resource_type": resource_type,
            "column_name": column,
            "inferred_type": inferred_type,
            "observed_types": observed_types
        })

    return pd.DataFrame(results)



def main():

    # Section 1: Configure command-line arguments
    parser = argparse.ArgumentParser(
        description="Profile FHIR staging tables."
    )

    parser.add_argument(
        "--resource",
        type=str,
        default=None,
        help="Profile a specific FHIR resource type."
    )

    args = parser.parse_args()

    # Section 2: Discover staging CSV files
    csv_files = sorted(
        path for path in STAGING_PATH.glob("*.csv")
        if path.is_file()
    )

    print("Available staging tables:", len(csv_files))

    # Section 3: Select a specific resource if requested
    if args.resource is not None:

        csv_files = [
            path for path in csv_files
            if path.stem.lower() == args.resource.lower()
        ]

    if not csv_files:
        print("No matching staging tables found.")
        return 1

    # Section 4: Initialize profiling results
    all_column_profiles = []
    all_id_profiles = []
    all_type_profiles = []

    total_records = 0

    # Section 5: Profile each staging table
    for file_path in csv_files:

        resource_type = file_path.stem

        print(f"\nProfiling: {resource_type}")

        df = load_table(file_path)

        total_records += len(df)

        # Generate column completeness statistics
        column_profile = profile_columns(
            df, resource_type
        )

        # Generate resource ID statistics
        id_profile = profile_resource_ids(
            df, resource_type
        )

        # Generate data type statistics
        type_profile = profile_data_types(
            df, resource_type
        )

        # Store the profiling results
        all_column_profiles.append(column_profile)
        all_id_profiles.append(id_profile)
        all_type_profiles.append(type_profile)

        print("Records:", len(df))
        print("Columns:", len(df.columns))
        print("Missing IDs:", id_profile["missing_ids"])
        print("Duplicate IDs:", id_profile["duplicate_ids"])

        # Release the current staging DataFrame
        del df

    # Section 6: Combine profiling results
    column_report = pd.concat(
        all_column_profiles,
        ignore_index=True
    )

    id_report = pd.DataFrame(all_id_profiles)

    type_report = pd.concat(
        all_type_profiles,
        ignore_index=True
    )

    # Section 7: Display the profiling summary
    print("\n--- Profiling Summary ---")

    print("Tables profiled:", len(csv_files))
    print(f"Records profiled: {total_records:,}")
    print("Columns profiled:", len(column_report))
    print("Missing IDs:", id_report["missing_ids"].sum())
    print("Duplicate IDs:", id_report["duplicate_ids"].sum())

    # Section 8: Generate reports for the full dataset
    if args.resource is None:

        DOCS_PATH.mkdir(parents=True, exist_ok=True)

        column_report.to_csv(
            DOCS_PATH / "column_profile.csv",
            index=False
        )

        id_report.to_csv(
            DOCS_PATH / "resource_id_profile.csv",
            index=False
        )

        type_report.to_csv(
            DOCS_PATH / "data_type_profile.csv",
            index=False
        )

        print("\nProfiling reports generated successfully.")

    else:

        print("\n--- Column Profile ---")
        print(column_report.to_string(index=False))

        print("\n--- Resource ID Profile ---")
        print(id_report.to_string(index=False))

        print("\n--- Data Type Profile ---")
        print(type_report.to_string(index=False))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
