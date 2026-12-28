"""
Healthcare FHIR Data Engineering Pipeline

Day 20: Structured Pipeline Logging

Responsibilities:
    - Generate unique pipeline run identifiers.
    - Create structured JSON Lines execution logs.
    - Record pipeline and stage execution statuses.
    - Track execution durations.
    - Capture aggregate operational metrics.
    - Record sanitized failure information.
"""

import json
import math
import re

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4


# ============================================================
# Logging Configuration
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

LOG_PATH = PROJECT_ROOT / "logs"

SUPPORTED_MODES = {
    "ASSESS",
    "EXECUTE",
    "VERIFY",
    "TEST",
}

STAGE_STATUSES = (
    "SUCCESS",
    "FAILED",
    "SKIPPED",
)

SUPPORTED_SKIP_REASONS = {
    "NO_PENDING_FILES",
    "ASSESS_ONLY",
    "NOT_REQUIRED",
    "TEST_SKIP",
}


# ============================================================
# Timestamp Utilities
# ============================================================

def utc_timestamp():
    """
    Return a timezone-aware UTC execution timestamp.
    """

    return datetime.now(timezone.utc).isoformat()


# ============================================================
# Operational Metric Validation
# ============================================================

def validate_metrics(metrics):
    """
    Allow only numeric and Boolean operational metrics.

    This prevents raw source records, exception messages,
    passwords, and arbitrary strings from being included
    in structured metric fields.
    """

    validated = {}

    for name, value in metrics.items():

        if not isinstance(name, str):
            raise ValueError("Invalid metric name.")

        if not re.fullmatch(
            r"[a-z][a-z0-9_]{0,63}",
            name,
        ):
            raise ValueError("Invalid metric name.")

        if isinstance(value, bool):

            validated[name] = value

        elif isinstance(value, int):

            validated[name] = value

        elif (
            isinstance(value, float)
            and math.isfinite(value)
        ):

            validated[name] = value

        else:

            raise ValueError(
                "Metrics must contain numeric or Boolean values."
            )

    return validated


# ============================================================
# Pipeline Run Logger
# ============================================================

class PipelineRun:
    """
    Manage the logging lifecycle of an individual pipeline run.

    Each run receives:
        - A unique run identifier.
        - A dedicated JSONL log file.
        - A start and completion timestamp.
        - Stage-level execution events.
        - Execution duration and aggregate metrics.
    """

    def __init__(self, mode, log_path=LOG_PATH):

        if mode not in SUPPORTED_MODES:
            raise ValueError("Unsupported pipeline execution mode.")

        self.mode = mode

        # Generate a unique identifier for this pipeline run.
        self.run_id = uuid4().hex

        self.log_path = Path(log_path)

        self.log_file = (
            self.log_path
            / f"pipeline_{self.run_id}.jsonl"
        )

        self.file_handle = None

        self.started_at = None

        self.outcome = "SUCCESS"

        self.metrics = {}

        self.stage_counts = {
            status: 0
            for status in STAGE_STATUSES
        }


    # ========================================================
    # Structured Event Writing
    # ========================================================

    def write_event(self, event, status, **details):
        """
        Write a structured event to the current run log.

        Event details must be supplied by trusted pipeline
        code rather than directly from source records.
        """

        if self.file_handle is None:
            raise RuntimeError("Pipeline logger is not active.")

        record = {
            "timestamp": utc_timestamp(),
            "run_id": self.run_id,
            "mode": self.mode,
            "event": event,
            "status": status,
            **details,
        }

        # Write one complete JSON object per line.
        self.file_handle.write(
            json.dumps(
                record,
                ensure_ascii=False,
                allow_nan=False,
            ) + "\n"
        )

        # Flush each event to the file.
        self.file_handle.flush()


    # ========================================================
    # Pipeline Initialization
    # ========================================================

    def __enter__(self):
        """
        Initialize a pipeline execution and its log file.
        """

        self.log_path.mkdir(
            parents=True,
            exist_ok=True,
        )

        # Exclusive creation prevents accidental overwriting
        # of an existing execution log.
        self.file_handle = self.log_file.open(
            "x",
            encoding="utf-8",
        )

        self.started_at = perf_counter()

        try:

            self.write_event(
                "RUN_STARTED",
                "RUNNING",
            )

        except BaseException:

            self.file_handle.close()
            self.file_handle = None

            raise

        print(f"Pipeline run ID: {self.run_id}")
        print(f"Pipeline execution mode: {self.mode}")
        print(f"Pipeline log file: {self.log_file}")

        return self


    # ========================================================
    # Stage-Level Logging
    # ========================================================

    @contextmanager
    def stage(self, stage_name):
        """
        Track execution status and duration for a stage.

        Usage:
            with run.stage("source_assessment") as metrics:
                metrics["source_files"] = 114
        """

        if not re.fullmatch(
            r"[a-z][a-z0-9_]{0,63}",
            stage_name,
        ):
            raise ValueError("Invalid pipeline stage name.")

        start_time = perf_counter()

        stage_metrics = {}

        self.write_event(
            "STAGE_STARTED",
            "RUNNING",
            stage=stage_name,
        )

        print(f"\n[{stage_name}] STARTED")

        try:

            yield stage_metrics

            validated_metrics = validate_metrics(
                stage_metrics
            )

        except BaseException as error:

            duration = round(
                perf_counter() - start_time,
                3,
            )

            self.stage_counts["FAILED"] += 1

            # Store the exception type only.
            # Raw exception messages may contain sensitive data.
            self.write_event(
                "STAGE_FINISHED",
                "FAILED",
                stage=stage_name,
                duration_seconds=duration,
                error_type=type(error).__name__,
            )

            print(f"[{stage_name}] FAILED")

            raise

        else:

            duration = round(
                perf_counter() - start_time,
                3,
            )

            self.stage_counts["SUCCESS"] += 1

            self.write_event(
                "STAGE_FINISHED",
                "SUCCESS",
                stage=stage_name,
                duration_seconds=duration,
                metrics=validated_metrics,
            )

            print(
                f"[{stage_name}] SUCCESS "
                f"({duration:.3f} seconds)"
            )


    # ========================================================
    # Skipped Stage Logging
    # ========================================================

    def skip_stage(
        self,
        stage_name,
        reason_code="NOT_REQUIRED",
    ):
        """
        Register a stage that does not require execution.
        """

        if not re.fullmatch(
            r"[a-z][a-z0-9_]{0,63}",
            stage_name,
        ):
            raise ValueError("Invalid pipeline stage name.")

        if reason_code not in SUPPORTED_SKIP_REASONS:
            raise ValueError("Unsupported stage skip reason.")

        self.stage_counts["SKIPPED"] += 1

        self.write_event(
            "STAGE_FINISHED",
            "SKIPPED",
            stage=stage_name,
            duration_seconds=0.0,
            reason_code=reason_code,
        )

        print(f"[{stage_name}] SKIPPED: {reason_code}")


    # ========================================================
    # Pipeline Outcome Management
    # ========================================================

    def set_outcome(self, status):
        """
        Set the successful or skipped pipeline outcome.

        Exceptions are handled automatically as failures.
        """

        if status not in ("SUCCESS", "SKIPPED"):
            raise ValueError("Unsupported pipeline outcome.")

        self.outcome = status


    # ========================================================
    # Pipeline Completion
    # ========================================================

    def __exit__(
        self,
        exception_type,
        exception_value,
        traceback,
    ):
        """
        Record the final pipeline status and execution duration.

        Exceptions are not suppressed.
        """

        duration = round(
            perf_counter() - self.started_at,
            3,
        )

        status = self.outcome

        if (
            exception_type is not None
            or self.stage_counts["FAILED"] > 0
        ):

            status = "FAILED"

        summary = {
            "duration_seconds": duration,
            "successful_stages": self.stage_counts["SUCCESS"],
            "failed_stages": self.stage_counts["FAILED"],
            "skipped_stages": self.stage_counts["SKIPPED"],
        }

        if exception_type is not None:

            summary["error_type"] = exception_type.__name__

        else:

            summary["metrics"] = validate_metrics(
                self.metrics
            )

        try:

            self.write_event(
                "RUN_FINISHED",
                status,
                **summary,
            )

        finally:

            self.file_handle.close()

            self.file_handle = None

        print("\n--- Pipeline Logging Summary ---")

        print(f"Run ID: {self.run_id}")
        print(f"Execution mode: {self.mode}")
        print(f"Execution status: {status}")
        print(f"Execution duration: {duration:.3f} seconds")
        print(f"Successful stages: {self.stage_counts['SUCCESS']}")
        print(f"Failed stages: {self.stage_counts['FAILED']}")
        print(f"Skipped stages: {self.stage_counts['SKIPPED']}")
        print(f"Log file: {self.log_file}")

        # Allow exceptions to propagate to the caller.
        return False


# ============================================================
# Logging Verification
# ============================================================

def main():
    """
    Execute an isolated logging demonstration without
    modifying healthcare or source tracking records.
    """

    print("--- Pipeline Logging Verification ---")

    with PipelineRun(mode="TEST") as run:

        # Simulate a successful processing stage.
        with run.stage("logging_verification") as metrics:

            metrics["verification_passed"] = True

            metrics["database_records_modified"] = 0

        # Simulate an unnecessary processing stage.
        run.skip_stage(
            "snapshot_refresh",
            reason_code="TEST_SKIP",
        )

        run.metrics["logging_verification_passed"] = True


if __name__ == "__main__":
    main()