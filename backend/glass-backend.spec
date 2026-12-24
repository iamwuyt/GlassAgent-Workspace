# Đóng gói backend thành glass-backend.exe (dùng chung cho CI và build-exe.bat).
#
# append_pkg=False: mã Python nằm trong glass-backend.pkg cạnh tệp .exe. Nhờ vậy glass-backend.exe chỉ là
# phần khởi động và giống hệt nhau giữa các bản (khi đặt SOURCE_DATE_EPOCH và giữ nguyên bản PyInstaller).
# Windows chấm độ tin cậy theo từng tệp .exe, nên tệp đổi sau mỗi bản cập nhật luôn bị coi là "tệp lạ".
import os

from PyInstaller.utils.hooks import collect_data_files

here = SPECPATH  # noqa: F821 - PyInstaller cung cấp

hidden = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "websockets",
    "qrcode.image.svg",
]

a = Analysis(  # noqa: F821
    [os.path.join(here, "main.py")],
    pathex=[here],
    datas=[(os.path.join(here, "local_actions", "rules.json"), "local_actions")] + collect_data_files("tzdata"),
    hiddenimports=hidden,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="glass-backend",
    console=False,
    upx=False,
    append_pkg=False,
)
