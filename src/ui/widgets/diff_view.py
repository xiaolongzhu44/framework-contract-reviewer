"""Template vs. vendor redline contract comparison view."""

from __future__ import annotations

import html
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.models import DiffChange, RiskLevel
from src.ui.theme import (
    RISK_HIGH_BG,
    RISK_HIGH_BORDER,
    RISK_HIGH_FG,
    RISK_MEDIUM_BG,
    RISK_MEDIUM_BORDER,
    RISK_MEDIUM_FG,
    SUCCESS_BG,
    SUCCESS_BORDER,
    SUCCESS_FG,
    TEXT_MUTED,
    badge_style,
    risk_palette,
)

CHANGE_TYPE_LABELS = {
    "equal": "无变化",
    "modified": "条款修改",
    "added": "供应商新增",
    "deleted": "供应商删除",
}


def _fallback_inline_diff_html(old_text: str, new_text: str) -> str:
    if not old_text and new_text:
        return f"<span style='background:#DCFCE7;color:#166534;padding:1px 3px;'>{html.escape(new_text)}</span>"
    if old_text and not new_text:
        return f"<span style='background:#FEE2E2;color:#991B1B;text-decoration:line-through;padding:1px 3px;'>{html.escape(old_text)}</span>"
    return (
        f"<div style='margin-bottom:6px;'><b style='color:#991B1B;'>原模板：</b>"
        f"<span style='background:#FEE2E2;color:#991B1B;text-decoration:line-through;'>{html.escape(old_text)}</span></div>"
        f"<div><b style='color:#166534;'>修改稿：</b>"
        f"<span style='background:#DCFCE7;color:#166534;'>{html.escape(new_text)}</span></div>"
    )


class DiffView(QWidget):
    """Side-by-side and inline-highlighted contract diff workspace."""

    compare_requested = Signal(str, str)  # (template_path, vendor_path)
    load_sample_pair_requested = Signal()
    import_high_risk_requested = Signal(list)  # list[DiffChange]
    status_message = Signal(str)

    def __init__(
        self,
        inline_diff_renderer: Optional[Callable[[str, str], str]] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._inline_renderer = inline_diff_renderer or _fallback_inline_diff_html
        self._changes: list[DiffChange] = []
        self._filtered: list[DiffChange] = []
        self._build_ui()

    def set_inline_renderer(self, renderer: Callable[[str, str], str]) -> None:
        self._inline_renderer = renderer

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        title = QLabel("模板比对审查")
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "对比「我方标准集采框架模板」与「供应商回传修改稿」，自动标注供应商暗改/删改的高风险条款并一键导入审查报告。"
        )
        subtitle.setObjectName("PageSubtitle")
        hdr.addWidget(title)
        hdr.addWidget(subtitle)
        root.addLayout(hdr)

        # File pickers & actions card
        bar_card = QFrame()
        bar_card.setObjectName("ToolbarCard")
        bar_vbox = QVBoxLayout(bar_card)
        bar_vbox.setContentsMargins(14, 12, 14, 12)
        bar_vbox.setSpacing(10)

        row_tpl = QHBoxLayout()
        row_tpl.setSpacing(8)
        tpl_lbl = QLabel("我方标准模板：")
        tpl_lbl.setFixedWidth(100)
        self.template_edit = QLineEdit()
        self.template_edit.setPlaceholderText("请选择我方标准集采框架协议模板 (.docx / .pdf / .txt)")
        tpl_btn = QPushButton("选择模板...")
        tpl_btn.clicked.connect(lambda: self._pick_file(self.template_edit, "选择我方标准模板"))
        row_tpl.addWidget(tpl_lbl)
        row_tpl.addWidget(self.template_edit, 1)
        row_tpl.addWidget(tpl_btn)
        bar_vbox.addLayout(row_tpl)

        row_vnd = QHBoxLayout()
        row_vnd.setSpacing(8)
        vnd_lbl = QLabel("供应商修改稿：")
        vnd_lbl.setFixedWidth(100)
        self.vendor_edit = QLineEdit()
        self.vendor_edit.setPlaceholderText("请选择供应商回传修改版合同 (.docx / .pdf / .txt)")
        vnd_btn = QPushButton("选择修改稿...")
        vnd_btn.clicked.connect(lambda: self._pick_file(self.vendor_edit, "选择供应商回传修改稿"))
        row_vnd.addWidget(vnd_lbl)
        row_vnd.addWidget(self.vendor_edit, 1)
        row_vnd.addWidget(vnd_btn)
        bar_vbox.addLayout(row_vnd)

        row_act = QHBoxLayout()
        row_act.setSpacing(10)
        self.sample_pair_btn = QPushButton("载入示例模板与修改稿")
        self.sample_pair_btn.setObjectName("GhostButton")
        self.sample_pair_btn.clicked.connect(self.load_sample_pair_requested.emit)

        self.compare_btn = QPushButton("开始比对分析")
        self.compare_btn.setObjectName("PrimaryButton")
        self.compare_btn.clicked.connect(self._trigger_compare)

        self.import_btn = QPushButton("将高风险差异导入当前审查报告")
        self.import_btn.setObjectName("AccentButton")
        self.import_btn.setEnabled(False)
        self.import_btn.clicked.connect(self._import_high_risk)

        self.only_diff_cb = QCheckBox("仅看差异条款")
        self.only_diff_cb.setChecked(True)
        self.only_diff_cb.stateChanged.connect(self._apply_filters)

        self.only_high_cb = QCheckBox("仅看高风险改动")
        self.only_high_cb.stateChanged.connect(self._apply_filters)

        row_act.addWidget(self.sample_pair_btn)
        row_act.addWidget(self.compare_btn)
        row_act.addWidget(self.import_btn)
        row_act.addStretch(1)
        row_act.addWidget(self.only_diff_cb)
        row_act.addWidget(self.only_high_cb)
        bar_vbox.addLayout(row_act)

        root.addWidget(bar_card)

        # Stats strip
        stat_row = QHBoxLayout()
        stat_row.setSpacing(10)
        self.diff_total_badge = QLabel("差异条款 0")
        self.diff_total_badge.setStyleSheet(badge_style("#334155", "#F1F5F9", "#CBD5E1"))
        self.diff_high_badge = QLabel("高风险改动 0")
        self.diff_high_badge.setStyleSheet(badge_style(RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER))
        self.diff_med_badge = QLabel("中风险改动 0")
        self.diff_med_badge.setStyleSheet(badge_style(RISK_MEDIUM_FG, RISK_MEDIUM_BG, RISK_MEDIUM_BORDER))
        self.diff_mod_badge = QLabel("修改 0 · 新增 0 · 删除 0")
        self.diff_mod_badge.setStyleSheet(badge_style(SUCCESS_FG, SUCCESS_BG, SUCCESS_BORDER))
        stat_row.addWidget(self.diff_total_badge)
        stat_row.addWidget(self.diff_high_badge)
        stat_row.addWidget(self.diff_med_badge)
        stat_row.addWidget(self.diff_mod_badge)
        stat_row.addStretch(1)
        root.addLayout(stat_row)

        # Splitter: top table of changes, bottom inline + side-by-side detail viewer
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        table_card = QFrame()
        table_card.setObjectName("Card")
        t_lay = QVBoxLayout(table_card)
        t_lay.setContentsMargins(10, 10, 10, 10)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["变动类型", "风险等级", "我方标准模板原文", "供应商回传修改内容", "风险研判说明"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._on_row_selected)

        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(4, 230)

        t_lay.addWidget(self.table)
        splitter.addWidget(table_card)

        # Bottom rich inline diff & side-by-side card
        detail_card = QFrame()
        detail_card.setObjectName("DetailCard")
        d_lay = QVBoxLayout(detail_card)
        d_lay.setContentsMargins(14, 12, 14, 12)
        d_lay.setSpacing(8)

        d_hdr = QHBoxLayout()
        d_title = QLabel("逐字差异高亮比对（红色删除线 = 供应商删去内容，绿色底纹 = 供应商新增内容）")
        d_title.setObjectName("SectionTitle")
        self.detail_risk_lbl = QLabel("")
        d_hdr.addWidget(d_title)
        d_hdr.addStretch(1)
        d_hdr.addWidget(self.detail_risk_lbl)
        d_lay.addLayout(d_hdr)

        self.diff_browser = QTextBrowser()
        self.diff_browser.setOpenExternalLinks(False)
        self.diff_browser.setHtml(
            f"<p style='color:{TEXT_MUTED};padding:12px;'>请先载入模板与供应商修改稿并点击「开始比对分析」，点击上方任意差异行查看逐字修订详情。</p>"
        )
        d_lay.addWidget(self.diff_browser, 1)

        splitter.addWidget(detail_card)
        splitter.setSizes([310, 300])
        root.addWidget(splitter, 1)

    def _pick_file(self, target_edit: QLineEdit, title: str) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            title,
            "",
            "合同文档 (*.docx *.pdf *.txt *.md);;所有文件 (*.*)",
        )
        if path:
            target_edit.setText(path)

    def set_file_paths(self, template_path: str, vendor_path: str) -> None:
        self.template_edit.setText(template_path)
        self.vendor_edit.setText(vendor_path)

    def set_busy(self, busy: bool) -> None:
        self.compare_btn.setEnabled(not busy)
        self.sample_pair_btn.setEnabled(not busy)

    def _trigger_compare(self) -> None:
        tpl = self.template_edit.text().strip()
        vnd = self.vendor_edit.text().strip()
        if not tpl or not vnd:
            QMessageBox.warning(self, "请选择文件", "请同时选择「我方标准模板」和「供应商修改稿」，或点击「载入示例模板与修改稿」。")
            return
        self.compare_requested.emit(tpl, vnd)

    def set_diff_changes(self, changes: list[DiffChange]) -> None:
        self._changes = changes
        diffs = [c for c in changes if c.change_type != "equal"]
        high_cnt = sum(1 for c in diffs if c.risk_level == RiskLevel.HIGH)
        med_cnt = sum(1 for c in diffs if c.risk_level == RiskLevel.MEDIUM)
        mod_cnt = sum(1 for c in diffs if c.change_type == "modified")
        add_cnt = sum(1 for c in diffs if c.change_type == "added")
        del_cnt = sum(1 for c in diffs if c.change_type == "deleted")

        self.diff_total_badge.setText(f"差异条款 {len(diffs)}")
        self.diff_high_badge.setText(f"高风险改动 {high_cnt}")
        self.diff_med_badge.setText(f"中风险改动 {med_cnt}")
        self.diff_mod_badge.setText(f"修改 {mod_cnt} · 新增 {add_cnt} · 删除 {del_cnt}")
        self.import_btn.setEnabled(any(c.risk_level in (RiskLevel.HIGH, RiskLevel.MEDIUM) for c in diffs))

        self._apply_filters()

    def _apply_filters(self) -> None:
        only_diff = self.only_diff_cb.isChecked()
        only_high = self.only_high_cb.isChecked()

        filtered: list[DiffChange] = []
        for ch in self._changes:
            if only_diff and ch.change_type == "equal":
                continue
            if only_high and ch.risk_level != RiskLevel.HIGH:
                continue
            filtered.append(ch)

        self._filtered = filtered
        self.table.setRowCount(len(filtered))

        for row, ch in enumerate(filtered):
            self.table.setRowHeight(row, 54)
            ct_label = CHANGE_TYPE_LABELS.get(ch.change_type, ch.change_type)
            ct_item = QTableWidgetItem(ct_label)
            ct_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if ch.change_type == "deleted":
                ct_item.setForeground(QBrush(QColor(RISK_HIGH_FG)))
            elif ch.change_type == "added":
                ct_item.setForeground(QBrush(QColor(SUCCESS_FG)))
            elif ch.change_type == "modified":
                ct_item.setForeground(QBrush(QColor("#2563EB")))

            if ch.risk_level is not None:
                fg, bg, _ = risk_palette(ch.risk_level)
                rk_item = QTableWidgetItem(ch.risk_level.value)
                rk_item.setForeground(QBrush(QColor(fg)))
                rk_item.setBackground(QBrush(QColor(bg)))
            else:
                rk_item = QTableWidgetItem("常规")
                rk_item.setForeground(QBrush(QColor(TEXT_MUTED)))
            rk_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            tpl_preview = ch.template_text.replace("\n", " ")[:120]
            vnd_preview = ch.vendor_text.replace("\n", " ")[:120]
            tpl_item = QTableWidgetItem(tpl_preview or "（原模板无此段）")
            vnd_item = QTableWidgetItem(vnd_preview or "（供应商已删除此段）")
            reason_item = QTableWidgetItem(ch.risk_reason or "-")
            reason_item.setToolTip(ch.risk_reason)

            self.table.setItem(row, 0, ct_item)
            self.table.setItem(row, 1, rk_item)
            self.table.setItem(row, 2, tpl_item)
            self.table.setItem(row, 3, vnd_item)
            self.table.setItem(row, 4, reason_item)

        if filtered:
            self.table.selectRow(0)
            self._show_change_detail(filtered[0])
        else:
            self.detail_risk_lbl.setText("")
            self.diff_browser.setHtml(
                f"<p style='color:{TEXT_MUTED};padding:12px;'>当前筛选条件下无匹配条款。</p>"
            )

    def _on_row_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._filtered):
            self._show_change_detail(self._filtered[row])

    def _show_change_detail(self, ch: DiffChange) -> None:
        if ch.risk_level is not None:
            fg, bg, border = risk_palette(ch.risk_level)
            self.detail_risk_lbl.setText(f"{ch.risk_level.value} · {CHANGE_TYPE_LABELS.get(ch.change_type, ch.change_type)}")
            self.detail_risk_lbl.setStyleSheet(badge_style(fg, bg, border))
        else:
            self.detail_risk_lbl.setText(CHANGE_TYPE_LABELS.get(ch.change_type, ch.change_type))
            self.detail_risk_lbl.setStyleSheet(badge_style("#475569", "#F1F5F9", "#CBD5E1"))

        inline_html = self._inline_renderer(ch.template_text, ch.vendor_text)
        loc_info = []
        if ch.template_index >= 0:
            loc_info.append(f"标准模板第 {ch.template_index + 1} 段")
        if ch.vendor_index >= 0:
            loc_info.append(f"供应商稿第 {ch.vendor_index + 1} 段")
        loc_text = " ⇄ ".join(loc_info) or "条款比对"

        reason_html = ""
        if ch.risk_reason:
            fg, bg, border = risk_palette(ch.risk_level)
            reason_html = (
                f"<div style='margin-bottom:10px;padding:8px 10px;background:{bg};"
                f"border:1px solid {border};border-radius:6px;color:{fg};font-weight:600;'>"
                f"风险研判：{html.escape(ch.risk_reason)}</div>"
            )

        side_by_side = (
            "<table width='100%' cellspacing='8' cellpadding='8' style='margin-top:10px;border-collapse:separate;'>"
            "<tr>"
            "<td width='50%' valign='top' style='background:#F8FAFC;border:1px solid #E2E8F0;border-radius:6px;'>"
            "<div style='font-size:12px;font-weight:700;color:#475569;margin-bottom:4px;'>我方标准模板原文</div>"
            f"<div style='font-size:13px;line-height:1.6;color:#0F172A;'>{html.escape(ch.template_text) or '<i>（原模板无此段）</i>'}</div>"
            "</td>"
            "<td width='50%' valign='top' style='background:#F8FAFC;border:1px solid #E2E8F0;border-radius:6px;'>"
            "<div style='font-size:12px;font-weight:700;color:#475569;margin-bottom:4px;'>供应商回传修改内容</div>"
            f"<div style='font-size:13px;line-height:1.6;color:#0F172A;'>{html.escape(ch.vendor_text) or '<i>（供应商删除了此段）</i>'}</div>"
            "</td>"
            "</tr></table>"
        )

        full_html = (
            "<div style='font-family:Microsoft YaHei UI,sans-serif;padding:4px;'>"
            f"<div style='font-size:12px;color:#64748B;margin-bottom:8px;'>定位：{html.escape(loc_text)}</div>"
            f"{reason_html}"
            "<div style='padding:10px 12px;background:#FFFFFF;border:1px solid #CBD5E1;border-radius:6px;"
            f"font-size:13.5px;line-height:1.75;'>{inline_html}</div>"
            f"{side_by_side}"
            "</div>"
        )
        self.diff_browser.setHtml(full_html)

    def _import_high_risk(self) -> None:
        risky = [
            c
            for c in self._changes
            if c.change_type != "equal" and c.risk_level in (RiskLevel.HIGH, RiskLevel.MEDIUM)
        ]
        if not risky:
            QMessageBox.information(self, "提示", "当前比对结果中没有高/中风险差异条款可导入。")
            return
        self.import_high_risk_requested.emit(risky)
