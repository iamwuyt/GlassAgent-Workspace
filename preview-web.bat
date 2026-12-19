@echo off
chcp 65001 >nul
echo ===================================================
echo   GlassAgent - PREVIEW giao dien tren trinh duyet
echo   (khong can Electron, khong can backend; sua file .jsx la tu cap nhat)
echo ===================================================
echo.
echo   Du lieu gia  : http://127.0.0.1:5173/preview.html
echo   Backend that : chay start-dev.bat truoc, roi them ?backend=real^&token=... (xem README)
echo.
cd /d "%~dp0desktop"
if not exist node_modules (
    echo [THONG BAO] Chua cai thu vien. Dang chay npm install...
    call npm install
)
call npm run preview:web
