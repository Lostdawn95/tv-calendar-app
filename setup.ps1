# Sets up TV Calendar on a Windows PC, even one with nothing installed.
# "Start TV Calendar.bat" and "Build EXE.bat" run this for you. By hand, in this folder:
#
#   powershell -ExecutionPolicy Bypass -File setup.ps1            install what is missing, ask for the TMDB key
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -NoAsk     the same without questions
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Check     only report what is ready; changes nothing
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -Exe       also build the .exe
#
# It installs Python for the current user (no administrator rights) when there is none, and puts
# everything else in the .venv folder here. Delete this folder to remove the app.
param([switch]$Check, [switch]$NoAsk, [switch]$Exe)

$Root = $PSScriptRoot
$Venv = Join-Path $Root '.venv\Scripts\python.exe'
$Ready = Join-Path $Root '.venv\ready.txt'
$EnvFile = Join-Path $Root '.env'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Stop-Setup($text) { Write-Host ''; Write-Host "STOPPED: $text" -ForegroundColor Red; exit 1 }

# A new Windows has a fake "python" that only opens the Microsoft Store, so every candidate must really run.
function Find-Python {
    $candidates = @(@('py', '-3'), @('python'))
    $folders = "$env:LOCALAPPDATA\Programs\Python", $env:ProgramFiles
    foreach ($exe in Get-ChildItem $folders -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue | Sort-Object { [int]($_.Name -replace '\D') } -Descending) {
        $candidates += , @((Join-Path $exe.FullName 'python.exe'))
    }
    foreach ($c in $candidates) {
        if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
        $more = @($c | Select-Object -Skip 1) + @('-c', 'import sys; print(sys.executable if sys.version_info >= (3, 10) else str())')
        try { $found = "$(& $c[0] @more 2>$null)".Trim() } catch { $found = '' }
        if ($LASTEXITCODE -eq 0 -and $found -and (Test-Path $found)) { return $found }
    }
    return ''
}

function Read-Key {
    if (-not (Test-Path $EnvFile)) { return '' }
    $line = Get-Content $EnvFile -Encoding UTF8 | Where-Object { $_ -match '^\s*TMDB_API_KEY\s*=' } | Select-Object -First 1
    return ($line -replace '^[^=]*=', '').Trim().Trim('"', "'")
}

# ok, wrong, or offline
function Test-Key($key) {
    try { $null = Invoke-RestMethod "https://api.themoviedb.org/3/configuration?api_key=$([uri]::EscapeDataString($key))" -TimeoutSec 20; return 'ok' }
    catch { if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 401) { return 'wrong' }; return 'offline' }
}

if ($Check) {
    $py = Find-Python
    Write-Host "Python 3.10 or newer: $(if ($py) { $py } else { 'MISSING' })"
    Write-Host "App installed:        $(if ((Test-Path $Ready) -and (Test-Path $Venv)) { 'yes' } else { 'NO' })"
    $key = Read-Key
    $state = if (-not $key) { 'MISSING' } else { @{ ok = 'works'; wrong = 'REJECTED by TMDB'; offline = 'set, but TMDB could not be reached' }[(Test-Key $key)] }
    Write-Host "TMDB key in .env:     $state"
    Write-Host "Program (.exe):       $(if (Test-Path (Join-Path $Root 'dist\TV Calendar\TV Calendar.exe')) { 'built' } else { 'not built' })"
    exit 0
}

# --- 1. Python ---------------------------------------------------------------
Write-Host '1/3  Python'
$python = Find-Python
if (-not $python) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Stop-Setup "Python is not installed and winget is not on this PC. Install Python from https://www.python.org/downloads/ (tick 'Add Python to PATH'), then run this again."
    }
    Write-Host '     Not found. Installing Python 3.13 for your user account...'
    & winget install --exact --id Python.Python.3.13 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Host
    $python = Find-Python
    if (-not $python) { Stop-Setup "Python did not install. Get it from https://www.python.org/downloads/ (tick 'Add Python to PATH'), then run this again." }
}
Write-Host "     $python"

# --- 2. The app and its packages ----------------------------------------------
Write-Host '2/3  The app (the first time takes a few minutes)'
if ((Test-Path $Venv) -and -not (Test-Path $Ready)) { Remove-Item (Join-Path $Root '.venv') -Recurse -Force }   # an earlier try that did not finish
if (Test-Path $Venv) { & $Venv -c 'pass' 2>$null; if ($LASTEXITCODE -ne 0) { Remove-Item (Join-Path $Root '.venv') -Recurse -Force } }   # its Python was removed
if (-not (Test-Path $Ready) -or $Exe) {
    if (-not (Test-Path $Venv)) { & $python -m venv (Join-Path $Root '.venv'); if ($LASTEXITCODE -ne 0) { Stop-Setup 'The .venv folder could not be made. The messages above say why.' } }
    & $Venv -m pip install --quiet --disable-pip-version-check --upgrade pip
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'pip could not be updated. Check the internet connection and run this again.' }
    Push-Location $Root; $env:PYTHONWARNINGS = 'ignore'
    & $Venv -m pip install --quiet --disable-pip-version-check -e $(if ($Exe) { '.[exe]' } else { '.' })
    $code = $LASTEXITCODE; Pop-Location
    if ($code -ne 0) { Stop-Setup 'The packages could not be installed. The messages above say why.' }
    Set-Content $Ready 'ok'
}
Write-Host '     Installed.'

# --- 3. The key --------------------------------------------------------------
Write-Host '3/3  Your TMDB key'
if (-not (Test-Path $EnvFile)) { Copy-Item (Join-Path $Root '.env.example') $EnvFile }
$key = Read-Key
if (-not $key -and -not $NoAsk) {
    Write-Host '     The app needs a free key from TMDB:'
    Write-Host '       1. Make an account:  https://www.themoviedb.org/signup'
    Write-Host '       2. Get the key:      https://www.themoviedb.org/settings/api   (copy "API Key", the short one)'
    while (-not $key) {
        $typed = (Read-Host '     Paste the key and press Enter (or only Enter to do it later)').Trim()
        if (-not $typed) { break }
        if ($typed.Length -gt 60) { Write-Host '     That is the long "Read Access Token". Copy the short "API Key" instead.'; continue }
        $answer = Test-Key $typed
        if ($answer -eq 'wrong') { Write-Host '     TMDB does not accept that key. Copy it again.'; continue }
        if ($typed -notmatch '^\w+$') { Write-Host '     A key has only letters and digits. Copy it again.'; continue }
        $text = [IO.File]::ReadAllText($EnvFile) -replace '(?m)^TMDB_API_KEY=[^\r\n]*', "TMDB_API_KEY=$typed"
        [IO.File]::WriteAllText($EnvFile, $text, (New-Object Text.UTF8Encoding $false))
        $key = $typed
    }
}
if ($key) {
    $answer = Test-Key $key
    if ($answer -eq 'ok') { Write-Host '     The key works.' }
    elseif ($answer -eq 'wrong') { Write-Host '     TMDB REJECTED the key in .env. Open .env in Notepad and paste it again.' -ForegroundColor Yellow }
    else { Write-Host '     TMDB could not be reached, so the key was not checked.' -ForegroundColor Yellow }
} else { Write-Host '     No key yet. Open .env in Notepad and paste it after TMDB_API_KEY=' -ForegroundColor Yellow }

if ($Exe) {
    Write-Host 'Building the program (a few minutes)...'
    & $Venv (Join-Path $Root 'tools\build_exe.py')
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'The build did not finish. The messages above say why.' }
}
Write-Host ''
Write-Host 'Setup is done. Double-click "Start TV Calendar.bat" to open the calendar.' -ForegroundColor Green
exit 0
