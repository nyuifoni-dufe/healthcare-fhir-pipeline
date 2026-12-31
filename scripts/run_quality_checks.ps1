# ==========================================================
# Healthcare FHIR Data Engineering Pipeline
# Day 25: Automated Data Quality Testing
# Day 26: Rejected Record Reprocessing Integration
# ==========================================================

$ErrorActionPreference = "Stop"

$PSNativeCommandUseErrorActionPreference = $false


# ==========================================================
# 1. PROJECT CONFIGURATION
# ==========================================================

$ProjectRoot = Split-Path -Parent $PSScriptRoot

$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

$Psql = "C:\Program Files\PostgreSQL\16\bin\psql.exe"

$SuccessfulStages = 0

$Stopwatch = [System.Diagnostics.Stopwatch]::StartNew()


# ==========================================================
# 2. REUSABLE QUALITY STAGE EXECUTION
# ==========================================================

function Invoke-QualityStage {

    param(
        [string]$Name,
        [string]$Executable,
        [string[]]$CommandArguments
    )

    Write-Host ""
    Write-Host "========================================"
    Write-Host "STARTED: $Name" -ForegroundColor Cyan
    Write-Host "========================================"

    # Execute the validation command.

    & $Executable @CommandArguments

    # Stop immediately if a validation command fails.

    if ($LASTEXITCODE -ne 0) {

        throw "$Name failed with exit code $LASTEXITCODE"

    }

    Write-Host "PASSED: $Name" -ForegroundColor Green

}


# ==========================================================
# 3. EXECUTE QUALITY TESTING WORKFLOW
# ==========================================================

Push-Location $ProjectRoot

try {

    # ------------------------------------------------------
    # STAGE 1: AUTOMATED REGRESSION TESTING
    #
    # Silver validation: 12 tests
    # Pipeline orchestration: 21 tests
    # Rejected Claim reprocessing: 10 tests
    # Total: 43 tests
    # ------------------------------------------------------

    Invoke-QualityStage `
        -Name "Automated regression tests" `
        -Executable $Python `
        -CommandArguments @(
            "-m",
            "pytest",
            "-v",
            "tests/test_silver_validation.py",
            "scripts/test_pipeline.py",
            "tests/test_reprocess_claims.py"
        )

    $SuccessfulStages++


    # ------------------------------------------------------
    # STAGE 2: END-TO-END PIPELINE VERIFICATION
    #
    # Validate Bronze, staging, Silver and PostgreSQL.
    # ------------------------------------------------------

    Invoke-QualityStage `
        -Name "End-to-end pipeline verification" `
        -Executable "powershell.exe" `
        -CommandArguments @(
            "-NoProfile",
            "-File",
            ".\scripts\run_pipeline.ps1",
            "-Mode",
            "verify"
        )

    $SuccessfulStages++


    # ------------------------------------------------------
    # STAGE 3: GOLD DATABASE QUALITY VERIFICATION
    #
    # Validate Gold schema, record reconciliation,
    # financial totals and additional quality rules.
    # ------------------------------------------------------

    Invoke-QualityStage `
        -Name "Gold database quality verification" `
        -Executable $Psql `
        -CommandArguments @(
            "-X",
            "-h", "localhost",
            "-p", "5432",
            "-U", "fhir_pipeline_user",
            "-d", "healthcare_fhir_db",
            "-W",
            "-v", "ON_ERROR_STOP=1",
            "-f", "sql/verify_gold_schema.sql",
            "-c", "BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY;",
            "-f", "sql/verify_gold_data.sql",
            "-c", "COMMIT;",
            "-f", "sql/test_gold_quality.sql"
        )

    $SuccessfulStages++


    # ------------------------------------------------------
    # STAGE 4: GOLD CSV QUALITY VERIFICATION
    #
    # Verify CSV structure, record counts, SHA-256
    # fingerprints and PostgreSQL content reconciliation.
    # ------------------------------------------------------

    Invoke-QualityStage `
        -Name "Gold CSV quality verification" `
        -Executable $Python `
        -CommandArguments @(
            "-m",
            "scripts.verify_gold_exports"
        )

    $SuccessfulStages++


    # ------------------------------------------------------
    # STAGE 5: REPORTING SECURITY AND METRICS
    #
    # Verify reporting account permissions and
    # generate reporting metrics for comparison.
    # ------------------------------------------------------

    Invoke-QualityStage `
        -Name "Reporting security and metrics verification" `
        -Executable $Psql `
        -CommandArguments @(
            "-X",
            "-h", "localhost",
            "-p", "5432",
            "-U", "fhir_reporting_user",
            "-d", "healthcare_fhir_db",
            "-W",
            "-v", "ON_ERROR_STOP=1",
            "-f", "sql/test_reporting_access.sql",
            "-f", "sql/verify_reporting_metrics.sql"
        )

    $SuccessfulStages++


    # ======================================================
    # 4. DISPLAY FINAL SUCCESS SUMMARY
    # ======================================================

    $Stopwatch.Stop()

    Write-Host ""
    Write-Host "========================================"
    Write-Host "DATA QUALITY TESTING SUMMARY"
    Write-Host "========================================"

    Write-Host "Successful stages: $SuccessfulStages / 5"

    Write-Host (
        "Execution duration: {0:N2} seconds" -f
        $Stopwatch.Elapsed.TotalSeconds
    )

    Write-Host "Overall quality status: PASSED" `
        -ForegroundColor Green

    exit 0

}


# ==========================================================
# 5. HANDLE FAILED QUALITY TESTS
# ==========================================================

catch {

    $Stopwatch.Stop()

    Write-Host ""
    Write-Host "Successful stages: $SuccessfulStages / 5"

    Write-Host "Quality testing FAILED" -ForegroundColor Red

    Write-Host $_.Exception.Message -ForegroundColor Red

    exit 1

}


# ==========================================================
# 6. RESTORE ORIGINAL WORKING DIRECTORY
# ==========================================================

finally {

    Pop-Location

}