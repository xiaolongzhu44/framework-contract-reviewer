# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for 集采框架协议兼职法审助手 (standalone single-file Windows GUI .exe)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

PROJECT_ROOT = Path(SPECPATH).resolve()

datas = [
    (str(PROJECT_ROOT / "src" / "rules" / "default_rules.json"), "src/rules"),
    (str(PROJECT_ROOT / "sample_contracts" / "01_我方标准集采框架协议模板.docx"), "sample_contracts"),
    (str(PROJECT_ROOT / "sample_contracts" / "02_供应商回传修改版_含典型风险.docx"), "sample_contracts"),
]
# python-docx relies on bundled default.docx & XML templates when creating new Word documents
datas += collect_data_files("docx")

hiddenimports = [
    "src",
    "src.models",
    "src.storage",
    "src.rules",
    "src.rules.clause_splitter",
    "src.rules.rule_engine",
    "src.rules.checklist",
    "src.io_handlers",
    "src.io_handlers.doc_parser",
    "src.io_handlers.diff_engine",
    "src.io_handlers.report_exporter",
    "src.io_handlers.llm_client",
    "src.ui",
    "src.ui.theme",
    "src.ui.main_window",
    "src.ui.widgets",
    "src.ui.widgets.review_view",
    "src.ui.widgets.diff_view",
    "src.ui.widgets.checklist_view",
    "src.ui.widgets.rules_view",
    "src.ui.widgets.history_view",
    "src.ui.widgets.settings_dialog",
    "src.ui.widgets.workers",
    "lxml.etree",
    "lxml._elementpath",
    "docx",
    "pypdf",
    "openpyxl",
    "et_xmlfile",
    "sqlite3",
]

excludes = [
    "pytest",
    "_pytest",
    "tkinter",
    "unittest",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DAnimation",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtGraphsWidgets",
    "PySide6.QtSql",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtRemoteObjects",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSpatialAudio",
    "PySide6.QtTest",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
]

a = Analysis(
    [str(PROJECT_ROOT / "src" / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="集采兼职法审助手",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
