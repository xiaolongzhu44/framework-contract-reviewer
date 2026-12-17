"""Main enterprise desktop window coordinating all legal review views and background workers."""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from src import storage
from src.io_handlers.diff_engine import compare_contracts, render_inline_diff_html
from src.io_handlers.doc_parser import parse_contract
from src.io_handlers.llm_client import (
    ai_review_clause,
    ai_review_contract_summary,
    test_connection,
)
from src.io_handlers.report_exporter import (
    export_annotated_docx,
    export_findings_excel,
    export_review_report_docx,
)
from src.models import (
    ContractDocument,
    DiffChange,
    ReviewFinding,
    ReviewReport,
    ReviewRule,
    RiskLevel,
    get_resource_path,
)
from src.rules.checklist import auto_prefill_checklist, get_default_checklist
from src.rules.clause_splitter import annotate_clauses
from src.rules.rule_engine import RuleEngine
from src.ui.theme import SIDEBAR_MUTED
from src.ui.widgets.checklist_view import ChecklistView
from src.ui.widgets.diff_view import DiffView
from src.ui.widgets.history_view import HistoryView
from src.ui.widgets.review_view import ReviewView
from src.ui.widgets.rules_view import RulesView
from src.ui.widgets.settings_dialog import SettingsDialog
from src.ui.widgets.workers import FunctionWorker

SAMPLE_TEMPLATE_REL = "sample_contracts/01_我方标准集采框架协议模板.docx"
SAMPLE_VENDOR_REL = "sample_contracts/02_供应商回传修改版_含典型风险.docx"


def _is_offscreen() -> bool:
    return os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen"


def _guess_supplier_name(doc: ContractDocument) -> str:
    """Best-effort extraction of Party B (乙方/供应商) name from opening paragraphs."""
    for para in doc.paragraphs[:25]:
        m = re.search(r"乙方[（(][^）)]*[）)]\s*[：:]\s*([^\n，。,;；]{2,40})", para.text)
        if m:
            val = m.group(1).strip()
            if val and not re.fullmatch(r"[_\s【】\[\]X]+", val):
                return val
        m2 = re.search(r"乙方\s*[：:]\s*([^\n，。,;；]{2,40})", para.text)
        if m2:
            val = m2.group(1).strip()
            if val and not re.fullmatch(r"[_\s【】\[\]X]+", val):
                return val
    return ""


class MainWindow(QMainWindow):
    """Main desktop window for 集采框架协议兼职法审助手."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("集采框架协议兼职法审助手")
        self.resize(1360, 860)
        self.setMinimumSize(1080, 680)

        # Shared application state
        self.settings: dict[str, Any] = storage.load_settings()
        self.rule_engine = RuleEngine()
        self._builtin_rules: list[ReviewRule] = self.rule_engine.load_rules()
        self._custom_rules: list[ReviewRule] = storage.load_custom_rules()
        self.active_rules: list[ReviewRule] = self.rule_engine.merge_rules(
            self._builtin_rules, self._custom_rules
        )

        self.current_doc: Optional[ContractDocument] = None
        self.current_report: Optional[ReviewReport] = None
        self._active_workers: list[FunctionWorker] = []

        self._nav_buttons: list[QPushButton] = []
        self._build_ui()
        self._wire_signals()
        self._init_data()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Left Sidebar ---
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(14, 20, 14, 16)
        sb_lay.setSpacing(6)

        brand_title = QLabel("集采法审助手")
        brand_title.setObjectName("BrandTitle")
        brand_sub = QLabel("框架协议兼职审查工作台")
        brand_sub.setObjectName("BrandSubtitle")
        sb_lay.addWidget(brand_title)
        sb_lay.addWidget(brand_sub)
        sb_lay.addSpacing(18)

        nav_items = [
            ("合同智能审查", "核心风险扫描与条款批注"),
            ("模板比对审查", "我方模板 vs 供应商修改稿"),
            ("兼职法审自检", "框架协议红线逐项核查"),
            ("集采规则库", "内置及企业自定义规则"),
            ("历史审查记录", "历次底稿存档与再导出"),
        ]
        for idx, (label, tip) in enumerate(nav_items):
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavButton")
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, i=idx: self.switch_view(i))
            sb_lay.addWidget(btn)
            self._nav_buttons.append(btn)

        sb_lay.addStretch(1)

        self.settings_btn = QPushButton("  设置与 AI 配置")
        self.settings_btn.setObjectName("SidebarFooterBtn")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self._open_settings_dialog)
        sb_lay.addWidget(self.settings_btn)

        sb_lay.addSpacing(6)
        footer_lbl = QLabel("本地离线优先 · 数据不出内网")
        footer_lbl.setStyleSheet(f"color: {SIDEBAR_MUTED}; font-size: 11px; padding-left: 4px;")
        sb_lay.addWidget(footer_lbl)

        root.addWidget(sidebar)

        # --- Main Stacked Area ---
        self.stack = QStackedWidget()
        self.review_view = ReviewView(self)
        self.diff_view = DiffView(inline_diff_renderer=render_inline_diff_html, parent=self)
        self.checklist_view = ChecklistView(self)
        self.rules_view = RulesView(self)
        self.history_view = HistoryView(self)

        self.stack.addWidget(self.review_view)
        self.stack.addWidget(self.diff_view)
        self.stack.addWidget(self.checklist_view)
        self.stack.addWidget(self.rules_view)
        self.stack.addWidget(self.history_view)

        root.addWidget(self.stack, 1)

        # --- Status Bar ---
        status = QStatusBar()
        self.setStatusBar(status)
        self.statusBar().showMessage(
            f"就绪 · 已加载 {sum(1 for r in self.active_rules if r.enabled)} 条集采审查规则。可点击「载入示例风险合同」快速体验。"
        )

        self.switch_view(0)

    def _wire_signals(self) -> None:
        # ReviewView
        self.review_view.open_file_requested.connect(self._on_open_contract_dialog)
        self.review_view.load_sample_requested.connect(lambda: self.load_sample_risky_contract(auto_scan=True))
        self.review_view.scan_requested.connect(self.run_scan)
        self.review_view.ai_review_requested.connect(self._on_ai_review)
        self.review_view.export_requested.connect(self._on_export_requested)
        self.review_view.save_report_requested.connect(self._on_save_report)
        self.review_view.finding_updated.connect(self._on_finding_or_checklist_changed)
        self.review_view.metadata_changed.connect(self._on_metadata_changed)
        self.review_view.status_message.connect(self._show_status)

        # DiffView
        self.diff_view.compare_requested.connect(self.run_diff)
        self.diff_view.load_sample_pair_requested.connect(lambda: self.load_sample_diff_pair(auto_compare=True))
        self.diff_view.import_high_risk_requested.connect(self._on_import_diff_findings)
        self.diff_view.status_message.connect(self._show_status)

        # ChecklistView
        self.checklist_view.checklist_changed.connect(self._on_finding_or_checklist_changed)
        self.checklist_view.auto_prefill_requested.connect(self.run_auto_prefill_checklist)
        self.checklist_view.reset_requested.connect(self._on_reset_checklist)

        # RulesView
        self.rules_view.rules_changed.connect(self._on_rules_changed)
        self.rules_view.status_message.connect(self._show_status)

        # HistoryView
        self.history_view.open_report_requested.connect(self._on_reopen_history_report)
        self.history_view.export_report_requested.connect(self._on_export_history_report)
        self.history_view.status_message.connect(self._show_status)

    def _init_data(self) -> None:
        self.review_view.set_defaults(
            str(self.settings.get("reviewer_name", "")),
            str(self.settings.get("default_category", "集采框架协议")),
        )
        self.rules_view.load_rules(self._builtin_rules, self._custom_rules)
        self.checklist_view.set_checklist(get_default_checklist())

        last_tpl = str(self.settings.get("last_template_path", "")).strip()
        if last_tpl and Path(last_tpl).exists():
            self.diff_view.template_edit.setText(last_tpl)

    # ------------------------------------------------------------------
    # Navigation & Worker Lifecycle
    # ------------------------------------------------------------------
    def switch_view(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if index == 4:
            self.history_view.refresh_history()

    def _show_status(self, msg: str, timeout_ms: int = 6000) -> None:
        self.statusBar().showMessage(msg, timeout_ms)

    def _start_worker(self, fn, *args, on_success, on_error=None, on_done=None, **kwargs) -> FunctionWorker:
        worker = FunctionWorker(fn, *args, parent=self, **kwargs)
        self._active_workers.append(worker)

        def _cleanup() -> None:
            if worker in self._active_workers:
                self._active_workers.remove(worker)
            if on_done is not None:
                on_done()
            worker.deleteLater()

        worker.succeeded.connect(on_success)
        if on_error is not None:
            worker.failed.connect(on_error)
        else:
            worker.failed.connect(self._default_worker_error)
        worker.finished.connect(_cleanup)
        worker.start()
        return worker

    def _default_worker_error(self, err: str) -> None:
        self._show_status(f"操作失败：{err}")
        if not _is_offscreen():
            QMessageBox.warning(self, "操作失败", err)

    def _ensure_report(self) -> ReviewReport:
        if self.current_report is None:
            supplier, reviewer, category = self.review_view.get_metadata()
            self.current_report = ReviewReport(
                id=ReviewReport.new_id(),
                created_at=ReviewReport.now_iso(),
                contract_name=self.current_doc.file_name if self.current_doc else "未命名合同",
                contract_path=self.current_doc.file_path if self.current_doc else "",
                reviewer_name=reviewer or str(self.settings.get("reviewer_name", "")),
                supplier_name=supplier,
                contract_category=category,
                checklist=self.checklist_view.get_checklist() or get_default_checklist(),
            )
        return self.current_report

    # ------------------------------------------------------------------
    # Contract Loading & Scanning
    # ------------------------------------------------------------------
    def _on_open_contract_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "打开集采框架协议合同",
            "",
            "合同文档 (*.docx *.pdf *.txt *.md);;Word 文档 (*.docx);;PDF 文档 (*.pdf);;文本文件 (*.txt *.md);;所有文件 (*.*)",
        )
        if path:
            self.load_contract_file(path, auto_scan=True)

    def load_sample_risky_contract(self, auto_scan: bool = True) -> None:
        sample_path = get_resource_path(SAMPLE_VENDOR_REL)
        if not sample_path.exists():
            msg = f"未找到内置示例合同文件：\n{sample_path}"
            self._show_status(msg)
            if not _is_offscreen():
                QMessageBox.warning(self, "文件不存在", msg)
            return
        self.load_contract_file(str(sample_path), auto_scan=auto_scan)

    def load_contract_file(self, file_path: str, auto_scan: bool = False) -> None:
        self.review_view.set_busy(True)
        self._show_status(f"正在解析合同文档：{Path(file_path).name} ...")

        def _parse_job(path_str: str) -> ContractDocument:
            doc = parse_contract(path_str)
            return annotate_clauses(doc)

        def _on_parsed(doc: ContractDocument) -> None:
            self.current_doc = doc
            guessed_supplier = _guess_supplier_name(doc)
            _, reviewer, category = self.review_view.get_metadata()
            self.current_report = ReviewReport(
                id=ReviewReport.new_id(),
                created_at=ReviewReport.now_iso(),
                contract_name=doc.file_name,
                contract_path=doc.file_path,
                reviewer_name=reviewer or str(self.settings.get("reviewer_name", "")),
                supplier_name=guessed_supplier,
                contract_category=category,
                checklist=get_default_checklist(),
            )
            self.review_view.set_document(doc)
            self.review_view.set_report(self.current_report)
            self.checklist_view.set_checklist(self.current_report.checklist)
            self.diff_view.vendor_edit.setText(doc.file_path)

            if doc.metadata.get("is_scanned_pdf"):
                warn = str(
                    doc.metadata.get(
                        "warning",
                        "检测到该 PDF 可能为扫描图片件，文本提取极少。请先进行 OCR 识别或上传 .docx 版本。",
                    )
                )
                self._show_status(warn, 10000)
                if not _is_offscreen():
                    QMessageBox.warning(self, "扫描件 PDF 提示", warn)

            self._show_status(f"已成功载入《{doc.file_name}》（共 {len(doc.paragraphs)} 段）。")
            if auto_scan:
                self.run_scan()

        self._start_worker(
            _parse_job,
            file_path,
            on_success=_on_parsed,
            on_done=lambda: self.review_view.set_busy(False),
        )

    def run_scan(self) -> None:
        if self.current_doc is None:
            if not _is_offscreen():
                QMessageBox.information(self, "请先打开合同", "请先打开一份合同文件，或点击「载入示例风险合同」。")
            return

        self.review_view.set_busy(True)
        self._show_status("正在执行集采框架协议规则引擎智能扫描...")

        doc = self.current_doc
        rules = list(self.active_rules)
        report = self._ensure_report()
        existing_checklist = list(report.checklist) if report.checklist else get_default_checklist()

        def _scan_job():
            findings = self.rule_engine.analyze(doc, rules=rules)
            # Preserve any previously imported diff or AI findings if same contract
            extra = [f for f in report.findings if f.source in ("ai", "diff")]
            merged_findings = findings + extra
            updated_checklist = auto_prefill_checklist(
                doc, merged_findings, existing_checklist, overwrite_existing=True
            )
            needs_esc, reasons, recommendation = self.rule_engine.evaluate_escalation(
                merged_findings, updated_checklist
            )
            return merged_findings, updated_checklist, needs_esc, reasons, recommendation

        def _on_scanned(result) -> None:
            findings, checklist, needs_esc, reasons, recommendation = result
            supplier, reviewer, category = self.review_view.get_metadata()
            report.supplier_name = supplier
            report.reviewer_name = reviewer
            report.contract_category = category
            report.findings = findings
            report.checklist = checklist
            report.needs_legal_escalation = needs_esc
            report.escalation_reasons = reasons
            report.overall_recommendation = recommendation
            report.created_at = ReviewReport.now_iso()

            self.review_view.set_report(report)
            self.checklist_view.set_checklist(checklist)

            if self.settings.get("auto_save_history", True):
                try:
                    storage.save_report(report)
                except Exception:  # noqa: BLE001
                    pass

            counts = report.risk_counts()
            self._show_status(
                f"扫描完成：共发现 {len(findings)} 项风险（高风险 {counts['高风险']}，中风险 {counts['中风险']}，低风险 {counts['低风险']}）· 结论：{recommendation}"
            )

        self._start_worker(
            _scan_job,
            on_success=_on_scanned,
            on_done=lambda: self.review_view.set_busy(False),
        )

    def _on_metadata_changed(self, supplier: str, reviewer: str, category: str) -> None:
        if self.current_report is not None:
            self.current_report.supplier_name = supplier
            self.current_report.reviewer_name = reviewer
            self.current_report.contract_category = category

    def _on_finding_or_checklist_changed(self) -> None:
        if self.current_report is None:
            return
        self.current_report.checklist = self.checklist_view.get_checklist()
        needs_esc, reasons, recommendation = self.rule_engine.evaluate_escalation(
            self.current_report.findings, self.current_report.checklist
        )
        self.current_report.needs_legal_escalation = needs_esc
        self.current_report.escalation_reasons = reasons
        self.current_report.overall_recommendation = recommendation
        # Update KPIs/banner without clobbering active text selection
        counts = self.current_report.risk_counts()
        self.review_view.kpi_total_val.setText(str(len(self.current_report.findings)))
        self.review_view.kpi_high_val.setText(str(counts.get(RiskLevel.HIGH.value, 0)))
        self.review_view.kpi_med_val.setText(str(counts.get(RiskLevel.MEDIUM.value, 0)))
        self.review_view.kpi_low_val.setText(
            str(counts.get(RiskLevel.LOW.value, 0) + counts.get(RiskLevel.INFO.value, 0))
        )
        self.review_view.kpi_concl_lbl.setText(recommendation)

    # ------------------------------------------------------------------
    # Optional AI Deep Review
    # ------------------------------------------------------------------
    def _on_ai_review(self) -> None:
        if self.current_doc is None:
            QMessageBox.information(self, "请先打开合同", "请先载入需要审查的合同文件。")
            return

        if not self.settings.get("llm_enabled") or not str(self.settings.get("llm_api_key", "")).strip():
            reply = QMessageBox.question(
                self,
                "未配置 AI 接口",
                "尚未启用或配置兼容 OpenAI 的大模型接口。\n是否现在打开「设置与 AI 配置」进行配置？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._open_settings_dialog()
            return

        self.review_view.set_busy(True)
        self._show_status("正在后台调用 AI 大模型进行重点条款深度法审，请稍候...")

        doc = self.current_doc
        report = self._ensure_report()
        cfg = dict(self.settings)

        def _ai_job():
            # Select top risky or substantive paragraphs (up to 6) for deep clause review
            risky_indices = list(
                dict.fromkeys(
                    f.paragraph_index
                    for f in report.findings
                    if f.paragraph_index >= 0 and f.risk_level in (RiskLevel.HIGH, RiskLevel.MEDIUM)
                )
            )[:5]
            if not risky_indices:
                risky_indices = [
                    p.index for p in doc.paragraphs if len(p.text.strip()) >= 40 and not p.is_heading
                ][:4]

            para_map = {p.index: p for p in doc.paragraphs}
            new_findings: list[ReviewFinding] = []
            for p_idx in risky_indices:
                para = para_map.get(p_idx)
                if para is None:
                    continue
                found = ai_review_clause(para.text, para.section, cfg, paragraph_index=para.index)
                new_findings.extend(found)

            summary = ai_review_contract_summary(doc, report.findings + new_findings, cfg)
            return new_findings, summary

        def _on_ai_done(res) -> None:
            ai_findings, summary = res
            # Replace previous AI findings to avoid duplication
            base = [f for f in report.findings if f.source != "ai"]
            report.findings = base + ai_findings
            if summary:
                report.summary_notes = summary
            needs_esc, reasons, recommendation = self.rule_engine.evaluate_escalation(
                report.findings, report.checklist
            )
            report.needs_legal_escalation = needs_esc
            report.escalation_reasons = reasons
            report.overall_recommendation = recommendation
            self.review_view.set_report(report)
            self._show_status(f"AI 深度复核完成：新增 {len(ai_findings)} 条 AI 风险提示。")
            if summary and not _is_offscreen():
                QMessageBox.information(self, "AI 深度复核综述", summary)

        self._start_worker(
            _ai_job,
            on_success=_on_ai_done,
            on_done=lambda: self.review_view.set_busy(False),
        )

    # ------------------------------------------------------------------
    # Template vs. Vendor Diff
    # ------------------------------------------------------------------
    def load_sample_diff_pair(self, auto_compare: bool = True) -> None:
        tpl_path = get_resource_path(SAMPLE_TEMPLATE_REL)
        vnd_path = get_resource_path(SAMPLE_VENDOR_REL)
        if not tpl_path.exists() or not vnd_path.exists():
            msg = f"未找到内置示例合同：\n{tpl_path}\n{vnd_path}"
            self._show_status(msg)
            if not _is_offscreen():
                QMessageBox.warning(self, "示例文件缺失", msg)
            return
        self.diff_view.set_file_paths(str(tpl_path), str(vnd_path))
        if auto_compare:
            self.run_diff(str(tpl_path), str(vnd_path))

    def run_diff(self, template_path: str, vendor_path: str) -> None:
        self.diff_view.set_busy(True)
        self._show_status("正在执行模板与供应商修改稿逐段比对及风险研判...")

        rules = list(self.active_rules)

        def _diff_job(tpl: str, vnd: str) -> list[DiffChange]:
            tpl_doc = annotate_clauses(parse_contract(tpl))
            vnd_doc = annotate_clauses(parse_contract(vnd))
            changes = compare_contracts(tpl_doc, vnd_doc)
            return self.rule_engine.assess_diff_risk(changes, rules=rules)

        def _on_diff_done(changes: list[DiffChange]) -> None:
            self.diff_view.set_diff_changes(changes)
            if self.current_report is not None:
                self.current_report.diff_changes = changes
            self.settings["last_template_path"] = template_path
            try:
                storage.save_settings(self.settings)
            except Exception:  # noqa: BLE001
                pass
            diff_cnt = sum(1 for c in changes if c.change_type != "equal")
            high_cnt = sum(1 for c in changes if c.change_type != "equal" and c.risk_level == RiskLevel.HIGH)
            self._show_status(f"模板比对完成：共发现 {diff_cnt} 处差异条款，其中高风险改动 {high_cnt} 处。")

        self._start_worker(
            _diff_job,
            template_path,
            vendor_path,
            on_success=_on_diff_done,
            on_done=lambda: self.diff_view.set_busy(False),
        )

    def _on_import_diff_findings(self, changes: list[DiffChange]) -> None:
        report = self._ensure_report()
        report.diff_changes = list(self.diff_view._changes)
        existing_keys = {(f.source, f.paragraph_index, f.matched_text[:40]) for f in report.findings}
        added = 0
        for ch in changes:
            risk = ch.risk_level or RiskLevel.MEDIUM
            snippet = ch.vendor_text or ch.template_text
            key = ("diff", ch.vendor_index, snippet[:40])
            if key in existing_keys:
                continue
            existing_keys.add(key)

            change_cn = {"modified": "修改", "added": "新增", "deleted": "删除"}.get(ch.change_type, ch.change_type)
            finding = ReviewFinding(
                id=f"DIFF-{uuid.uuid4().hex[:8].upper()}",
                rule_id="DIFF-CHECK",
                rule_name=f"供应商{change_cn}标准模板条款（{risk.value}）",
                category="模板偏离风险",
                risk_level=risk,
                paragraph_index=ch.vendor_index,
                section="模板比对差异",
                matched_text=snippet[:180],
                context_text=f"【原模板】{ch.template_text or '无'}\n【供应商稿】{ch.vendor_text or '（已删除）'}",
                issue_summary=ch.risk_reason or f"供应商对标准框架模板条款进行了{change_cn}，可能弱化买方保护。",
                legal_basis="集采标准框架协议偏离管控要求：偏离我方标准红线条款须经审批或转专职法务复核。",
                suggestion="建议要求供应商恢复我方标准集采框架协议模板原文；如确需调整，请记录商业理由并转法务审核。",
                sample_clause=ch.template_text or "",
                escalate_to_legal=(risk == RiskLevel.HIGH),
                status="待处理",
                source="diff",
            )
            report.findings.append(finding)
            added += 1

        needs_esc, reasons, recommendation = self.rule_engine.evaluate_escalation(
            report.findings, report.checklist
        )
        report.needs_legal_escalation = needs_esc
        report.escalation_reasons = reasons
        report.overall_recommendation = recommendation

        self.review_view.set_report(report)
        self.switch_view(0)
        self._show_status(f"已将 {added} 条高/中风险模板差异导入当前审查报告。")

    # ------------------------------------------------------------------
    # Checklist Actions
    # ------------------------------------------------------------------
    def run_auto_prefill_checklist(self) -> None:
        if self.current_report is None:
            if not _is_offscreen():
                QMessageBox.information(self, "提示", "请先在「合同智能审查」载入并扫描一份合同后再自动预填。")
            return
        updated = auto_prefill_checklist(
            self.current_doc,
            self.current_report.findings,
            self.current_report.checklist,
            overwrite_existing=True,
        )
        self.current_report.checklist = updated
        self.checklist_view.set_checklist(updated)
        self._on_finding_or_checklist_changed()
        self._show_status("已根据合同扫描结果自动预填兼职法审自检清单，请采购经办人逐项复核确认。")

    def _on_reset_checklist(self) -> None:
        fresh = get_default_checklist()
        if self.current_report is not None:
            self.current_report.checklist = fresh
        self.checklist_view.set_checklist(fresh)
        self._on_finding_or_checklist_changed()
        self._show_status("已重置自检清单。")

    # ------------------------------------------------------------------
    # Rules & Settings
    # ------------------------------------------------------------------
    def _on_rules_changed(self, updated_rules: list[ReviewRule]) -> None:
        self.active_rules = list(updated_rules)

    def _open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self.settings, test_connection_fn=test_connection, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.settings = storage.save_settings(dlg.get_settings())
            self.review_view.set_defaults(
                str(self.settings.get("reviewer_name", "")),
                str(self.settings.get("default_category", "集采框架协议")),
            )
            self._show_status("系统设置与 AI 配置已保存。")

    # ------------------------------------------------------------------
    # Save, Export & History Reopen
    # ------------------------------------------------------------------
    def _on_save_report(self) -> None:
        if self.current_report is None:
            QMessageBox.information(self, "提示", "当前没有可保存的审查结果，请先载入并扫描合同。")
            return
        supplier, reviewer, category = self.review_view.get_metadata()
        self.current_report.supplier_name = supplier
        self.current_report.reviewer_name = reviewer
        self.current_report.contract_category = category
        self.current_report.checklist = self.checklist_view.get_checklist()
        report_id = storage.save_report(self.current_report)
        self.history_view.refresh_history()
        self._show_status(f"审查记录已保存到本地历史库（编号：{report_id}）。")

    def _on_export_requested(self, kind: str) -> None:
        if self.current_report is None:
            QMessageBox.information(self, "提示", "请先载入并扫描合同后再导出审查成果。")
            return
        self.run_export(kind, report=self.current_report, doc=self.current_doc)

    def run_export(
        self,
        kind: str,
        report: Optional[ReviewReport] = None,
        doc: Optional[ContractDocument] = None,
        output_path: Optional[str] = None,
    ) -> None:
        target_report = report or self.current_report
        if target_report is None:
            return
        target_doc = doc if doc is not None else self.current_doc

        stem = Path(target_report.contract_name or "集采框架协议").stem
        if kind == "annotated_docx":
            if target_doc is None:
                QMessageBox.warning(self, "无法导出批注版", "当前未载入合同原文文件，请重新打开原合同后再导出批注版。")
                return
            default_name = f"{stem}_法审批注版.docx"
            file_filter = "Word 文档 (*.docx)"
        elif kind == "report_docx":
            default_name = f"{stem}_集采法审意见书.docx"
            file_filter = "Word 文档 (*.docx)"
        else:
            default_name = f"{stem}_法审底稿.xlsx"
            file_filter = "Excel 工作簿 (*.xlsx)"

        if not output_path:
            output_path, _ = QFileDialog.getSaveFileName(self, "选择导出保存路径", default_name, file_filter)
            if not output_path:
                return

        self.review_view.set_busy(True)
        self._show_status(f"正在生成导出文件：{Path(output_path).name} ...")

        def _export_job() -> str:
            if kind == "annotated_docx":
                assert target_doc is not None
                return export_annotated_docx(target_doc, target_report, output_path)
            if kind == "report_docx":
                return export_review_report_docx(target_report, output_path)
            return export_findings_excel(target_report, output_path)

        def _on_exported(saved_path: str) -> None:
            self._show_status(f"导出成功：{saved_path}", 10000)
            if not _is_offscreen():
                QMessageBox.information(self, "导出成功", f"文件已成功导出至：\n{saved_path}")

        self._start_worker(
            _export_job,
            on_success=_on_exported,
            on_done=lambda: self.review_view.set_busy(False),
        )

    def _on_reopen_history_report(self, report_id: str) -> None:
        loaded = storage.load_report(report_id)
        if loaded is None:
            QMessageBox.warning(self, "记录不存在", "未能从本地数据库加载该条历史记录。")
            return

        self.current_report = loaded
        self.checklist_view.set_checklist(loaded.checklist or get_default_checklist())
        if loaded.diff_changes:
            self.diff_view.set_diff_changes(loaded.diff_changes)

        if loaded.contract_path and Path(loaded.contract_path).exists():
            self._show_status(f"正在重新载入历史合同《{loaded.contract_name}》...")
            self._start_worker(
                lambda p: annotate_clauses(parse_contract(p)),
                loaded.contract_path,
                on_success=lambda d: self._finish_reopen(d, loaded),
                on_error=lambda _err: self._finish_reopen(None, loaded),
            )
        else:
            self._finish_reopen(None, loaded)

    def _finish_reopen(self, doc: Optional[ContractDocument], report: ReviewReport) -> None:
        self.current_doc = doc
        self.review_view.set_document(doc)
        self.review_view.set_report(report)
        self.switch_view(0)
        if doc is None:
            self._show_status(f"已恢复历史审查报告《{report.contract_name}》（原合同文件未在原路径找到，仅展示审查记录）。")
        else:
            self._show_status(f"已恢复历史审查报告及合同正文：《{report.contract_name}》。")

    def _on_export_history_report(self, report_id: str, kind: str) -> None:
        loaded = storage.load_report(report_id)
        if loaded is None:
            QMessageBox.warning(self, "记录不存在", "未能加载该条历史审查记录。")
            return
        self.run_export(kind, report=loaded, doc=None)
