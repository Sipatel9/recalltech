# RecallTech: save a backup of the CLOUD database onto this computer.
# Run any time (e.g. weekly) from C:\Users\Samira\RecallTech:
#   powershell -ExecutionPolicy Bypass -File .\deploy\backup_cloud_database.ps1
# The cloud database is only read, never changed.

$ErrorActionPreference = "Continue"
$env:PGOPTIONS = "-c client_min_messages=warning"
$root = Split-Path -Parent $PSScriptRoot

$binDir = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\pg_dump.exe" -ErrorAction SilentlyContinue |
    Sort-Object { [int]($_.Directory.Parent.Name -replace '\D', '') } -Descending |
    Select-Object -First 1 | ForEach-Object { $_.Directory.FullName }
if (-not $binDir) { Write-Host "pg_dump.exe not found in C:\Program Files\PostgreSQL\" -ForegroundColor Red; exit 1 }

$cloudUrl = (Read-Host "Paste the cloud 'External Database URL' from Render").Trim()
if ($cloudUrl -notmatch '^postgres(ql)?://') { Write-Host "That isn't a database URL." -ForegroundColor Red; exit 1 }
if ($cloudUrl -notmatch 'sslmode=') { $cloudUrl += $(if ($cloudUrl.Contains('?')) { '&' } else { '?' }) + 'sslmode=require' }

$backupDir = Join-Path $root "RecallTech_Backups\cloud"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$file = Join-Path $backupDir ("cloud_database_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".sql")

& (Join-Path $binDir "pg_dump.exe") --dbname=$cloudUrl --format=plain --encoding=UTF8 --no-owner --no-privileges --file=$file
if ($LASTEXITCODE -ne 0) { Write-Host "Backup failed - check the URL and your internet connection." -ForegroundColor Red; exit 1 }
Write-Host "Backup saved: $file" -ForegroundColor Green
Write-Host "Keep it private - it contains your uncle's business records."
