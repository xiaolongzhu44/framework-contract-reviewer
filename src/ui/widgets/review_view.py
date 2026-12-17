"""Primary contract intelligent legal review workspace view."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.models import ContractDocument, ContractParagraph, ReviewFinding, ReviewReport, RiskLevel
from src.ui.theme import (
    BORDER_COLOR,
    FONT_FAMILY,
    PRIMARY_BLUE,
    PRIMARY_BLUE_LIGHT,
    RISK_HIGH_BG,
    RISK_HIGH_BORDER,
    RISK_HIGH_FG,
    RISK_LOW_FG,
    RISK_MEDIUM_FG,
    SUCCESS_FG,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    badge_style,
    risk_palette,
    status_palette,
)

FINDING_STATUSES = ["待处理", "已采纳", "已忽略", "转法务"]

ROLE_PARA_INDEX = Qt.ItemDataRole.UserRole + 1
ROLE_PARA_SECTION = Qt.ItemDataRole.UserRole + 2
ROLE_PARA_IS_HEADING = Qt.ItemDataRole.UserRole + 3
ROLE_PARA_RISK = Qt.ItemDataRole.UserRole + 4
ROLE_PARA_FINDING_COUNT = Qt.ItemDataRole.UserRole + 5
ROLE_PARA_PAGE = Qt.ItemDataRole.UserRole + 6


class ParagraphItemDelegate(QStyledItemDelegate):
    """Custom delegate rendering numbered contract paragraphs with severity accents and clean wrapping."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = option.rect.adjusted(4, 3, -4, -3)
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        para_idx = int(index.data(ROLE_PARA_INDEX) or 0)
        is_heading = bool(index.data(ROLE_PARA_IS_HEADING))
        risk_val = index.data(ROLE_PARA_RISK)
        finding_cnt = int(index.data(ROLE_PARA_FINDING_COUNT) or 0)
        page_num = int(index.data(ROLE_PARA_PAGE) or 0)

        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)

        if risk_val:
            fg_hex, bg_hex, border_hex = risk_palette(risk_val)
            bg_color = QColor(bg_hex)
            border_color = QColor(PRIMARY_BLUE if is_selected else border_hex)
            accent_color = QColor(fg_hex)
        else:
            bg_color = QColor(PRIMARY_BLUE_LIGHT if is_selected else "#FFFFFF")
            border_color = QColor(PRIMARY_BLUE if is_selected else "#F1F5F9")
            accent_color = QColor(PRIMARY_BLUE if is_selected else "#CBD5E1")

        # Card background
        painter.setBrush(QBrush(bg_color))
        painter.setPen(QPen(border_color, 1.5 if is_selected else 1.0))
        painter.drawRoundedRect(rect, 6, 6)

        # Left severity accent bar
        if risk_val or is_selected:
            bar_rect = QRect(rect.left(), rect.top() + 2, 4, rect.height() - 4)
            painter.setBrush(QBrush(accent_color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(bar_rect, 2, 2)

        # Header meta line: [#001] + optional page + optional risk tag
        meta_font = QFont(FONT_FAMILY, 8)
        meta_font.setBold(True)
        painter.setFont(meta_font)
        meta_rect = QRect(rect.left() + 12, rect.top() + 6, rect.width() - 24, 16)

        prefix = f"第 {para_idx + 1} 段"
        if page_num > 0:
            prefix += f" · 第{page_num}页"
        painter.setPen(QColor(TEXT_MUTED))
        painter.drawText(meta_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, prefix)

        if risk_val and finding_cnt > 0:
            fg_hex, _, _ = risk_palette(risk_val)
            painter.setPen(QColor(fg_hex))
            tag_text = f"● {risk_val}（{finding_cnt}项）"
            painter.drawText(meta_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, tag_text)

        # Body text
        body_font = QFont(FONT_FAMILY, 10 if is_heading else 9)
        body_font.setBold(is_heading)
        painter.setFont(body_font)
        painter.setPen(QColor(TEXT_PRIMARY))
        body_rect = QRect(rect.left() + 12, rect.top() + 24, rect.width() - 24, rect.height() - 30)
        painter.drawText(
            body_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            text,
        )

        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        is_heading = bool(index.data(ROLE_PARA_IS_HEADING))
        width = max(260, option.rect.width() - 34)
        body_font = QFont(FONT_FAMILY, 10 if is_heading else 9)
        body_font.setBold(is_heading)
        fm = QFontMetrics(body_font)
        bounds = fm.boundingRect(
            QRect(0, 0, width, 10000),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            text or " ",
        )
        return QSize(option.rect.width(), max(54, bounds.height() + 38))


class ReviewView(QWidget):
    """Primary contract review workspace with document viewer, KPIs, and findings panel."""

    open_file_requested = Signal()
    load_sample_requested = Signal()
    scan_requested = Signal()
    ai_review_requested = Signal()
    export_requested = Signal(str)  # "annotated_docx" | "report_docx" | "excel"
    save_report_requested = Signal()
    finding_updated = Signal()
    metadata_changed = Signal(str, str, str)  # supplier, reviewer, category
    status_message = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._doc: Optional[ContractDocument] = None
        self._report: Optional[ReviewReport] = None
        self._filtered_findings: list[ReviewFinding] = []
        self._current_finding: Optional[ReviewFinding] = None
        self._para_risk_map: dict[int, tuple[RiskLevel, int]] = {}
        self._para_row_map: dict[int, int] = {}
        self._updating_detail = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(10)

        # 1. Top Toolbar Card
        toolbar_card = QFrame()
        toolbar_card.setObjectName("ToolbarCard")
        tb_vbox = QVBoxLayout(toolbar_card)
        tb_vbox.setContentsMargins(14, 10, 14, 10)
        tb_vbox.setSpacing(8)

        # Row 1: Action buttons
        action_row = QHBoxLayout()
        action_row.setSpacing(8)

        self.open_btn = QPushButton("打开合同 (.docx/.pdf/.txt)")
        self.open_btn.clicked.connect(self.open_file_requested.emit)

        self.sample_btn = QPushButton("载入示例风险合同")
        self.sample_btn.setObjectName("GhostButton")
        self.sample_btn.setToolTip("一键载入内置《供应商回传修改版_含典型风险.docx》体验完整审查流程")
        self.sample_btn.clicked.connect(self.load_sample_requested.emit)

        self.scan_btn = QPushButton("一键扫描审查")
        self.scan_btn.setObjectName("PrimaryButton")
        self.scan_btn.clicked.connect(self.scan_requested.emit)

        self.ai_btn = QPushButton("AI 深度复核")
        self.ai_btn.setObjectName("AccentButton")
        self.ai_btn.setToolTip("可选：调用设置中配置的兼容 OpenAI 大模型进行条款深度法审")
        self.ai_btn.clicked.connect(self.ai_review_requested.emit)

        self.export_btn = QPushButton("导出审查成果 ▾")
        export_menu = QMenu(self.export_btn)
        act_ann = export_menu.addAction("导出批注版合同 (.docx)")
        act_ann.triggered.connect(lambda: self.export_requested.emit("annotated_docx"))
        act_rpt = export_menu.addAction("导出正式法审意见书 (.docx)")
        act_rpt.triggered.connect(lambda: self.export_requested.emit("report_docx"))
        act_xls = export_menu.addAction("导出 Excel 审查底稿 (.xlsx)")
        act_xls.triggered.connect(lambda: self.export_requested.emit("excel"))
        self.export_btn.setMenu(export_menu)

        self.save_btn = QPushButton("保存审查记录")
        self.save_btn.clicked.connect(self.save_report_requested.emit)

        action_row.addWidget(self.open_btn)
        action_row.addWidget(self.sample_btn)
        action_row.addSpacing(6)
        action_row.addWidget(self.scan_btn)
        action_row.addWidget(self.ai_btn)
        action_row.addStretch(1)
        action_row.addWidget(self.export_btn)
        action_row.addWidget(self.save_btn)
        tb_vbox.addLayout(action_row)

        # Row 2: Document info & metadata inputs
        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)

        self.file_badge = QLabel("未载入合同文件")
        self.file_badge.setStyleSheet(
            "background-color: #F1F5F9; color: #334155; border: 1px solid #CBD5E1;"
            "border-radius: 6px; padding: 4px 10px; font-weight: 600; font-size: 12px;"
        )
        self.file_badge.setMaximumWidth(360)

        self.supplier_edit = QLineEdit()
        self.supplier_edit.setPlaceholderText("输入供应商名称（用于意见书）")
        self.supplier_edit.setMinimumWidth(180)
        self.supplier_edit.textChanged.connect(self._emit_metadata)

        self.reviewer_edit = QLineEdit()
        self.reviewer_edit.setPlaceholderText("兼职法审人姓名")
        self.reviewer_edit.setMaximumWidth(150)
        self.reviewer_edit.textChanged.connect(self._emit_metadata)

        self.category_combo = QComboBox()
        self.category_combo.setEditable(True)
        self.category_combo.addItems(["集采框架协议", "年度采购框架协议", "物资集中采购协议", "服务框架协议"])
        self.category_combo.setMaximumWidth(150)
        self.category_combo.currentTextChanged.connect(self._emit_metadata)

        meta_row.addWidget(self.file_badge)
        meta_row.addWidget(QLabel("供应商："))
        meta_row.addWidget(self.supplier_edit, 1)
        meta_row.addWidget(QLabel("法审人："))
        meta_row.addWidget(self.reviewer_edit)
        meta_row.addWidget(QLabel("类型："))
        meta_row.addWidget(self.category_combo)
        tb_vbox.addLayout(meta_row)

        root.addWidget(toolbar_card)

        # 2. KPI Summary Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_total_val = self._add_kpi_card(kpi_row, "风险问题总数", "0", TEXT_PRIMARY)
        self.kpi_high_val = self._add_kpi_card(kpi_row, "高风险（红线）", "0", RISK_HIGH_FG)
        self.kpi_med_val = self._add_kpi_card(kpi_row, "中风险", "0", RISK_MEDIUM_FG)
        self.kpi_low_val = self._add_kpi_card(kpi_row, "低风险 / 提示", "0", RISK_LOW_FG)

        # Conclusion Card (wider)
        concl_card = QFrame()
        concl_card.setObjectName("KpiCard")
        concl_lay = QVBoxLayout(concl_card)
        concl_lay.setContentsMargins(14, 10, 14, 10)
        concl_lay.setSpacing(4)
        c_title = QLabel("总体审查结论")
        c_title.setObjectName("KpiTitle")
        self.kpi_concl_lbl = QLabel("等待载入并扫描合同")
        self.kpi_concl_lbl.setWordWrap(True)
        self.kpi_concl_lbl.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {TEXT_MUTED};")
        concl_lay.addWidget(c_title)
        concl_lay.addWidget(self.kpi_concl_lbl)
        kpi_row.addWidget(concl_card, 2)
        root.addLayout(kpi_row)

        # 3. Escalation Alert Banner (hidden until scan/load)
        self.banner_frame = QFrame()
        self.banner_frame.setObjectName("EscalationBanner")
        banner_lay = QHBoxLayout(self.banner_frame)
        banner_lay.setContentsMargins(14, 9, 14, 9)
        banner_lay.setSpacing(10)

        self.banner_title = QLabel("")
        self.banner_title.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {RISK_HIGH_FG};")
        self.banner_detail = QLabel("")
        self.banner_detail.setWordWrap(True)
        self.banner_detail.setStyleSheet("font-size: 12px; color: #7F1D1D;")
        banner_lay.addWidget(self.banner_title)
        banner_lay.addWidget(self.banner_detail, 1)
        self.banner_frame.setVisible(False)
        root.addWidget(self.banner_frame)

        # 4. Main Horizontal Splitter: Left = Contract Viewer, Right = Findings & Detail
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        main_splitter.setChildrenCollapsible(False)

        # --- Left Pane: Contract Viewer ---
        doc_card = QFrame()
        doc_card.setObjectName("Card")
        doc_lay = QVBoxLayout(doc_card)
        doc_lay.setContentsMargins(12, 12, 12, 12)
        doc_lay.setSpacing(8)

        doc_hdr = QHBoxLayout()
        doc_title = QLabel("合同正文阅览器")
        doc_title.setObjectName("SectionTitle")
        self.doc_stats_lbl = QLabel("0 段")
        self.doc_stats_lbl.setObjectName("MutedLabel")
        doc_hdr.addWidget(doc_title)
        doc_hdr.addWidget(self.doc_stats_lbl)
        doc_hdr.addStretch(1)
        self.only_risk_para_cb = QCheckBox("仅看含风险段落")
        self.only_risk_para_cb.stateChanged.connect(self._render_paragraphs)
        doc_hdr.addWidget(self.only_risk_para_cb)
        doc_lay.addLayout(doc_hdr)

        self.doc_search_edit = QLineEdit()
        self.doc_search_edit.setPlaceholderText("在合同正文中搜索关键词或条款编号...")
        self.doc_search_edit.setClearButtonEnabled(True)
        self.doc_search_edit.textChanged.connect(self._render_paragraphs)
        doc_lay.addWidget(self.doc_search_edit)

        self.para_list = QListWidget()
        self.para_list.setItemDelegate(ParagraphItemDelegate(self.para_list))
        self.para_list.setSpacing(2)
        self.para_list.setUniformItemSizes(False)
        self.para_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.para_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.para_list.itemClicked.connect(self._on_paragraph_clicked)
        doc_lay.addWidget(self.para_list, 1)

        main_splitter.addWidget(doc_card)

        # --- Right Pane: Vertical Splitter (Findings List + Detail Card) ---
        right_splitter = QSplitter(Qt.Orientation.Vertical)
        right_splitter.setChildrenCollapsible(False)

        # Top Right: Findings Panel
        findings_card = QFrame()
        findings_card.setObjectName("Card")
        f_lay = QVBoxLayout(findings_card)
        f_lay.setContentsMargins(12, 12, 12, 12)
        f_lay.setSpacing(8)

        f_hdr = QHBoxLayout()
        f_title = QLabel("法审风险问题清单")
        f_title.setObjectName("SectionTitle")
        self.findings_count_lbl = QLabel("0 项")
        self.findings_count_lbl.setObjectName("MutedLabel")
        f_hdr.addWidget(f_title)
        f_hdr.addWidget(self.findings_count_lbl)
        f_hdr.addStretch(1)
        f_lay.addLayout(f_hdr)

        # Filter bar
        f_filter = QHBoxLayout()
        f_filter.setSpacing(6)
        self.filter_risk_combo = QComboBox()
        self.filter_risk_combo.addItems(["全部等级", RiskLevel.HIGH.value, RiskLevel.MEDIUM.value, RiskLevel.LOW.value, RiskLevel.INFO.value])
        self.filter_risk_combo.currentIndexChanged.connect(self._apply_finding_filters)

        self.filter_cat_combo = QComboBox()
        self.filter_cat_combo.addItem("全部分类")
        self.filter_cat_combo.currentIndexChanged.connect(self._apply_finding_filters)

        self.filter_status_combo = QComboBox()
        self.filter_status_combo.addItems(["全部状态"] + FINDING_STATUSES)
        self.filter_status_combo.currentIndexChanged.connect(self._apply_finding_filters)

        self.filter_search_edit = QLineEdit()
        self.filter_search_edit.setPlaceholderText("筛选问题...")
        self.filter_search_edit.setClearButtonEnabled(True)
        self.filter_search_edit.textChanged.connect(self._apply_finding_filters)

        f_filter.addWidget(self.filter_risk_combo)
        f_filter.addWidget(self.filter_cat_combo)
        f_filter.addWidget(self.filter_status_combo)
        f_filter.addWidget(self.filter_search_edit, 1)
        f_lay.addLayout(f_filter)

        self.findings_table = QTableWidget(0, 5)
        self.findings_table.setHorizontalHeaderLabels(["等级", "风险点名称", "位置 / 章节", "红线", "状态"])
        self.findings_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.findings_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.findings_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.findings_table.verticalHeader().setVisible(False)
        self.findings_table.itemSelectionChanged.connect(self._on_finding_selected)

        fh = self.findings_table.horizontalHeader()
        fh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        fh.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        fh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        fh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.findings_table.setColumnWidth(2, 130)

        f_lay.addWidget(self.findings_table, 1)
        right_splitter.addWidget(findings_card)

        # Bottom Right: Finding Detail Card
        detail_card = QFrame()
        detail_card.setObjectName("DetailCard")
        d_outer = QVBoxLayout(detail_card)
        d_outer.setContentsMargins(14, 12, 14, 12)
        d_outer.setSpacing(8)

        d_top = QHBoxLayout()
        d_top.setSpacing(8)
        self.detail_title_lbl = QLabel("点击上方任意风险项查看法审依据、修改建议及参考条款")
        self.detail_title_lbl.setStyleSheet("font-size: 14px; font-weight: 700;")
        self.detail_title_lbl.setWordWrap(True)
        d_top.addWidget(self.detail_title_lbl, 1)
        d_outer.addLayout(d_top)

        d_meta_row = QHBoxLayout()
        d_meta_row.setSpacing(8)
        self.detail_risk_badge = QLabel("")
        self.detail_risk_badge.setVisible(False)
        self.detail_redline_badge = QLabel("红线 · 转专职法务")
        self.detail_redline_badge.setStyleSheet(badge_style(RISK_HIGH_FG, RISK_HIGH_BG, RISK_HIGH_BORDER))
        self.detail_redline_badge.setVisible(False)
        self.detail_source_badge = QLabel("")
        self.detail_source_badge.setVisible(False)
        self.detail_loc_lbl = QLabel("")
        self.detail_loc_lbl.setObjectName("MutedLabel")

        self.jump_para_btn = QPushButton("定位原文")
        self.jump_para_btn.setVisible(False)
        self.jump_para_btn.clicked.connect(self._jump_to_current_finding_para)

        self.copy_clause_btn = QPushButton("一键复制参考条款")
        self.copy_clause_btn.setObjectName("GhostButton")
        self.copy_clause_btn.setVisible(False)
        self.copy_clause_btn.clicked.connect(self._copy_sample_clause)

        d_meta_row.addWidget(self.detail_risk_badge)
        d_meta_row.addWidget(self.detail_redline_badge)
        d_meta_row.addWidget(self.detail_source_badge)
        d_meta_row.addStretch(1)
        d_meta_row.addWidget(self.jump_para_btn)
        d_meta_row.addWidget(self.copy_clause_btn)
        d_outer.addLayout(d_meta_row)

        self.detail_loc_lbl.setWordWrap(True)
        d_outer.addWidget(self.detail_loc_lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_body = QWidget()
        s_lay = QVBoxLayout(scroll_body)
        s_lay.setContentsMargins(0, 2, 6, 4)
        s_lay.setSpacing(8)

        self.box_excerpt = self._make_info_box("原文摘录", "#FFF7ED", "#FED7AA")
        self.box_summary = self._make_info_box("风险说明")
        self.box_legal = self._make_info_box("实务 / 法理依据")
        self.box_suggestion = self._make_info_box("具体修改建议", "#EFF6FF", "#BFDBFE")
        self.box_sample = self._make_info_box("参考替代条款（买方友好示范）", "#ECFDF5", "#A7F3D0")

        for frame, _ in (
            self.box_excerpt,
            self.box_summary,
            self.box_legal,
            self.box_suggestion,
            self.box_sample,
        ):
            s_lay.addWidget(frame)

        # Reviewer status & note controls
        review_box = QFrame()
        review_box.setStyleSheet(
            f"QFrame {{ background-color: #F8FAFC; border: 1px solid {BORDER_COLOR}; border-radius: 6px; }}"
        )
        rb_lay = QVBoxLayout(review_box)
        rb_lay.setContentsMargins(10, 8, 10, 8)
        rb_lay.setSpacing(6)

        st_row = QHBoxLayout()
        st_lbl = QLabel("处理状态：")
        st_lbl.setStyleSheet("font-weight: 700; font-size: 12px; border: none;")
        self.detail_status_combo = QComboBox()
        self.detail_status_combo.addItems(FINDING_STATUSES)
        self.detail_status_combo.setMinimumWidth(110)
        self.detail_status_combo.currentTextChanged.connect(self._on_detail_status_changed)
        st_row.addWidget(st_lbl)
        st_row.addWidget(self.detail_status_combo)
        st_row.addStretch(1)
        rb_lay.addLayout(st_row)

        note_lbl = QLabel("兼职法审备注（将写入批注版合同、意见书及 Excel 底稿）：")
        note_lbl.setStyleSheet("font-weight: 700; font-size: 12px; color: #334155; border: none;")
        self.detail_note_edit = QPlainTextEdit()
        self.detail_note_edit.setPlaceholderText("输入谈判沟通意见、业务部门确认说明或需法务重点关注事项...")
        self.detail_note_edit.setFixedHeight(64)
        self.detail_note_edit.textChanged.connect(self._on_detail_note_changed)
        rb_lay.addWidget(note_lbl)
        rb_lay.addWidget(self.detail_note_edit)

        self.review_box = review_box
        s_lay.addWidget(review_box)
        s_lay.addStretch(1)

        scroll.setWidget(scroll_body)
        d_outer.addWidget(scroll, 1)
        self._set_detail_visible(False)

        right_splitter.addWidget(detail_card)
        right_splitter.setSizes([310, 390])

        main_splitter.addWidget(right_splitter)
        main_splitter.setSizes([540, 620])

        root.addWidget(main_splitter, 1)

    def _add_kpi_card(self, parent_layout: QHBoxLayout, label: str, initial: str, color: str) -> QLabel:
        card = QFrame()
        card.setObjectName("KpiCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        t_lbl = QLabel(label)
        t_lbl.setObjectName("KpiTitle")
        v_lbl = QLabel(initial)
        v_lbl.setObjectName("KpiValue")
        v_lbl.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {color};")
        lay.addWidget(t_lbl)
        lay.addWidget(v_lbl)
        parent_layout.addWidget(card, 1)
        return v_lbl

    def _make_info_box(
        self, title: str, bg: str = "#F8FAFC", border: str = BORDER_COLOR
    ) -> tuple[QFrame, QLabel]:
        frame = QFrame()
        frame.setStyleSheet(
            f"QFrame {{ background-color: {bg}; border: 1px solid {border}; border-radius: 6px; }}"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(3)
        hdr = QLabel(title)
        hdr.setStyleSheet("font-weight: 700; font-size: 12px; color: #334155; border: none; background: transparent;")
        val = QLabel("")
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        val.setStyleSheet(f"font-size: 12.5px; color: {TEXT_PRIMARY}; border: none; background: transparent;")
        lay.addWidget(hdr)
        lay.addWidget(val)
        return frame, val

    def _set_detail_visible(self, visible: bool) -> None:
        for frame, _ in (
            self.box_excerpt,
            self.box_summary,
            self.box_legal,
            self.box_suggestion,
            self.box_sample,
        ):
            frame.setVisible(visible)
        self.review_box.setVisible(visible)
        self.detail_risk_badge.setVisible(visible)
        self.detail_source_badge.setVisible(visible)
        self.copy_clause_btn.setVisible(visible)
        if not visible:
            self.detail_redline_badge.setVisible(False)
            self.jump_para_btn.setVisible(False)
            self.detail_loc_lbl.setText("")

    def set_busy(self, busy: bool) -> None:
        for btn in (self.open_btn, self.sample_btn, self.scan_btn, self.ai_btn, self.export_btn, self.save_btn):
            btn.setEnabled(not busy)

    def set_defaults(self, reviewer_name: str, category: str = "集采框架协议") -> None:
        if reviewer_name and not self.reviewer_edit.text().strip():
            self.reviewer_edit.setText(reviewer_name)
        if category:
            idx = self.category_combo.findText(category)
            if idx >= 0:
                self.category_combo.setCurrentIndex(idx)

    def get_metadata(self) -> tuple[str, str, str]:
        return (
            self.supplier_edit.text().strip(),
            self.reviewer_edit.text().strip(),
            self.category_combo.currentText().strip() or "集采框架协议",
        )

    def _emit_metadata(self) -> None:
        self.metadata_changed.emit(*self.get_metadata())

    def set_document(self, doc: Optional[ContractDocument]) -> None:
        self._doc = doc
        if doc is None:
            self.file_badge.setText("未载入合同文件")
            self.doc_stats_lbl.setText("0 段")
            self.para_list.clear()
            return
        self.file_badge.setText(f"当前合同：{doc.file_name}")
        self.file_badge.setToolTip(doc.file_path)
        self.doc_stats_lbl.setText(f"共 {len(doc.paragraphs)} 段")
        self._rebuild_para_risk_map()
        self._render_paragraphs()

    def set_report(self, report: Optional[ReviewReport]) -> None:
        self._report = report
        if report is None:
            self._para_risk_map.clear()
            self.kpi_total_val.setText("0")
            self.kpi_high_val.setText("0")
            self.kpi_med_val.setText("0")
            self.kpi_low_val.setText("0")
            self.kpi_concl_lbl.setText("等待扫描合同")
            self.banner_frame.setVisible(False)
            self.findings_table.setRowCount(0)
            self._set_detail_visible(False)
            return

        # Sync metadata fields without loop
        self.supplier_edit.blockSignals(True)
        self.reviewer_edit.blockSignals(True)
        self.category_combo.blockSignals(True)
        self.supplier_edit.setText(report.supplier_name)
        self.reviewer_edit.setText(report.reviewer_name)
        if report.contract_category:
            self.category_combo.setCurrentText(report.contract_category)
        self.supplier_edit.blockSignals(False)
        self.reviewer_edit.blockSignals(False)
        self.category_combo.blockSignals(False)

        if report.contract_name and (self._doc is None or self._doc.file_name != report.contract_name):
            self.file_badge.setText(f"当前合同：{report.contract_name}")

        # Populate category filter
        cur_cat = self.filter_cat_combo.currentText()
        cats = ["全部分类"] + list(dict.fromkeys(f.category for f in report.findings if f.category))
        self.filter_cat_combo.blockSignals(True)
        self.filter_cat_combo.clear()
        self.filter_cat_combo.addItems(cats)
        idx = self.filter_cat_combo.findText(cur_cat)
        self.filter_cat_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.filter_cat_combo.blockSignals(False)

        self.refresh_summary_and_views()

    def refresh_summary_and_views(self) -> None:
        if self._report is None:
            return
        counts = self._report.risk_counts()
        high_c = counts.get(RiskLevel.HIGH.value, 0)
        med_c = counts.get(RiskLevel.MEDIUM.value, 0)
        low_c = counts.get(RiskLevel.LOW.value, 0) + counts.get(RiskLevel.INFO.value, 0)
        total_c = len(self._report.findings)

        self.kpi_total_val.setText(str(total_c))
        self.kpi_high_val.setText(str(high_c))
        self.kpi_med_val.setText(str(med_c))
        self.kpi_low_val.setText(str(low_c))

        concl = self._report.overall_recommendation or "已完成初步扫描"
        self.kpi_concl_lbl.setText(concl)
        if self._report.needs_legal_escalation or high_c > 0:
            self.kpi_concl_lbl.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {RISK_HIGH_FG};")
        elif med_c > 0:
            self.kpi_concl_lbl.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {RISK_MEDIUM_FG};")
        else:
            self.kpi_concl_lbl.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {SUCCESS_FG};")

        # Update escalation banner
        self.banner_frame.setVisible(True)
        if self._report.needs_legal_escalation:
            self.banner_frame.setObjectName("EscalationBanner")
            self.banner_title.setText("⚠ 触发红线：必须转专职法务复核")
            self.banner_title.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {RISK_HIGH_FG};")
            reasons = "；".join(self._report.escalation_reasons[:5]) if self._report.escalation_reasons else "命中企业集采红线条款或多项高风险问题"
            self.banner_detail.setText(f"触发原因：{reasons}")
            self.banner_detail.setStyleSheet("font-size: 12px; color: #7F1D1D;")
        elif high_c > 0 or med_c > 0:
            self.banner_frame.setObjectName("WarnBanner")
            self.banner_title.setText("⚡ 兼职法审提示：建议修改后签署")
            self.banner_title.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {RISK_MEDIUM_FG};")
            self.banner_detail.setText("未触发专职法务强制复核红线，请采购经办人参照右侧修改建议与供应商协商完善。")
            self.banner_detail.setStyleSheet("font-size: 12px; color: #78350F;")
        else:
            self.banner_frame.setObjectName("SafeBanner")
            self.banner_title.setText("✓ 审查通过：未发现高/中风险条款")
            self.banner_title.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {SUCCESS_FG};")
            self.banner_detail.setText("文本整体符合买方集采框架协议要求，请完成自检清单核心项确认后提交审批。")
            self.banner_detail.setStyleSheet("font-size: 12px; color: #065F46;")
        self.banner_frame.style().unpolish(self.banner_frame)
        self.banner_frame.style().polish(self.banner_frame)

        self._rebuild_para_risk_map()
        self._render_paragraphs()
        self._apply_finding_filters()

    def _rebuild_para_risk_map(self) -> None:
        self._para_risk_map.clear()
        if self._report is None:
            return
        for f in self._report.findings:
            if f.paragraph_index < 0:
                continue
            prev = self._para_risk_map.get(f.paragraph_index)
            if prev is None:
                self._para_risk_map[f.paragraph_index] = (f.risk_level, 1)
            else:
                best = f.risk_level if f.risk_level.severity_rank > prev[0].severity_rank else prev[0]
                self._para_risk_map[f.paragraph_index] = (best, prev[1] + 1)

    def _render_paragraphs(self) -> None:
        self.para_list.clear()
        self._para_row_map.clear()
        if self._doc is None:
            return

        kw = self.doc_search_edit.text().strip().lower()
        only_risk = self.only_risk_para_cb.isChecked()

        shown = 0
        for p in self._doc.paragraphs:
            risk_info = self._para_risk_map.get(p.index)
            if only_risk and risk_info is None:
                continue
            if kw and kw not in p.text.lower() and kw not in p.section.lower():
                continue

            item = QListWidgetItem(p.text)
            item.setData(ROLE_PARA_INDEX, p.index)
            item.setData(ROLE_PARA_SECTION, p.section)
            item.setData(ROLE_PARA_IS_HEADING, p.is_heading)
            item.setData(ROLE_PARA_PAGE, p.page)
            if risk_info is not None:
                item.setData(ROLE_PARA_RISK, risk_info[0].value)
                item.setData(ROLE_PARA_FINDING_COUNT, risk_info[1])
            else:
                item.setData(ROLE_PARA_RISK, "")
                item.setData(ROLE_PARA_FINDING_COUNT, 0)

            self.para_list.addItem(item)
            self._para_row_map[p.index] = shown
            shown += 1

        self.doc_stats_lbl.setText(f"显示 {shown} / 共 {len(self._doc.paragraphs)} 段")

    def _apply_finding_filters(self) -> None:
        if self._report is None:
            self._filtered_findings = []
            self.findings_table.setRowCount(0)
            self.findings_count_lbl.setText("0 项")
            return

        r_filter = self.filter_risk_combo.currentText()
        c_filter = self.filter_cat_combo.currentText()
        s_filter = self.filter_status_combo.currentText()
        kw = self.filter_search_edit.text().strip().lower()

        filtered: list[ReviewFinding] = []
        for f in self._report.findings:
            if r_filter and r_filter != "全部等级" and f.risk_level.value != r_filter:
                continue
            if c_filter and c_filter != "全部分类" and f.category != c_filter:
                continue
            if s_filter and s_filter != "全部状态" and f.status != s_filter:
                continue
            if kw:
                hay = " ".join([f.rule_name, f.category, f.section, f.matched_text, f.issue_summary]).lower()
                if kw not in hay:
                    continue
            filtered.append(f)

        # Sort by severity descending, then paragraph index
        filtered.sort(key=lambda x: (-x.risk_level.severity_rank, x.paragraph_index))
        self._filtered_findings = filtered
        self.findings_count_lbl.setText(f"显示 {len(filtered)} / 共 {len(self._report.findings)} 项")

        prev_id = self._current_finding.id if self._current_finding else None
        self.findings_table.blockSignals(True)
        self.findings_table.setRowCount(len(filtered))

        select_row = -1
        for row, f in enumerate(filtered):
            self.findings_table.setRowHeight(row, 36)
            if f.id == prev_id:
                select_row = row

            fg, bg, _ = risk_palette(f.risk_level)
            lv_item = QTableWidgetItem(f.risk_level.value)
            lv_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            lv_item.setForeground(QBrush(QColor(fg)))
            lv_item.setBackground(QBrush(QColor(bg)))

            name_item = QTableWidgetItem(f.rule_name)
            name_item.setToolTip(f.issue_summary)

            if f.paragraph_index >= 0:
                loc_str = f"第{f.paragraph_index + 1}段"
                if f.section:
                    loc_str = f"{f.section[:14]} · {loc_str}"
            else:
                loc_str = f.section or "全文缺失"
            loc_item = QTableWidgetItem(loc_str)
            loc_item.setToolTip(f.section or loc_str)

            red_item = QTableWidgetItem("转法务" if f.escalate_to_legal else "-")
            red_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if f.escalate_to_legal:
                red_item.setForeground(QBrush(QColor(RISK_HIGH_FG)))

            st_fg, st_bg, _ = status_palette(f.status)
            st_item = QTableWidgetItem(f.status)
            st_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            st_item.setForeground(QBrush(QColor(st_fg)))
            st_item.setBackground(QBrush(QColor(st_bg)))

            self.findings_table.setItem(row, 0, lv_item)
            self.findings_table.setItem(row, 1, name_item)
            self.findings_table.setItem(row, 2, loc_item)
            self.findings_table.setItem(row, 3, red_item)
            self.findings_table.setItem(row, 4, st_item)

        self.findings_table.blockSignals(False)

        if filtered:
            target = select_row if select_row >= 0 else 0
            self.findings_table.selectRow(target)
            self._show_finding_detail(filtered[target], jump_para=False)
        else:
            self._current_finding = None
            self.detail_title_lbl.setText("当前筛选条件下无风险问题")
            self._set_detail_visible(False)

    def _on_finding_selected(self) -> None:
        row = self.findings_table.currentRow()
        if 0 <= row < len(self._filtered_findings):
            self._show_finding_detail(self._filtered_findings[row], jump_para=True)

    def _show_finding_detail(self, finding: ReviewFinding, jump_para: bool = True) -> None:
        self._current_finding = finding
        self._updating_detail = True
        try:
            self._set_detail_visible(True)
            self.detail_title_lbl.setText(finding.rule_name)

            fg, bg, border = risk_palette(finding.risk_level)
            self.detail_risk_badge.setText(finding.risk_level.value)
            self.detail_risk_badge.setStyleSheet(badge_style(fg, bg, border))
            self.detail_redline_badge.setVisible(finding.escalate_to_legal)

            src_labels = {"rule": "规则引擎", "ai": "AI深度复核", "diff": "模板比对导入"}
            self.detail_source_badge.setText(src_labels.get(finding.source, finding.source))
            self.detail_source_badge.setStyleSheet(badge_style("#475569", "#F1F5F9", "#CBD5E1"))

            if finding.paragraph_index >= 0:
                loc = f"定位：第 {finding.paragraph_index + 1} 段"
                if finding.section:
                    loc += f"（{finding.section}）"
                self.jump_para_btn.setVisible(True)
            else:
                loc = f"定位：{finding.section or '全文审查（缺失必备条款）'}"
                self.jump_para_btn.setVisible(False)
            self.detail_loc_lbl.setText(loc)

            excerpt = finding.matched_text or finding.context_text or "（全文未检测到对应保护性条款）"
            if finding.context_text and finding.matched_text and finding.matched_text != finding.context_text:
                excerpt = f"命中片段：{finding.matched_text}\n段落上下文：{finding.context_text}"
            self.box_excerpt[1].setText(excerpt)
            self.box_summary[1].setText(finding.issue_summary or "无")
            self.box_legal[1].setText(finding.legal_basis or "无")
            self.box_suggestion[1].setText(finding.suggestion or "无")
            self.box_sample[1].setText(finding.sample_clause or "（无预设参考条款）")
            self.copy_clause_btn.setEnabled(bool(finding.sample_clause.strip()))

            idx = self.detail_status_combo.findText(finding.status)
            self.detail_status_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.detail_note_edit.setPlainText(finding.reviewer_note)
        finally:
            self._updating_detail = False

        if jump_para and finding.paragraph_index >= 0:
            self.jump_to_paragraph(finding.paragraph_index)

    def jump_to_paragraph(self, para_index: int) -> None:
        if para_index < 0:
            return
        if para_index not in self._para_row_map:
            # Clear search filter if paragraph was filtered out
            if self.doc_search_edit.text().strip():
                self.doc_search_edit.clear()
            if self.only_risk_para_cb.isChecked() and para_index not in self._para_risk_map:
                self.only_risk_para_cb.setChecked(False)
        row = self._para_row_map.get(para_index)
        if row is not None and 0 <= row < self.para_list.count():
            item = self.para_list.item(row)
            self.para_list.setCurrentRow(row)
            self.para_list.scrollToItem(item, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _jump_to_current_finding_para(self) -> None:
        if self._current_finding and self._current_finding.paragraph_index >= 0:
            self.jump_to_paragraph(self._current_finding.paragraph_index)

    def _on_paragraph_clicked(self, item: QListWidgetItem) -> None:
        para_idx = int(item.data(ROLE_PARA_INDEX) or -1)
        if para_idx < 0:
            return
        for row, f in enumerate(self._filtered_findings):
            if f.paragraph_index == para_idx:
                self.findings_table.selectRow(row)
                self._show_finding_detail(f, jump_para=False)
                return

    def _copy_sample_clause(self) -> None:
        if self._current_finding and self._current_finding.sample_clause.strip():
            QApplication.clipboard().setText(self._current_finding.sample_clause.strip())
            self.status_message.emit("已复制参考替代条款到剪贴板，可直接粘贴到合同中修改。")

    def _on_detail_status_changed(self, status: str) -> None:
        if self._updating_detail or self._current_finding is None:
            return
        self._current_finding.status = status
        row = self.findings_table.currentRow()
        if 0 <= row < self.findings_table.rowCount():
            st_fg, st_bg, _ = status_palette(status)
            item = self.findings_table.item(row, 4)
            if item is not None:
                item.setText(status)
                item.setForeground(QBrush(QColor(st_fg)))
                item.setBackground(QBrush(QColor(st_bg)))
        self.finding_updated.emit()

    def _on_detail_note_changed(self) -> None:
        if self._updating_detail or self._current_finding is None:
            return
        self._current_finding.reviewer_note = self.detail_note_edit.toPlainText().strip()
        self.finding_updated.emit()
