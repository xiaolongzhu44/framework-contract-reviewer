"""Build script for packaging 集采框架协议兼职法审助手 into a standalone Windows .exe."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
SPEC_FILE = PROJECT_ROOT / "ContractReviewer.spec"
EXE_PATH = PROJECT_ROOT / "dist" / "集采兼职法审助手.exe"
SAMPLES = [
    PROJECT_ROOT / "sample_contracts" / "01_我方标准集采框架协议模板.docx",
    PROJECT_ROOT / "sample_contracts" / "02_供应商回传修改版_含典型风险.docx",
]


def ensure_prerequisites() -> None:
    rules_file = PROJECT_ROOT / "src" / "rules" / "default_rules.json"
    if not rules_file.exists():
        raise FileNotFoundError(f"Missing rules file: {rules_file}")

    missing_samples = [p for p in SAMPLES if not p.exists()]
    if missing_samples:
        print("Generating missing sample contracts...")
        subprocess.run(
            [sys.executable, str(PROJECT_ROOT / "sample_contracts" / "generate_samples.py")],
            cwd=str(PROJECT_ROOT),
            check=True,
        )


def build(clean: bool = True) -> Path:
    ensure_prerequisites()

    if clean:
        for folder in (PROJECT_ROOT / "build", PROJECT_ROOT / "dist"):
            if folder.exists():
                shutil.rmtree(folder, ignore_errors=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        str(SPEC_FILE),
    ]
    print(f"Running: {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)

    if not EXE_PATH.exists():
        raise FileNotFoundError(f"Expected executable not found: {EXE_PATH}")

    size_mb = EXE_PATH.stat().st_size / (1024 * 1024)
    print(f"Build succeeded: {EXE_PATH} ({size_mb:.2f} MB)")
    return EXE_PATH


if __name__ == "__main__":
    build(clean="--no-clean" not in sys.argv)
