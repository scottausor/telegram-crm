# Builds a clean ZIP of this app on your Desktop, ready to send to someone else.
#
# Copies ONLY the app's own files. Deliberately left out:
#   .venv    - tied to this computer's Python; the recipient's copy builds its own
#   .env     - your bot token (a password)
#   crm.db   - your companies, projects and tasks
Set-Location -LiteralPath $PSScriptRoot

$include = @(
    "bot.py", "web.py", "db.py", "dates.py", "reminders.py", "config.py",
    "test_crm.py", "requirements.txt", ".env.example", ".gitignore", "README.md",
    "_bootstrap.ps1", "run.ps1", "run_web.ps1",
    "Start CRM Bot.bat", "Start Dashboard.bat",
    "Make Shareable Zip.ps1", "Make Shareable Zip.bat",
    "templates\dashboard.html"
)

$zipPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "Telegram-CRM.zip"
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }

Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::Open($zipPath, "Create")
$missing = @()
try {
    foreach ($relative in $include) {
        if (-not (Test-Path -LiteralPath $relative)) { $missing += $relative; continue }
        # Entry names must use forward slashes to be a valid ZIP. Both
        # Compress-Archive and ZipFile::CreateFromDirectory get this wrong on
        # Windows PowerShell, so the entries are written by hand.
        $entryName = $relative -replace '\\', '/'
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $archive, (Resolve-Path -LiteralPath $relative).Path, $entryName, "Optimal") | Out-Null
    }
} finally {
    $archive.Dispose()
}

if ($missing.Count -gt 0) {
    Write-Host "Warning: these files weren't found and are not in the ZIP:" -ForegroundColor Yellow
    $missing | ForEach-Object { Write-Host "  $_" }
}

Write-Host ""
Write-Host "Created: $zipPath" -ForegroundColor Green
Write-Host "Your bot token (.env), your data (crm.db) and this PC's Python setup (.venv) were left out."
Write-Host "Tell whoever receives it to read README.md and start with 'Start CRM Bot.bat'."
Write-Host ""
Read-Host "Press Enter to close"
