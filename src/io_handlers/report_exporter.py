"""Export utilities: annotated .docx, formal legal review report .docx, and Excel .xlsx workbook."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.io_handlers.doc_parser import iter_docx_blocks
from src.models import ContractDocument, DiffChange, ReviewFinding, ReviewReport, RiskLevel

_FONT_CN = "微软雅黑"

# Semantic color palette (Word/Excel hex without '#')
_RISK_STYLE: dict[RiskLevel, dict[str, str]] = {
    RiskLevel.HIGH: {
        "para_fill": "FEE2E2",
        "box_fill": "FFF5F5",
        "border": "DC2626",
        "text": "B91C1C",
        "badge_fill": "FEE2E2",
    },
    RiskLevel.MEDIUM: {
        "para_fill": "FEF3C7",
        "box_fill": "FFFBEB",
        "border": "D97706",
        "text": "B45309",
        "badge_fill": "FEF3C7",
    },
    RiskLevel.LOW: {
        "para_fill": "DBEAFE",
        "box_fill": "EFF6FF",
        "border": "2563EB",
        "text": "1D4ED8",
        "badge_fill": "DBEAFE",
    },
    RiskLevel.INFO: {
        "para_fill": "F1F5F9",
        "box_fill": "F8FAFC",
        "border": "64748B",
        "text": "475569",
        "badge_fill": "F1F5F9",
    },
}

_CHANGE_TYPE_LABELS = {
    "equal": "无变更",
    "modified": "修改",
    "added": "新增",
    "deleted": "删除",
}


def _hex_to_rgb(hex_color: str) -> RGBColor:
    c = hex_color.lstrip("#")
    return RGBColor(int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _set_run_font(
    run: Any,
    size_pt: float = 10.0,
    bold: bool = False,
    color_hex: str | None = None,
    font_name: str = _FONT_CN,
) -> None:
    run.font.name = font_name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:eastAsia"), font_name)
    rfonts.set(qn("w:cs"), font_name)
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color_hex:
        run.font.color.rgb = _hex_to_rgb(color_hex)


def _configure_doc_defaults(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = _FONT_CN
    normal.font.size = Pt(10.5)
    rpr = normal._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), _FONT_CN)
    rfonts.set(qn("w:ascii"), _FONT_CN)
    rfonts.set(qn("w:hAnsi"), _FONT_CN)

    for section in doc.sections:
        section.top_margin = Cm(2.0)
        section.bottom_margin = Cm(2.0)
        section.left_margin = Cm(2.0)
        section.right_margin = Cm(2.0)


def _set_paragraph_shading(paragraph: Paragraph, fill_hex: str) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    for existing in ppr.findall(qn("w:shd")):
        ppr.remove(existing)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    ppr.append(shd)


def _set_paragraph_box_border(
    paragraph: Paragraph,
    left_color: str,
    outer_color: str = "E2E8F0",
) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    for existing in ppr.findall(qn("w:pBdr")):
        ppr.remove(existing)
    pbdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'  <w:left w:val="single" w:sz="24" w:space="6" w:color="{left_color}"/>'
        f'  <w:top w:val="single" w:sz="4" w:space="4" w:color="{outer_color}"/>'
        f'  <w:right w:val="single" w:sz="4" w:space="6" w:color="{outer_color}"/>'
        f'  <w:bottom w:val="single" w:sz="4" w:space="4" w:color="{outer_color}"/>'
        f"</w:pBdr>"
    )
    ppr.append(pbdr)


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    for existing in tcpr.findall(qn("w:shd")):
        tcpr.remove(existing)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    tcpr.append(shd)


def _set_cell_margins(cell: Any, top: int = 80, bottom: int = 80, left: int = 110, right: int = 110) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    for existing in tcpr.findall(qn("w:tcMar")):
        tcpr.remove(existing)
    tcmar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tcMar>"
    )
    tcpr.append(tcmar)


def _set_table_borders(table: Any, color: str = "CBD5E1") -> None:
    tblpr = table._tbl.tblPr
    for existing in tblpr.findall(qn("w:tblBorders")):
        tblpr.remove(existing)
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'  <w:left w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'  <w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'  <w:right w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'  <w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'  <w:insideV w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f"</w:tblBorders>"
    )
    tblpr.append(borders)


def _mark_row_header(row: Any) -> None:
    trpr = row._tr.get_or_add_trPr()
    trpr.append(OxmlElement("w:tblHeader"))


def _mark_row_cant_split(row: Any) -> None:
    trpr = row._tr.get_or_add_trPr()
    trpr.append(OxmlElement("w:cantSplit"))


def _write_cell_text(
    cell: Any,
    text: str,
    size_pt: float = 9.0,
    bold: bool = False,
    color_hex: str = "1E293B",
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
) -> None:
    cell.text = ""
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_margins(cell)
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(1)
    p.paragraph_format.line_spacing = 1.15
    run = p.add_run(text or "")
    _set_run_font(run, size_pt=size_pt, bold=bold, color_hex=color_hex)


def _create_callout_element(parent_doc: Document, finding: ReviewFinding, prefix_tag: str = "") -> Any:
    """Create a standalone XML <w:p> styled as a Word/WPS-compatible legal review callout box."""
    p_elm = OxmlElement("w:p")
    para = Paragraph(p_elm, parent_doc)
    style = _RISK_STYLE.get(finding.risk_level, _RISK_STYLE[RiskLevel.MEDIUM])

    para.paragraph_format.left_indent = Cm(0.5)
    para.paragraph_format.right_indent = Cm(0.3)
    para.paragraph_format.space_before = Pt(3)
    para.paragraph_format.space_after = Pt(5)
    para.paragraph_format.line_spacing = 1.18
    _set_paragraph_shading(para, style["box_fill"])
    _set_paragraph_box_border(para, left_color=style["border"])

    escalate_tag = " 【红线-须转专职法务】" if finding.escalate_to_legal else ""
    header_text = (
        f"{prefix_tag}[法审风险-{finding.risk_level.value}] "
        f"{finding.rule_name}（{finding.category}）{escalate_tag}"
    )
    r_head = para.add_run(header_text)
    _set_run_font(r_head, size_pt=9.5, bold=True, color_hex=style["text"])

    def _append_line(label: str, value: str, color: str = "334155") -> None:
        if not value:
            return
        r_br = para.add_run("\n")
        _set_run_font(r_br, size_pt=9.0)
        r_lbl = para.add_run(f"{label}：")
        _set_run_font(r_lbl, size_pt=9.0, bold=True, color_hex="1E293B")
        r_val = para.add_run(value)
        _set_run_font(r_val, size_pt=9.0, bold=False, color_hex=color)

    _append_line("风险说明", finding.issue_summary)
    _append_line("修改建议", finding.suggestion)
    if finding.sample_clause:
        _append_line("参考条款", finding.sample_clause, color="0F766E")

    meta_parts = [f"处理状态：{finding.status or '待处理'}"]
    if finding.reviewer_note:
        meta_parts.append(f"审阅备注：{finding.reviewer_note}")
    _append_line("审阅记录", " | ".join(meta_parts), color="475569")

    return p_elm


def _sorted_findings(findings: list[ReviewFinding]) -> list[ReviewFinding]:
    return sorted(
        findings,
        key=lambda f: (-f.risk_level.severity_rank, f.paragraph_index, f.rule_id),
    )


def _append_summary_appendix(
    doc: Document,
    report: ReviewReport,
    unanchored_findings: list[ReviewFinding],
) -> None:
    """Append a structured overall review & missing-clause summary section to annotated docx."""
    doc.add_page_break()

    h = doc.add_paragraph()
    h.paragraph_format.space_before = Pt(6)
    h.paragraph_format.space_after = Pt(8)
    r_h = h.add_run("总体法审意见与缺失条款摘要")
    _set_run_font(r_h, size_pt=14, bold=True, color_hex="1E293B")

    counts = report.risk_counts()
    meta_rows = [
        ("合同名称", report.contract_name, "审查日期", report.created_at),
        ("供应商名称", report.supplier_name or "（未填写）", "兼职法审人", report.reviewer_name or "（未填写）"),
        (
            "总体结论",
            report.overall_recommendation or "待确认",
            "转专职法务复核",
            "是（触发红线）" if report.needs_legal_escalation else "否",
        ),
        (
            "风险统计",
            (
                f"共 {len(report.findings)} 项（高风险 {counts['高风险']} / "
                f"中风险 {counts['中风险']} / 低风险 {counts['低风险']} / 提示 {counts['提示']}）"
            ),
            "合同类别",
            report.contract_category or "集采框架协议",
        ),
    ]
    tbl = doc.add_table(rows=len(meta_rows), cols=4)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(tbl)
    for r_idx, (k1, v1, k2, v2) in enumerate(meta_rows):
        row = tbl.rows[r_idx]
        _mark_row_cant_split(row)
        _set_cell_shading(row.cells[0], "F1F5F9")
        _set_cell_shading(row.cells[2], "F1F5F9")
        _write_cell_text(row.cells[0], k1, size_pt=9.0, bold=True)
        _write_cell_text(row.cells[1], v1, size_pt=9.0)
        _write_cell_text(row.cells[2], k2, size_pt=9.0, bold=True)
        v2_color = "B91C1C" if (k2 == "转专职法务复核" and report.needs_legal_escalation) else "1E293B"
        _write_cell_text(row.cells[3], v2, size_pt=9.0, bold=(v2_color == "B91C1C"), color_hex=v2_color)

    if report.needs_legal_escalation and report.escalation_reasons:
        p_esc = doc.add_paragraph()
        p_esc.paragraph_format.space_before = Pt(8)
        p_esc.paragraph_format.space_after = Pt(8)
        _set_paragraph_shading(p_esc, "FEF2F2")
        _set_paragraph_box_border(p_esc, left_color="DC2626", outer_color="FECACA")
        r1 = p_esc.add_run("【红线预警：必须转专职法务复核】\n")
        _set_run_font(r1, size_pt=10.0, bold=True, color_hex="B91C1C")
        for idx, reason in enumerate(report.escalation_reasons, start=1):
            r_item = p_esc.add_run(f"{idx}. {reason}\n")
            _set_run_font(r_item, size_pt=9.5, color_hex="7F1D1D")

    if report.summary_notes:
        p_note = doc.add_paragraph()
        p_note.paragraph_format.space_before = Pt(6)
        p_note.paragraph_format.space_after = Pt(6)
        r_lbl = p_note.add_run("综合审查备注：")
        _set_run_font(r_lbl, size_pt=9.5, bold=True, color_hex="1E293B")
        r_txt = p_note.add_run(report.summary_notes)
        _set_run_font(r_txt, size_pt=9.5, color_hex="334155")

    sub = doc.add_paragraph()
    sub.paragraph_format.space_before = Pt(10)
    sub.paragraph_format.space_after = Pt(6)
    title_text = "缺失条款及全文级风险汇总" if unanchored_findings else "全部风险点快速索引表"
    r_sub = sub.add_run(title_text)
    _set_run_font(r_sub, size_pt=11.5, bold=True, color_hex="1E293B")

    rows_source = _sorted_findings(unanchored_findings if unanchored_findings else report.findings)
    if not rows_source:
        p_ok = doc.add_paragraph()
        r_ok = p_ok.add_run("本次审查未发现显著法审风险或缺失条款。")
        _set_run_font(r_ok, size_pt=9.5, color_hex="059669")
        return

    ftbl = doc.add_table(rows=1 + len(rows_source), cols=6)
    ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(ftbl)
    headers = ["序号", "风险等级", "风险点（类别）", "风险说明", "修改建议", "参考替代条款"]
    hdr_row = ftbl.rows[0]
    _mark_row_header(hdr_row)
    for col_i, h_text in enumerate(headers):
        _set_cell_shading(hdr_row.cells[col_i], "1E293B")
        _write_cell_text(
            hdr_row.cells[col_i],
            h_text,
            size_pt=9.0,
            bold=True,
            color_hex="FFFFFF",
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )

    for idx, f in enumerate(rows_source, start=1):
        row = ftbl.rows[idx]
        _mark_row_cant_split(row)
        st = _RISK_STYLE.get(f.risk_level, _RISK_STYLE[RiskLevel.MEDIUM])
        _write_cell_text(row.cells[0], str(idx), size_pt=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        _set_cell_shading(row.cells[1], st["badge_fill"])
        _write_cell_text(
            row.cells[1],
            f.risk_level.value,
            size_pt=8.5,
            bold=True,
            color_hex=st["text"],
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )
        _write_cell_text(row.cells[2], f"{f.rule_name}\n（{f.category}）", size_pt=8.5, bold=True)
        _write_cell_text(row.cells[3], f.issue_summary, size_pt=8.5)
        _write_cell_text(row.cells[4], f.suggestion, size_pt=8.5)
        _write_cell_text(row.cells[5], f.sample_clause or "—", size_pt=8.5, color_hex="0F766E")


def export_annotated_docx(
    source_doc: ContractDocument,
    report: ReviewReport,
    output_path: str,
) -> str:
    """Export an annotated Word (.docx) copy of the contract with inline risk callout boxes."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    findings_by_para: dict[int, list[ReviewFinding]] = defaultdict(list)
    unanchored: list[ReviewFinding] = []
    for f in report.findings:
        if 0 <= f.paragraph_index < len(source_doc.paragraphs):
            findings_by_para[f.paragraph_index].append(f)
        else:
            unanchored.append(f)

    src_path = Path(source_doc.file_path) if source_doc.file_path else None
    use_original_docx = (
        source_doc.file_type == "docx"
        and src_path is not None
        and src_path.exists()
        and src_path.is_file()
    )

    if use_original_docx:
        doc = Document(str(src_path))
        blocks = iter_docx_blocks(doc)
        table_callouts: dict[int, list[tuple[Any, ReviewFinding]]] = defaultdict(list)

        # Insert paragraph callouts directly; defer table callouts so all rows in a table finish first
        for para_idx, block in enumerate(blocks):
            matched_findings = _sorted_findings(findings_by_para.get(para_idx, []))
            if not matched_findings:
                continue
            top_risk = matched_findings[0].risk_level
            style = _RISK_STYLE.get(top_risk, _RISK_STYLE[RiskLevel.MEDIUM])

            if block["kind"] == "paragraph":
                para: Paragraph = block["element"]
                _set_paragraph_shading(para, style["para_fill"])
                anchor = para._p
                for finding in matched_findings:
                    callout_elm = _create_callout_element(doc, finding)
                    anchor.addnext(callout_elm)
                    anchor = callout_elm
            else:
                row = block["row"]
                seen_tcs: set[int] = set()
                for cell in row.cells:
                    tc_id = id(cell._tc)
                    if tc_id not in seen_tcs:
                        seen_tcs.add(tc_id)
                        _set_cell_shading(cell, style["para_fill"])
                t_ord = block["table_ordinal"]
                for finding in matched_findings:
                    table_callouts[t_ord].append((block["table"]._tbl, finding))

        for _t_ord, items in table_callouts.items():
            anchor = items[0][0]
            for _tbl_elm, finding in items:
                callout_elm = _create_callout_element(doc, finding, prefix_tag="[表格条款] ")
                anchor.addnext(callout_elm)
                anchor = callout_elm
    else:
        doc = Document()
        _configure_doc_defaults(doc)
        title_p = doc.add_paragraph()
        title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_title = title_p.add_run(f"{report.contract_name or source_doc.file_name}（法审批注版）")
        _set_run_font(r_title, size_pt=14, bold=True, color_hex="1E293B")

        for cp in source_doc.paragraphs:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.line_spacing = 1.25
            r = p.add_run(cp.text)
            _set_run_font(r, size_pt=11.0 if cp.is_heading else 10.0, bold=cp.is_heading)

            matched_findings = _sorted_findings(findings_by_para.get(cp.index, []))
            if matched_findings:
                top_style = _RISK_STYLE.get(
                    matched_findings[0].risk_level, _RISK_STYLE[RiskLevel.MEDIUM]
                )
                _set_paragraph_shading(p, top_style["para_fill"])
                anchor = p._p
                for finding in matched_findings:
                    callout_elm = _create_callout_element(doc, finding)
                    anchor.addnext(callout_elm)
                    anchor = callout_elm

    _append_summary_appendix(doc, report, unanchored)
    doc.save(str(out))
    return str(out.resolve())


def _add_section_heading(doc: Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.keep_with_next = True
    _set_paragraph_shading(p, "F1F5F9")
    _set_paragraph_box_border(p, left_color="1E293B", outer_color="E2E8F0")
    r = p.add_run(title)
    _set_run_font(r, size_pt=11.5, bold=True, color_hex="0F172A")


def export_review_report_docx(report: ReviewReport, output_path: str) -> str:
    """Export a formal《集采框架协议兼职法审意见书》Word document ready for OA attachment."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    _configure_doc_defaults(doc)

    # Title block
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_after = Pt(4)
    r_t = p_title.add_run("集采框架协议兼职法审意见书")
    _set_run_font(r_t, size_pt=18, bold=True, color_hex="0F172A")

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_after = Pt(10)
    r_sub = p_sub.add_run(f"意见书编号：{report.id or '未编号'}    |    审查日期：{report.created_at or ''}")
    _set_run_font(r_sub, size_pt=9.5, color_hex="64748B")

    # Section 1: Metadata
    _add_section_heading(doc, "一、合同基本信息与总体审查结论")
    meta_rows = [
        ("合同名称", report.contract_name or "（未命名合同）", "合同类别", report.contract_category or "集采框架协议"),
        ("供应商名称", report.supplier_name or "（未填写）", "兼职法审人", report.reviewer_name or "（未填写）"),
        ("审查时间", report.created_at or "", "合同文件路径", report.contract_path or "—"),
        (
            "总体审查结论",
            report.overall_recommendation or "待法审人确认",
            "是否转专职法务",
            "是 — 触发红线，必须转专职法务复核" if report.needs_legal_escalation else "否 — 兼职法审可闭环处理",
        ),
    ]
    tbl_meta = doc.add_table(rows=len(meta_rows), cols=4)
    tbl_meta.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(tbl_meta)
    for r_i, (k1, v1, k2, v2) in enumerate(meta_rows):
        row = tbl_meta.rows[r_i]
        _mark_row_cant_split(row)
        _set_cell_shading(row.cells[0], "F1F5F9")
        _set_cell_shading(row.cells[2], "F1F5F9")
        _write_cell_text(row.cells[0], k1, size_pt=9.0, bold=True)
        _write_cell_text(row.cells[1], v1, size_pt=9.0, bold=(k1 == "总体审查结论"))
        _write_cell_text(row.cells[2], k2, size_pt=9.0, bold=True)
        esc_highlight = k2 == "是否转专职法务" and report.needs_legal_escalation
        if esc_highlight:
            _set_cell_shading(row.cells[3], "FEE2E2")
        _write_cell_text(
            row.cells[3],
            v2,
            size_pt=9.0,
            bold=esc_highlight,
            color_hex="B91C1C" if esc_highlight else "059669" if k2 == "是否转专职法务" else "1E293B",
        )

    # Redline escalation banner
    if report.needs_legal_escalation:
        p_banner = doc.add_paragraph()
        p_banner.paragraph_format.space_before = Pt(8)
        p_banner.paragraph_format.space_after = Pt(8)
        _set_paragraph_shading(p_banner, "FEF2F2")
        _set_paragraph_box_border(p_banner, left_color="DC2626", outer_color="FECACA")
        r_b1 = p_banner.add_run("【红线预警：本合同已触发转专职法务复核条件】\n")
        _set_run_font(r_b1, size_pt=10.5, bold=True, color_hex="B91C1C")
        reasons = report.escalation_reasons or ["存在高风险红线条款，建议由专职法务进一步把关。"]
        for i, reason in enumerate(reasons, start=1):
            r_b2 = p_banner.add_run(f"  {i}. {reason}\n")
            _set_run_font(r_b2, size_pt=9.5, color_hex="7F1D1D")

    # Section 2: Risk distribution
    _add_section_heading(doc, "二、风险分布概览")
    counts = report.risk_counts()
    pending_cnt = sum(1 for f in report.findings if (f.status or "待处理") == "待处理")
    kpi_tbl = doc.add_table(rows=2, cols=6)
    kpi_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(kpi_tbl)
    kpi_cols = [
        ("风险总数", str(len(report.findings)), "1E293B", "F8FAFC"),
        ("高风险（红线）", str(counts[RiskLevel.HIGH.value]), "B91C1C", "FEE2E2"),
        ("中风险", str(counts[RiskLevel.MEDIUM.value]), "B45309", "FEF3C7"),
        ("低风险", str(counts[RiskLevel.LOW.value]), "1D4ED8", "DBEAFE"),
        ("提示项", str(counts[RiskLevel.INFO.value]), "475569", "F1F5F9"),
        ("待处理项", str(pending_cnt), "0F172A", "F8FAFC"),
    ]
    for col_i, (lbl, val, color, bg) in enumerate(kpi_cols):
        _set_cell_shading(kpi_tbl.rows[0].cells[col_i], "1E293B")
        _write_cell_text(
            kpi_tbl.rows[0].cells[col_i],
            lbl,
            size_pt=9.0,
            bold=True,
            color_hex="FFFFFF",
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )
        _set_cell_shading(kpi_tbl.rows[1].cells[col_i], bg)
        _write_cell_text(
            kpi_tbl.rows[1].cells[col_i],
            val,
            size_pt=12.0,
            bold=True,
            color_hex=color,
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )

    if report.summary_notes:
        p_sum = doc.add_paragraph()
        p_sum.paragraph_format.space_before = Pt(8)
        p_sum.paragraph_format.space_after = Pt(4)
        r_sl = p_sum.add_run("法审综合说明：\n")
        _set_run_font(r_sl, size_pt=9.5, bold=True, color_hex="1E293B")
        r_sv = p_sum.add_run(report.summary_notes)
        _set_run_font(r_sv, size_pt=9.5, color_hex="334155")

    # Section 3: Detailed findings table
    _add_section_heading(doc, "三、法审风险问题明细")
    ordered_findings = _sorted_findings(report.findings)
    if not ordered_findings:
        p_empty = doc.add_paragraph()
        r_empty = p_empty.add_run("本次合同审查未检出风险问题。")
        _set_run_font(r_empty, size_pt=9.5, color_hex="059669")
    else:
        ftbl = doc.add_table(rows=1 + len(ordered_findings), cols=8)
        ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(ftbl)
        f_headers = [
            "序号",
            "条款位置",
            "风险等级",
            "风险点",
            "原文摘录",
            "法审建议",
            "参考条款",
            "处理状态",
        ]
        _mark_row_header(ftbl.rows[0])
        for c_i, text in enumerate(f_headers):
            _set_cell_shading(ftbl.rows[0].cells[c_i], "1E293B")
            _write_cell_text(
                ftbl.rows[0].cells[c_i],
                text,
                size_pt=8.5,
                bold=True,
                color_hex="FFFFFF",
                align=WD_ALIGN_PARAGRAPH.CENTER,
            )

        for idx, f in enumerate(ordered_findings, start=1):
            row = ftbl.rows[idx]
            _mark_row_cant_split(row)
            st = _RISK_STYLE.get(f.risk_level, _RISK_STYLE[RiskLevel.MEDIUM])
            loc = f.section or ("全文/缺失条款" if f.paragraph_index < 0 else f"第{f.paragraph_index + 1}段")
            risk_label = f"{f.risk_level.value}" + ("\n(红线)" if f.escalate_to_legal else "")
            excerpt = f.matched_text or (f.context_text[:120] + ("…" if len(f.context_text) > 120 else ""))
            advice = f.issue_summary
            if f.suggestion:
                advice = f"{advice}\n【建议】{f.suggestion}" if advice else f.suggestion
            status_text = f.status or "待处理"
            if f.reviewer_note:
                status_text += f"\n备注：{f.reviewer_note}"

            _write_cell_text(row.cells[0], str(idx), size_pt=8.0, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell_text(row.cells[1], loc, size_pt=8.0)
            _set_cell_shading(row.cells[2], st["badge_fill"])
            _write_cell_text(
                row.cells[2],
                risk_label,
                size_pt=8.0,
                bold=True,
                color_hex=st["text"],
                align=WD_ALIGN_PARAGRAPH.CENTER,
            )
            _write_cell_text(row.cells[3], f"{f.rule_name}\n[{f.category}]", size_pt=8.0, bold=True)
            _write_cell_text(row.cells[4], excerpt or "（条款缺失）", size_pt=8.0, color_hex="475569")
            _write_cell_text(row.cells[5], advice, size_pt=8.0)
            _write_cell_text(row.cells[6], f.sample_clause or "—", size_pt=8.0, color_hex="0F766E")
            _write_cell_text(row.cells[7], status_text, size_pt=8.0, align=WD_ALIGN_PARAGRAPH.CENTER)

    # Section 4: Checklist summary
    if report.checklist:
        _add_section_heading(doc, "四、兼职法审自检清单核查汇总")
        total_chk = len(report.checklist)
        done_chk = sum(1 for c in report.checklist if c.result != "未核查")
        risk_chk = sum(1 for c in report.checklist if c.result == "存在风险")
        p_ck = doc.add_paragraph()
        r_ck = p_ck.add_run(
            f"自检清单共 {total_chk} 项，已核查 {done_chk} 项，其中标示「存在风险」{risk_chk} 项。"
        )
        _set_run_font(r_ck, size_pt=9.5, color_hex="334155")

        ctbl = doc.add_table(rows=1 + len(report.checklist), cols=5)
        ctbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(ctbl)
        _mark_row_header(ctbl.rows[0])
        for c_i, text in enumerate(["序号", "类别", "核查项", "核查结果", "核查备注"]):
            _set_cell_shading(ctbl.rows[0].cells[c_i], "1E293B")
            _write_cell_text(
                ctbl.rows[0].cells[c_i],
                text,
                size_pt=8.5,
                bold=True,
                color_hex="FFFFFF",
                align=WD_ALIGN_PARAGRAPH.CENTER,
            )

        for idx, item in enumerate(report.checklist, start=1):
            row = ctbl.rows[idx]
            _mark_row_cant_split(row)
            title = f"【红线】{item.title}" if item.redline else item.title
            _write_cell_text(row.cells[0], str(idx), size_pt=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell_text(row.cells[1], item.category, size_pt=8.5)
            _write_cell_text(row.cells[2], title, size_pt=8.5, bold=item.redline)
            res_bg = (
                "FEE2E2"
                if item.result == "存在风险"
                else "DCFCE7"
                if item.result == "通过"
                else "F1F5F9"
            )
            res_color = (
                "B91C1C"
                if item.result == "存在风险"
                else "059669"
                if item.result == "通过"
                else "475569"
            )
            _set_cell_shading(row.cells[3], res_bg)
            _write_cell_text(
                row.cells[3],
                item.result,
                size_pt=8.5,
                bold=(item.result == "存在风险"),
                color_hex=res_color,
                align=WD_ALIGN_PARAGRAPH.CENTER,
            )
            _write_cell_text(row.cells[4], item.note or "—", size_pt=8.5)

    # Section 5: Vendor diff summary
    actual_diffs = [d for d in report.diff_changes if d.change_type != "equal"]
    if actual_diffs:
        _add_section_heading(doc, "五、标准模板与供应商修改稿比对差异摘要")
        mod_cnt = sum(1 for d in actual_diffs if d.change_type == "modified")
        add_cnt = sum(1 for d in actual_diffs if d.change_type == "added")
        del_cnt = sum(1 for d in actual_diffs if d.change_type == "deleted")
        p_df = doc.add_paragraph()
        r_df = p_df.add_run(
            f"共检出 {len(actual_diffs)} 处条款差异（修改 {mod_cnt} 处、新增 {add_cnt} 处、删除 {del_cnt} 处）。"
        )
        _set_run_font(r_df, size_pt=9.5, color_hex="334155")

        dtbl = doc.add_table(rows=1 + len(actual_diffs), cols=5)
        dtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(dtbl)
        _mark_row_header(dtbl.rows[0])
        for c_i, text in enumerate(["变更类型", "风险等级", "我方标准模板", "供应商修改稿", "差异风险说明"]):
            _set_cell_shading(dtbl.rows[0].cells[c_i], "1E293B")
            _write_cell_text(
                dtbl.rows[0].cells[c_i],
                text,
                size_pt=8.5,
                bold=True,
                color_hex="FFFFFF",
                align=WD_ALIGN_PARAGRAPH.CENTER,
            )

        for idx, chg in enumerate(actual_diffs, start=1):
            row = dtbl.rows[idx]
            _mark_row_cant_split(row)
            _write_cell_text(
                row.cells[0],
                _CHANGE_TYPE_LABELS.get(chg.change_type, chg.change_type),
                size_pt=8.0,
                bold=True,
                align=WD_ALIGN_PARAGRAPH.CENTER,
            )
            if chg.risk_level is not None:
                st = _RISK_STYLE.get(chg.risk_level, _RISK_STYLE[RiskLevel.INFO])
                _set_cell_shading(row.cells[1], st["badge_fill"])
                _write_cell_text(
                    row.cells[1],
                    chg.risk_level.value,
                    size_pt=8.0,
                    bold=True,
                    color_hex=st["text"],
                    align=WD_ALIGN_PARAGRAPH.CENTER,
                )
            else:
                _write_cell_text(row.cells[1], "常规差异", size_pt=8.0, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write_cell_text(row.cells[2], chg.template_text or "（模板无此条款）", size_pt=8.0)
            _write_cell_text(row.cells[3], chg.vendor_text or "（已被供应商删除）", size_pt=8.0)
            _write_cell_text(row.cells[4], chg.risk_reason or "—", size_pt=8.0)

    # Sign-off block
    p_sign = doc.add_paragraph()
    p_sign.paragraph_format.space_before = Pt(16)
    r_sign = p_sign.add_run(
        "兼职法审人签字：________________        采购负责人复核：________________\n"
        "专职法务复核意见（如触发红线）：________________________________________\n"
        "日期：______年____月____日"
    )
    _set_run_font(r_sign, size_pt=9.5, color_hex="334155")

    doc.save(str(out))
    return str(out.resolve())


def export_findings_excel(report: ReviewReport, output_path: str) -> str:
    """Export a styled multi-sheet Excel (.xlsx) legal review workbook."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()

    thin_side = Side(style="thin", color="CBD5E1")
    border_all = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    header_fill = PatternFill("solid", fgColor="1E293B")
    sub_fill = PatternFill("solid", fgColor="F1F5F9")
    header_font = Font(name=_FONT_CN, size=10, bold=True, color="FFFFFF")
    title_font = Font(name=_FONT_CN, size=14, bold=True, color="0F172A")
    section_font = Font(name=_FONT_CN, size=11, bold=True, color="1E293B")
    bold_font = Font(name=_FONT_CN, size=10, bold=True, color="1E293B")
    body_font = Font(name=_FONT_CN, size=9.5, color="1E293B")

    align_center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    align_left = Alignment(horizontal="left", vertical="top", wrap_text=True)
    align_mid_left = Alignment(horizontal="left", vertical="center", wrap_text=True)

    def _style_risk_cell(cell: Any, level: RiskLevel | None) -> None:
        if level is None:
            cell.font = body_font
            cell.alignment = align_center
            return
        st = _RISK_STYLE.get(level, _RISK_STYLE[RiskLevel.INFO])
        cell.fill = PatternFill("solid", fgColor=st["badge_fill"])
        cell.font = Font(name=_FONT_CN, size=9.5, bold=True, color=st["text"])
        cell.alignment = align_center

    def _apply_header_row(ws: Any, headers: list[str], widths: list[int]) -> None:
        ws.append(headers)
        ws.row_dimensions[1].height = 26
        for idx, width in enumerate(widths, start=1):
            c = ws.cell(row=1, column=idx)
            c.fill = header_fill
            c.font = header_font
            c.alignment = align_center
            c.border = border_all
            ws.column_dimensions[get_column_letter(idx)].width = width
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"

    # ---- Sheet 1: 法审汇总 ----
    ws_sum = wb.active
    ws_sum.title = "法审汇总"
    ws_sum.merge_cells("A1:D1")
    ws_sum["A1"] = "集采框架协议兼职法审汇总表"
    ws_sum["A1"].font = title_font
    ws_sum["A1"].alignment = align_center
    ws_sum.row_dimensions[1].height = 32

    counts = report.risk_counts()
    actual_diffs = [d for d in report.diff_changes if d.change_type != "equal"]
    summary_rows = [
        ("报告编号", report.id or "—", "审查日期", report.created_at or "—"),
        ("合同名称", report.contract_name or "—", "合同类别", report.contract_category or "集采框架协议"),
        ("供应商名称", report.supplier_name or "（未填写）", "兼职法审人", report.reviewer_name or "（未填写）"),
        ("总体结论", report.overall_recommendation or "待确认", "是否转专职法务", "是（触发红线）" if report.needs_legal_escalation else "否"),
        ("风险总数", len(report.findings), "高风险（红线）", counts[RiskLevel.HIGH.value]),
        ("中风险", counts[RiskLevel.MEDIUM.value], "低风险 / 提示", f"{counts[RiskLevel.LOW.value]} / {counts[RiskLevel.INFO.value]}"),
        ("自检清单完成", f"{sum(1 for c in report.checklist if c.result != '未核查')} / {len(report.checklist)}", "模板比对差异数", len(actual_diffs)),
    ]

    for row_idx, (k1, v1, k2, v2) in enumerate(summary_rows, start=3):
        ws_sum.row_dimensions[row_idx].height = 24
        for col_i, val in enumerate((k1, v1, k2, v2), start=1):
            c = ws_sum.cell(row=row_idx, column=col_i, value=val)
            c.border = border_all
            if col_i in (1, 3):
                c.fill = sub_fill
                c.font = bold_font
                c.alignment = align_mid_left
            else:
                c.font = body_font
                c.alignment = align_mid_left
                if col_i == 4 and k2 == "是否转专职法务" and report.needs_legal_escalation:
                    c.fill = PatternFill("solid", fgColor="FEE2E2")
                    c.font = Font(name=_FONT_CN, size=10, bold=True, color="B91C1C")
                elif col_i == 4 and k2 == "高风险（红线）" and counts[RiskLevel.HIGH.value] > 0:
                    c.fill = PatternFill("solid", fgColor="FEE2E2")
                    c.font = Font(name=_FONT_CN, size=10, bold=True, color="B91C1C")

    next_row = 11
    if report.needs_legal_escalation and report.escalation_reasons:
        ws_sum.merge_cells(f"A{next_row}:D{next_row}")
        c_esc = ws_sum[f"A{next_row}"]
        c_esc.value = "红线预警：转专职法务复核原因"
        c_esc.font = Font(name=_FONT_CN, size=10.5, bold=True, color="B91C1C")
        c_esc.fill = PatternFill("solid", fgColor="FEE2E2")
        c_esc.alignment = align_mid_left
        ws_sum.row_dimensions[next_row].height = 24
        next_row += 1
        for i, reason in enumerate(report.escalation_reasons, start=1):
            ws_sum.merge_cells(f"A{next_row}:D{next_row}")
            c_r = ws_sum[f"A{next_row}"]
            c_r.value = f"{i}. {reason}"
            c_r.font = Font(name=_FONT_CN, size=9.5, color="7F1D1D")
            c_r.fill = PatternFill("solid", fgColor="FFF5F5")
            c_r.alignment = align_left
            c_r.border = border_all
            ws_sum.row_dimensions[next_row].height = 22
            next_row += 1

    if report.summary_notes:
        next_row += 1
        ws_sum.merge_cells(f"A{next_row}:D{next_row}")
        ws_sum[f"A{next_row}"] = "综合法审备注"
        ws_sum[f"A{next_row}"].font = section_font
        next_row += 1
        ws_sum.merge_cells(f"A{next_row}:D{next_row}")
        ws_sum[f"A{next_row}"] = report.summary_notes
        ws_sum[f"A{next_row}"].font = body_font
        ws_sum[f"A{next_row}"].alignment = align_left
        ws_sum.row_dimensions[next_row].height = 60

    for col_i, width in enumerate((18, 36, 18, 36), start=1):
        ws_sum.column_dimensions[get_column_letter(col_i)].width = width

    # ---- Sheet 2: 风险问题清单 ----
    ws_find = wb.create_sheet("风险问题清单")
    _apply_header_row(
        ws_find,
        [
            "序号",
            "风险等级",
            "风险类别",
            "规则名称",
            "条款位置",
            "段落号",
            "须转法务",
            "来源",
            "原文摘录",
            "风险说明",
            "法律/实务依据",
            "修改建议",
            "参考替代条款",
            "处理状态",
            "审阅备注",
        ],
        [7, 11, 16, 22, 22, 9, 10, 9, 32, 34, 28, 34, 36, 12, 24],
    )
    ordered_findings = _sorted_findings(report.findings)
    for idx, f in enumerate(ordered_findings, start=1):
        r_idx = idx + 1
        row_vals = [
            idx,
            f.risk_level.value,
            f.category,
            f.rule_name,
            f.section or ("缺失条款/全文" if f.paragraph_index < 0 else f"第{f.paragraph_index + 1}段"),
            f.paragraph_index + 1 if f.paragraph_index >= 0 else "全文",
            "是" if f.escalate_to_legal else "否",
            "AI复核" if f.source == "ai" else "规则引擎",
            f.matched_text or f.context_text,
            f.issue_summary,
            f.legal_basis,
            f.suggestion,
            f.sample_clause,
            f.status or "待处理",
            f.reviewer_note,
        ]
        ws_find.append(row_vals)
        ws_find.row_dimensions[r_idx].height = 48
        for col_i in range(1, len(row_vals) + 1):
            c = ws_find.cell(row=r_idx, column=col_i)
            c.border = border_all
            if col_i == 2:
                _style_risk_cell(c, f.risk_level)
            elif col_i in (1, 6, 7, 8, 14):
                c.font = bold_font if (col_i == 7 and f.escalate_to_legal) else body_font
                if col_i == 7 and f.escalate_to_legal:
                    c.font = Font(name=_FONT_CN, size=9.5, bold=True, color="B91C1C")
                c.alignment = align_center
            else:
                c.font = body_font
                c.alignment = align_left

    # ---- Sheet 3: 自检清单 ----
    ws_chk = wb.create_sheet("自检清单")
    _apply_header_row(
        ws_chk,
        ["序号", "类别", "核查项目", "是否红线", "审查要点指引", "核查结果", "核查备注"],
        [7, 16, 28, 10, 44, 13, 28],
    )
    for idx, item in enumerate(report.checklist, start=1):
        r_idx = idx + 1
        row_vals = [
            idx,
            item.category,
            item.title,
            "红线" if item.redline else "常规",
            item.guidance,
            item.result,
            item.note,
        ]
        ws_chk.append(row_vals)
        ws_chk.row_dimensions[r_idx].height = 34
        for col_i in range(1, len(row_vals) + 1):
            c = ws_chk.cell(row=r_idx, column=col_i)
            c.border = border_all
            if col_i == 4 and item.redline:
                c.fill = PatternFill("solid", fgColor="FEE2E2")
                c.font = Font(name=_FONT_CN, size=9.5, bold=True, color="B91C1C")
                c.alignment = align_center
            elif col_i == 6:
                if item.result == "存在风险":
                    c.fill = PatternFill("solid", fgColor="FEE2E2")
                    c.font = Font(name=_FONT_CN, size=9.5, bold=True, color="B91C1C")
                elif item.result == "通过":
                    c.fill = PatternFill("solid", fgColor="DCFCE7")
                    c.font = Font(name=_FONT_CN, size=9.5, bold=True, color="059669")
                else:
                    c.fill = PatternFill("solid", fgColor="F1F5F9")
                    c.font = body_font
                c.alignment = align_center
            elif col_i in (1, 4):
                c.font = body_font
                c.alignment = align_center
            else:
                c.font = body_font
                c.alignment = align_left

    # ---- Sheet 4: 模板比对差异 ----
    ws_diff = wb.create_sheet("模板比对差异")
    _apply_header_row(
        ws_diff,
        ["序号", "变更类型", "风险等级", "模板段号", "供应商段号", "标准模板原文", "供应商修改稿", "差异风险说明"],
        [7, 11, 11, 10, 11, 40, 40, 32],
    )
    for idx, chg in enumerate(actual_diffs, start=1):
        r_idx = idx + 1
        row_vals = [
            idx,
            _CHANGE_TYPE_LABELS.get(chg.change_type, chg.change_type),
            chg.risk_level.value if chg.risk_level else "常规差异",
            chg.template_index + 1 if chg.template_index >= 0 else "—",
            chg.vendor_index + 1 if chg.vendor_index >= 0 else "—",
            chg.template_text or "（模板无此条款）",
            chg.vendor_text or "（供应商已删除）",
            chg.risk_reason or "—",
        ]
        ws_diff.append(row_vals)
        ws_diff.row_dimensions[r_idx].height = 46
        for col_i in range(1, len(row_vals) + 1):
            c = ws_diff.cell(row=r_idx, column=col_i)
            c.border = border_all
            if col_i == 3:
                _style_risk_cell(c, chg.risk_level)
            elif col_i in (1, 2, 4, 5):
                c.font = body_font
                c.alignment = align_center
            else:
                c.font = body_font
                c.alignment = align_left

    wb.save(str(out))
    return str(out.resolve())
