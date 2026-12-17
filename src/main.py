"""Desktop application entry point for 集采框架协议兼职法审助手."""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path


def _ensure_project_root_on_path() -> None:
    """Ensure `src.*` imports resolve in `python src/main.py`, `python -m src.main`, and PyInstaller."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass and meipass not in sys.path:
            sys.path.insert(0, str(meipass))
        return

    project_root = str(Path(__file__).resolve().parent.parent)
    if project_root not in sys.path:
        sys.path.insert(0, project_root)


_ensure_project_root_on_path()

from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from src.ui.main_window import MainWindow  # noqa: E402
from src.ui.theme import FONT_FAMILY, get_app_stylesheet  # noqa: E402


def _install_exception_hook(app: QApplication) -> None:
    """Prevent silent crashes in GUI callbacks by showing a readable error dialog."""
    orig_hook = sys.excepthook

    def _handle_exception(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            orig_hook(exc_type, exc_value, exc_tb)
            return
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        sys.stderr.write(tb_text)
        # Skip modal dialogs when running headless/offscreen automated tests
        if os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen":
            QMessageBox.critical(
                None,
                "程序运行异常",
                f"操作过程中发生未预期异常：\n{exc_value}\n\n详情已输出至标准错误日志。",
            )

    sys.excepthook = _handle_exception


def create_application(argv: list[str] | None = None) -> tuple[QApplication, MainWindow]:
    """Create and configure the QApplication and MainWindow (reusable in automated tests)."""
    args = argv if argv is not None else sys.argv
    app = QApplication.instance()
    if app is None:
        app = QApplication(args)

    app.setApplicationName("集采框架协议兼职法审助手")
    app.setOrganizationName("FrameworkContractReviewer")
    app.setFont(QFont(FONT_FAMILY, 9))
    app.setStyleSheet(get_app_stylesheet())
    _install_exception_hook(app)

    window = MainWindow()
    return app, window


def main() -> int:
    app, window = create_application(sys.argv)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
