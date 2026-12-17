"""Settings and optional OpenAI-compatible AI configuration dialog."""

from __future__ import annotations

from typing import Any, Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from src.storage import DEFAULT_SETTINGS
from src.ui.theme import RISK_HIGH_FG, SUCCESS_FG, TEXT_MUTED
from src.ui.widgets.workers import FunctionWorker


class SettingsDialog(QDialog):
    """Modal dialog for editing reviewer defaults and optional LLM settings."""

    def __init__(
        self,
        settings: dict[str, Any],
        test_connection_fn: Optional[Callable[[str, str, str], tuple[bool, str]]] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("系统设置与 AI 深度复核配置")
        self.setMinimumWidth(620)
        self.setModal(True)

        self._settings = dict(DEFAULT_SETTINGS)
        self._settings.update(settings or {})
        self._test_connection_fn = test_connection_fn
        self._worker: Optional[FunctionWorker] = None

        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        title = QLabel("系统设置与 AI 复核配置")
        title.setObjectName("PageTitle")
        subtitle = QLabel("设置默认兼职法审人员信息；可选配置兼容 OpenAI 接口的大模型以开启 AI 深度复核。")
        subtitle.setObjectName("PageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(subtitle)

        # Card 1: Basic Info
        basic_card = QFrame()
        basic_card.setObjectName("Card")
        basic_layout = QVBoxLayout(basic_card)
        basic_layout.setContentsMargins(18, 16, 18, 16)
        basic_layout.setSpacing(12)

        basic_hdr = QLabel("一、基础法审信息")
        basic_hdr.setObjectName("SectionTitle")
        basic_layout.addWidget(basic_hdr)

        basic_form = QFormLayout()
        basic_form.setSpacing(10)
        basic_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.reviewer_edit = QLineEdit()
        self.reviewer_edit.setPlaceholderText("例如：张伟（集采经办/兼职法审）")
        self.company_edit = QLineEdit()
        self.company_edit.setPlaceholderText("例如：XX集团有限公司集中采购中心")
        self.department_edit = QLineEdit()
        self.department_edit.setPlaceholderText("例如：集中采购部")
        self.auto_save_cb = QCheckBox("每次完成合同扫描后自动保存到历史审查记录")

        basic_form.addRow("默认法审人：", self.reviewer_edit)
        basic_form.addRow("采购主体/公司：", self.company_edit)
        basic_form.addRow("所属部门：", self.department_edit)
        basic_form.addRow("", self.auto_save_cb)
        basic_layout.addLayout(basic_form)
        root.addWidget(basic_card)

        # Card 2: AI Configuration
        ai_card = QFrame()
        ai_card.setObjectName("Card")
        ai_layout = QVBoxLayout(ai_card)
        ai_layout.setContentsMargins(18, 16, 18, 16)
        ai_layout.setSpacing(12)

        ai_hdr = QLabel("二、AI 深度复核配置（可选，兼容 OpenAI 接口）")
        ai_hdr.setObjectName("SectionTitle")
        ai_layout.addWidget(ai_hdr)

        ai_hint = QLabel(
            "未配置或关闭时，工具将 100% 本地离线运行规则引擎、模板比对与导出功能，不上传任何合同数据。"
        )
        ai_hint.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        ai_hint.setWordWrap(True)
        ai_layout.addWidget(ai_hint)

        self.llm_enabled_cb = QCheckBox("启用 AI 深度复核功能")
        ai_layout.addWidget(self.llm_enabled_cb)

        ai_form = QFormLayout()
        ai_form.setSpacing(10)
        ai_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.base_url_edit = QLineEdit()
        self.base_url_edit.setPlaceholderText("例如：https://api.openai.com/v1 或 DeepSeek/通义千问兼容地址")

        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("sk-...")
        self.toggle_key_btn = QPushButton("显示")
        self.toggle_key_btn.setFixedWidth(64)
        self.toggle_key_btn.clicked.connect(self._toggle_api_key_visibility)
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(self.toggle_key_btn)

        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("例如：gpt-4o-mini / deepseek-chat / qwen-plus")

        ai_form.addRow("API Base URL：", self.base_url_edit)
        ai_form.addRow("API Key：", key_row)
        ai_form.addRow("模型名称：", self.model_edit)
        ai_layout.addLayout(ai_form)

        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self.test_btn = QPushButton("测试连接")
        self.test_btn.setObjectName("GhostButton")
        self.test_btn.clicked.connect(self._run_connection_test)
        self.test_status_lbl = QLabel("")
        self.test_status_lbl.setWordWrap(True)
        test_row.addWidget(self.test_btn)
        test_row.addWidget(self.test_status_lbl, 1)
        ai_layout.addLayout(test_row)

        root.addWidget(ai_card)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("保存配置")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

    def _load_values(self) -> None:
        self.reviewer_edit.setText(str(self._settings.get("reviewer_name", "")))
        self.company_edit.setText(str(self._settings.get("company_name", "")))
        self.department_edit.setText(str(self._settings.get("department", "集中采购部")))
        self.auto_save_cb.setChecked(bool(self._settings.get("auto_save_history", True)))
        self.llm_enabled_cb.setChecked(bool(self._settings.get("llm_enabled", False)))
        self.base_url_edit.setText(str(self._settings.get("llm_base_url", "")))
        self.api_key_edit.setText(str(self._settings.get("llm_api_key", "")))
        self.model_edit.setText(str(self._settings.get("llm_model", "gpt-4o-mini")))

    def _toggle_api_key_visibility(self) -> None:
        if self.api_key_edit.echoMode() == QLineEdit.EchoMode.Password:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText("隐藏")
        else:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText("显示")

    def _run_connection_test(self) -> None:
        base_url = self.base_url_edit.text().strip()
        api_key = self.api_key_edit.text().strip()
        model = self.model_edit.text().strip()
        if not base_url or not api_key or not model:
            QMessageBox.warning(self, "参数不完整", "请先填写 API Base URL、API Key 和模型名称。")
            return

        if self._test_connection_fn is None:
            try:
                from src.io_handlers.llm_client import test_connection
                fn = test_connection
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, "模块不可用", f"无法加载 AI 客户端模块：{exc}")
                return
        else:
            fn = self._test_connection_fn

        self.test_btn.setEnabled(False)
        self.test_status_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        self.test_status_lbl.setText("正在后台测试接口连通性，请稍候...")

        self._worker = FunctionWorker(fn, base_url, api_key, model, parent=self)
        self._worker.succeeded.connect(self._on_test_succeeded)
        self._worker.failed.connect(self._on_test_failed)
        self._worker.finished.connect(lambda: self.test_btn.setEnabled(True))
        self._worker.start()

    def _on_test_succeeded(self, result: object) -> None:
        ok, msg = result if isinstance(result, tuple) and len(result) == 2 else (False, str(result))
        if ok:
            self.test_status_lbl.setStyleSheet(f"color: {SUCCESS_FG}; font-weight: 600; font-size: 12px;")
            self.test_status_lbl.setText(f"连接成功：{msg}")
        else:
            self.test_status_lbl.setStyleSheet(f"color: {RISK_HIGH_FG}; font-weight: 600; font-size: 12px;")
            self.test_status_lbl.setText(f"连接失败：{msg}")

    def _on_test_failed(self, err: str) -> None:
        self.test_status_lbl.setStyleSheet(f"color: {RISK_HIGH_FG}; font-weight: 600; font-size: 12px;")
        self.test_status_lbl.setText(f"连接异常：{err}")

    def _on_save(self) -> None:
        self._settings.update(
            {
                "reviewer_name": self.reviewer_edit.text().strip(),
                "company_name": self.company_edit.text().strip(),
                "department": self.department_edit.text().strip() or "集中采购部",
                "auto_save_history": self.auto_save_cb.isChecked(),
                "llm_enabled": self.llm_enabled_cb.isChecked(),
                "llm_base_url": self.base_url_edit.text().strip(),
                "llm_api_key": self.api_key_edit.text().strip(),
                "llm_model": self.model_edit.text().strip() or "gpt-4o-mini",
            }
        )
        self.accept()

    def get_settings(self) -> dict[str, Any]:
        return dict(self._settings)
