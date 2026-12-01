# Starts the web dashboard and opens it in your browser.
# Works with or without the bot running -- both use the same crm.db.
Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot "_bootstrap.ps1")

$python = Ensure-Environment

# Port comes from .env if it was customised there (default 8090)
$port = 8090
if (Test-Path -LiteralPath ".env") {
    $line = Select-String -LiteralPath ".env" -Pattern "^WEB_PORT=(\d+)" | Select-Object -First 1
    if ($line) { $port = [int]$line.Matches[0].Groups[1].Value }
}

# Open the browser as soon as the server is actually listening, rather than
# after a fixed wait that a slow first start would lose.
Start-Job -ScriptBlock {
    param($url, $tcpPort)
    for ($i = 0; $i -lt 60; $i++) {
        try {
            $client = New-Object System.Net.Sockets.TcpClient
            $client.Connect("127.0.0.1", $tcpPort)
            $client.Close()
            Start-Process $url
            return
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
} -ArgumentList "http://127.0.0.1:$port", $port | Out-Null

Write-Step "Starting the dashboard at http://127.0.0.1:$port"
Write-Host "Your browser opens as soon as it's ready. Keep this window open (minimized is fine)."
& $python web.py
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "The dashboard stopped with an error (see the message above)." -ForegroundColor Red
    exit 1
}
