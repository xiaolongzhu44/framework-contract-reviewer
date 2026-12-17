"""Document parser for .docx, .pdf, .txt, and .md contracts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from src.models import ContractDocument, ContractParagraph

# Common Chinese contract heading patterns for lightweight initial tagging
_HEADING_PATTERNS = [
    re.compile(r"^第[一二三四五六七八九十百千万0-9]+[条章节部分篇]\b.*"),
    re.compile(r"^附件[一二三四五六七八九十0-9]+[：:\s].*"),
    re.compile(r"^[一二三四五六七八九十]+[、.．]\s*\S+"),
]

_TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16")


def _looks_like_heading(text: str, style_name: str = "") -> bool:
    """Return True if a paragraph appears to be a section/article heading."""
    style_lower = (style_name or "").strip().lower()
    if style_lower.startswith("heading") or "标题" in style_lower or style_lower == "title":
        return True
    cleaned = text.strip()
    if not cleaned or len(cleaned) > 60:
        return False
    return any(pat.match(cleaned) for pat in _HEADING_PATTERNS)


def _extract_table_row_text(row: Any) -> str:
    """Extract cell text from a docx table row, deduplicating horizontally merged cells."""
    cell_texts: list[str] = []
    seen_tc_ids: set[int] = set()
    for cell in row.cells:
        tc_id = id(cell._tc)
        if tc_id in seen_tc_ids:
            continue
        seen_tc_ids.add(tc_id)
        parts = [p.text.strip() for p in cell.paragraphs if p.text and p.text.strip()]
        cell_text = " ".join(parts).strip()
        if cell_text:
            cell_texts.append(cell_text)
    return " | ".join(cell_texts)


def iter_docx_blocks(doc: Document) -> list[dict[str, Any]]:
    """Walk a python-docx Document body in exact visual order (paragraphs + table rows).

    Shared with report_exporter so annotated export can map ContractParagraph.index
    back to the exact paragraph or table row in the original Word file.
    """
    blocks: list[dict[str, Any]] = []
    para_ordinal = 0
    table_ordinal = 0

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if text:
                style_name = para.style.name if para.style is not None else ""
                blocks.append(
                    {
                        "kind": "paragraph",
                        "text": text,
                        "style_name": style_name,
                        "para_ordinal": para_ordinal,
                        "element": para,
                    }
                )
            para_ordinal += 1
        elif isinstance(child, CT_Tbl):
            table = Table(child, doc)
            for row_idx, row in enumerate(table.rows):
                row_text = _extract_table_row_text(row)
                if row_text:
                    blocks.append(
                        {
                            "kind": "table_row",
                            "text": row_text,
                            "style_name": "",
                            "table_ordinal": table_ordinal,
                            "row_index": row_idx,
                            "table": table,
                            "row": row,
                        }
                    )
            table_ordinal += 1

    return blocks


def _parse_docx(path: Path) -> ContractDocument:
    doc = Document(str(path))
    blocks = iter_docx_blocks(doc)

    paragraphs: list[ContractParagraph] = []
    block_map: list[dict[str, Any]] = []
    current_section = ""
    table_indices: set[int] = set()

    for block in blocks:
        text = block["text"]
        is_heading = (
            block["kind"] == "paragraph"
            and _looks_like_heading(text, block.get("style_name", ""))
        )
        if is_heading:
            current_section = text

        idx = len(paragraphs)
        paragraphs.append(
            ContractParagraph(
                index=idx,
                text=text,
                section=current_section,
                page=0,
                is_heading=is_heading,
            )
        )

        if block["kind"] == "paragraph":
            block_map.append(
                {
                    "paragraph_index": idx,
                    "kind": "paragraph",
                    "para_ordinal": block["para_ordinal"],
                }
            )
        else:
            table_indices.add(block["table_ordinal"])
            block_map.append(
                {
                    "paragraph_index": idx,
                    "kind": "table_row",
                    "table_ordinal": block["table_ordinal"],
                    "row_index": block["row_index"],
                }
            )

    full_text = "\n".join(p.text for p in paragraphs)
    metadata: dict[str, Any] = {
        "paragraph_count": len(paragraphs),
        "table_count": len(table_indices),
        "char_count": len(full_text),
        "is_scanned_pdf": False,
        "warnings": [],
        "docx_block_map": block_map,
    }
    if not paragraphs:
        msg = "未能从该 Word 文档中提取到有效正文内容，请检查文件是否为空或全为图片。"
        metadata["warning"] = msg
        metadata["warnings"].append(msg)

    return ContractDocument(
        file_path=str(path.resolve()),
        file_name=path.name,
        file_type="docx",
        paragraphs=paragraphs,
        full_text=full_text,
        metadata=metadata,
    )


def _split_pdf_page_lines(raw_text: str) -> list[str]:
    """Split raw pypdf page text into logical paragraphs."""
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in normalized.split("\n")]
    paragraphs: list[str] = []
    buffer: list[str] = []

    def _flush() -> None:
        if buffer:
            joined = "".join(buffer).strip()
            if joined:
                paragraphs.append(joined)
            buffer.clear()

    clause_start_re = re.compile(
        r"^(?:第[一二三四五六七八九十百千万0-9]+[条章节]|附件[一二三四五六七八九十0-9]+|"
        r"[一二三四五六七八九十]+[、.．]|\d+(?:\.\d+)+[\s、.．]?|\d+[、.．]\s*|"
        r"[（(][一二三四五六七八九十0-9]+[）)]|甲方|乙方|签署日期|法定代表人)"
    )

    for line in lines:
        if not line:
            _flush()
            continue
        if buffer and (clause_start_re.match(line) or _looks_like_heading(line)):
            _flush()
        buffer.append(line)
        # Flush on strong sentence/paragraph endings or headings
        if _looks_like_heading(line) or line.endswith(("。", "；", "：", ":")):
            _flush()

    _flush()
    return paragraphs


def _parse_pdf(path: Path) -> ContractDocument:
    reader = PdfReader(str(path))
    paragraphs: list[ContractParagraph] = []
    current_section = ""
    total_non_ws_chars = 0

    for page_num, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""

        total_non_ws_chars += len(re.sub(r"\s+", "", page_text))
        for para_text in _split_pdf_page_lines(page_text):
            is_heading = _looks_like_heading(para_text)
            if is_heading:
                current_section = para_text
            paragraphs.append(
                ContractParagraph(
                    index=len(paragraphs),
                    text=para_text,
                    section=current_section,
                    page=page_num,
                    is_heading=is_heading,
                )
            )

    page_count = len(reader.pages)
    avg_chars = (total_non_ws_chars / page_count) if page_count > 0 else 0.0
    is_scanned = page_count > 0 and (total_non_ws_chars < 30 or avg_chars < 15)

    full_text = "\n".join(p.text for p in paragraphs)
    metadata: dict[str, Any] = {
        "paragraph_count": len(paragraphs),
        "page_count": page_count,
        "char_count": len(full_text),
        "is_scanned_pdf": is_scanned,
        "warnings": [],
    }
    if is_scanned:
        warning_msg = (
            "检测到该PDF几乎无法提取有效文本，疑似扫描件或纯图片型PDF。"
            "建议先使用OCR工具识别转换为可编辑的Word(.docx)或带文字层的PDF后再进行审查。"
        )
        metadata["warning"] = warning_msg
        metadata["warnings"].append(warning_msg)

    return ContractDocument(
        file_path=str(path.resolve()),
        file_name=path.name,
        file_type="pdf",
        paragraphs=paragraphs,
        full_text=full_text,
        metadata=metadata,
    )


def _decode_text_bytes(raw: bytes) -> tuple[str, str]:
    for enc in _TEXT_ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8(replace)"


def _parse_text(path: Path, file_type: str) -> ContractDocument:
    raw = path.read_bytes()
    content, encoding = _decode_text_bytes(raw)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")

    paragraphs: list[ContractParagraph] = []
    current_section = ""

    for line in normalized.split("\n"):
        text = line.strip()
        if not text:
            continue
        # Strip markdown heading markers when checking heading status
        clean_for_heading = re.sub(r"^#+\s*", "", text)
        is_heading = text.startswith("#") or _looks_like_heading(clean_for_heading)
        if is_heading:
            current_section = clean_for_heading
        paragraphs.append(
            ContractParagraph(
                index=len(paragraphs),
                text=clean_for_heading if text.startswith("#") else text,
                section=current_section,
                page=0,
                is_heading=is_heading,
            )
        )

    full_text = "\n".join(p.text for p in paragraphs)
    metadata: dict[str, Any] = {
        "paragraph_count": len(paragraphs),
        "char_count": len(full_text),
        "encoding": encoding,
        "is_scanned_pdf": False,
        "warnings": [],
    }

    return ContractDocument(
        file_path=str(path.resolve()),
        file_name=path.name,
        file_type=file_type,
        paragraphs=paragraphs,
        full_text=full_text,
        metadata=metadata,
    )


def parse_contract(file_path: str) -> ContractDocument:
    """Parse a contract file (.docx, .pdf, .txt, .md) into a ContractDocument.

    Raises:
        FileNotFoundError: If the path does not exist.
        ValueError: For legacy .doc files or unsupported formats.
    """
    path = Path(file_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"找不到合同文件：{file_path}")

    ext = path.suffix.lower()
    if ext == ".docx":
        return _parse_docx(path)
    if ext == ".pdf":
        return _parse_pdf(path)
    if ext in (".txt", ".md"):
        return _parse_text(path, file_type=ext.lstrip("."))
    if ext == ".doc":
        raise ValueError(
            "暂不支持旧版 Word 97-2003（.doc）格式。"
            "请使用 Microsoft Word 或 WPS Office 打开该文件，选择「另存为」转换为 .docx 格式后再导入审查。"
        )
    raise ValueError(
        f"不支持的文件格式：{ext or '(无扩展名)'}。目前支持 .docx、.pdf、.txt、.md 格式的合同文件。"
    )
