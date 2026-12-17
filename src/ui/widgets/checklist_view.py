"""Interactive part-time legal reviewer self-check checklist view."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from src.models import ChecklistItem
from src.ui.theme import (
    RISK_HIGH_BG,
    RISK_HIGH_BORDER,
    RISK_HIGH_FG,
    SUCCESS_BG,
    SUCCESS_BORDER,
    SUCCESS_FG,
    TEXT_MUTED,
    TEXT_PRIMARY,
    badge_style,
    status_palette,
)

CHECKLIST_STATUS_OPTIONS = ["未核查", "通过", "存在风险", "不适用"]


class ChecklistView(QWidget):
    """Structured interactive redline checklist for procurement part-time reviewers."""

    checklist_changed = Signal()
    auto_prefill_requested = Signal()
    reset_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._items: list[ChecklistItem] = []
        self._updating_ui = False
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        # Header
        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        title = QLabel("兼职法审自检清单")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "对照集采框架协议关键红线逐项确认；标注「红线」且存在风险的条目将自动触发转专职法务复核提醒。"
        )
        subtitle.setObjectName("PageSubtitle")
        hdr.addWidget(title)
        hdr.addWidget(subtitle)
        root.addLayout(hdr)

        # Summary & action bar
        top_card = QFrame()
        top_card.setObjectName("ToolbarCard")
        top_layout = QVBoxLayout(top_card)
        top_layout.setContentsMargins(16, 12, 16, 12)
        top_layout.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(12)

        self.progress_lbl = QLabel("核查进度：0 / 0")
        self.progress_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedWidth(220)

        self.pass_badge = QLabel("通过 0")
        self.pass_badge.setStyleSheet(badge_style(SUCCESS_FG, SUCCESS_BG, SUCCESS_BORDER))
        self.risk_badge = QLabel("存在风险 0")
        self.risk_badge.setStyleSheet(badge_style(RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER))
        self.redline_badge = QLabel("红线风险 0")
        self.redline_badge.setStyleSheet(badge_style("#FFFFFF", RISK_HIGH_FG, RISK_HIGH_FG))

        self.prefill_btn = QPushButton("根据扫描结果自动预填")
        self.prefill_btn.setObjectName("PrimaryButton")
        self.prefill_btn.clicked.connect(self.auto_prefill_requested.emit)

        self.reset_btn = QPushButton("重置自检清单")
        self.reset_btn.clicked.connect(self.reset_requested.emit)

        row1.addWidget(self.progress_lbl)
        row1.addWidget(self.progress_bar)
        row1.addWidget(self.pass_badge)
        row1.addWidget(self.risk_badge)
        row1.addWidget(self.redline_badge)
        row1.addStretch(1)
        row1.addWidget(self.prefill_btn)
        row1.addWidget(self.reset_btn)
        top_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(12)
        row2.addWidget(QLabel("审查维度："))
        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(160)
        self.category_combo.addItem("全部维度")
        self.category_combo.currentIndexChanged.connect(self._render_table)

        self.redline_only_cb = QCheckBox("仅看红线核查项")
        self.redline_only_cb.stateChanged.connect(self._render_table)

        self.pending_or_risk_cb = QCheckBox("仅看未核查 / 存在风险")
        self.pending_or_risk_cb.stateChanged.connect(self._render_table)

        row2.addWidget(self.category_combo)
        row2.addWidget(self.redline_only_cb)
        row2.addWidget(self.pending_or_risk_cb)
        row2.addStretch(1)
        top_layout.addLayout(row2)

        root.addWidget(top_card)

        # Checklist table card
        table_card = QFrame()
        table_card.setObjectName("Card")
        table_layout = QVBoxLayout(table_card)
        table_layout.setContentsMargins(12, 12, 12, 12)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["级别", "审查维度", "核查项目与实务要点", "核查结论", "核查备注 / 整改记录"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(0, 88)
        self.table.setColumnWidth(1, 130)
        self.table.setColumnWidth(3, 128)
        self.table.setColumnWidth(4, 250)

        table_layout.addWidget(self.table, 1)
        root.addWidget(table_card, 1)

    def set_checklist(self, items: list[ChecklistItem]) -> None:
        self._items = items
        self._updating_ui = True
        try:
            current_cat = self.category_combo.currentText()
            categories = ["全部维度"] + list(dict.fromkeys(it.category for it in items if it.category))
            self.category_combo.clear()
            self.category_combo.addItems(categories)
            idx = self.category_combo.findText(current_cat)
            self.category_combo.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self._updating_ui = False

        self._render_table()
        self._refresh_stats()

    def get_checklist(self) -> list[ChecklistItem]:
        return self._items

    def _filtered_items(self) -> list[ChecklistItem]:
        cat = self.category_combo.currentText()
        redline_only = self.redline_only_cb.isChecked()
        pending_or_risk = self.pending_or_risk_cb.isChecked()
        result: list[ChecklistItem] = []
        for item in self._items:
            if cat and cat != "全部维度" and item.category != cat:
                continue
            if redline_only and not item.redline:
                continue
            if pending_or_risk and item.result not in ("未核查", "存在风险"):
                continue
            result.append(item)
        return result

    def _render_table(self) -> None:
        if self._updating_ui:
            return
        visible = self._filtered_items()
        self.table.setRowCount(len(visible))

        for row, item in enumerate(visible):
            # Col 0: Redline badge
            badge_wrap = QWidget()
            badge_lay = QHBoxLayout(badge_wrap)
            badge_lay.setContentsMargins(6, 4, 6, 4)
            badge_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge = QLabel("红线" if item.redline else "常规")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setMinimumWidth(52)
            if item.redline:
                badge.setStyleSheet(badge_style(RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER))
            else:
                badge.setStyleSheet(badge_style("#475569", "#F1F5F9", "#CBD5E1"))
            badge_lay.addWidget(badge)
            self.table.setCellWidget(row, 0, badge_wrap)

            # Col 1: Category
            cat_wrap = QWidget()
            cat_lay = QVBoxLayout(cat_wrap)
            cat_lay.setContentsMargins(8, 6, 8, 6)
            cat_lay.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            cat_lbl = QLabel(item.category)
            cat_lbl.setWordWrap(True)
            cat_lbl.setStyleSheet("font-weight: 600; color: #334155; font-size: 12px;")
            cat_lay.addWidget(cat_lbl)
            self.table.setCellWidget(row, 1, cat_wrap)

            # Col 2: Title + Guidance
            desc_wrap = QWidget()
            desc_lay = QVBoxLayout(desc_wrap)
            desc_lay.setContentsMargins(8, 8, 8, 8)
            desc_lay.setSpacing(3)
            title_lbl = QLabel(item.title)
            title_lbl.setWordWrap(True)
            title_lbl.setStyleSheet(f"font-weight: 700; color: {TEXT_PRIMARY}; font-size: 13px;")
            guide_lbl = QLabel(item.guidance)
            guide_lbl.setWordWrap(True)
            guide_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
            desc_lay.addWidget(title_lbl)
            desc_lay.addWidget(guide_lbl)
            self.table.setCellWidget(row, 2, desc_wrap)

            # Col 3: Status dropdown
            status_wrap = QWidget()
            status_lay = QHBoxLayout(status_wrap)
            status_lay.setContentsMargins(8, 6, 8, 6)
            combo = QComboBox()
            combo.addItems(CHECKLIST_STATUS_OPTIONS)
            idx = combo.findText(item.result)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
            self._apply_combo_style(combo, item.result)
            combo.currentTextChanged.connect(
                lambda val, it=item, cb=combo: self._on_status_changed(it, cb, val)
            )
            status_lay.addWidget(combo)
            self.table.setCellWidget(row, 3, status_wrap)

            # Col 4: Note line edit
            note_wrap = QWidget()
            note_lay = QHBoxLayout(note_wrap)
            note_lay.setContentsMargins(8, 6, 8, 6)
            note_edit = QLineEdit(item.note)
            note_edit.setCursorPosition(0)
            note_edit.setToolTip(item.note)
            note_edit.setPlaceholderText("填写核查情况或整改说明...")
            note_edit.textChanged.connect(lambda val, it=item: self._on_note_changed(it, val))
            note_lay.addWidget(note_edit)
            self.table.setCellWidget(row, 4, note_wrap)

            # Generous row height to avoid clipping wrapped guidance
            est_lines = max(2, (len(item.guidance) // 34) + 2)
            self.table.setRowHeight(row, max(72, est_lines * 20 + 20))

    def _apply_combo_style(self, combo: QComboBox, status: str) -> None:
        fg, bg, border = status_palette(status)
        combo.setStyleSheet(
            f"QComboBox {{ color: {fg}; background-color: {bg}; border: 1px solid {border};"
            " border-radius: 6px; padding: 4px 8px; font-weight: 600; }}"
        )

    def _on_status_changed(self, item: ChecklistItem, combo: QComboBox, value: str) -> None:
        item.result = value
        item.checked = value != "未核查"
        self._apply_combo_style(combo, value)
        self._refresh_stats()
        self.checklist_changed.emit()

    def _on_note_changed(self, item: ChecklistItem, value: str) -> None:
        item.note = value
        self.checklist_changed.emit()

    def _refresh_stats(self) -> None:
        total = len(self._items)
        checked = sum(1 for it in self._items if it.result != "未核查")
        passed = sum(1 for it in self._items if it.result == "通过")
        risks = sum(1 for it in self._items if it.result == "存在风险")
        redline_risks = sum(1 for it in self._items if it.redline and it.result == "存在风险")

        pct = int((checked / total) * 100) if total else 0
        self.progress_lbl.setText(f"核查进度：{checked} / {total} 项 ({pct}%)")
        self.progress_bar.setValue(pct)
        self.pass_badge.setText(f"通过 {passed}")
        self.risk_badge.setText(f"存在风险 {risks}")
        self.redline_badge.setText(f"红线风险 {redline_risks}")
        self.redline_badge.setVisible(redline_risks > 0)
