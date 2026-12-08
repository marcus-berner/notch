# Notch installer for Windows 10 or 11.
# Run from the notch folder:
#   powershell -ExecutionPolicy Bypass -File install.ps1
# Makes .venv, installs the packages, then runs scripts\setup.py (notes folder and areas).
# Safe to run again, it reuses the venv. Nothing is deleted.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Find-Python {
    foreach ($c in @(@("py", "-3.12"), @("py", "-3"), @("python"))) {
        try {
            $exe = $c[0]
            $rest = @($c | Select-Object -Skip 1)
            $v = & $exe @rest -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $v -and [version]$v -ge [version]"3.12") { return ,$c }
        } catch { }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "Python 3.12 or newer is needed. Get it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run this again."
    exit 1
}

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Making the Python environment in .venv ..."
    $exe = $py[0]
    $rest = @($py | Select-Object -Skip 1)
    & $exe @rest -m venv .venv
}

Write-Host "Installing packages, this takes a few minutes the first time ..."
& .venv\Scripts\python.exe -m pip install --upgrade pip --quiet
if (Test-Path "requirements.txt") {
    & .venv\Scripts\python.exe -m pip install -r requirements.txt --quiet
} else {
    Write-Host "No requirements.txt here, skipped the packages."
}
if ($LASTEXITCODE -ne 0) { Write-Host "Package install failed, see the lines above."; exit 1 }

Write-Host ""
& .venv\Scripts\python.exe scripts\setup.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
$start = Read-Host "Start the notch now? (Y/n)"
if ($start -eq "" -or $start -match "^[yY]") {
    Start-Process -FilePath ".venv\Scripts\pythonw.exe" -ArgumentList "run.pyw" -WorkingDirectory $PSScriptRoot
    Write-Host "The notch is starting at the top of your screen. Its tray icon has the menu."
}
