@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
title Cap nhat GlassAgent Workspace v1.3.7 beta

echo ===================================================
echo   GlassAgent Workspace v1.3.7 beta - Cap nhat nhanh (Giu nguyen Key)
echo ===================================================
echo.

set "SRC_DIR=%~dp0"
if "%SRC_DIR:~-1%"=="\" set "SRC_DIR=%SRC_DIR:~0,-1%"

set "TARGET_DIR="

if exist "%SRC_DIR%\desktop\node_modules" (
    set "TARGET_DIR=%SRC_DIR%"
    goto :FOUND
)

for %%D in (
    "C:\GlassAgent"
    "C:\glass-agent"
    "D:\GlassAgent"
    "D:\glass-agent"
    "E:\GlassAgent"
    "%USERPROFILE%\GlassAgent"
    "%USERPROFILE%\glass-agent"
    "%USERPROFILE%\Desktop\GlassAgent"
    "%USERPROFILE%\Desktop\glass-agent"
    "%USERPROFILE%\Documents\GlassAgent"
    "%USERPROFILE%\Documents\glass-agent"
) do (
    if exist "%%~D\backend\agent_engine.py" if exist "%%~D\desktop\node_modules" (
        set "TARGET_DIR=%%~D"
        goto :FOUND
    )
)

echo Khong tu tim thay thu muc cai dat GlassAgent o vi tri mac dinh.
set /p "TARGET_DIR=Hay keo tha thu muc GlassAgent cu vao day roi bam Enter: "
set "TARGET_DIR=%TARGET_DIR:"=%"

if not exist "%TARGET_DIR%\backend\agent_engine.py" (
    echo [LOI] Thu muc "%TARGET_DIR%" khong phai thu muc GlassAgent hop le!
    pause
    exit /b 1
)

:FOUND
echo [1/4] Thu muc dich: %TARGET_DIR%

echo [2/4] Dang dong GlassAgent cu (khong anh huong app Electron khac)...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter "Name='electron.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*%TARGET_DIR%*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*uvicorn*8765*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

if /I not "%SRC_DIR%"=="%TARGET_DIR%" (
    echo [3/4] Dang chep ma nguon moi (backend + src + electron + requirements)...
    xcopy "%SRC_DIR%\backend\*.py" "%TARGET_DIR%\backend\" /Y /Q >nul
    if exist "%SRC_DIR%\backend\requirements.txt" copy /Y "%SRC_DIR%\backend\requirements.txt" "%TARGET_DIR%\backend\requirements.txt" >nul
    xcopy "%SRC_DIR%\desktop\src\*" "%TARGET_DIR%\desktop\src\" /E /Y /Q >nul
    xcopy "%SRC_DIR%\desktop\electron\*" "%TARGET_DIR%\desktop\electron\" /E /Y /Q >nul
) else (
    echo [3/4] Ban da giai nen de truc tiep, bo qua buoc chep file...
)

if exist "%TARGET_DIR%\backend\.venv\Scripts\pip.exe" (
    "%TARGET_DIR%\backend\.venv\Scripts\pip.exe" install -q pypdf >nul 2>&1
)

echo [4/4] Dang build giao dien va khoi dong lai GlassAgent...
cd /d "%TARGET_DIR%\desktop"
call npm.cmd run build:vite
if errorlevel 1 (
    echo [LOI] Build giao dien that bai. Hay kiem tra Node.js/npm!
    pause
    exit /b 1
)

echo.
echo [XONG] Cap nhat thanh cong! Dang mo GlassAgent...
if exist "%TARGET_DIR%\desktop\node_modules\electron\dist\electron.exe" (
    start "" /D "%TARGET_DIR%\desktop" "%TARGET_DIR%\desktop\node_modules\electron\dist\electron.exe" "%TARGET_DIR%\desktop"
) else (
    cd /d "%TARGET_DIR%"
    start "" "%TARGET_DIR%\start-dev.bat"
)
timeout /t 2 >nul
exit /b 0
