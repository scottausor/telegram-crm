# Shared setup used by "Start CRM Bot.bat" and "Start Dashboard.bat".
#
# Makes the app run on any Windows PC with no assumptions about this computer:
#   1. Repairs the .venv folder if it was copied from someone else's machine
#      (a virtual environment stores the absolute path of the Python that built
#      it, so a copied one always points at a folder that doesn't exist here).
#   2. Finds an installed Python, wherever it lives.
#   3. If there is none, installs a private copy under
#      %LOCALAPPDATA%\TelegramCRM\python -- nothing else on the PC is touched.
#
# Dot-sourced, not run directly. Ensure-Environment returns the python.exe to use.

$AppRoot = $PSScriptRoot
# 3.10+, not 3.9: the app's type annotations use the "X | None" form, which is
# evaluated when each function is defined and raises TypeError on 3.9.
$MinPythonMinor = 10
$ManagedRoot = Join-Path $env:LOCALAPPDATA "TelegramCRM"
$ManagedPythonDir = Join-Path $ManagedRoot "python"
$ManagedPythonExe = Join-Path $ManagedPythonDir "python.exe"
$PythonVersion = "3.12.8"
$PythonArch = "amd64"
if ("$env:PROCESSOR_ARCHITECTURE$env:PROCESSOR_ARCHITEW6432" -match "ARM64") { $PythonArch = "arm64" }
$PythonInstallerUrl =
    "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-$PythonArch.exe"

function Write-Step($message) {
    Write-Host ""
    Write-Host $message -ForegroundColor Cyan
}

function Fail($message) {
    # No prompt here: the .bat wrapper pauses on a non-zero exit code, so
    # prompting as well would ask the user to press a key twice.
    Write-Host ""
    Write-Host $message -ForegroundColor Red
    exit 1
}

function Test-IsWindowsExecutable($path) {
    # Every real .exe starts with the bytes "MZ". Checking this before running
    # anything weeds out dummy files, half-finished copies and OneDrive
    # placeholders, which would otherwise fail with a confusing OS-level error.
    try {
        $stream = [System.IO.File]::OpenRead($path)
        try {
            $buffer = New-Object byte[] 2
            if ($stream.Read($buffer, 0, 2) -ne 2) { return $false }
            return ($buffer[0] -eq 0x4D -and $buffer[1] -eq 0x5A)
        } finally { $stream.Dispose() }
    } catch {
        return $false
    }
}

function Test-UsablePython($exe) {
    if (-not $exe) { return $false }
    # -LiteralPath throughout: a folder like "Telegram-CRM [1]" (what a browser
    # names a second download) would otherwise be read as a wildcard and never
    # be found.
    if (-not (Test-Path -LiteralPath $exe)) { return $false }
    # The "python.exe" Windows ships in WindowsApps is a stub that just opens
    # the Microsoft Store -- never usable.
    if ($exe -like "*\WindowsApps\*") { return $false }
    if (-not (Test-IsWindowsExecutable $exe)) { return $false }
    $reported = ""
    try {
        $reported = & $exe -c "import sys; sys.stdout.write('%d.%d' % sys.version_info[:2])"
    } catch {
        return $false
    }
    if ($LASTEXITCODE -ne 0) { return $false }
    if ("$reported".Trim() -notmatch '^3\.(\d+)$') { return $false }
    return ([int]$Matches[1] -ge $MinPythonMinor)
}

function Find-SystemPython {
    # A private copy installed by a previous run wins -- we know it works.
    if (Test-UsablePython $ManagedPythonExe) { return $ManagedPythonExe }

    # The "py" launcher knows about every properly installed Python.
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $found = & $launcher.Source -3 -c "import sys; sys.stdout.write(sys.executable)"
            if ($LASTEXITCODE -eq 0 -and (Test-UsablePython "$found".Trim())) {
                return "$found".Trim()
            }
        } catch {}
    }

    # Anything on PATH.
    foreach ($name in @("python.exe", "python3.exe")) {
        foreach ($cmd in @(Get-Command $name -All -ErrorAction SilentlyContinue)) {
            if (Test-UsablePython $cmd.Source) { return $cmd.Source }
        }
    }

    # The usual install locations, newest version first.
    $patterns = @(
        "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe",
        "$env:ProgramFiles\Python3*\python.exe",
        "${env:ProgramFiles(x86)}\Python3*\python.exe",
        "$env:USERPROFILE\Anaconda3\python.exe",
        "$env:USERPROFILE\anaconda3\python.exe",
        "$env:LOCALAPPDATA\Continuum\anaconda3\python.exe",
        "$env:ProgramData\Anaconda3\python.exe",
        "$env:USERPROFILE\Miniconda3\python.exe"
    )
    $candidates = @()
    foreach ($pattern in $patterns) {
        $candidates += @(Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue)
    }
    foreach ($candidate in ($candidates | Sort-Object FullName -Descending)) {
        if (Test-UsablePython $candidate.FullName) { return $candidate.FullName }
    }

    return $null
}

function Install-ManagedPython {
    Write-Step "Python isn't installed on this computer, so I'll set up a private copy for this app."
    Write-Host "  Where:  $ManagedPythonDir"
    Write-Host "  Source: python.org (official installer, about 26 MB)"
    Write-Host "  Your PATH, file associations and any other Python stay untouched."

    if (-not [Environment]::Is64BitOperatingSystem) {
        Fail ("This automatic install needs 64-bit Windows.`n" +
              "Please install Python yourself from https://www.python.org/downloads/ " +
              "(tick 'Add python.exe to PATH'), then start this again.")
    }
    Write-Host "  Edition: $PythonArch (matched to this PC)"

    New-Item -ItemType Directory -Force -Path $ManagedRoot | Out-Null
    $installer = Join-Path $env:TEMP "python-$PythonVersion-amd64.exe"

    Write-Host ""
    Write-Host "Downloading..."
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $PythonInstallerUrl -OutFile $installer -UseBasicParsing
    } catch {
        Fail ("Could not download Python: $($_.Exception.Message)`n" +
              "Check your internet connection and try again, or install Python yourself " +
              "from https://www.python.org/downloads/ (tick 'Add python.exe to PATH').")
    }

    Write-Host "Installing (a progress window appears for a minute)..."
    # Per-user install into our own folder: no admin rights, no PATH changes.
    # TargetDir's value is quoted because PowerShell joins these arguments with
    # spaces without quoting them: a user folder like "C:\Users\Jose Garcia"
    # would otherwise arrive at the installer as two separate arguments.
    Start-Process -FilePath $installer -Wait -ArgumentList @(
        "/passive",
        "InstallAllUsers=0",
        "PrependPath=0",
        "Include_launcher=0",
        "AssociateFiles=0",
        "Shortcuts=0",
        "Include_test=0",
        "Include_doc=0",
        "TargetDir=`"$ManagedPythonDir`""
    ) | Out-Null
    Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue

    if (-not (Test-UsablePython $ManagedPythonExe)) {
        Fail ("The Python install didn't finish. Please install Python yourself from`n" +
              "https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), " +
              "then start this again.")
    }
    Write-Host "Python is ready." -ForegroundColor Green
    return $ManagedPythonExe
}

function Test-VenvUsableHere($venvDir) {
    # Judged by inspecting files rather than running the copied python.exe: a
    # venv from another computer fails with an OS-level error or a missing-DLL
    # popup, neither of which is catchable here.
    $exe = Join-Path $venvDir "Scripts\python.exe"
    $cfg = Join-Path $venvDir "pyvenv.cfg"
    if (-not (Test-Path -LiteralPath $exe) -or -not (Test-Path -LiteralPath $cfg)) { return $false }
    if (-not (Test-IsWindowsExecutable $exe)) { return $false }
    # A venv records the absolute path of the Python that built it; if that
    # install isn't on this computer, the venv cannot run.
    $homeLine = Select-String -LiteralPath $cfg -Pattern '^\s*home\s*=\s*(.+)$' | Select-Object -First 1
    if (-not $homeLine) { return $false }
    $baseDir = $homeLine.Matches[0].Groups[1].Value.Trim()
    if (-not (Test-Path -LiteralPath $baseDir)) { return $false }
    return (Test-UsablePython $exe)
}

function Test-RequirementsPresent($venvExe) {
    # find_spec only looks packages up, so a missing one doesn't print a traceback.
    & $venvExe -c "import importlib.util as u, sys; sys.exit(0 if all(u.find_spec(m) for m in ('telegram','flask','dateparser','dotenv')) else 1)" | Out-Host
    return ($LASTEXITCODE -eq 0)
}

function Install-Requirements($venvExe) {
    # Out-Host on every command that prints: a program's output would otherwise
    # become part of this function's return value, not just appear on screen.
    & $venvExe -m pip install --disable-pip-version-check --upgrade pip | Out-Host
    & $venvExe -m pip install --disable-pip-version-check -r (Join-Path $AppRoot "requirements.txt") | Out-Host
    if (-not (Test-RequirementsPresent $venvExe)) {
        Fail ("Could not install the app's components.`n" +
              "Check your internet connection and start this again.`n" +
              "If it keeps happening, delete the folder called '.venv' in this directory first.")
    }
}

function Ensure-Environment {
    $venvDir = Join-Path $AppRoot ".venv"
    $venvExe = Join-Path $venvDir "Scripts\python.exe"

    if ((Test-Path -LiteralPath $venvDir) -and -not (Test-VenvUsableHere $venvDir)) {
        Write-Step "This folder was set up on a different computer -- rebuilding it for this one."
        Remove-Item -LiteralPath $venvDir -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $venvDir) {
            Fail ("Could not remove the old .venv folder. Delete the folder called '.venv' " +
                  "in this directory yourself, then start this again.")
        }
    }

    if (-not (Test-Path -LiteralPath $venvExe)) {
        $python = Find-SystemPython
        if (-not $python) { $python = Install-ManagedPython }
        Write-Host "Using Python: $python"
        Write-Step "First-time setup: installing the app's components (a few minutes)..."
        & $python -m venv $venvDir | Out-Host
        if (-not (Test-VenvUsableHere $venvDir)) {
            Fail ("Could not create the app's Python environment using:`n  $python`n" +
                  "Try installing Python from https://www.python.org/downloads/ " +
                  "(tick 'Add python.exe to PATH'), then start this again.")
        }
        Install-Requirements $venvExe
        Write-Host "Setup done." -ForegroundColor Green
    } elseif (-not (Test-RequirementsPresent $venvExe)) {
        # A previous setup was interrupted part-way through.
        Write-Step "Finishing an incomplete setup..."
        Install-Requirements $venvExe
    }

    return $venvExe
}
