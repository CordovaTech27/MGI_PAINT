# PyInstaller spec for MG-Paint-Backend.exe (one folder). Run through scripts/build-backend.ps1.
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = (
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + ["email_validator", "dns.resolver"]
)

a = Analysis(
    ["run_server.py"],
    pathex=["."],
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MG-Paint-Backend",
    console=True,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="MG-Paint-Backend",
)
