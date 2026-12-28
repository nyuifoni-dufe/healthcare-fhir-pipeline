# ============================================================
# Healthcare FHIR Data Engineering Pipeline
# Day 20: Automated Pipeline Execution
# ============================================================

param(

    [ValidateSet("assess", "execute", "verify")]
    [string]$Mode = "assess",

    [ValidateRange(1, 2147483647)]
    [int]$BatchSize = 500

)

$ErrorActionPreference = "Stop"

# Preserve explicit handling of native process exit codes.
$PSNativeCommandUseErrorActionPreference = $false


# ============================================================
# Project Configuration
# ============================================================

# Resolve project root relative to this PowerShell script.
$ProjectRoot = Split-Path -Parent $PSScriptRoot

# Use the project's Python virtual environment directly.
$PythonExecutable = Join-Path `
    $ProjectRoot ".venv\Scripts\python.exe"

# Locate the PostgreSQL password file outside the project.
$CredentialPath = Join-Path `
    $env:LOCALAPPDATA "HealthcareFHIR\credentials\pgpass.conf"


# ============================================================
# Preserve Existing Environment Configuration
# ============================================================

$PreviousAuthMode = $env:FHIR_DB_AUTH

$PreviousPassFile = $env:PGPASSFILE

$LocationChanged = $false

$ExitCode = 1

$StartTime = Get-Date


# ============================================================
# Automated Pipeline Execution
# ============================================================

try {

    Write-Host "--- Healthcare FHIR Pipeline Automation ---"

    Write-Host "Execution mode: $Mode"

    Write-Host "Batch size: $BatchSize"


    # ========================================================
    # Environment Validation
    # ========================================================

    if (-not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf)) {

        throw "Project Python virtual environment was not found."

    }

    if (-not (Test-Path -LiteralPath $CredentialPath -PathType Leaf)) {

        throw "PostgreSQL password file was not found."

    }

    if (Test-Path Env:PGPASSWORD) {

        throw "PGPASSWORD must not be set for password-file authentication."

    }

    Write-Host "Python environment verification: PASSED"

    Write-Host "Credential configuration verification: PASSED"


    # ========================================================
    # Configure Non-Interactive Authentication
    # ========================================================

    $env:FHIR_DB_AUTH = "passfile"

    $env:PGPASSFILE = $CredentialPath


    # ========================================================
    # Set Project Working Directory
    # ========================================================

    Push-Location -LiteralPath $ProjectRoot

    $LocationChanged = $true


    # ========================================================
    # Execute the Centralized Pipeline
    # ========================================================

    & $PythonExecutable `
        -m scripts.pipeline `
        --mode $Mode `
        --batch-size $BatchSize

    # Capture the Python process exit code immediately.
    $ExitCode = $LASTEXITCODE

    if ($ExitCode -eq 0) {

        Write-Host "Automated pipeline execution: PASSED" `
            -ForegroundColor Green

    }
    else {

        Write-Host "Automated pipeline execution: FAILED" `
            -ForegroundColor Red

    }

}
catch {

    $ExitCode = 1

    # Report the exception type without exposing credentials
    # or potentially sensitive source information.
    Write-Host "Automation failure type: $($_.Exception.GetType().Name)"

}
finally {

    # ========================================================
    # Restore Original Working Directory
    # ========================================================

    if ($LocationChanged) {

        Pop-Location

    }


    # ========================================================
    # Restore Original Environment Variables
    # ========================================================

    [Environment]::SetEnvironmentVariable(
        "FHIR_DB_AUTH",
        $PreviousAuthMode,
        "Process"
    )

    [Environment]::SetEnvironmentVariable(
        "PGPASSFILE",
        $PreviousPassFile,
        "Process"
    )


    # ========================================================
    # Automation Execution Summary
    # ========================================================

    $Duration = (
        (Get-Date) - $StartTime
    ).TotalSeconds

    Write-Host ""

    Write-Host "--- Automation Execution Summary ---"

    Write-Host "Execution mode: $Mode"

    Write-Host "Execution duration: $([Math]::Round($Duration, 3)) seconds"

    Write-Host "Process exit code: $ExitCode"

    Write-Host "Environment configuration restored."

}

# Return the final status to a calling automation system.
exit $ExitCode