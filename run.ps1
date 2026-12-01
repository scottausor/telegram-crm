# Starts the CRM bot. First run installs what's needed and asks for your token.
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot "_bootstrap.ps1")

$python = Ensure-Environment

# Bot token (first run only)
if (-not (Test-Path -LiteralPath ".env")) {
    Write-Step "I need your Telegram bot token (one-time step):"
    Write-Host "  1. Open Telegram and search for: BotFather"
    Write-Host "  2. Send it the message: /newbot   and answer its two questions."
    Write-Host "  3. It replies with a token that looks like  123456789:AAF8xk..."
    Write-Host ""
    $token = (Read-Host "Paste your token here and press Enter").Trim()
    if (-not $token) { Fail "No token entered. Start this again when you have it." }
    Set-Content -LiteralPath ".env" -Value "BOT_TOKEN=$token" -Encoding ascii
    Write-Host "Saved. You won't be asked again." -ForegroundColor Green
}

Write-Step "Starting the CRM bot. Keep this window open (minimized is fine)."
& $python bot.py
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "The bot stopped with an error (see the message above)." -ForegroundColor Red
    Write-Host "If it says your token was rejected: delete the .env file in this folder and start again."
    exit 1
}
