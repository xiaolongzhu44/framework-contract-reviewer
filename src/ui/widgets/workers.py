"""Background QThread worker utilities so heavy I/O and AI calls never freeze the UI."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal


class FunctionWorker(QThread):
    """Run an arbitrary Python callable in a background QThread."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        parent=None,
        **kwargs: Any,
    ) -> None:
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            result = self._fn(*self._args, **self._kwargs)
            self.succeeded.emit(result)
        except Exception as exc:  # noqa: BLE001
            detail = f"{exc}\n\n{traceback.format_exc(limit=4)}"
            self.failed.emit(str(exc) if str(exc) else detail)
