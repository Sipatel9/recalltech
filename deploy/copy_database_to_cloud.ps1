# RecallTech: copy your laptop database to the cloud database (one time).
#
# Run from C:\Users\Samira\RecallTech in PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\deploy\copy_database_to_cloud.ps1
#
# What it does
#   1. Makes a full backup of your LAPTOP database into RecallTech_Backups\
#      (your laptop database is only read, never changed).
#   2. Checks the CLOUD database has no real business data yet.
#   3. Copies everything (Demo data, the empty Real data, your login and
#      two-step setup) into the cloud database.

# Native tools report success/failure through $LASTEXITCODE (checked after
# every step). "Continue" stops Windows PowerShell from treating harmless
# notices on stderr as fatal errors.
$ErrorActionPreference = "Continue"
# Hide PostgreSQL's informational notices ("...does not exist, skipping").
$env:PGOPTIONS = "-c client_min_messages=warning"
$root = Split-Path -Parent $PSScriptRoot

function Stop-WithMessage($message) {
    Write-Host ""
    Write-Host "STOPPED - nothing was copied to the cloud." -ForegroundColor Red
    Write-Host $message
    exit 1
}

# --- Find PostgreSQL tools (pg_dump / psql) installed with PostgreSQL ---
$binDir = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\pg_dump.exe" -ErrorAction SilentlyContinue |
    Sort-Object { [int]($_.Directory.Parent.Name -replace '\D', '') } -Descending |
    Select-Object -First 1 | ForEach-Object { $_.Directory.FullName }
if (-not $binDir) {
    Stop-WithMessage "Could not find PostgreSQL's pg_dump.exe in C:\Program Files\PostgreSQL\. Is PostgreSQL installed there?"
}
$pgDump = Join-Path $binDir "pg_dump.exe"
$psql = Join-Path $binDir "psql.exe"
Write-Host "Using PostgreSQL tools from $binDir"

# --- Read the laptop database settings from backend\.env ---
$envFile = Join-Path $root "backend\.env"
if (-not (Test-Path $envFile)) { Stop-WithMessage "backend\.env not found." }
$settings = @{}
foreach ($line in Get-Content $envFile) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
        $value = $Matches[2].Trim()
        if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        $settings[$Matches[1]] = $value
    }
}
foreach ($key in "PGHOST", "PGDATABASE", "PGUSER", "PGPASSWORD") {
    if (-not $settings[$key]) { Stop-WithMessage "$key is missing from backend\.env." }
}
$port = if ($settings["PGPORT"]) { $settings["PGPORT"] } else { "5432" }

# --- Ask for the cloud database address ---
Write-Host ""
Write-Host "Paste the cloud database 'External Database URL' from Render"
Write-Host "(Render dashboard -> recalltech-db -> Connect -> External)."
$cloudUrl = (Read-Host "External Database URL").Trim()
if ($cloudUrl -notmatch '^postgres(ql)?://') {
    Stop-WithMessage "That doesn't look like a database URL (it should start with postgresql://)."
}
if ($cloudUrl -notmatch 'sslmode=') {
    $cloudUrl += $(if ($cloudUrl.Contains('?')) { '&' } else { '?' }) + 'sslmode=require'
}

# --- 1. Back up the laptop database ---
$backupDir = Join-Path $root "RecallTech_Backups"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$dumpFile = Join-Path $backupDir "laptop_database_$stamp.sql"

Write-Host ""
Write-Host "1/3 Backing up your laptop database..."
$env:PGPASSWORD = $settings["PGPASSWORD"]
& $pgDump --host=$($settings["PGHOST"]) --port=$port --username=$($settings["PGUSER"]) `
    --dbname=$($settings["PGDATABASE"]) --format=plain --encoding=UTF8 `
    --no-owner --no-privileges --clean --if-exists --file=$dumpFile
if ($LASTEXITCODE -ne 0) { Stop-WithMessage "pg_dump failed. Is PostgreSQL running on your laptop?" }
Remove-Item Env:\PGPASSWORD

# Newer pg_dump versions add a setting older cloud servers don't know.
$sql = Get-Content -Raw -Encoding UTF8 $dumpFile
$sql = $sql -replace '(?m)^SET transaction_timeout = 0;\r?\n', ''
[System.IO.File]::WriteAllText($dumpFile, $sql, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "    Backup saved: $dumpFile"

# --- 2. Make sure the cloud database has no business data yet ---
Write-Host "2/3 Checking the cloud database is still empty..."
$tablesExist = & $psql $cloudUrl -tAq -c "SELECT to_regclass('public.devices') IS NOT NULL AND to_regclass('public.sales') IS NOT NULL" 2>&1
if ($LASTEXITCODE -ne 0) {
    Stop-WithMessage "Could not connect to the cloud database. Check the URL and your internet connection.`n$tablesExist"
}
$realRows = "0"
if (("$tablesExist").Trim() -eq "t") {
    $realRows = & $psql $cloudUrl -tAq -c "SELECT (SELECT COUNT(*) FROM devices WHERE record_type = 'real') + (SELECT COUNT(*) FROM sales WHERE record_type = 'real')" 2>&1
    if ($LASTEXITCODE -ne 0) { Stop-WithMessage "Could not check the cloud database.`n$realRows" }
}
$realRows = ("$realRows").Trim()
if ($realRows -and $realRows -ne "0") {
    Stop-WithMessage "The cloud database already has $realRows REAL business records. Copying would overwrite them, so it was stopped."
}

# --- 3. Copy into the cloud ---
Write-Host "3/3 Copying to the cloud (this can take a minute)..."
& $psql $cloudUrl -q -v ON_ERROR_STOP=1 --single-transaction -f $dumpFile | Out-Null
if ($LASTEXITCODE -ne 0) {
    Stop-WithMessage "Copy failed (the cloud database was left unchanged). Send Claude the red error text above."
}

$summary = & $psql $cloudUrl -tAq -c "SELECT (SELECT COUNT(*) FROM devices) || ' devices, ' || (SELECT COUNT(*) FROM sales) || ' sales, ' || (SELECT COUNT(*) FROM app_users) || ' user accounts'"
Write-Host ""
Write-Host "SUCCESS - the cloud database now has: $summary" -ForegroundColor Green
Write-Host "Your laptop database was not changed. Backup: $dumpFile"
