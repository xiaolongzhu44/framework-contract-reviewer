"""History review records workspace view."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src import storage
from src.ui.theme import (
    RISK_HIGH_BG,
    RISK_HIGH_FG,
    RISK_MEDIUM_FG,
    SUCCESS_BG,
    SUCCESS_FG,
    TEXT_MUTED,
)


class HistoryView(QWidget):
    """Browse, reopen, re-export, or delete saved review reports."""

    open_report_requested = Signal(str)
    export_report_requested = Signal(str, str)  # (report_id, export_kind)
    status_message = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._records: list[dict[str, Any]] = []
        self._build_ui()
        self.refresh_history()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        # Header
        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        title = QLabel("历史审查记录")
        title.setObjectName("PageTitle")
        subtitle = QLabel("本地持久化保存历次集采框架协议审查底稿，支持双击重新载入工作台或二次导出意见书/Excel。")
        subtitle.setObjectName("PageSubtitle")
        hdr.addWidget(title)
        hdr.addWidget(subtitle)
        root.addLayout(hdr)

        # Toolbar card
        bar_card = QFrame()
        bar_card.setObjectName("ToolbarCard")
        bar = QHBoxLayout(bar_card)
        bar.setContentsMargins(14, 10, 14, 10)
        bar.setSpacing(10)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("按合同名称、供应商名称或法审人搜索...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self.refresh_history)

        self.refresh_btn = QPushButton("刷新")
        self.refresh_btn.clicked.connect(self.refresh_history)

        self.open_btn = QPushButton("打开到审查工作台")
        self.open_btn.setObjectName("PrimaryButton")
        self.open_btn.clicked.connect(self._open_selected)

        self.export_docx_btn = QPushButton("导出法审意见书")
        self.export_docx_btn.clicked.connect(lambda: self._export_selected("report_docx"))

        self.export_excel_btn = QPushButton("导出Excel底稿")
        self.export_excel_btn.clicked.connect(lambda: self._export_selected("excel"))

        self.delete_btn = QPushButton("删除记录")
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.clicked.connect(self._delete_selected)

        bar.addWidget(self.search_edit, 1)
        bar.addWidget(self.refresh_btn)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.export_docx_btn)
        bar.addWidget(self.export_excel_btn)
        bar.addWidget(self.delete_btn)
        root.addWidget(bar_card)

        # Table card
        table_card = QFrame()
        table_card.setObjectName("Card")
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(14, 14, 14, 14)
        table_layout.setSpacing(8)

        self.count_lbl = QLabel("共 0 条审查记录")
        self.count_lbl.setObjectName("MutedLabel")
        table_layout.addWidget(self.count_lbl)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            [
                "审查时间",
                "合同名称",
                "供应商名称",
                "兼职法审人",
                "高风险",
                "中/低风险",
                "总体审查结论",
                "转专职法务",
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(False)
        self.table.doubleClicked.connect(self._open_selected)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(2, 175)
        self.table.setColumnWidth(6, 220)

        table_layout.addWidget(self.table, 1)

        self.empty_lbl = QLabel("暂无历史审查记录。请在「合同智能审查」扫描合同后点击「保存审查记录」。")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_lbl.setStyleSheet(f"color: {TEXT_MUTED}; padding: 20px;")
        table_layout.addWidget(self.empty_lbl)

        root.addWidget(table_card, 1)

    def refresh_history(self) -> None:
        search = self.search_edit.text().strip()
        try:
            self._records = storage.list_reports(limit=200, search=search)
        except Exception as exc:  # noqa: BLE001
            self._records = []
            self.status_message.emit(f"加载历史记录失败：{exc}")

        self.table.setRowCount(len(self._records))
        self.count_lbl.setText(f"共 {len(self._records)} 条审查记录")
        self.empty_lbl.setVisible(len(self._records) == 0)

        for row, rec in enumerate(self._records):
            self.table.setRowHeight(row, 40)
            id_val = rec["id"]

            time_item = QTableWidgetItem(rec.get("created_at", ""))
            time_item.setData(Qt.ItemDataRole.UserRole, id_val)

            name_item = QTableWidgetItem(rec.get("contract_name", ""))
            name_item.setToolTip(rec.get("contract_path", ""))

            supplier_item = QTableWidgetItem(rec.get("supplier_name", "") or "-")
            reviewer_item = QTableWidgetItem(rec.get("reviewer_name", "") or "-")

            high_cnt = int(rec.get("high_count", 0))
            med_cnt = int(rec.get("medium_count", 0))
            low_cnt = int(rec.get("low_count", 0))

            high_item = QTableWidgetItem(str(high_cnt))
            high_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if high_cnt > 0:
                high_item.setForeground(QBrush(QColor(RISK_HIGH_FG)))
            else:
                high_item.setForeground(QBrush(QColor(SUCCESS_FG)))

            med_low_item = QTableWidgetItem(f"{med_cnt} / {low_cnt}")
            med_low_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if med_cnt > 0:
                med_low_item.setForeground(QBrush(QColor(RISK_MEDIUM_FG)))

            rec_text = rec.get("overall_recommendation", "") or "已审查"
            rec_item = QTableWidgetItem(rec_text)

            escalate = bool(rec.get("needs_legal_escalation", False))
            esc_item = QTableWidgetItem("需转法务" if escalate else "可自主把关")
            esc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if escalate:
                esc_item.setForeground(QBrush(QColor(RISK_HIGH_FG)))
                esc_item.setBackground(QBrush(QColor(RISK_HIGH_BG)))
            else:
                esc_item.setForeground(QBrush(QColor(SUCCESS_FG)))
                esc_item.setBackground(QBrush(QColor(SUCCESS_BG)))

            self.table.setItem(row, 0, time_item)
            self.table.setItem(row, 1, name_item)
            self.table.setItem(row, 2, supplier_item)
            self.table.setItem(row, 3, reviewer_item)
            self.table.setItem(row, 4, high_item)
            self.table.setItem(row, 5, med_low_item)
            self.table.setItem(row, 6, rec_item)
            self.table.setItem(row, 7, esc_item)

    def _selected_report_id(self) -> str:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._records):
            return ""
        return str(self._records[row].get("id", ""))

    def _open_selected(self) -> None:
        report_id = self._selected_report_id()
        if not report_id:
            QMessageBox.information(self, "提示", "请先选择一条历史审查记录。")
            return
        self.open_report_requested.emit(report_id)

    def _export_selected(self, kind: str) -> None:
        report_id = self._selected_report_id()
        if not report_id:
            QMessageBox.information(self, "提示", "请先选择一条历史审查记录。")
            return
        self.export_report_requested.emit(report_id, kind)

    def _delete_selected(self) -> None:
        report_id = self._selected_report_id()
        if not report_id:
            QMessageBox.information(self, "提示", "请先选择要删除的审查记录。")
            return
        reply = QMessageBox.question(
            self,
            "确认删除",
            "确定要永久删除该条历史审查记录吗？此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            deleted = storage.delete_report(report_id)
            if deleted:
                self.status_message.emit("已删除选中的历史审查记录。")
                self.refresh_history()
