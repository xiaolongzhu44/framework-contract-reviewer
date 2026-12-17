"""Chinese contract clause and section heading detector."""

from __future__ import annotations

import re
from typing import Optional

from src.models import ContractDocument, ContractParagraph

# Major top-level headings: 第一条, 第1条, 第一章, 第一部分, 一、, 附件一, 签署页
_MAJOR_ARTICLE_RE = re.compile(
    r"^(第[一二三四五六七八九十百零\d]+[条章节篇部分])\s*[：:、\.．\-\s]*(.*)$"
)
_MAJOR_CN_NUM_RE = re.compile(
    r"^([一二三四五六七八九十百]+[、\.．])\s*(.*)$"
)
_MAJOR_APPENDIX_RE = re.compile(
    r"^(附件\s*[一二三四五六七八九十\d]*)\s*[：:、\.．\-\s]*(.*)$"
)
_SIGN_PAGE_RE = re.compile(
    r"^(?:签[署字]盖?章?页|合同签署|双方签章|（以下无正文.*?）|\(以下无正文.*?\))$"
)

# Sub-level headings: 1. 标题 / 1、标题 / 1.1 标题 / （一）标题
_ARABIC_TOP_RE = re.compile(r"^(\d{1,2})[、\.．]\s*(.+)$")
_ARABIC_SUB_RE = re.compile(r"^(\d{1,2}\.\d{1,2}(?:\.\d{1,2})?)\s*[、\.．\s]*(.+)$")
_PAREN_CN_RE = re.compile(r"^([（(][一二三四五六七八九十百]+[)）])\s*(.+)$")


def _clean_title(text: str, max_len: int = 40) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip())
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1] + "…"
    return cleaned


def _looks_like_short_title(rest: str, max_len: int = 36) -> bool:
    """Return True if the remainder looks like a heading title rather than a full body sentence."""
    s = rest.strip()
    if not s:
        return True
    if len(s) > max_len:
        return False
    # Full sentences with terminal or clause punctuation in the body are usually not pure titles
    if "。" in s or "；" in s or ";" in s:
        return False
    if s.endswith(("，", ",", "、")):
        return False
    return True


def _extract_inline_title(prefix: str, rest: str) -> str:
    """Extract a concise heading title even when body text follows on the same line."""
    s = rest.strip()
    if not s:
        return prefix.strip()
    # Common Chinese contract pattern: "第一条 采购标的：本协议..." or "第一条 采购标的 本协议..."
    m = re.match(r"^([^。；;，,：:\s]{2,22})[：:\s]", s)
    if m:
        return f"{prefix.strip()} {m.group(1).strip()}"
    if len(s) <= 28 and "。" not in s:
        return f"{prefix.strip()} {s}"
    return prefix.strip()


def detect_heading(text: str) -> tuple[bool, int, str]:
    """Detect whether a paragraph is a Chinese contract heading.

    Returns:
        (is_heading, level, section_title)
        level: 1 for major section/article, 2 for sub-section, 0 if not a heading.
    """
    stripped = text.strip()
    if not stripped:
        return False, 0, ""

    # Signature / closing page markers
    if _SIGN_PAGE_RE.match(stripped):
        return True, 1, "签署盖章页"

    # Appendix headings
    m = _MAJOR_APPENDIX_RE.match(stripped)
    if m and len(stripped) <= 60:
        prefix, rest = m.group(1), m.group(2)
        title = _extract_inline_title(prefix, rest) if rest else prefix
        return True, 1, _clean_title(title)

    # 第一条 / 第1条 / 第一章 ...
    m = _MAJOR_ARTICLE_RE.match(stripped)
    if m:
        prefix, rest = m.group(1), m.group(2)
        if _looks_like_short_title(rest, max_len=40):
            title = f"{prefix} {rest.strip()}".strip()
            return True, 1, _clean_title(title)
        # Inline article heading + body on the same paragraph: update section, not pure heading
        title = _extract_inline_title(prefix, rest)
        return False, 1, _clean_title(title)

    # 一、二、三、...
    m = _MAJOR_CN_NUM_RE.match(stripped)
    if m:
        prefix, rest = m.group(1), m.group(2)
        if _looks_like_short_title(rest, max_len=36):
            return True, 1, _clean_title(f"{prefix}{rest.strip()}")
        title = _extract_inline_title(prefix, rest)
        return False, 1, _clean_title(title)

    # 1.1 / 1.2.1 ...
    m = _ARABIC_SUB_RE.match(stripped)
    if m:
        num_prefix, rest = m.group(1), m.group(2)
        if _looks_like_short_title(rest, max_len=32):
            return True, 2, _clean_title(f"{num_prefix} {rest.strip()}")
        return False, 0, ""

    # 1. / 1、... (careful not to misclassify numbered body sentences or currency/dates)
    m = _ARABIC_TOP_RE.match(stripped)
    if m:
        num_str, rest = m.group(1), m.group(2)
        # Avoid matching years like "2026年..." or decimal numbers like "1.5%"
        if not re.match(r"^\d", rest) and _looks_like_short_title(rest, max_len=30):
            return True, 1, _clean_title(f"{num_str}. {rest.strip()}")
        return False, 0, ""

    # （一） / (一) ...
    m = _PAREN_CN_RE.match(stripped)
    if m:
        prefix, rest = m.group(1), m.group(2)
        if _looks_like_short_title(rest, max_len=32):
            return True, 2, _clean_title(f"{prefix}{rest.strip()}")
        return False, 0, ""

    return False, 0, ""


def split_clauses(paragraphs: list[ContractParagraph]) -> list[ContractParagraph]:
    """Annotate each paragraph with its section heading and is_heading flag in place."""
    current_major: str = "合同首部/前言"
    current_sub: Optional[str] = None

    for para in paragraphs:
        is_heading, level, title = detect_heading(para.text)
        if level == 1 and title:
            current_major = title
            current_sub = None
            para.is_heading = is_heading
            para.section = current_major
        elif level == 2 and title:
            current_sub = title
            para.is_heading = is_heading
            if current_major and current_major != "合同首部/前言":
                para.section = f"{current_major} / {current_sub}"
            else:
                para.section = current_sub
        else:
            para.is_heading = False
            if current_sub and current_major != "合同首部/前言":
                para.section = f"{current_major} / {current_sub}"
            else:
                para.section = current_major

    return paragraphs


def annotate_clauses(doc: ContractDocument) -> ContractDocument:
    """Annotate all paragraphs in a ContractDocument with section metadata."""
    split_clauses(doc.paragraphs)
    return doc
