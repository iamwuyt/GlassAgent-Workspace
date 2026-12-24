# ==============================================================================
# GlassAgent Workspace v1.3.7 beta - Tu dong tai & thiet lap moi truong dong goi Windows (.exe)
# Chay: Chuot phai -> Run with PowerShell, hoac tu dong goi qua build-exe.bat
# ==============================================================================
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$DesktopDir = Join-Path $RootDir "desktop"

function Write-Step($msg) {
    Write-Host "`n==> $msg" -ForegroundColor Cyan
}

function Write-Ok($msg) {
    Write-Host "[OK] $msg" -ForegroundColor Green
}

function Write-Warn($msg) {
    Write-Host "[!] $msg" -ForegroundColor Yellow
}

function Refresh-SessionPath {
    $machinePath = [System.Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [System.Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machinePath;$userPath"
}

function Ensure-Tool {
    param(
        [string]$Name,
        [string]$CheckCmd,
        [string]$WingetId,
        [string]$FallbackUrl,
        [string]$InstallerName,
        [string]$SilentArgs
    )

    if (Get-Command $CheckCmd -ErrorAction SilentlyContinue) {
        $ver = & $CheckCmd --version 2>$null
        Write-Ok "$Name da co san ($ver)"
        return
    }

    Write-Warn "Chua thay $Name. Dang tu dong tai va cai dat..."
    $hasWinget = [bool](Get-Command winget -ErrorAction SilentlyContinue)

    if ($hasWinget) {
        Write-Host "Dang cai $Name qua winget ($WingetId)..."
        winget install --id $WingetId -e --silent --accept-package-agreements --accept-source-agreements
        Refresh-SessionPath
        if (Get-Command $CheckCmd -ErrorAction SilentlyContinue) {
            Write-Ok "Da cai xong $Name qua winget."
            return
        }
    }

    Write-Warn "Dang tai truc tiep bo cai $Name tu trang chu..."
    $tmpInstaller = Join-Path $env:TEMP $InstallerName
    Invoke-WebRequest -Uri $FallbackUrl -OutFile $tmpInstaller -UseBasicParsing

    if ($InstallerName.EndsWith(".msi")) {
        Start-Process msiexec.exe -ArgumentList "/i `"$tmpInstaller`" /qn /norestart" -Wait
    } else {
        Start-Process $tmpInstaller -ArgumentList $SilentArgs -Wait
    }

    Remove-Item $tmpInstaller -Force -ErrorAction SilentlyContinue
    Refresh-SessionPath

    if (-not (Get-Command $CheckCmd -ErrorAction SilentlyContinue)) {
        throw "Da cai $Name nhung chua nhan PATH. Hay dong cua so nay va mo lai build-exe.bat."
    }
    Write-Ok "Da cai xong $Name."
}

Write-Host "==========================================================" -ForegroundColor Magenta
Write-Host "  GlassAgent Workspace v1.3.7 beta - Thiet lap moi truong Build EXE Windows" -ForegroundColor Magenta
Write-Host "==========================================================" -ForegroundColor Magenta

# 1. Kiem tra & cai Python 3.11 neu thieu
Write-Step "[1/4] Kiem tra Python 3.11+"
Ensure-Tool `
    -Name "Python 3.11" `
    -CheckCmd "python" `
    -WingetId "Python.Python.3.11" `
    -FallbackUrl "https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe" `
    -InstallerName "python-3.11.9-amd64.exe" `
    -SilentArgs "/quiet InstallAllUsers=0 PrependPath=1 Include_test=0"

# 2. Kiem tra & cai Node.js 20 LTS neu thieu
Write-Step "[2/4] Kiem tra Node.js 20 LTS (npm)"
Ensure-Tool `
    -Name "Node.js 20 LTS" `
    -CheckCmd "npm" `
    -WingetId "OpenJS.NodeJS.LTS" `
    -FallbackUrl "https://nodejs.org/dist/v20.18.1/node-v20.18.1-x64.msi" `
    -InstallerName "node-v20.18.1-x64.msi" `
    -SilentArgs ""

# 3. Tao Python .venv va cai requirements + PyInstaller
Write-Step "[3/4] Cai dat thu vien Python & PyInstaller (de dong goi backend thanh .exe)"
Push-Location $BackendDir
try {
    $venvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        python -m venv .venv
    }
    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r requirements.txt pyinstaller==6.22.3
    Write-Ok "Hoan tat moi truong Python + PyInstaller."
} finally {
    Pop-Location
}

# 4. Cai dat Electron, React, Vite va electron-builder
Write-Step "[4/4] Cai dat thu vien Electron + React + electron-builder"
Push-Location $DesktopDir
try {
    npm install
    Write-Ok "Hoan tat cai dat thu vien desktop (node_modules)."
} finally {
    Pop-Location
}

Write-Host "`n==========================================================" -ForegroundColor Green
Write-Host "  THIET LAP HOAN TAT! Bay gio ban co the nhan build-exe.bat" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
