# Opens the reel editor in the browser, and sets it up first when it is not. The same as start.sh, which says how it is used, for Windows.
# Windows PowerShell 5.1 has to read this file: only plain ASCII, no "&&", no "? :".
$env:PSModulePath = "$PSHOME\Modules;$env:PSModulePath" # first its own modules: those of PowerShell 7, which perhaps started Claude, do not load in it
Set-StrictMode -Off # a caller's strict rules hold in here too: then it is an error to ask for the path of a program that does not run
$ErrorActionPreference = 'Continue' # what uv and Python write as they work is no error, also where Claude's shell gathers it or is strict
$ProgressPreference = 'SilentlyContinue' # Expand-Archive draws a bar, which is slow
$more = @($args)
function Stop-With($text) { [Console]::Error.WriteLine($text); exit 1 }

Set-Location -LiteralPath $PSScriptRoot
$data = Join-Path $PSScriptRoot '.data'
$venv = Join-Path $PSScriptRoot '.venv'
if ($more.Count -ge 2 -and $more[0] -eq '--data') {
    New-Item -ItemType Directory -Force -Path $more[1] -ErrorAction Stop | Out-Null
    $data = (Get-Item -LiteralPath $more[1]).FullName # Git Bash gives it with "/", but Windows names a program with "\"
    $venv = Join-Path $data 'env'
    $more = @($more | Select-Object -Skip 2)
    $videos = [Environment]::GetFolderPath('MyVideos')
    if (-not $videos) { $videos = Join-Path $HOME 'Videos' }
    if (-not $env:REEL_HOME) { $env:REEL_HOME = Join-Path $videos 'Reels' }
    if (-not $env:REEL_MODELS_DIR) { $env:REEL_MODELS_DIR = Join-Path $data 'models' }
}
New-Item -ItemType Directory -Force -Path $data | Out-Null
$half = Join-Path $data '.half'
$python = Join-Path $venv 'Scripts\python.exe'
# Claude asks for the editor that it has just started: start.sh says what happens then
for ($left = 20; "$more" -eq 'tell look' -and (-not (Test-Path -LiteralPath $python) -or (Test-Path -LiteralPath $half)); $left--) {
    if (-not $left) {
        Write-Output 'The editor is still being set up, which takes a few minutes the first time. Run `tell wait` in the background: it says when it is ready.'
        exit 0
    }
    Start-Sleep 1
}

# uv installs Python and the packages of uv.lock. With none on this computer, or an older one, which does not know our Python, this one is fetched
$version = '0.11.14'
$uv = 'uv'
$have = ''
if (Get-Command uv -CommandType Application -ErrorAction SilentlyContinue) { $have = "$(& uv --version)" }
if ($have -notmatch '^uv (0\.(11\.(1[4-9]|[2-9][0-9])|1[2-9]\.|[2-9][0-9]\.)|[1-9])') {
    $uv = Join-Path $data "uv-$version\uv.exe"
    if (-not (Test-Path -LiteralPath $uv)) {
        $file = 'uv-x86_64-pc-windows-msvc'
        $sum = '52ba5d19409aaa688a8a1a6ec8dfb6a4817230d20186e75f4006105c3e39a846'
        if ("$env:PROCESSOR_ARCHITECTURE $env:PROCESSOR_ARCHITEW6432" -match 'ARM64') {
            $file = 'uv-aarch64-pc-windows-msvc'
            $sum = 'd66c76ba912ba66fed011e0189dfbc4527dd9e620a2b5d5d5ecd2ad8936601b8'
        }
        $part = Join-Path $data ".uv-$PID"
        try {
            New-Item -ItemType Directory -Force -Path $part, (Join-Path $data "uv-$version") | Out-Null
            Write-Output 'Fetching the tool that sets the editor up (uv, 25 MB).'
            $get = '-fsSL', '--proto', '=https', '--retry', '3', '--connect-timeout', '60', '--speed-time', '60', '-o', "$part\uv.zip", "https://github.com/astral-sh/uv/releases/download/$version/$file.zip"
            $curl = "$env:SystemRoot\System32\curl.exe" # from Git Bash, "curl.exe" is Git's, which does not know the certificate of a company
            & $curl --ssl-revoke-best-effort @get # in many a company's network nobody answers whether a certificate was revoked: go on then
            if ($LASTEXITCODE -eq 2) { & $curl @get } # the curl of a Windows 10 without updates does not know that option
            if ($LASTEXITCODE) { Stop-With 'It could not be fetched. Is this computer online? Then start the editor again.' }
            if ((Get-FileHash -LiteralPath "$part\uv.zip" -Algorithm SHA256).Hash -ne $sum) { # -ne takes capital letters as the same
                Stop-With 'What arrived is not the file it has to be, so it was deleted and nothing of it ran. Start the editor again later.'
            }
            Expand-Archive -LiteralPath "$part\uv.zip" -DestinationPath "$part\uv" -ErrorAction Stop
            if (-not (Test-Path -LiteralPath $uv)) { Move-Item -LiteralPath "$part\uv\uv.exe" -Destination $uv -Force -ErrorAction Stop }
        } catch { # also when the checksum could not be made: then nothing of the file may run
            Stop-With "$_`nThe set-up did not finish. Is this computer online, and is there 1 GB free on its disk? Then start the editor again."
        } finally {
            Remove-Item -LiteralPath $part -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}
$env:UV_PROJECT_ENVIRONMENT = $venv
$env:UV_PYTHON_INSTALL_DIR = Join-Path $data 'python'; $env:UV_CACHE_DIR = Join-Path $data 'cache'
$env:UV_PYTHON_PREFERENCE = 'only-managed'
$env:UV_PYTHON = '3.13.13' # and not '3.13': start.sh says why
$env:UV_SYSTEM_CERTS = '1' # as curl does: many a company's network has a certificate of its own, which only the computer knows
# a uv.toml of the user's could send uv elsewhere. This leaves out the settings of our pyproject.toml too, so that the list is here once more
$env:UV_NO_CONFIG = '1'
$env:UV_NO_BUILD_PACKAGE = 'numpy opencv-python pydantic-core resvg-py sherpa-onnx'
$env:UV_NO_DEV = '1' # the tools of developers (pytest, ruff, mypy) are not for users
# this file is there while uv installs, with the process number of its launcher: start.sh says why. If it has our own already, a start in this
# same window was stopped. Only a PowerShell counts: Windows soon gives the number of an ended program to another one
$env:UV_PYTHON_DOWNLOADS = 'never'
$global:LASTEXITCODE = 1 # it stays 1 when uv cannot start at all, as where a company forbids programs that it does not know
& $uv sync --check --quiet --frozen --project $PSScriptRoot *> $null
$env:UV_PYTHON_DOWNLOADS = 'automatic'
$todo = $LASTEXITCODE -ne 0
try { $who = Get-Content -LiteralPath $half -ErrorAction Stop; $todo = $true } catch { $who = 'nobody' }
$works = $who -ne $PID -and (Get-Process powershell*, pwsh*).Id -contains $who
# the editor of before an update: start.sh says what happens then
$open = $todo -and -not $works -and (Get-Process python -ErrorAction SilentlyContinue).Path -contains $python
if ($open) {
    Write-Output 'The editor is open already, as it was before its update. The new one starts after you have quit Claude and opened it again.'
} elseif ($todo) {
    Write-Output 'Setting up the editor. The first time, this takes a few minutes.'
    if (-not $works -and (Get-Content -LiteralPath $half -ErrorAction SilentlyContinue) -eq $who) {
        Remove-Item -LiteralPath $venv -Recurse -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $venv)) { Remove-Item -LiteralPath $half -Force }
    }
    if (-not (Test-Path -LiteralPath $half)) { Set-Content -LiteralPath $half -Value $PID }
    $global:LASTEXITCODE = 1
    & $uv sync --quiet --frozen --project $PSScriptRoot
    if ($LASTEXITCODE) { Stop-With 'The set-up did not finish. Is this computer online, and is there 1 GB free on its disk? Then start the editor again.' }
    if ((Get-Content -LiteralPath $half -ErrorAction SilentlyContinue) -eq $PID) { Remove-Item -LiteralPath $half -Force }
}

$env:REEL_DATA = $data
$env:PYTHONUTF8 = '1'
$ffmpeg = Join-Path $data 'ffmpeg'
if (Test-Path -LiteralPath $ffmpeg) { $env:PATH = "$ffmpeg;$env:PATH" } # server/install_ffmpeg.py fetched it
$what = 'server'
if ($more.Count -and $more[0] -eq 'reel') {
    $what = 'engine'
    $more = @($more | Select-Object -Skip 1)
}
if ($open -and (Test-Path -LiteralPath (Join-Path $venv 'Lib\site-packages\reel_ui.pth'))) { # as they were called until version 0.1.2
    $what = @{ server = 'reel_ui'; engine = 'reel_pipeline' }[$what]
}
$global:LASTEXITCODE = 1 # as before uv: when Python cannot start, that is an error too
& $python -P -m $what @more # -P: start.sh says why
exit $LASTEXITCODE
