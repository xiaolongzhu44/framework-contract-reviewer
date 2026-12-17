"""Unit tests for src.io_handlers (parser, diff engine, report exporters, LLM client)."""

from __future__ import annotations

import io
import json
import socket
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from docx import Document
from openpyxl import load_workbook

from src.io_handlers import (
    LLMClientError,
    ai_review_clause,
    ai_review_contract_summary,
    compare_contracts,
    export_annotated_docx,
    export_findings_excel,
    export_review_report_docx,
    parse_contract,
    render_inline_diff_html,
    summarize_diff,
    test_connection,
)
from src.models import (
    ChecklistItem,
    ContractDocument,
    ContractParagraph,
    DiffChange,
    ReviewFinding,
    ReviewReport,
    RiskLevel,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_STD = PROJECT_ROOT / "sample_contracts" / "01_我方标准集采框架协议模板.docx"
SAMPLE_VND = PROJECT_ROOT / "sample_contracts" / "02_供应商回传修改版_含典型风险.docx"


def _make_sample_docx(path: Path) -> Path:
    doc = Document()
    doc.add_heading("第一条 价格与税费", level=2)
    doc.add_paragraph("1.1 价格表如下，均为含13%增值税专用发票价格。")
    table = doc.add_table(rows=2, cols=3)
    table.rows[0].cells[0].text = "物料编码"
    table.rows[0].cells[1].text = "单价"
    table.rows[0].cells[2].text = "税率"
    table.rows[1].cells[0].text = "MAT-001"
    table.rows[1].cells[1].text = "100.00"
    table.rows[1].cells[2].text = "6%普票"
    doc.add_heading("第二条 违约责任", level=2)
    doc.add_paragraph("2.1 乙方累计赔偿责任上限不超过订单金额的5%。")
    doc.save(str(path))
    return path


def _make_sample_report(contract_path: str, contract_name: str = "测试集采框架协议.docx") -> ReviewReport:
    return ReviewReport(
        id="RPT-TEST-001",
        created_at="2026-04-16 10:00:00",
        contract_name=contract_name,
        contract_path=contract_path,
        reviewer_name="王采购",
        supplier_name="盛达工业精密设备有限公司",
        contract_category="集采框架协议",
        findings=[
            ReviewFinding(
                id="F-001",
                rule_id="R-CAP",
                rule_name="供应商赔偿责任设上限",
                category="违约与责任限制",
                risk_level=RiskLevel.HIGH,
                paragraph_index=5,
                section="第二条 违约责任",
                matched_text="累计赔偿责任上限不超过订单金额的5%",
                context_text="2.1 乙方累计赔偿责任上限不超过订单金额的5%。",
                issue_summary="供应商将赔偿上限限制在5%，严重削弱甲方质量及断供索赔保障。",
                legal_basis="《民法典》第五百八十四条完全赔偿原则",
                suggestion="删除赔偿责任上限，或至少提高至累计订单总额100%且不限制重大过失/侵权责任。",
                sample_clause="乙方应全额赔偿因违约给甲方造成的全部直接及可预见损失，不设赔偿上限。",
                escalate_to_legal=True,
                status="转法务",
                reviewer_note="供应商坚持保留上限，须专职法务介入。",
                source="rule",
            ),
            ReviewFinding(
                id="F-002",
                rule_id="R-TAX",
                rule_name="附件税率与正文不一致",
                category="价格与税费机制",
                risk_level=RiskLevel.MEDIUM,
                paragraph_index=3,
                section="第一条 价格与税费",
                matched_text="6%普票",
                context_text="MAT-001 | 100.00 | 6%普票",
                issue_summary="表格注明6%普票，与正文13%专票冲突。",
                legal_basis="增值税抵扣合规要求",
                suggestion="统一修改为13%增值税专用发票。",
                sample_clause="全部货物均开具13%增值税专用发票。",
                escalate_to_legal=False,
                status="待处理",
                reviewer_note="",
                source="rule",
            ),
            ReviewFinding(
                id="F-003",
                rule_id="R-MISSING-BRIBE",
                rule_name="缺失廉洁反商业贿赂条款",
                category="知产保密与合规",
                risk_level=RiskLevel.HIGH,
                paragraph_index=-1,
                section="全文缺失条款",
                matched_text="",
                context_text="",
                issue_summary="合同未包含廉洁自律与反商业贿赂条款。",
                legal_basis="集团集中采购内控红线制度",
                suggestion="补充标准廉洁条款并约定高额违约金及黑名单机制。",
                sample_clause="乙方严禁向甲方员工提供任何回扣、礼金或不正当利益。",
                escalate_to_legal=True,
                status="待处理",
                reviewer_note="",
                source="rule",
            ),
        ],
        checklist=[
            ChecklistItem(
                id="CK-01",
                category="框架性质与采购量",
                title="确认无保底采购量/排他性承诺",
                guidance="核实合同明确不承诺最低采购额且非排他。",
                redline=True,
                checked=True,
                result="通过",
                note="已核实无保底量。",
            ),
            ChecklistItem(
                id="CK-02",
                category="违约与责任限制",
                title="核查供应商是否设置赔偿责任上限",
                guidance="不得接受低于100%的赔偿上限。",
                redline=True,
                checked=True,
                result="存在风险",
                note="第2.1条存在5%上限。",
            ),
        ],
        diff_changes=[
            DiffChange(
                change_type="equal",
                template_index=0,
                vendor_index=0,
                template_text="第一条 价格与税费",
                vendor_text="第一条 价格与税费",
            ),
            DiffChange(
                change_type="modified",
                template_index=1,
                vendor_index=1,
                template_text="本协议不对乙方违约损害赔偿设定责任上限。",
                vendor_text="乙方累计赔偿责任上限不超过订单金额的5%。",
                risk_level=RiskLevel.HIGH,
                risk_reason="供应商新增5%赔偿责任上限红线",
            ),
            DiffChange(
                change_type="deleted",
                template_index=2,
                vendor_index=-1,
                template_text="第九条 廉洁自律与反商业贿赂条款",
                vendor_text="",
                risk_level=RiskLevel.HIGH,
                risk_reason="供应商删除了廉洁反商业贿赂条款",
            ),
        ],
        overall_recommendation="触发红线-必须转专职法务复核",
        needs_legal_escalation=True,
        escalation_reasons=[
            "触发红线：供应商赔偿责任设上限（5%）",
            "触发红线：缺失廉洁反商业贿赂条款",
        ],
        summary_notes="建议退回供应商按批注修改，并同步提交专职法务复核。",
    )


# ---------------------------------------------------------------------------
# 1. Document Parser Tests
# ---------------------------------------------------------------------------


def test_parse_docx_with_tables_and_order(tmp_path: Path) -> None:
    docx_path = _make_sample_docx(tmp_path / "sample.docx")
    doc = parse_contract(str(docx_path))

    assert doc.file_type == "docx"
    assert doc.file_name == "sample.docx"
    assert doc.metadata["table_count"] == 1
    assert doc.metadata["is_scanned_pdf"] is False

    texts = [p.text for p in doc.paragraphs]
    assert texts == [
        "第一条 价格与税费",
        "1.1 价格表如下，均为含13%增值税专用发票价格。",
        "物料编码 | 单价 | 税率",
        "MAT-001 | 100.00 | 6%普票",
        "第二条 违约责任",
        "2.1 乙方累计赔偿责任上限不超过订单金额的5%。",
    ]
    assert doc.paragraphs[0].is_heading is True
    assert doc.paragraphs[3].section == "第一条 价格与税费"
    assert doc.paragraphs[5].section == "第二条 违约责任"


def test_parse_txt_utf8_and_gb18030(tmp_path: Path) -> None:
    utf8_file = tmp_path / "utf8.txt"
    utf8_file.write_text("第一条 总则\n本协议不承诺最低采购量。\n", encoding="utf-8")
    doc_u = parse_contract(str(utf8_file))
    assert doc_u.file_type == "txt"
    assert len(doc_u.paragraphs) == 2
    assert "最低采购量" in doc_u.full_text

    gb_file = tmp_path / "gbk.txt"
    gb_file.write_bytes("第一条 结算\n甲方在收到13%增值税专票后60日内付款。\n".encode("gb18030"))
    doc_g = parse_contract(str(gb_file))
    assert doc_g.metadata["encoding"] in ("gb18030", "gbk")
    assert "增值税专票" in doc_g.full_text


def test_parse_pdf_text_and_scanned_detection(tmp_path: Path) -> None:
    fake_pdf = tmp_path / "contract.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")

    # Case A: normal text PDF
    page1 = MagicMock()
    page1.extract_text.return_value = "第一条 合作范围\n1.1 甲方不承诺保底采购量，协议有效期为一年。"
    page2 = MagicMock()
    page2.extract_text.return_value = "第二条 争议解决\n2.1 协商不成的，向甲方所在地人民法院提起诉讼。"
    mock_reader = MagicMock()
    mock_reader.pages = [page1, page2]

    with patch("src.io_handlers.doc_parser.PdfReader", return_value=mock_reader):
        doc = parse_contract(str(fake_pdf))

    assert doc.file_type == "pdf"
    assert doc.metadata["is_scanned_pdf"] is False
    assert doc.metadata["page_count"] == 2
    assert any(p.page == 1 for p in doc.paragraphs)
    assert any(p.page == 2 for p in doc.paragraphs)

    # Case B: scanned (nearly empty) PDF
    empty_page = MagicMock()
    empty_page.extract_text.return_value = "   \n "
    scanned_reader = MagicMock()
    scanned_reader.pages = [empty_page, empty_page]

    with patch("src.io_handlers.doc_parser.PdfReader", return_value=scanned_reader):
        scanned_doc = parse_contract(str(fake_pdf))

    assert scanned_doc.metadata["is_scanned_pdf"] is True
    assert "扫描件" in scanned_doc.metadata.get("warning", "")


def test_parse_doc_raises_helpful_chinese_error(tmp_path: Path) -> None:
    legacy_doc = tmp_path / "old_contract.doc"
    legacy_doc.write_bytes(b"fake legacy doc")
    with pytest.raises(ValueError, match=r"\.docx"):
        parse_contract(str(legacy_doc))

    with pytest.raises(FileNotFoundError):
        parse_contract(str(tmp_path / "missing.docx"))


# ---------------------------------------------------------------------------
# 2. Diff Engine Tests
# ---------------------------------------------------------------------------


def test_compare_contracts_and_inline_html() -> None:
    tpl = ContractDocument(
        file_path="tpl.docx",
        file_name="tpl.docx",
        file_type="docx",
        paragraphs=[
            ContractParagraph(0, "第一条 框架性质"),
            ContractParagraph(1, "1.1 本协议不承诺最低采购量。"),
            ContractParagraph(2, "第二条 廉洁条款"),
            ContractParagraph(3, "2.1 乙方严禁商业贿赂。"),
            ContractParagraph(4, "第三条 争议解决"),
            ContractParagraph(5, "3.1 向甲方所在地人民法院提起诉讼。"),
        ],
    )
    vnd = ContractDocument(
        file_path="vnd.docx",
        file_name="vnd.docx",
        file_type="docx",
        paragraphs=[
            ContractParagraph(0, "第一条  框架性质"),  # whitespace difference only
            ContractParagraph(1, "1.1 甲方承诺最低采购量500万元。"),
            ContractParagraph(2, "第二条 争议解决"),  # renumbered after deleting 廉洁条款
            ContractParagraph(3, "3.1 向乙方所在地人民法院提起诉讼。"),
            ContractParagraph(4, "4.1 新增：甲方逾期付款乙方有权停供。"),
        ],
    )

    changes = compare_contracts(tpl, vnd)
    types = [c.change_type for c in changes]
    assert "equal" in types
    assert "modified" in types
    assert "deleted" in types
    assert "added" in types

    deleted_texts = [c.template_text for c in changes if c.change_type == "deleted"]
    assert any("廉洁" in t for t in deleted_texts)

    summary = summarize_diff(changes)
    assert summary["deleted"] >= 1
    assert summary["modified"] >= 1
    assert summary["total_changes"] >= 3

    html_diff = render_inline_diff_html("向甲方所在地<法院>诉讼", "向乙方所在地<法院>诉讼")
    assert "line-through" in html_diff
    assert "underline" in html_diff
    assert "&lt;法院&gt;" in html_diff
    assert ">甲</span>" in html_diff and ">乙</span>" in html_diff


@pytest.mark.skipif(
    not (SAMPLE_STD.exists() and SAMPLE_VND.exists()),
    reason="Sample contracts not present",
)
def test_parse_and_diff_real_sample_contracts() -> None:
    std_doc = parse_contract(str(SAMPLE_STD))
    vnd_doc = parse_contract(str(SAMPLE_VND))

    assert std_doc.metadata["table_count"] == 1
    assert vnd_doc.metadata["table_count"] == 1
    assert any("13%专票" in p.text for p in std_doc.paragraphs)
    assert any("6%普票另计" in p.text for p in vnd_doc.paragraphs)

    changes = compare_contracts(std_doc, vnd_doc)
    summary = summarize_diff(changes)
    assert summary["modified"] >= 10
    deleted_texts = [c.template_text for c in changes if c.change_type == "deleted"]
    assert any("廉洁" in t for t in deleted_texts)


# ---------------------------------------------------------------------------
# 3. Export Tests (Annotated DOCX, Formal Report DOCX, Excel XLSX)
# ---------------------------------------------------------------------------


def test_export_annotated_docx_from_docx_and_txt(tmp_path: Path) -> None:
    src_docx = _make_sample_docx(tmp_path / "src.docx")
    parsed = parse_contract(str(src_docx))
    report = _make_sample_report(str(src_docx), "src.docx")

    out_path = tmp_path / "out_annotated.docx"
    saved = export_annotated_docx(parsed, report, str(out_path))
    assert Path(saved).exists() and Path(saved).stat().st_size > 0

    reopened = Document(saved)
    all_text = "\n".join(p.text for p in reopened.paragraphs)
    assert "[法审风险-高风险] 供应商赔偿责任设上限" in all_text
    assert "[表格条款] [法审风险-中风险] 附件税率与正文不一致" in all_text
    assert "总体法审意见与缺失条款摘要" in all_text
    assert "红线预警" in all_text

    # Also test fallback path for non-docx (txt) source
    txt_doc = ContractDocument(
        file_path=str(tmp_path / "plain.txt"),
        file_name="plain.txt",
        file_type="txt",
        paragraphs=parsed.paragraphs,
    )
    out_txt_annotated = tmp_path / "out_txt_annotated.docx"
    saved2 = export_annotated_docx(txt_doc, report, str(out_txt_annotated))
    reopened2 = Document(saved2)
    assert any("供应商赔偿责任设上限" in p.text for p in reopened2.paragraphs)


def test_export_review_report_docx(tmp_path: Path) -> None:
    report = _make_sample_report("C:/fake/vendor.docx", "供应商回传修改版.docx")
    out_path = tmp_path / "formal_report.docx"
    saved = export_review_report_docx(report, str(out_path))
    assert Path(saved).exists() and Path(saved).stat().st_size > 0

    doc = Document(saved)
    full_para_text = "\n".join(p.text for p in doc.paragraphs)
    assert "集采框架协议兼职法审意见书" in full_para_text
    assert "红线预警" in full_para_text
    # Metadata + KPI + Findings + Checklist + Diff = 5 tables
    assert len(doc.tables) == 5
    findings_table_text = "\n".join(
        cell.text for row in doc.tables[2].rows for cell in row.cells
    )
    assert "供应商赔偿责任设上限" in findings_table_text
    assert "缺失廉洁反商业贿赂条款" in findings_table_text


def test_export_findings_excel(tmp_path: Path) -> None:
    report = _make_sample_report("C:/fake/vendor.docx", "供应商回传修改版.docx")
    out_path = tmp_path / "findings.xlsx"
    saved = export_findings_excel(report, str(out_path))
    assert Path(saved).exists() and Path(saved).stat().st_size > 0

    wb = load_workbook(saved)
    assert wb.sheetnames == ["法审汇总", "风险问题清单", "自检清单", "模板比对差异"]

    ws_find = wb["风险问题清单"]
    assert ws_find.max_row == 1 + len(report.findings)
    assert ws_find.cell(row=2, column=2).value == "高风险"
    assert ws_find.cell(row=2, column=4).value in ("供应商赔偿责任设上限", "缺失廉洁反商业贿赂条款")

    ws_chk = wb["自检清单"]
    assert ws_chk.max_row == 1 + len(report.checklist)

    ws_diff = wb["模板比对差异"]
    # Only non-equal diffs exported (2 of 3)
    assert ws_diff.max_row == 1 + 2


# ---------------------------------------------------------------------------
# 4. Mocked LLM Client Tests
# ---------------------------------------------------------------------------


def _mock_urlopen_json(payload: dict) -> MagicMock:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = raw
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def test_llm_test_connection_success_and_error() -> None:
    ok_resp = _mock_urlopen_json(
        {"choices": [{"message": {"content": "OK"}}]}
    )
    with patch("urllib.request.urlopen", return_value=ok_resp):
        ok, msg = test_connection("https://api.example.com/v1", "sk-test", "gpt-4o-mini")
    assert ok is True
    assert "连接成功" in msg

    http_401 = urllib.error.HTTPError(
        url="https://api.example.com/v1/chat/completions",
        code=401,
        msg="Unauthorized",
        hdrs=None,
        fp=io.BytesIO(b'{"error":{"message":"invalid api key"}}'),
    )
    with patch("urllib.request.urlopen", side_effect=http_401):
        ok2, msg2 = test_connection("https://api.example.com/v1", "sk-bad", "gpt-4o-mini")
    assert ok2 is False
    assert "401" in msg2


def test_llm_ai_review_clause_and_summary() -> None:
    clause_json = {
        "findings": [
            {
                "rule_name": "单方涨价权风险",
                "category": "价格与税费机制",
                "risk_level": "高风险",
                "matched_text": "乙方有权提前7日通知后单方上调价格",
                "issue_summary": "允许供应商单方涨价，破坏集采锁价目的。",
                "legal_basis": "《民法典》第五百四十三条协商一致变更原则",
                "suggestion": "删除单方调价条款，要求调价必须双方书面协商一致。",
                "sample_clause": "未经甲方书面同意，乙方不得以任何理由上调本协议价格。",
                "escalate_to_legal": True,
            }
        ]
    }
    fenced_content = f"```json\n{json.dumps(clause_json, ensure_ascii=False)}\n```"
    resp = _mock_urlopen_json({"choices": [{"message": {"content": fenced_content}}]})

    # Test with storage.py-style keys (llm_base_url / llm_api_key / llm_model)
    cfg = {
        "llm_base_url": "https://api.example.com/v1/",
        "llm_api_key": "sk-123",
        "llm_model": "gpt-4o-mini",
    }
    with patch("urllib.request.urlopen", return_value=resp):
        findings = ai_review_clause(
            "乙方有权提前7日通知后单方上调价格。",
            section="第三条 价格机制",
            config=cfg,
            paragraph_index=8,
        )

    assert len(findings) == 1
    assert findings[0].risk_level == RiskLevel.HIGH
    assert findings[0].source == "ai"
    assert findings[0].paragraph_index == 8
    assert findings[0].escalate_to_legal is True

    # Test summary
    sum_resp = _mock_urlopen_json(
        {"choices": [{"message": {"content": "1. 总体结论：触发红线，建议退回修改并转专职法务复核。"}}]}
    )
    doc = ContractDocument("a.docx", "a.docx", "docx", [ContractParagraph(0, "合同正文")])
    with patch("urllib.request.urlopen", return_value=sum_resp):
        summary = ai_review_contract_summary(doc, findings, cfg)
    assert "红线" in summary

    # Test timeout handling
    timeout_err = urllib.error.URLError(socket.timeout("timed out"))
    with patch("urllib.request.urlopen", side_effect=timeout_err):
        with pytest.raises(LLMClientError, match="超时"):
            ai_review_clause("测试条款", "第一条", cfg)
