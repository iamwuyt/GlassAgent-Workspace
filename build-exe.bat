@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

echo ===========================================================
echo   GlassAgent Workspace v1.3.7 beta - Tu dong thiet lap & Dong goi file .EXE
echo ===========================================================
echo.

set "ROOT_DIR=%~dp0"
set "BACKEND_DIR=%ROOT_DIR%backend"
set "DESKTOP_DIR=%ROOT_DIR%desktop"
set "VENV_PY=%BACKEND_DIR%\.venv\Scripts\python.exe"
set "RES_BACKEND=%DESKTOP_DIR%\resources\backend"

REM 1. Neu thieu moi truong (.venv, pyinstaller hoac node_modules) -> Tu chay setup-exe-env.ps1
set "NEED_SETUP=0"
if not exist "%VENV_PY%" set "NEED_SETUP=1"
if not exist "%DESKTOP_DIR%\node_modules" set "NEED_SETUP=1"
if "%NEED_SETUP%"=="0" (
    "%VENV_PY%" -c "import PyInstaller" >nul 2>nul
    if !errorlevel! neq 0 set "NEED_SETUP=1"
)

if "%NEED_SETUP%"=="1" (
    echo [1/3] Phat hien thieu moi truong build. Dang chay setup-exe-env.ps1...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%setup-exe-env.ps1"
    if !errorlevel! neq 0 (
        echo [LOI] Thiet lap moi truong that bai. Vui long kiem tra ket noi mang hoac chay lai.
        pause
        exit /b 1
    )
) else (
    echo [1/3] Moi truong Python + PyInstaller + Node.js da san sang.
)

REM 2. Dong goi Python backend thanh file doc lap glass-backend.exe
echo.
echo [2/3] Dang dong goi Python backend thanh glass-backend.exe (PyInstaller)...
if not exist "%RES_BACKEND%" mkdir "%RES_BACKEND%"
cd /d "%BACKEND_DIR%"
"%VENV_PY%" -c "import qrcode" >nul 2>nul || "%VENV_PY%" -m pip install "qrcode>=7.4"
"%VENV_PY%" -c "import cryptography" >nul 2>nul || "%VENV_PY%" -m pip install "cryptography>=42.0"
"%VENV_PY%" -m PyInstaller --noconfirm --onefile --noconsole ^
    --name glass-backend ^
    --distpath "%RES_BACKEND%" ^
    --workpath "%BACKEND_DIR%\build_pyi" ^
    --specpath "%BACKEND_DIR%\build_pyi" ^
    --hidden-import uvicorn.logging ^
    --hidden-import uvicorn.loops ^
    --hidden-import uvicorn.loops.auto ^
    --hidden-import uvicorn.protocols ^
    --hidden-import uvicorn.protocols.http ^
    --hidden-import uvicorn.protocols.http.auto ^
    --hidden-import uvicorn.protocols.websockets ^
    --hidden-import uvicorn.protocols.websockets.auto ^
    --hidden-import uvicorn.lifespan ^
    --hidden-import uvicorn.lifespan.on ^
    --hidden-import websockets ^
    --hidden-import qrcode.image.svg ^
    main.py

if %errorlevel% neq 0 (
    echo [LOI] Dong goi backend glass-backend.exe that bai.
    pause
    exit /b 1
)

REM 3. Build React + Dong goi bo cai Windows .exe bang electron-builder
echo.
echo [3/3] Dang build giao dien React va dong goi bo cai Windows (.exe)...
cd /d "%DESKTOP_DIR%"
set "CSC_IDENTITY_AUTO_DISCOVERY=false"
REM rcedit (gan icon cho GlassAgent.exe) - cai bo sung neu node_modules cu chua co
if not exist "%DESKTOP_DIR%\node_modules\rcedit" call npm install --no-audit --no-fund
call npm run build:win
if %errorlevel% neq 0 (
    echo [LOI] Dong goi Electron .exe that bai.
    pause
    exit /b 1
)

echo.
echo ===========================================================
echo   HOAN TAT! File cai dat .exe nam tai:
echo   %DESKTOP_DIR%\dist-electron\
echo ===========================================================
if exist "%DESKTOP_DIR%\dist-electron" (
    start "" "%DESKTOP_DIR%\dist-electron"
)
pause
