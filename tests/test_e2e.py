"""End-to-end verification tests for 集采框架协议兼职法审助手."""
from __future__ import annotations

from pathlib import Path
import docx
import openpyxl
import pytest

from src.io_handlers import (
    compare_contracts,
    export_annotated_docx,
    export_findings_excel,
    export_review_report_docx,
    parse_contract,
    render_inline_diff_html,
)
from src.models import ReviewReport, RiskLevel
from src.rules import RuleEngine, auto_prefill_checklist, get_default_checklist
from src.storage import (
    delete_report,
    list_reports,
    load_custom_rules,
    load_report,
    load_settings,
    save_custom_rules,
    save_report,
    save_settings,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_TEMPLATE = PROJECT_ROOT / "sample_contracts" / "01_我方标准集采框架协议模板.docx"
SAMPLE_VENDOR = PROJECT_ROOT / "sample_contracts" / "02_供应商回传修改版_含典型风险.docx"


def test_e2e_standard_template_clean_no_escalation():
    assert SAMPLE_TEMPLATE.exists(), f"Missing sample template: {SAMPLE_TEMPLATE}"
    doc = parse_contract(str(SAMPLE_TEMPLATE))
    assert len(doc.paragraphs) >= 30

    engine = RuleEngine()
    rules = engine.load_rules()
    assert len(rules) >= 45

    findings = engine.analyze(doc, rules)
    high_findings = [f for f in findings if f.risk_level == RiskLevel.HIGH]
    medium_findings = [f for f in findings if f.risk_level == RiskLevel.MEDIUM]
    assert len(high_findings) == 0, f"Unexpected HIGH false positives: {[f.rule_name for f in high_findings]}"
    assert len(medium_findings) <= 2, f"Too many MEDIUM false positives: {[f.rule_name for f in medium_findings]}"

    checklist = auto_prefill_checklist(doc, findings, get_default_checklist())
    assert len(checklist) >= 18
    needs_esc, reasons, rec = engine.evaluate_escalation(findings, checklist)
    assert needs_esc is False, f"Standard template falsely triggered escalation: {reasons}"
    assert "通过" in rec


def test_e2e_vendor_risky_contract_catches_traps_and_escalates():
    assert SAMPLE_VENDOR.exists(), f"Missing sample vendor contract: {SAMPLE_VENDOR}"
    doc = parse_contract(str(SAMPLE_VENDOR))
    assert len(doc.paragraphs) >= 30

    engine = RuleEngine()
    rules = engine.load_rules()
    findings = engine.analyze(doc, rules)
    rule_names = " | ".join(f.rule_name for f in findings)

    expected_keywords = [
        "保底",
        "排他",
        "单方涨价",
        "自动续期",
        "责任上限",
        "间接损失",
        "管辖",
        "廉洁",
        "空白占位符",
        "单方停供",
        "连带保证",
        "不一致",
    ]
    for kw in expected_keywords:
        assert kw in rule_names, f"Expected vendor trap keyword '{kw}' not found in findings: {rule_names}"

    checklist = auto_prefill_checklist(doc, findings, get_default_checklist())
    needs_esc, reasons, rec = engine.evaluate_escalation(findings, checklist)
    assert needs_esc is True
    assert len(reasons) >= 5
    assert "法务" in rec


def test_e2e_template_vs_vendor_diff_and_risk_tagging():
    d1 = parse_contract(str(SAMPLE_TEMPLATE))
    d2 = parse_contract(str(SAMPLE_VENDOR))
    diffs = compare_contracts(d1, d2)
    assert any(c.change_type == "modified" for c in diffs)
    assert any(c.change_type == "deleted" for c in diffs)

    engine = RuleEngine()
    tagged = engine.assess_diff_risk(diffs, engine.load_rules())
    high_diffs = [c for c in tagged if c.risk_level == RiskLevel.HIGH]
    assert len(high_diffs) >= 8, f"Expected >= 8 HIGH risk diffs, got {len(high_diffs)}"

    sample_mod = next(c for c in high_diffs if c.change_type == "modified")
    html = render_inline_diff_html(sample_mod.template_text, sample_mod.vendor_text)
    assert "<" in html and len(html) > 0


def test_e2e_all_three_exports_and_storage_roundtrip(tmp_path: Path):
    d1 = parse_contract(str(SAMPLE_TEMPLATE))
    d2 = parse_contract(str(SAMPLE_VENDOR))
    engine = RuleEngine()
    rules = engine.load_rules()
    findings = engine.analyze(d2, rules)
    checklist = auto_prefill_checklist(d2, findings, get_default_checklist())
    diffs = engine.assess_diff_risk(compare_contracts(d1, d2), rules)
    needs_esc, reasons, rec = engine.evaluate_escalation(findings, checklist)

    report = ReviewReport(
        id=ReviewReport.new_id(),
        created_at=ReviewReport.now_iso(),
        contract_name=d2.file_name,
        contract_path=str(SAMPLE_VENDOR),
        reviewer_name="王采购（兼职法审）",
        supplier_name="华星机电设备有限公司",
        findings=findings,
        checklist=checklist,
        diff_changes=diffs,
        overall_recommendation=rec,
        needs_legal_escalation=needs_esc,
        escalation_reasons=reasons,
        summary_notes="端到端验证测试备注",
    )

    # 1. Annotated docx
    out_ann = tmp_path / "批注版.docx"
    export_annotated_docx(d2, report, str(out_ann))
    assert out_ann.exists() and out_ann.stat().st_size > 10_000
    ann_doc = docx.Document(str(out_ann))
    ann_text = "\n".join(p.text for p in ann_doc.paragraphs)
    assert "法审风险" in ann_text or "高风险" in ann_text

    # 2. Formal review report docx
    out_rep = tmp_path / "法审意见书.docx"
    export_review_report_docx(report, str(out_rep))
    assert out_rep.exists() and out_rep.stat().st_size > 10_000
    rep_doc = docx.Document(str(out_rep))
    rep_text = "\n".join(p.text for p in rep_doc.paragraphs) + "\n" + "\n".join(
        cell.text for t in rep_doc.tables for row in t.rows for cell in row.cells
    )
    assert "兼职法审意见书" in rep_text
    assert "华星机电设备有限公司" in rep_text
    assert "专职法务" in rep_text

    # 3. Excel workbook
    out_xls = tmp_path / "底稿.xlsx"
    export_findings_excel(report, str(out_xls))
    assert out_xls.exists() and out_xls.stat().st_size > 8_000
    wb = openpyxl.load_workbook(str(out_xls))
    assert set(["法审汇总", "风险问题清单", "自检清单", "模板比对差异"]).issubset(set(wb.sheetnames))
    assert wb["风险问题清单"].max_row == len(findings) + 1
    assert wb["自检清单"].max_row == len(checklist) + 1
    assert wb["模板比对差异"].max_row >= 2

    # 4. Storage round-trip
    data_dir = tmp_path / "userdata"
    save_report(report, data_dir=data_dir)
    listed = list_reports(data_dir=data_dir)
    assert len(listed) == 1 and listed[0]["id"] == report.id
    loaded = load_report(report.id, data_dir=data_dir)
    assert loaded is not None
    assert loaded.contract_name == report.contract_name
    assert len(loaded.findings) == len(report.findings)
    assert loaded.needs_legal_escalation is True
    assert delete_report(report.id, data_dir=data_dir) is True
    assert list_reports(data_dir=data_dir) == []

    # Settings & custom rules round-trip
    settings = load_settings(data_dir=data_dir)
    settings["reviewer_name"] = "李法审"
    save_settings(settings, data_dir=data_dir)
    assert load_settings(data_dir=data_dir)["reviewer_name"] == "李法审"

    save_custom_rules([rules[0]], data_dir=data_dir)
    loaded_rules = load_custom_rules(data_dir=data_dir)
    assert len(loaded_rules) == 1 and loaded_rules[0].id == rules[0].id


def test_e2e_pyside6_gui_views_and_exports(tmp_path: Path, monkeypatch):
    import time
    from PySide6.QtWidgets import QMessageBox
    from src.main import create_application

    monkeypatch.setenv("FCR_DATA_DIR", str(tmp_path / "gui_data"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(
        QMessageBox, "information", staticmethod(lambda *a, **kw: QMessageBox.StandardButton.Ok)
    )

    app, win = create_application(["pytest-gui"])
    win.resize(1360, 860)

    def pump(ms: int = 120):
        deadline = time.time() + ms / 1000.0
        while time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)

    def wait_workers(timeout: float = 20.0):
        deadline = time.time() + timeout
        pump(100)
        while win._active_workers and time.time() < deadline:
            app.processEvents()
            time.sleep(0.02)
        pump(150)

    try:
        # 1. Review view: load sample risky contract & scan
        win.load_sample_risky_contract(auto_scan=True)
        wait_workers()
        assert win.current_doc is not None
        assert win.current_report is not None
        assert len(win.current_report.findings) >= 20
        assert win.current_report.needs_legal_escalation is True
        assert win.review_view.findings_table.rowCount() >= 20

        # Select a paragraph-linked finding and verify paragraph jump works
        for r in range(win.review_view.findings_table.rowCount()):
            f = win.review_view._filtered_findings[r]
            if f.paragraph_index >= 0:
                win.review_view.findings_table.selectRow(r)
                pump(100)
                break

        # Save report
        win._on_save_report()
        pump(100)

        # 2. Diff view: load sample pair & compare
        win.switch_view(1)
        win.load_sample_diff_pair(auto_compare=True)
        wait_workers()
        assert win.diff_view.table.rowCount() >= 10
        win.diff_view.table.selectRow(0)
        pump(100)

        # 3. Checklist view: auto-prefill
        win.switch_view(2)
        win.run_auto_prefill_checklist()
        pump(120)
        assert len(win.checklist_view.get_checklist()) >= 18

        # 4. Rules view
        win.switch_view(3)
        pump(100)
        assert win.rules_view.table.rowCount() >= 45

        # 5. History view
        win.switch_view(4)
        pump(100)
        assert win.history_view.table.rowCount() >= 1

        # 6. UI exports
        for kind, fname in [
            ("annotated_docx", "gui_ann.docx"),
            ("report_docx", "gui_rep.docx"),
            ("excel", "gui_xls.xlsx"),
        ]:
            out = tmp_path / fname
            win.run_export(kind, output_path=str(out))
            wait_workers()
            assert out.exists() and out.stat().st_size > 5_000
    finally:
        win.close()
        pump(50)

