"""
Healthcare FHIR Data Engineering Pipeline
Day 26: Rejected Claim Reprocessing
"""

# ==========================================================
# 1. IMPORT LIBRARIES
# ==========================================================

import argparse
import csv
import hashlib
import json

from pathlib import Path
from uuid import UUID, uuid4
from datetime import datetime, timezone

from scripts import transform_claims as claims


PROJECT_ROOT = Path(__file__).resolve().parents[1]


# ==========================================================
# 2. REUSABLE CSV FUNCTIONS
# ==========================================================

def read_csv(file_path):

    with file_path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file, strict=True)

        if not reader.fieldnames:
            raise ValueError("CSV header is missing.")

        if len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError("Duplicate CSV column names.")

        records = list(reader)

        for record in records:

            if None in record or None in record.values():
                raise ValueError("Invalid CSV record structure.")

        return reader.fieldnames, records


def write_csv(file_path, columns, records):

    with file_path.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as file:

        writer = csv.DictWriter(file, fieldnames=columns)

        writer.writeheader()

        writer.writerows(records)


# ==========================================================
# 3. GENERATE FILE FINGERPRINT
# ==========================================================

def generate_hash(file_path):

    with file_path.open("rb") as file:

        return hashlib.file_digest(
            file,
            "sha256"
        ).hexdigest()


# ==========================================================
# 4. PRESERVE RECORD IDENTITY AND LINEAGE
# ==========================================================

def record_key(record):

    return (
        record["id"],
        record["_source_file"],
        record["_entry_index"],
        record["_full_url"]
    )


def index_records(records, id_column):

    indexed = {}

    for record in records:

        # Normalize UUIDs when checking uniqueness.

        resource_id = str(UUID(record[id_column]))

        if resource_id in indexed:
            raise ValueError("Duplicate resource identifier detected.")

        indexed[resource_id] = record

    return indexed


# ==========================================================
# 5. MAIN REPROCESSING WORKFLOW
# ==========================================================

def reprocess_claims(work_dir):

    work_dir = work_dir.resolve()

    # Protect the main project from accidental modifications.

    if work_dir.is_relative_to(PROJECT_ROOT):
        raise ValueError(
            "Reprocessing directory must be outside the project."
        )

    csv.field_size_limit(100 * 1024 * 1024)

    staging_path = work_dir / "Claim.csv"

    rejected_path = work_dir / "initial_claims_rejected.csv"

    accepted_path = work_dir / "initial_claims.csv"

    corrections_path = work_dir / "corrections.json"

    input_files = [
        staging_path,
        rejected_path,
        accepted_path,
        corrections_path
    ]

    # Capture original file fingerprints for audit purposes.

    original_hashes = {
        path.name: generate_hash(path)
        for path in input_files
    }

    columns, staging_records = read_csv(staging_path)

    _, rejected_records = read_csv(rejected_path)

    _, initially_accepted = read_csv(accepted_path)

    staging_index = index_records(staging_records, "id")

    rejected_index = index_records(rejected_records, "id")

    accepted_index = index_records(initially_accepted, "claim_id")

    # Verify the initial accepted and rejected populations.

    if set(accepted_index) & set(rejected_index):

        raise ValueError(
            "Accepted and rejected records overlap."
        )

    if set(accepted_index) | set(rejected_index) != set(staging_index):

        raise ValueError(
            "Initial record reconciliation failed."
        )

    # Confirm that each rejected record matches its
    # unchanged original staging record.

    for resource_id, rejected in rejected_index.items():

        original = staging_index[resource_id]

        rejected_snapshot = {
            key: value
            for key, value in rejected.items()
            if key != "validation_issues"
        }

        if rejected_snapshot != original:

            raise ValueError(
                "Rejected record differs from original staging."
            )

    # Load explicitly documented corrections.

    with corrections_path.open(
        "r",
        encoding="utf-8"
    ) as file:

        corrections = json.load(file)

    if not isinstance(corrections, list) or not corrections:

        raise ValueError("No approved corrections supplied.")

    corrected_records = {
        resource_id: record.copy()
        for resource_id, record in staging_index.items()
    }

    corrected_ids = set()

    audit_entries = []


    # ======================================================
    # 6. VALIDATE AND APPLY APPROVED CORRECTIONS
    # ======================================================

    for correction in corrections:

        resource_id = str(UUID(correction["id"]))

        # Only previously rejected records may be corrected.

        if resource_id not in rejected_index:

            raise ValueError(
                "Correction does not target a rejected record."
            )

        if resource_id in corrected_ids:

            raise ValueError(
                "Duplicate correction request."
            )

        original = staging_index[resource_id]

        # Verify identity and source lineage.

        if record_key(correction) != record_key(original):

            raise ValueError(
                "Correction lineage mismatch."
            )

        field = correction["field"]

        # This workflow supports monetary amount
        # corrections only.

        if field != "total.value":

            raise ValueError(
                "Unsupported correction field."
            )

        errors = json.loads(
            rejected_index[resource_id]["validation_issues"]
        )

        if not any(
            issue["code"] == "INVALID_MONETARY_AMOUNT"
            and issue["field"] == field
            for issue in errors
        ):

            raise ValueError(
                "Correction does not match a recorded error."
            )

        # Prevent stale corrections from overwriting changes.

        if original[field] != correction["old_value"]:

            raise ValueError(
                "Original value does not match correction."
            )

        # Require review metadata.

        if not correction["approved_by"].strip():

            raise ValueError("Correction reviewer is missing.")

        if not correction["reason"].strip():

            raise ValueError("Correction reason is missing.")

        new_value = correction["new_value"]

        if not isinstance(new_value, str):

            raise ValueError("Corrected value must be a string.")

        if new_value == original[field]:

            raise ValueError("Correction does not change the value.")

        # Apply the correction to an isolated record copy.

        corrected_records[resource_id][field] = new_value

        corrected_ids.add(resource_id)

        audit_entries.append({
            "resource_id": resource_id,
            "field": field,
            "approved_by": correction["approved_by"],
            "reason": correction["reason"]
        })


    # ======================================================
    # 7. CREATE A SEPARATE REPROCESSING ATTEMPT
    # ======================================================

    attempt_id = str(uuid4())

    output_dir = work_dir / "attempts" / attempt_id

    output_dir.mkdir(parents=True, exist_ok=False)

    corrected_staging_path = output_dir / "Claim.csv"

    records = list(corrected_records.values())

    write_csv(
        corrected_staging_path,
        columns,
        records
    )


    # ======================================================
    # 8. RERUN THE ORIGINAL CLAIM TRANSFORMATION
    # ======================================================

    claims.run_financial_pipeline(
        resource_type="Claim",
        load_records=lambda config: records,
        transform_record=claims.transform_claim,
        target_columns=claims.TARGET_COLUMNS,
        primary_key="claim_id",
        amount_column="total_amount",
        currency_column="currency",
        silver_path=output_dir / "claims.csv",
        verify_path=output_dir / "claims_rejected.csv",
        warnings_path=output_dir / "claims_warnings.csv"
    )


    # ======================================================
    # 9. RECONCILE REPROCESSING RESULTS
    # ======================================================

    _, accepted_after = read_csv(output_dir / "claims.csv")

    _, rejected_after = read_csv(
        output_dir / "claims_rejected.csv"
    )

    final_accepted = index_records(
        accepted_after,
        "claim_id"
    )

    final_rejected = index_records(
        rejected_after,
        "id"
    )

    # Ensure no records were duplicated or lost.

    if set(final_accepted) & set(final_rejected):

        raise ValueError(
            "Final accepted and rejected records overlap."
        )

    if set(final_accepted) | set(final_rejected) != set(staging_index):

        raise ValueError(
            "Final record reconciliation failed."
        )

    # Previously accepted records must remain unchanged.

    for resource_id, record in accepted_index.items():

        if final_accepted.get(resource_id) != record:

            raise ValueError(
                "Previously accepted record changed."
            )

    recovered_ids = set(rejected_index) & set(final_accepted)

    if not recovered_ids.issubset(corrected_ids):

        raise ValueError(
            "Unapproved record recovery detected."
        )

    # Confirm that original files were not modified.

    for path in input_files:

        if generate_hash(path) != original_hashes[path.name]:

            raise ValueError(
                "Original input file was modified."
            )


    # ======================================================
    # 10. GENERATE THE REPROCESSING AUDIT REPORT
    # ======================================================

    for entry in audit_entries:

        if entry["resource_id"] in recovered_ids:

            entry["status"] = "RECOVERED"

        else:

            entry["status"] = "STILL_REJECTED"

    status = (
        "PARTIAL_RECOVERY"
        if final_rejected
        else "COMPLETE_RECOVERY"
    )

    audit = {
        "attempt_id": attempt_id,
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "resource_type": "Claim",
        "source_records": len(staging_records),
        "initial_accepted": len(accepted_index),
        "initial_rejected": len(rejected_index),
        "approved_corrections": len(corrected_ids),
        "recovered_records": len(recovered_ids),
        "final_accepted": len(final_accepted),
        "remaining_rejected": len(final_rejected),
        "original_file_hashes": original_hashes,
        "corrections": audit_entries,
        "status": status
    }

    with (output_dir / "reprocessing_audit.json").open(
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(audit, file, indent=4)


    # ======================================================
    # 11. DISPLAY FINAL SUMMARY
    # ======================================================

    print("\n--- Reprocessing Summary ---")

    print("Initial accepted:", len(accepted_index))
    print("Initial rejected:", len(rejected_index))
    print("Approved corrections:", len(corrected_ids))
    print("Recovered records:", len(recovered_ids))
    print("Final accepted:", len(final_accepted))
    print("Remaining rejected:", len(final_rejected))

    print("Record reconciliation: PASSED")
    print("Duplicate prevention: PASSED")
    print("Original file integrity: PASSED")

    print("Reprocessing status:", status)
    print("Output directory:", output_dir)

    return 2 if status == "PARTIAL_RECOVERY" else 0


# ==========================================================
# 12. COMMAND-LINE INTERFACE
# ==========================================================

def main():

    parser = argparse.ArgumentParser(
        description="Reprocess rejected Claim records."
    )

    parser.add_argument(
        "--work-dir",
        type=Path,
        required=True
    )

    args = parser.parse_args()

    try:

        return reprocess_claims(args.work_dir)

    except Exception as error:

        print("Reprocessing FAILED:", type(error).__name__)

        return 1


if __name__ == "__main__":
    raise SystemExit(main())