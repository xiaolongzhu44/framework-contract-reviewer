"""Centralized procurement legal review rules management view."""

from __future__ import annotations

import uuid
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src import storage
from src.models import ReviewRule, RiskLevel
from src.ui.theme import (
    BORDER_COLOR,
    RISK_HIGH_BG,
    RISK_HIGH_BORDER,
    RISK_HIGH_FG,
    TEXT_MUTED,
    badge_style,
    risk_palette,
)

RULE_TYPE_LABELS = {
    "pattern": "风险条款匹配",
    "missing": "必备条款缺失",
    "placeholder": "空白占位符",
    "numeric": "数值阈值核查",
    "consistency": "文本前后一致性",
}

DEFAULT_CATEGORIES = [
    "主体与适用范围",
    "框架性质与采购量",
    "价格与税费机制",
    "订单与交付验收",
    "结算与付款风险",
    "质量保证与售后",
    "违约与责任限制",
    "期限续签与退出",
    "知产保密与合规",
    "不可抗力与争议解决",
    "形式与文本完整性",
    "企业自定义红线",
]


class RuleEditDialog(QDialog):
    """Dialog to add a new custom rule or edit an existing rule."""

    def __init__(self, rule: Optional[ReviewRule] = None, categories: Optional[list[str]] = None, parent=None) -> None:
        super().__init__(parent)
        self._editing = rule is not None
        self.setWindowTitle("编辑审查规则" if self._editing else "新增自定义集采红线规则")
        self.setMinimumSize(640, 620)
        self._rule = rule
        self._categories = categories or DEFAULT_CATEGORIES
        self._build_ui()
        if rule is not None:
            self._populate(rule)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        form = QFormLayout(body)
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("自动生成，例如 CUSTOM-001")
        if self._editing:
            self.id_edit.setReadOnly(True)
        else:
            self.id_edit.setText(f"CUSTOM-{uuid.uuid4().hex[:6].upper()}")

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：禁止约定采购方承担单方滞纳金复利")

        self.category_combo = QComboBox()
        self.category_combo.setEditable(True)
        self.category_combo.addItems(self._categories)

        self.risk_combo = QComboBox()
        self.risk_combo.addItems([r.value for r in RiskLevel])

        self.type_combo = QComboBox()
        for code, label in RULE_TYPE_LABELS.items():
            self.type_combo.addItem(f"{label} ({code})", code)

        flag_row = QHBoxLayout()
        self.enabled_cb = QCheckBox("启用此规则")
        self.enabled_cb.setChecked(True)
        self.escalate_cb = QCheckBox("命中即触发「转专职法务复核」红线")
        flag_row.addWidget(self.enabled_cb)
        flag_row.addWidget(self.escalate_cb)
        flag_row.addStretch(1)

        self.patterns_edit = QPlainTextEdit()
        self.patterns_edit.setPlaceholderText("每行一条正则表达式或关键词（支持正则），命中任意一条即触发")
        self.patterns_edit.setFixedHeight(78)

        self.exclude_edit = QPlainTextEdit()
        self.exclude_edit.setPlaceholderText("可选：每行一条豁免正则（如买方有利表述“不承诺最低采购量”可避免误报）")
        self.exclude_edit.setFixedHeight(64)

        self.desc_edit = QPlainTextEdit()
        self.desc_edit.setPlaceholderText("清晰说明该条款对集采采购方的风险点...")
        self.desc_edit.setFixedHeight(68)

        self.legal_edit = QPlainTextEdit()
        self.legal_edit.setPlaceholderText("例如：《民法典》第五百八十五条 / 公司集采内控红线...")
        self.legal_edit.setFixedHeight(58)

        self.suggestion_edit = QPlainTextEdit()
        self.suggestion_edit.setPlaceholderText("给采购经办人的实操修改或谈判建议...")
        self.suggestion_edit.setFixedHeight(68)

        self.sample_edit = QPlainTextEdit()
        self.sample_edit.setPlaceholderText("可直接复制替换进合同的买方友好参考条款...")
        self.sample_edit.setFixedHeight(78)

        form.addRow("规则编号：", self.id_edit)
        form.addRow("规则名称*：", self.name_edit)
        form.addRow("风险分类：", self.category_combo)
        form.addRow("风险等级：", self.risk_combo)
        form.addRow("匹配类型：", self.type_combo)
        form.addRow("规则开关：", flag_row)
        form.addRow("匹配表达式*：", self.patterns_edit)
        form.addRow("排除表达式：", self.exclude_edit)
        form.addRow("风险说明：", self.desc_edit)
        form.addRow("法理/实务依据：", self.legal_edit)
        form.addRow("修改建议：", self.suggestion_edit)
        form.addRow("参考替代条款：", self.sample_edit)

        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("保存规则")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_accept)
        btns.addWidget(cancel_btn)
        btns.addWidget(save_btn)
        root.addLayout(btns)

    def _populate(self, rule: ReviewRule) -> None:
        self.id_edit.setText(rule.id)
        self.name_edit.setText(rule.name)
        idx = self.category_combo.findText(rule.category)
        if idx >= 0:
            self.category_combo.setCurrentIndex(idx)
        else:
            self.category_combo.setCurrentText(rule.category)
        r_idx = self.risk_combo.findText(rule.risk_level.value)
        if r_idx >= 0:
            self.risk_combo.setCurrentIndex(r_idx)
        t_idx = self.type_combo.findData(rule.rule_type)
        if t_idx >= 0:
            self.type_combo.setCurrentIndex(t_idx)
        self.enabled_cb.setChecked(rule.enabled)
        self.escalate_cb.setChecked(rule.escalate_to_legal)
        self.patterns_edit.setPlainText("\n".join(rule.patterns))
        self.exclude_edit.setPlainText("\n".join(rule.exclude_patterns))
        self.desc_edit.setPlainText(rule.description)
        self.legal_edit.setPlainText(rule.legal_basis)
        self.suggestion_edit.setPlainText(rule.suggestion)
        self.sample_edit.setPlainText(rule.sample_clause)

    def _on_accept(self) -> None:
        name = self.name_edit.text().strip()
        patterns = [line.strip() for line in self.patterns_edit.toPlainText().splitlines() if line.strip()]
        if not name:
            QMessageBox.warning(self, "校验提示", "请填写规则名称。")
            return
        if not patterns:
            QMessageBox.warning(self, "校验提示", "请至少填写一条匹配表达式或关键词。")
            return
        self.accept()

    def build_rule(self) -> ReviewRule:
        patterns = [line.strip() for line in self.patterns_edit.toPlainText().splitlines() if line.strip()]
        excludes = [line.strip() for line in self.exclude_edit.toPlainText().splitlines() if line.strip()]
        return ReviewRule(
            id=self.id_edit.text().strip() or f"CUSTOM-{uuid.uuid4().hex[:6].upper()}",
            name=self.name_edit.text().strip(),
            category=self.category_combo.currentText().strip() or "企业自定义红线",
            risk_level=RiskLevel.from_value(self.risk_combo.currentText()),
            rule_type=str(self.type_combo.currentData() or "pattern"),
            patterns=patterns,
            exclude_patterns=excludes,
            description=self.desc_edit.toPlainText().strip(),
            legal_basis=self.legal_edit.toPlainText().strip(),
            suggestion=self.suggestion_edit.toPlainText().strip(),
            sample_clause=self.sample_edit.toPlainText().strip(),
            enabled=self.enabled_cb.isChecked(),
            escalate_to_legal=self.escalate_cb.isChecked(),
        )


class RulesView(QWidget):
    """Searchable, editable centralized procurement legal rules manager."""

    rules_changed = Signal(list)
    status_message = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._builtin_rules: list[ReviewRule] = []
        self._builtin_ids: set[str] = set()
        self._rules: list[ReviewRule] = []
        self._filtered: list[ReviewRule] = []
        self._custom_map: dict[str, ReviewRule] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        title = QLabel("集采规则库管理")
        title.setObjectName("PageTitle")
        subtitle = QLabel("管理内置集采框架协议风险规则，支持启停控制、新增企业专属红线规则并自动持久化保存。")
        subtitle.setObjectName("PageSubtitle")
        hdr.addWidget(title)
        hdr.addWidget(subtitle)
        root.addLayout(hdr)

        # Filter & action card
        bar_card = QFrame()
        bar_card.setObjectName("ToolbarCard")
        bar_vbox = QVBoxLayout(bar_card)
        bar_vbox.setContentsMargins(14, 10, 14, 10)
        bar_vbox.setSpacing(10)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索规则名称、编号、风险说明或匹配词...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filters)

        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(145)
        self.category_combo.addItem("全部分类")
        self.category_combo.currentIndexChanged.connect(self._apply_filters)

        self.risk_combo = QComboBox()
        self.risk_combo.addItems(["全部等级", RiskLevel.HIGH.value, RiskLevel.MEDIUM.value, RiskLevel.LOW.value, RiskLevel.INFO.value])
        self.risk_combo.currentIndexChanged.connect(self._apply_filters)

        self.type_combo = QComboBox()
        self.type_combo.addItem("全部类型", "")
        for code, label in RULE_TYPE_LABELS.items():
            self.type_combo.addItem(label, code)
        self.type_combo.currentIndexChanged.connect(self._apply_filters)

        row1.addWidget(self.search_edit, 1)
        row1.addWidget(self.category_combo)
        row1.addWidget(self.risk_combo)
        row1.addWidget(self.type_combo)
        bar_vbox.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.stats_lbl = QLabel("共 0 条规则")
        self.stats_lbl.setObjectName("MutedLabel")

        self.add_btn = QPushButton("＋ 新增自定义规则")
        self.add_btn.setObjectName("PrimaryButton")
        self.add_btn.clicked.connect(self._add_rule)

        self.edit_btn = QPushButton("编辑选中规则")
        self.edit_btn.clicked.connect(self._edit_selected)

        self.delete_btn = QPushButton("删除自定义规则")
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.clicked.connect(self._delete_selected)

        self.reset_btn = QPushButton("恢复默认规则库")
        self.reset_btn.clicked.connect(self._reset_defaults)

        row2.addWidget(self.stats_lbl)
        row2.addStretch(1)
        row2.addWidget(self.add_btn)
        row2.addWidget(self.edit_btn)
        row2.addWidget(self.delete_btn)
        row2.addWidget(self.reset_btn)
        bar_vbox.addLayout(row2)

        root.addWidget(bar_card)

        # Main splitter: table (left) + detail panel (right)
        splitter = QSplitter(Qt.Orientation.Horizontal)

        table_card = QFrame()
        table_card.setObjectName("Card")
        t_lay = QVBoxLayout(table_card)
        t_lay.setContentsMargins(10, 10, 10, 10)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["启用", "规则名称", "分类", "风险等级", "类型", "转法务", "来源"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.doubleClicked.connect(self._edit_selected)

        hdr_view = self.table.horizontalHeader()
        hdr_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        hdr_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr_view.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr_view.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr_view.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr_view.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hdr_view.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(0, 52)
        t_lay.addWidget(self.table)
        splitter.addWidget(table_card)

        # Detail card
        detail_card = QFrame()
        detail_card.setObjectName("DetailCard")
        d_outer = QVBoxLayout(detail_card)
        d_outer.setContentsMargins(14, 14, 14, 14)
        d_outer.setSpacing(8)

        d_title = QLabel("规则详情预览")
        d_title.setObjectName("SectionTitle")
        d_outer.addWidget(d_title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.detail_body = QWidget()
        self.detail_layout = QVBoxLayout(self.detail_body)
        self.detail_layout.setContentsMargins(2, 4, 6, 4)
        self.detail_layout.setSpacing(10)

        self.detail_name_lbl = QLabel("请在左侧选择一条规则查看详情")
        self.detail_name_lbl.setWordWrap(True)
        self.detail_name_lbl.setStyleSheet("font-size: 15px; font-weight: 700;")

        self.detail_badges_row = QHBoxLayout()
        self.detail_risk_badge = QLabel("")
        self.detail_esc_badge = QLabel("红线 · 触发转法务")
        self.detail_esc_badge.setStyleSheet(badge_style(RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER))
        self.detail_esc_badge.setVisible(False)
        self.detail_meta_lbl = QLabel("")
        self.detail_meta_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px;")
        self.detail_badges_row.addWidget(self.detail_risk_badge)
        self.detail_badges_row.addWidget(self.detail_esc_badge)
        self.detail_badges_row.addWidget(self.detail_meta_lbl)
        self.detail_badges_row.addStretch(1)

        self.detail_desc = self._make_detail_box("风险说明")
        self.detail_legal = self._make_detail_box("法理 / 实务依据")
        self.detail_sugg = self._make_detail_box("具体修改建议")
        self.detail_sample = self._make_detail_box("参考替代条款")
        self.detail_patterns = self._make_detail_box("匹配规则 / 排除表达式")

        self.detail_layout.addWidget(self.detail_name_lbl)
        self.detail_layout.addLayout(self.detail_badges_row)
        for box_container, _ in (
            self.detail_desc,
            self.detail_legal,
            self.detail_sugg,
            self.detail_sample,
            self.detail_patterns,
        ):
            self.detail_layout.addWidget(box_container)
        self.detail_layout.addStretch(1)

        scroll.setWidget(self.detail_body)
        d_outer.addWidget(scroll, 1)
        splitter.addWidget(detail_card)
        splitter.setSizes([800, 400])

        root.addWidget(splitter, 1)

    def _make_detail_box(self, title: str) -> tuple[QFrame, QLabel]:
        frame = QFrame()
        frame.setStyleSheet(
            f"QFrame {{ background-color: #F8FAFC; border: 1px solid {BORDER_COLOR}; border-radius: 6px; }}"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(4)
        hdr = QLabel(title)
        hdr.setStyleSheet("font-weight: 700; font-size: 12px; color: #334155; border: none;")
        val = QLabel("-")
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        val.setStyleSheet("font-size: 12.5px; color: #0F172A; border: none;")
        lay.addWidget(hdr)
        lay.addWidget(val)
        return frame, val

    def load_rules(self, builtin_rules: list[ReviewRule], custom_rules: list[ReviewRule]) -> None:
        self._builtin_rules = [ReviewRule.from_dict(r.to_dict()) for r in builtin_rules]
        self._builtin_ids = {r.id for r in self._builtin_rules}
        self._custom_map = {r.id: ReviewRule.from_dict(r.to_dict()) for r in custom_rules}
        self._rebuild_merged_rules()

    def _rebuild_merged_rules(self) -> None:
        merged: list[ReviewRule] = []
        seen: set[str] = set()
        for r in self._builtin_rules:
            if r.id in self._custom_map:
                merged.append(self._custom_map[r.id])
            else:
                merged.append(ReviewRule.from_dict(r.to_dict()))
            seen.add(r.id)
        for cid, cr in self._custom_map.items():
            if cid not in seen:
                merged.append(cr)
        self._rules = merged

        current_cat = self.category_combo.currentText()
        cats = ["全部分类"] + list(dict.fromkeys(r.category for r in self._rules if r.category))
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItems(cats)
        idx = self.category_combo.findText(current_cat)
        self.category_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.category_combo.blockSignals(False)

        self._apply_filters()

    def get_active_rules(self) -> list[ReviewRule]:
        return list(self._rules)

    def _persist_and_notify(self) -> None:
        storage.save_custom_rules(list(self._custom_map.values()))
        self._rebuild_merged_rules()
        self.rules_changed.emit(self.get_active_rules())

    def _apply_filters(self) -> None:
        kw = self.search_edit.text().strip().lower()
        cat = self.category_combo.currentText()
        risk = self.risk_combo.currentText()
        rtype = str(self.type_combo.currentData() or "")

        filtered: list[ReviewRule] = []
        for r in self._rules:
            if cat and cat != "全部分类" and r.category != cat:
                continue
            if risk and risk != "全部等级" and r.risk_level.value != risk:
                continue
            if rtype and r.rule_type != rtype:
                continue
            if kw:
                haystack = " ".join([r.id, r.name, r.category, r.description, " ".join(r.patterns)]).lower()
                if kw not in haystack:
                    continue
            filtered.append(r)

        self._filtered = filtered
        enabled_total = sum(1 for r in self._rules if r.enabled)
        custom_cnt = sum(1 for cid in self._custom_map if cid not in self._builtin_ids)
        self.stats_lbl.setText(
            f"显示 {len(filtered)} / 共 {len(self._rules)} 条规则（已启用 {enabled_total} 条，自定义 {custom_cnt} 条）"
        )

        self.table.setRowCount(len(filtered))
        for row, rule in enumerate(filtered):
            self.table.setRowHeight(row, 38)

            # Col 0: Enable toggle
            cb_wrap = QWidget()
            cb_lay = QHBoxLayout(cb_wrap)
            cb_lay.setContentsMargins(0, 0, 0, 0)
            cb_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb = QCheckBox()
            cb.setChecked(rule.enabled)
            cb.toggled.connect(lambda checked, r=rule: self._toggle_rule_enabled(r, checked))
            cb_lay.addWidget(cb)
            self.table.setCellWidget(row, 0, cb_wrap)

            name_item = QTableWidgetItem(rule.name)
            name_item.setToolTip(f"{rule.id}: {rule.description}")
            cat_item = QTableWidgetItem(rule.category)

            fg, bg, _ = risk_palette(rule.risk_level)
            risk_item = QTableWidgetItem(rule.risk_level.value)
            risk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            risk_item.setForeground(QBrush(QColor(fg)))
            risk_item.setBackground(QBrush(QColor(bg)))

            type_item = QTableWidgetItem(RULE_TYPE_LABELS.get(rule.rule_type, rule.rule_type))
            type_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            esc_item = QTableWidgetItem("红线" if rule.escalate_to_legal else "-")
            esc_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if rule.escalate_to_legal:
                esc_item.setForeground(QBrush(QColor(RISK_HIGH_FG)))

            if rule.id not in self._builtin_ids:
                src_text = "自定义"
            elif rule.id in self._custom_map:
                src_text = "内置(已改)"
            else:
                src_text = "内置"
            src_item = QTableWidgetItem(src_text)
            src_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            self.table.setItem(row, 1, name_item)
            self.table.setItem(row, 2, cat_item)
            self.table.setItem(row, 3, risk_item)
            self.table.setItem(row, 4, type_item)
            self.table.setItem(row, 5, esc_item)
            self.table.setItem(row, 6, src_item)

        if filtered:
            self.table.selectRow(0)
            self._show_rule_detail(filtered[0])

    def _toggle_rule_enabled(self, rule: ReviewRule, enabled: bool) -> None:
        updated = ReviewRule.from_dict(rule.to_dict())
        updated.enabled = enabled
        self._custom_map[updated.id] = updated
        storage.save_custom_rules(list(self._custom_map.values()))
        # Update in-place without resetting table selection
        for idx, r in enumerate(self._rules):
            if r.id == updated.id:
                self._rules[idx] = updated
                break
        enabled_total = sum(1 for r in self._rules if r.enabled)
        custom_cnt = sum(1 for cid in self._custom_map if cid not in self._builtin_ids)
        self.stats_lbl.setText(
            f"显示 {len(self._filtered)} / 共 {len(self._rules)} 条规则（已启用 {enabled_total} 条，自定义 {custom_cnt} 条）"
        )
        self.rules_changed.emit(self.get_active_rules())
        self.status_message.emit(f"规则「{updated.name}」已{'启用' if enabled else '停用'}。")

    def _selected_rule(self) -> Optional[ReviewRule]:
        row = self.table.currentRow()
        if 0 <= row < len(self._filtered):
            return self._filtered[row]
        return None

    def _on_selection_changed(self) -> None:
        rule = self._selected_rule()
        if rule is not None:
            self._show_rule_detail(rule)

    def _show_rule_detail(self, rule: ReviewRule) -> None:
        self.detail_name_lbl.setText(f"[{rule.id}] {rule.name}")
        fg, bg, border = risk_palette(rule.risk_level)
        self.detail_risk_badge.setText(rule.risk_level.value)
        self.detail_risk_badge.setStyleSheet(badge_style(fg, bg, border))
        self.detail_esc_badge.setVisible(rule.escalate_to_legal)
        self.detail_meta_lbl.setText(
            f"{rule.category} · {RULE_TYPE_LABELS.get(rule.rule_type, rule.rule_type)}"
        )

        self.detail_desc[1].setText(rule.description or "无")
        self.detail_legal[1].setText(rule.legal_basis or "无")
        self.detail_sugg[1].setText(rule.suggestion or "无")
        self.detail_sample[1].setText(rule.sample_clause or "无")

        pat_text = "匹配表达式：\n" + ("\n".join(f"• {p}" for p in rule.patterns) or "无")
        if rule.exclude_patterns:
            pat_text += "\n\n豁免/排除表达式：\n" + "\n".join(f"• {p}" for p in rule.exclude_patterns)
        self.detail_patterns[1].setText(pat_text)

    def _add_rule(self) -> None:
        cats = list(dict.fromkeys([r.category for r in self._rules] + DEFAULT_CATEGORIES))
        dlg = RuleEditDialog(rule=None, categories=cats, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_rule = dlg.build_rule()
            self._custom_map[new_rule.id] = new_rule
            self._persist_and_notify()
            self.status_message.emit(f"已新增自定义规则：{new_rule.name}")

    def _edit_selected(self) -> None:
        rule = self._selected_rule()
        if rule is None:
            QMessageBox.information(self, "提示", "请先选择一条规则。")
            return
        cats = list(dict.fromkeys([r.category for r in self._rules] + DEFAULT_CATEGORIES))
        dlg = RuleEditDialog(rule=rule, categories=cats, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = dlg.build_rule()
            self._custom_map[updated.id] = updated
            self._persist_and_notify()
            self.status_message.emit(f"已更新规则：{updated.name}")

    def _delete_selected(self) -> None:
        rule = self._selected_rule()
        if rule is None:
            QMessageBox.information(self, "提示", "请先选择一条自定义规则。")
            return
        if rule.id in self._builtin_ids:
            if rule.id in self._custom_map:
                reply = QMessageBox.question(
                    self,
                    "还原内置规则",
                    f"「{rule.name}」属于内置规则，不能删除，是否将其还原为出厂默认设置？",
                )
                if reply == QMessageBox.StandardButton.Yes:
                    self._custom_map.pop(rule.id, None)
                    self._persist_and_notify()
                    self.status_message.emit(f"已将内置规则「{rule.name}」还原为默认设置。")
            else:
                QMessageBox.information(self, "提示", "内置默认规则不可删除，您可以通过取消勾选「启用」来停用它。")
            return

        reply = QMessageBox.question(
            self,
            "删除自定义规则",
            f"确定删除自定义规则「{rule.name}」吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._custom_map.pop(rule.id, None)
            self._persist_and_notify()
            self.status_message.emit(f"已删除自定义规则：{rule.name}")

    def _reset_defaults(self) -> None:
        reply = QMessageBox.question(
            self,
            "恢复默认规则库",
            "确定清除所有自定义规则及启停修改，恢复为系统内置默认集采规则库吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._custom_map.clear()
            self._persist_and_notify()
            self.status_message.emit("已恢复为系统内置默认集采规则库。")
