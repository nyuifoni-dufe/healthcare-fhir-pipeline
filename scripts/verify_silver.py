"""
Script: verify_silver.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Independently verify Silver datasets against staging
    records and Verify rejection reports.

Responsibilities:
    1. Reconcile source resource counts.
    2. Verify accepted and rejected records.
    3. Verify warning report counts.
    4. Reconcile derived Observation components.
    5. Display overall Silver quality statistics.
"""


# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import csv                 # Read CSV datasets
import json                # Parse nested component arrays

from pathlib import Path   # Manage filesystem paths
from uuid import UUID      # Verify normalized UUID identifiers
from collections import defaultdict
from decimal import Decimal, InvalidOperation, Inexact, localcontext


# ==========================================================
# 2. CONFIGURE PROJECT DIRECTORIES
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

STAGING_PATH = PROJECT_ROOT / "data" / "staging"

SILVER_PATH = PROJECT_ROOT / "data" / "silver"

VERIFY_PATH = PROJECT_ROOT / "data" / "verify"

# Allow large FHIR JSON structures inside CSV cells.

csv.field_size_limit(100 * 1024 * 1024)


# ==========================================================
# 3. DEFINE CORE RESOURCE MAPPINGS
# ==========================================================

# Each FHIR resource maps to its relational Silver dataset.

RESOURCE_MAPPINGS = {
    "Patient": "patients",
    "Encounter": "encounters",
    "Observation": "observations",
    "Condition": "conditions",
    "Procedure": "procedures",
    "Claim": "claims",
    "ExplanationOfBenefit": "explanation_of_benefits"
}

# Define the expected primary key for each core resource.

PRIMARY_KEYS = {
    "Patient": "patient_id",
    "Encounter": "encounter_id",
    "Observation": "observation_id",
    "Condition": "condition_id",
    "Procedure": "procedure_id",
    "Claim": "claim_id",
    "ExplanationOfBenefit": "eob_id"
}


# ==========================================================
# 4. DEFINE INDEPENDENT CSV RECORD COUNTER
# ==========================================================

def count_csv_records(path):

    """
    Count CSV data records while verifying that every
    record follows the expected CSV header width.

    Returns:
        int: Number of records excluding the header.
    """

    if not path.exists():

        raise FileNotFoundError(
            f"Required dataset not found: {path}"
        )

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.reader(
            file,
            strict=True
        )

        # Read the header separately so it is not
        # included in the record count.

        header = next(reader, None)

        if not header:

            raise ValueError(
                f"Missing CSV header: {path.name}"
            )

        column_count = len(header)

        record_count = 0

        # Count records and verify column width.

        for row in reader:

            if len(row) != column_count:

                raise ValueError(
                    f"Invalid row width: {path.name}"
                )

            record_count += 1

    return record_count


# ==========================================================
# 5. RECONCILE CORE FHIR RESOURCE COUNTS
# ==========================================================

def reconcile_core_resources():

    """
    Verify that every core source resource is represented
    by an accepted Silver record or a rejected Verify record.

    Returns:
        dict: Overall resource reconciliation statistics.
    """

    total_source = 0

    total_accepted = 0

    total_rejected = 0

    total_warning_records = 0

    all_passed = True

    print("--- Core Resource Reconciliation ---")

    print(
        f"{'Resource':<25}"
        f"{'Source':>10}"
        f"{'Accepted':>10}"
        f"{'Rejected':>10}"
        f"{'Warnings':>10}"
        f"{'Status':>10}"
    )

    # Process all seven core FHIR resources.

    for resource, table in RESOURCE_MAPPINGS.items():

        # Count original staging records.

        source_count = count_csv_records(
            STAGING_PATH / f"{resource}.csv"
        )

        # Count accepted Silver records.

        accepted_count = count_csv_records(
            SILVER_PATH / f"{table}.csv"
        )

        # Count rejected records.

        rejected_count = count_csv_records(
            VERIFY_PATH / f"{table}_rejected.csv"
        )

        # Warning reports describe accepted records.
        # They are not additional source resources.

        warning_count = count_csv_records(
            VERIFY_PATH / f"{table}_warnings.csv"
        )

        # Every source resource must be accepted or rejected.

        passed = (
            source_count
            == accepted_count + rejected_count
        )

        # Warning-record counts must not exceed the
        # number of accepted records.

        if warning_count > accepted_count:

            passed = False

        if not passed:

            all_passed = False

        status = "PASS" if passed else "FAIL"

        print(
            f"{resource:<25}"
            f"{source_count:>10,}"
            f"{accepted_count:>10,}"
            f"{rejected_count:>10,}"
            f"{warning_count:>10,}"
            f"{status:>10}"
        )

        # Aggregate overall resource counts.

        total_source += source_count

        total_accepted += accepted_count

        total_rejected += rejected_count

        total_warning_records += warning_count

    return {
        "source": total_source,
        "accepted": total_accepted,
        "rejected": total_rejected,
        "warnings": total_warning_records,
        "passed": all_passed
    }


# ==========================================================
# 6. RECONCILE OBSERVATION COMPONENT RECORDS
# ==========================================================

def reconcile_observation_components():

    """
    Compare nested component arrays belonging to accepted
    Silver Observations against derived component rows.

    Component records are counted separately from
    independent FHIR resources.
    """

    observation_path = (
        SILVER_PATH / "observations.csv"
    )

    component_path = (
        SILVER_PATH / "observation_components.csv"
    )

    expected_components = 0

    # Count nested components in accepted Observations.

    with observation_path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        for record in reader:

            raw_components = record["components"]

            if raw_components.strip():

                components = json.loads(raw_components)

                if not isinstance(components, list):

                    raise ValueError(
                        "Invalid Silver component array"
                    )

                expected_components += len(components)

    # Count normalized Observation component records.

    actual_components = count_csv_records(
        component_path
    )

    passed = (
        expected_components == actual_components
    )

    print("\n--- Observation Component Reconciliation ---")

    print("Expected components:", expected_components)

    print("Actual components:", actual_components)

    print(
        "Component variance:",
        actual_components - expected_components
    )

    print(
        "Component reconciliation:",
        "PASSED" if passed else "FAILED"
    )

    return {
        "expected": expected_components,
        "actual": actual_components,
        "passed": passed
    }

# ==========================================================
# SILVER PRIMARY AND FOREIGN KEY VERIFICATION
# ==========================================================

def verify_silver_keys():

    """
    Verify primary key uniqueness, parent foreign keys
    and clinical and financial relationship consistency
    across all accepted Silver resources.

    Returns:
        dict:
            Primary key and relationship verification results.
    """

    # Initialize resource primary key collections.

    primary_ids = {}

    # Map accepted Encounters to their associated Patients.

    encounter_patients = {}

    # Map accepted Claims to their associated Patients.

    claim_patients = {}

    # Track expected component counts for each Observation.

    observation_component_counts = {}

    print("\n--- Silver Primary and Foreign Key Verification ---")

    # ------------------------------------------------------
    # 1. Process core resources in dependency order
    # ------------------------------------------------------

    # RESOURCE_MAPPINGS processes Patient before Encounter
    # and Claim before ExplanationOfBenefit.

    for resource, table in RESOURCE_MAPPINGS.items():

        path = SILVER_PATH / f"{table}.csv"

        primary_key = PRIMARY_KEYS[resource]

        resource_ids = set()

        # --------------------------------------------------
        # 2. Verify each Silver resource
        # --------------------------------------------------

        for record in iter_csv_records(path):

            resource_id = record[primary_key]

            # Verify the primary key is populated
            # and contains a normalized UUID.

            if not resource_id.strip():

                raise ValueError(
                    f"Missing {resource} primary key"
                )

            try:

                normalized_id = str(UUID(resource_id))

            except ValueError:

                raise ValueError(
                    f"Invalid {resource} UUID"
                )

            if normalized_id != resource_id:

                raise ValueError(
                    f"Non-normalized {resource} UUID"
                )

            # Detect duplicate resource identifiers.

            if resource_id in resource_ids:

                raise ValueError(
                    f"Duplicate {resource} primary key"
                )

            resource_ids.add(resource_id)

            # ------------------------------------------------
            # 3. Verify Patient foreign keys
            # ------------------------------------------------

            # Every core resource except Patient contains
            # a Patient foreign key.

            if resource != "Patient":

                patient_id = record["patient_id"]

                if patient_id not in primary_ids["Patient"]:

                    raise ValueError(
                        f"Orphaned Patient reference in {resource}"
                    )

            # ------------------------------------------------
            # 4. Store accepted Encounter relationships
            # ------------------------------------------------

            if resource == "Encounter":

                encounter_patients[resource_id] = (
                    record["patient_id"]
                )

            # ------------------------------------------------
            # 5. Verify clinical Encounter relationships
            # ------------------------------------------------

            if resource in {
                "Observation",
                "Condition",
                "Procedure"
            }:

                encounter_id = record["encounter_id"]

                if encounter_id not in encounter_patients:

                    raise ValueError(
                        f"Orphaned Encounter reference in {resource}"
                    )

                if encounter_patients[encounter_id] != (
                    record["patient_id"]
                ):

                    raise ValueError(
                        f"Patient-Encounter mismatch in {resource}"
                    )

            # ------------------------------------------------
            # 6. Store accepted Claim relationships
            # ------------------------------------------------

            if resource == "Claim":

                claim_patients[resource_id] = (
                    record["patient_id"]
                )

            # ------------------------------------------------
            # 7. Verify EOB Claim relationships
            # ------------------------------------------------

            if resource == "ExplanationOfBenefit":

                claim_id = record["claim_id"]

                if claim_id not in claim_patients:

                    raise ValueError(
                        "Orphaned EOB Claim reference"
                    )

                if claim_patients[claim_id] != (
                    record["patient_id"]
                ):

                    raise ValueError(
                        "EOB Patient-Claim relationship mismatch"
                    )

            # ------------------------------------------------
            # 8. Track Observation component array counts
            # ------------------------------------------------

            if resource == "Observation":

                raw_components = record["components"]

                if raw_components.strip():

                    components = json.loads(raw_components)

                    if not isinstance(components, list):

                        raise ValueError(
                            "Invalid Observation component array"
                        )

                    component_count = len(components)

                else:

                    component_count = 0

                observation_component_counts[
                    resource_id
                ] = component_count

        # Store verified primary keys for subsequent
        # dependent resource verification.

        primary_ids[resource] = resource_ids

        print(
            f"{resource}: "
            f"{len(resource_ids):,} unique IDs - PASSED"
        )

    # ------------------------------------------------------
    # 9. Verify Observation component composite primary keys
    # ------------------------------------------------------

    component_keys = set()

    component_path = (
        SILVER_PATH / "observation_components.csv"
    )

    for record in iter_csv_records(component_path):

        observation_id = record["observation_id"]

        component_index = int(
            record["component_index"]
        )

        # Verify the accepted parent Observation exists.

        if observation_id not in primary_ids["Observation"]:

            raise ValueError(
                "Orphaned Observation component"
            )

        # Verify that the component index corresponds
        # to an actual position in the parent JSON array.

        expected_count = observation_component_counts[
            observation_id
        ]

        if not 0 <= component_index < expected_count:

            raise ValueError(
                "Invalid Observation component index"
            )

        # Verify uniqueness of the composite primary key.

        key = (
            observation_id,
            component_index
        )

        if key in component_keys:

            raise ValueError(
                "Duplicate Observation component key"
            )

        component_keys.add(key)

    # ------------------------------------------------------
    # 10. Verify every original component position exists
    # ------------------------------------------------------

    expected_keys = {

        (observation_id, index)

        for observation_id, count
        in observation_component_counts.items()

        for index in range(count)

    }

    if expected_keys != component_keys:

        raise ValueError(
            "Observation component key reconciliation failed"
        )

    # ------------------------------------------------------
    # 11. Display overall verification results
    # ------------------------------------------------------

    print(
        "Observation components:",
        f"{len(component_keys):,} unique composite keys - PASSED"
    )

    print("\n--- Relationship Verification Summary ---")

    print("Duplicate primary keys: 0")

    print("Orphaned Patient references: 0")

    print("Orphaned Encounter references: 0")

    print("Orphaned Claim references: 0")

    print("Orphaned Observation components: 0")

    print("Patient-Encounter mismatches: 0")

    print("Patient-Claim mismatches: 0")

    print("Component key reconciliation: PASSED")

    print("Overall referential integrity: PASSED")

    return {
        "resource_ids": primary_ids,
        "component_keys": component_keys,
        "passed": True
    }

# ==========================================================
# 7. MAIN SILVER VERIFICATION PIPELINE
# ==========================================================

# ==========================================================
# INDEPENDENT CSV RECORD READER
# ==========================================================

def iter_csv_records(path):

    """
    Read CSV records individually instead of loading
    the entire dataset into memory.

    Parameters:
        path (Path):
            Source CSV file location.

    Yields:
        dict:
            Individual CSV records.
    """

    if not path.exists():

        raise FileNotFoundError(
            f"Required dataset not found: {path}"
        )

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        reader = csv.DictReader(file)

        if not reader.fieldnames:

            raise ValueError(
                f"Missing dataset header: {path.name}"
            )

        # Yield one record at a time to reduce memory usage.

        for record in reader:

            yield record

# ==========================================================
# INDEPENDENT SOURCE LINEAGE VERIFICATION
# ==========================================================

def get_lineage_key(record, staging=False):
    """
    Construct a composite key identifying the original
    FHIR resource within its source bundle.

    Parameters:
        record (dict):
            Staging, Silver or Verify record.

        staging (bool):
            Indicates whether the record uses original
            staging column names.

    Returns:
        tuple:
            Source filename, entry index and full URL.
    """

    if staging:
        source_file = record["_source_file"]
        entry_index = int(record["_entry_index"])
        full_url = record["_full_url"]

    else:
        source_file = record["source_file"]
        entry_index = int(record["source_entry_index"])
        full_url = record["source_full_url"]

    # Verify that required lineage values are populated.
    if not source_file or not full_url or entry_index < 0:
        raise ValueError("Invalid source lineage")

    return source_file, entry_index, full_url


def verify_validation_issues(record, required_severity):
    """
    Verify that rejected and warning records contain
    structured validation reasons.
    """

    issues = json.loads(record["validation_issues"])

    if not isinstance(issues, list) or not issues:
        raise ValueError("Missing validation issues")

    allowed_severities = (
        {"ERROR", "WARNING"}
        if required_severity == "ERROR"
        else {"WARNING"}
    )

    # Verify the structure of each validation issue.
    for issue in issues:

        if not isinstance(issue, dict):
            raise ValueError("Malformed validation issue")

        for field in ("code", "field", "message", "severity"):

            if not issue.get(field):
                raise ValueError(
                    f"Missing validation issue field: {field}"
                )

        if issue["severity"] not in allowed_severities:
            raise ValueError("Unexpected validation severity")

    # Confirm that the required severity is present.
    if not any(
        issue["severity"] == required_severity
        for issue in issues
    ):
        raise ValueError(
            f"Missing {required_severity} validation issue"
        )


def verify_source_lineage():
    """
    Independently reconcile staging resources against
    accepted Silver records and Verify reports.

    Verify original resource identifiers, source lineage,
    foreign key accuracy and record disposition.
    """

    print("\n--- Independent Source Lineage Verification ---")

    # Store accepted parent references by resource type.
    reference_lookups = {}

    total_verified = 0
    total_rejected = 0
    total_warnings = 0

    for resource, table in RESOURCE_MAPPINGS.items():

        primary_key = PRIMARY_KEYS[resource]

        # --------------------------------------------------
        # 1. Define source-to-target reference mappings
        # --------------------------------------------------

        reference_rules = {}

        if resource in {
            "Encounter",
            "Observation",
            "Condition",
            "Procedure"
        }:
            reference_rules["subject.reference"] = (
                "Patient",
                "patient_id"
            )

        if resource in {
            "Observation",
            "Condition",
            "Procedure"
        }:
            reference_rules["encounter.reference"] = (
                "Encounter",
                "encounter_id"
            )

        if resource in {"Claim", "ExplanationOfBenefit"}:
            reference_rules["patient.reference"] = (
                "Patient",
                "patient_id"
            )

        if resource == "ExplanationOfBenefit":
            reference_rules["claim.reference"] = (
                "Claim",
                "claim_id"
            )

        # --------------------------------------------------
        # 2. Build the original source lineage lookup
        # --------------------------------------------------

        source_lookup = {}

        for record in iter_csv_records(
            STAGING_PATH / f"{resource}.csv"
        ):

            key = get_lineage_key(record, staging=True)

            if key in source_lookup:
                raise ValueError(
                    f"{resource}: Duplicate source lineage"
                )

            # Retain only the fields needed for verification.
            source_lookup[key] = {
                "id": record["id"],
                **{
                    field: record[field]
                    for field in reference_rules
                }
            }

        accepted_lookup = {}
        rejected_keys = set()
        warning_keys = set()

        reference_lookups[resource] = {}

        # --------------------------------------------------
        # 3. Verify accepted Silver records
        # --------------------------------------------------

        for record in iter_csv_records(
            SILVER_PATH / f"{table}.csv"
        ):

            key = get_lineage_key(record)

            if key not in source_lookup:
                raise ValueError(
                    f"{resource}: Unmatched Silver lineage"
                )

            if key in accepted_lookup:
                raise ValueError(
                    f"{resource}: Duplicate Silver lineage"
                )

            source = source_lookup[key]

            # Compare the normalized original FHIR UUID
            # against the Silver primary key.
            expected_id = str(UUID(source["id"]))

            if record[primary_key] != expected_id:
                raise ValueError(
                    f"{resource}: Source ID mismatch"
                )

            # Verify that each foreign key matches the
            # original reference from the source bundle.
            for source_field, rule in reference_rules.items():

                parent_resource, target_field = rule

                reference_key = (
                    key[0],
                    source[source_field]
                )

                expected_parent = reference_lookups[
                    parent_resource
                ].get(reference_key)

                if (
                    expected_parent is None
                    or record[target_field] != expected_parent
                ):
                    raise ValueError(
                        f"{resource}: Incorrect {target_field}"
                    )

            accepted_lookup[key] = record[primary_key]

            # Build a bundle-aware reference lookup for
            # resources that depend on this resource.
            parent_key = (key[0], key[2])

            if parent_key in reference_lookups[resource]:
                raise ValueError(
                    f"{resource}: Duplicate reference key"
                )

            reference_lookups[resource][parent_key] = (
                record[primary_key]
            )

        # --------------------------------------------------
        # 4. Verify rejected records
        # --------------------------------------------------

        for record in iter_csv_records(
            VERIFY_PATH / f"{table}_rejected.csv"
        ):

            key = get_lineage_key(record, staging=True)

            if key not in source_lookup:
                raise ValueError(
                    f"{resource}: Unmatched rejected lineage"
                )

            if key in rejected_keys or key in accepted_lookup:
                raise ValueError(
                    f"{resource}: Duplicate record disposition"
                )

            # Rejected records must preserve the raw ID.
            if record["id"] != source_lookup[key]["id"]:
                raise ValueError(
                    f"{resource}: Rejected ID mismatch"
                )

            verify_validation_issues(record, "ERROR")

            rejected_keys.add(key)

        # --------------------------------------------------
        # 5. Verify warning records
        # --------------------------------------------------

        for record in iter_csv_records(
            VERIFY_PATH / f"{table}_warnings.csv"
        ):

            key = get_lineage_key(record)

            # Warnings must belong to accepted records.
            if key not in accepted_lookup:
                raise ValueError(
                    f"{resource}: Warning without accepted record"
                )

            if key in warning_keys:
                raise ValueError(
                    f"{resource}: Duplicate warning record"
                )

            if record[primary_key] != accepted_lookup[key]:
                raise ValueError(
                    f"{resource}: Warning ID mismatch"
                )

            verify_validation_issues(record, "WARNING")

            warning_keys.add(key)

        # --------------------------------------------------
        # 6. Reconcile every original source record
        # --------------------------------------------------

        processed_keys = set(accepted_lookup) | rejected_keys

        if processed_keys != set(source_lookup):
            raise ValueError(
                f"{resource}: Source lineage reconciliation failed"
            )

        total_verified += len(accepted_lookup)
        total_rejected += len(rejected_keys)
        total_warnings += len(warning_keys)

        print(
            f"{resource}: "
            f"{len(processed_keys):,} source records reconciled "
            "- PASSED"
        )

    # ------------------------------------------------------
    # 7. Display overall lineage statistics
    # ------------------------------------------------------

    print("\n--- Source Lineage Summary ---")

    print("Verified Silver records:", total_verified)
    print("Verified rejected records:", total_rejected)
    print("Verified warning records:", total_warnings)
    print("Source identifier accuracy: PASSED")
    print("Source reference accuracy: PASSED")
    print("Record disposition verification: PASSED")
    print("Overall source lineage verification: PASSED")

    return {
        "accepted": total_verified,
        "rejected": total_rejected,
        "warnings": total_warnings,
        "passed": True
    }

# ==========================================================
# INDEPENDENT FINANCIAL RECONCILIATION
# ==========================================================

def read_money_pair(amount_value, currency_value):
    """
    Independently parse a financial amount and its currency.

    Decimal is used instead of float to preserve the
    original financial precision.

    Returns:
        tuple: Decimal amount and currency code.
    """

    amount_text = amount_value.strip()
    currency = currency_value.strip()

    # Preserve completely missing monetary values.
    # Missing amounts must not be converted into zeros.
    if not amount_text and not currency:
        return None, None

    # Both monetary fields must be present together.
    if not amount_text or not currency:
        raise ValueError("Incomplete monetary pair")

    # Convert the original string directly into Decimal.
    try:
        amount = Decimal(amount_text)

    except InvalidOperation as error:

        raise ValueError(
            "Invalid financial amount"
        ) from error

    # Reject NaN, Infinity and negative Infinity.
    if not amount.is_finite():
        raise ValueError("Non-finite financial amount")

    return amount, currency


def verify_financial_reconciliation():
    """
    Independently verify Claim amounts and
    ExplanationOfBenefit payments.

    Financial reconciliation is performed at two levels:

        1. Individual resource monetary accuracy.
        2. Aggregate monetary accuracy by currency.

    Returns:
        dict: Financial verification results.
    """

    print("\n--- Independent Financial Reconciliation ---")

    # ------------------------------------------------------
    # 1. Define financial source-to-target mappings
    # ------------------------------------------------------

    financial_mappings = {
        "Claim": {
            "source_amount": "total.value",
            "source_currency": "total.currency",
            "target_amount": "total_amount",
            "target_currency": "currency"
        },

        "ExplanationOfBenefit": {
            "source_amount": "payment.amount.value",
            "source_currency": "payment.amount.currency",
            "target_amount": "payment_amount",
            "target_currency": "payment_currency"
        }
    }

    # Retrieve supported currencies from project rules.
    with (PROJECT_ROOT / "config" / "validation_rules.json").open(
        "r",
        encoding="utf-8-sig"
    ) as file:

        config = json.load(file)

    allowed_currencies = set(
        config["financial_rules"]["allowed_currencies"]
    )

    financial_results = {}

    # Use sufficient arithmetic precision for this dataset.
    # Raise an exception if arithmetic loses precision.
    with localcontext() as context:

        context.prec = 50
        context.traps[Inexact] = True

        for resource, mapping in financial_mappings.items():

            table = RESOURCE_MAPPINGS[resource]

            # ----------------------------------------------
            # 2. Initialize financial lookup collections
            # ----------------------------------------------

            source_lookup = {}

            source_totals = defaultdict(Decimal)
            silver_totals = defaultdict(Decimal)

            verified_records = 0
            missing_amounts = 0
            zero_amounts = 0
            positive_amounts = 0
            negative_amounts = 0

            # ----------------------------------------------
            # 3. Load original staging financial fields
            # ----------------------------------------------

            for record in iter_csv_records(
                STAGING_PATH / f"{resource}.csv"
            ):

                key = get_lineage_key(
                    record,
                    staging=True
                )

                if key in source_lookup:
                    raise ValueError(
                        f"{resource}: Duplicate financial lineage"
                    )

                # Preserve the original monetary strings
                # until the resource disposition is known.
                source_lookup[key] = (
                    record[mapping["source_amount"]],
                    record[mapping["source_currency"]]
                )

            source_count = len(source_lookup)

            # ----------------------------------------------
            # 4. Verify individual accepted Silver records
            # ----------------------------------------------

            for record in iter_csv_records(
                SILVER_PATH / f"{table}.csv"
            ):

                key = get_lineage_key(record)

                if key not in source_lookup:
                    raise ValueError(
                        f"{resource}: Unmatched financial record"
                    )

                # Remove the processed source record.
                # This also prevents duplicate processing.
                source_values = source_lookup.pop(key)

                source_amount, source_currency = (
                    read_money_pair(*source_values)
                )

                silver_amount, silver_currency = (
                    read_money_pair(
                        record[mapping["target_amount"]],
                        record[mapping["target_currency"]]
                    )
                )

                # Compare monetary values without rounding.
                if source_amount != silver_amount:
                    raise ValueError(
                        f"{resource}: Financial amount mismatch"
                    )

                # Verify that the original currency is retained.
                if source_currency != silver_currency:
                    raise ValueError(
                        f"{resource}: Currency mismatch"
                    )

                verified_records += 1

                # Missing amounts remain missing.
                if source_amount is None:

                    missing_amounts += 1

                    continue

                # Verify supported currencies.
                if silver_currency not in allowed_currencies:

                    raise ValueError(
                        f"{resource}: Unsupported currency"
                    )

                # ------------------------------------------
                # 5. Aggregate amounts by currency
                # ------------------------------------------

                source_totals[source_currency] += source_amount

                silver_totals[silver_currency] += silver_amount

                # Classify monetary amounts.
                if silver_amount == Decimal("0"):

                    zero_amounts += 1

                elif silver_amount > Decimal("0"):

                    positive_amounts += 1

                else:

                    negative_amounts += 1

            # ----------------------------------------------
            # 6. Verify excluded financial records
            # ----------------------------------------------

            rejected_records = 0

            for record in iter_csv_records(
                VERIFY_PATH / f"{table}_rejected.csv"
            ):

                key = get_lineage_key(
                    record,
                    staging=True
                )

                if key not in source_lookup:

                    raise ValueError(
                        f"{resource}: Unmatched rejected record"
                    )

                # Check that rejected records retain their
                # original monetary source fields.
                original_values = source_lookup.pop(key)

                rejected_values = (
                    record[mapping["source_amount"]],
                    record[mapping["source_currency"]]
                )

                if original_values != rejected_values:

                    raise ValueError(
                        f"{resource}: Rejected monetary data mismatch"
                    )

                rejected_records += 1

            # Every source financial resource must have
            # been accepted or rejected.
            if source_lookup:

                raise ValueError(
                    f"{resource}: Unreconciled financial records"
                )

            # ----------------------------------------------
            # 7. Display financial reconciliation results
            # ----------------------------------------------

            print(f"\n--- {resource} Financial Verification ---")

            print("Source records:", source_count)
            print("Verified accepted records:", verified_records)
            print("Excluded rejected records:", rejected_records)
            print("Missing amounts:", missing_amounts)
            print("Zero amounts:", zero_amounts)
            print("Positive amounts:", positive_amounts)
            print("Negative amounts:", negative_amounts)

            # Reconcile financial totals separately
            # for every currency.
            currencies = (
                set(source_totals) | set(silver_totals)
            )

            for currency in sorted(currencies):

                source_total = source_totals[currency]

                silver_total = silver_totals[currency]

                variance = silver_total - source_total

                print(
                    f"{currency} source total: "
                    f"{source_total}"
                )

                print(
                    f"{currency} Silver total: "
                    f"{silver_total}"
                )

                print(
                    f"{currency} financial variance: "
                    f"{variance}"
                )

                if variance != Decimal("0"):

                    raise ValueError(
                        f"{resource}: Financial totals mismatch"
                    )

            print("Individual monetary accuracy: PASSED")
            print("Currency accuracy: PASSED")
            print("Financial record reconciliation: PASSED")
            print("Financial reconciliation: PASSED")

            financial_results[resource] = {
                "source_records": source_count,
                "accepted_records": verified_records,
                "rejected_records": rejected_records,
                "source_totals": dict(source_totals),
                "silver_totals": dict(silver_totals),
                "passed": True
            }

    print("\nOverall financial reconciliation: PASSED")

    return {
        "resources": financial_results,
        "passed": True
    }

def main():

    """
    Execute core resource and derived component
    record reconciliation.
    """

    resource_results = reconcile_core_resources()

    component_results = reconcile_observation_components()

    # Verify primary keys, foreign keys and relationships.

    key_results = verify_silver_keys()

    # Verify source lineage and transformation relationships.
    lineage_results = verify_source_lineage()

    # Independently verify Claim and EOB financial accuracy.
    financial_results = verify_financial_reconciliation()

    # Calculate the total number of relational Silver rows.

    total_silver = (
        resource_results["accepted"]
        + component_results["actual"]
    )

    acceptance_rate = (

        resource_results["accepted"]
        / resource_results["source"]

    ) * 100

    print("\n--- Overall Silver Reconciliation ---")

    print("Core source resources:", resource_results["source"])

    print("Accepted resources:", resource_results["accepted"])

    print("Rejected resources:", resource_results["rejected"])

    print("Warning records:", resource_results["warnings"])

    print("Derived components:", component_results["actual"])

    print("Total Silver records:", total_silver)

    print(f"Acceptance rate: {acceptance_rate:.2f}%")

    # Verify that both reconciliation stages succeeded.

    if (
        resource_results["passed"]
        and component_results["passed"]
        and key_results["passed"]
        and lineage_results["passed"]
        and financial_results["passed"]
    ):

        print("\nOverall Silver reconciliation: PASSED")

        return 0

    print("\nOverall Silver reconciliation: FAILED")

    return 1


# ==========================================================
# 8. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    raise SystemExit(main())