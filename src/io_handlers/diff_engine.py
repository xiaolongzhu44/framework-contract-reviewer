"""Paragraph-level and inline HTML diff engine for comparing framework agreements."""

from __future__ import annotations

import difflib
import html
import re

from src.models import ContractDocument, ContractParagraph, DiffChange

_WS_RE = re.compile(r"\s+")
_CLAUSE_PREFIX_RE = re.compile(
    r"^(?:第[一二三四五六七八九十百千万0-9]+[条章节]|附件[一二三四五六七八九十0-9]+|\d+(?:\.\d+)+)"
)
_INLINE_TOKEN_RE = re.compile(r"[A-Za-z0-9_.,%]+|[\u4e00-\u9fff]|\s+|.")


def _normalize_for_match(text: str) -> str:
    """Normalize whitespace and full-width spaces for resilient paragraph matching."""
    cleaned = text.replace("\u3000", " ").strip()
    return _WS_RE.sub(" ", cleaned)


def _strip_article_number(text: str) -> str:
    """Strip leading Chinese article or sub-clause numbering (e.g. '第十条 ', '10.1 ') for renumbered matching."""
    stripped = re.sub(r"^第[一二三四五六七八九十百千万0-9]+[条章节]\s*", "", text).strip()
    stripped = re.sub(r"^\d+(?:\.\d+)+[\s、.．]*", "", stripped).strip()
    return stripped


def _paragraph_similarity(tpl_text: str, vnd_text: str) -> float:
    """Compute similarity score in [0.0, 1.0] tuned for Chinese contract clauses."""
    a = _normalize_for_match(tpl_text)
    b = _normalize_for_match(vnd_text)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0

    ratio = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()

    # Handle renumbered articles like "第十条 不可抗力" vs "第九条 不可抗力"
    a_no_num = _strip_article_number(a)
    b_no_num = _strip_article_number(b)
    if a_no_num and b_no_num and (a_no_num != a or b_no_num != b):
        ratio = max(ratio, difflib.SequenceMatcher(None, a_no_num, b_no_num, autojunk=False).ratio())

    # Small bonus if both share exact sub-clause prefix like "1.2", "4.2"
    m_a = _CLAUSE_PREFIX_RE.match(a)
    m_b = _CLAUSE_PREFIX_RE.match(b)
    if m_a and m_b and m_a.group(0) == m_b.group(0):
        # Only boost if sub-clause numeric prefix (e.g., 1.2) or heading shares some tokens
        if re.match(r"^\d+\.\d+", m_a.group(0)):
            ratio = min(1.0, ratio + 0.12)

    return ratio


def _pair_replace_block(
    tpl_slice: list[ContractParagraph],
    vnd_slice: list[ContractParagraph],
    threshold: float = 0.24,
) -> list[DiffChange]:
    """Order-preserving optimal pairing of template vs vendor paragraphs in a replace block.

    Ensures deleted clauses (such as a removed anti-bribery article) are reported as
    'deleted' rather than mis-paired with subsequent renumbered clauses.
    """
    m = len(tpl_slice)
    n = len(vnd_slice)

    # Single-to-single replace: use a slightly softer threshold so heavily edited clauses stay paired
    if m == 1 and n == 1:
        sim = _paragraph_similarity(tpl_slice[0].text, vnd_slice[0].text)
        if sim >= 0.20:
            return [
                DiffChange(
                    change_type="modified",
                    template_index=tpl_slice[0].index,
                    vendor_index=vnd_slice[0].index,
                    template_text=tpl_slice[0].text,
                    vendor_text=vnd_slice[0].text,
                )
            ]
        return [
            DiffChange(
                change_type="deleted",
                template_index=tpl_slice[0].index,
                vendor_index=-1,
                template_text=tpl_slice[0].text,
                vendor_text="",
            ),
            DiffChange(
                change_type="added",
                template_index=-1,
                vendor_index=vnd_slice[0].index,
                template_text="",
                vendor_text=vnd_slice[0].text,
            ),
        ]

    # Precompute similarity matrix
    sims = [
        [_paragraph_similarity(tpl_slice[i].text, vnd_slice[j].text) for j in range(n)]
        for i in range(m)
    ]

    # DP for max total similarity of monotonic pairs with sim >= threshold
    dp = [[0.0] * (n + 1) for _ in range(m + 1)]
    choice = [[0] * (n + 1) for _ in range(m + 1)]  # 1=skip tpl, 2=skip vnd, 3=pair

    for i in range(m - 1, -1, -1):
        for j in range(n - 1, -1, -1):
            best = dp[i + 1][j]
            act = 1
            if dp[i][j + 1] > best:
                best = dp[i][j + 1]
                act = 2
            if sims[i][j] >= threshold:
                # Slight preference for pairing strong matches over leaving gaps
                cand = sims[i][j] + dp[i + 1][j + 1]
                if cand > best:
                    best = cand
                    act = 3
            dp[i][j] = best
            choice[i][j] = act

    # Backtrack to emit ordered DiffChange records
    results: list[DiffChange] = []
    i, j = 0, 0
    while i < m and j < n:
        act = choice[i][j]
        if act == 3:
            tpl_p = tpl_slice[i]
            vnd_p = vnd_slice[j]
            chg_type = (
                "equal"
                if _normalize_for_match(tpl_p.text) == _normalize_for_match(vnd_p.text)
                else "modified"
            )
            results.append(
                DiffChange(
                    change_type=chg_type,
                    template_index=tpl_p.index,
                    vendor_index=vnd_p.index,
                    template_text=tpl_p.text,
                    vendor_text=vnd_p.text,
                )
            )
            i += 1
            j += 1
        elif act == 1:
            tpl_p = tpl_slice[i]
            results.append(
                DiffChange(
                    change_type="deleted",
                    template_index=tpl_p.index,
                    vendor_index=-1,
                    template_text=tpl_p.text,
                    vendor_text="",
                )
            )
            i += 1
        else:
            vnd_p = vnd_slice[j]
            results.append(
                DiffChange(
                    change_type="added",
                    template_index=-1,
                    vendor_index=vnd_p.index,
                    template_text="",
                    vendor_text=vnd_p.text,
                )
            )
            j += 1

    while i < m:
        tpl_p = tpl_slice[i]
        results.append(
            DiffChange(
                change_type="deleted",
                template_index=tpl_p.index,
                vendor_index=-1,
                template_text=tpl_p.text,
                vendor_text="",
            )
        )
        i += 1

    while j < n:
        vnd_p = vnd_slice[j]
        results.append(
            DiffChange(
                change_type="added",
                template_index=-1,
                vendor_index=vnd_p.index,
                template_text="",
                vendor_text=vnd_p.text,
            )
        )
        j += 1

    return results


def compare_contracts(
    template_doc: ContractDocument,
    vendor_doc: ContractDocument,
) -> list[DiffChange]:
    """Compare a standard template against a vendor-edited contract paragraph by paragraph.

    Returns an ordered list of DiffChange items with change_type in:
    'equal', 'modified', 'added', 'deleted'.
    """
    tpl_paras = template_doc.paragraphs
    vnd_paras = vendor_doc.paragraphs

    norm_tpl = [_normalize_for_match(p.text) for p in tpl_paras]
    norm_vnd = [_normalize_for_match(p.text) for p in vnd_paras]

    matcher = difflib.SequenceMatcher(None, norm_tpl, norm_vnd, autojunk=False)
    changes: list[DiffChange] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                tp = tpl_paras[i1 + offset]
                vp = vnd_paras[j1 + offset]
                changes.append(
                    DiffChange(
                        change_type="equal",
                        template_index=tp.index,
                        vendor_index=vp.index,
                        template_text=tp.text,
                        vendor_text=vp.text,
                    )
                )
        elif tag == "delete":
            for tp in tpl_paras[i1:i2]:
                changes.append(
                    DiffChange(
                        change_type="deleted",
                        template_index=tp.index,
                        vendor_index=-1,
                        template_text=tp.text,
                        vendor_text="",
                    )
                )
        elif tag == "insert":
            for vp in vnd_paras[j1:j2]:
                changes.append(
                    DiffChange(
                        change_type="added",
                        template_index=-1,
                        vendor_index=vp.index,
                        template_text="",
                        vendor_text=vp.text,
                    )
                )
        elif tag == "replace":
            changes.extend(_pair_replace_block(tpl_paras[i1:i2], vnd_paras[j1:j2]))

    return changes


def render_inline_diff_html(old_text: str, new_text: str) -> str:
    """Render an inline HTML diff with red strikethrough deletions and green underline additions."""
    old_text = old_text or ""
    new_text = new_text or ""

    del_open = (
        '<span style="background-color:#FEE2E2;color:#991B1B;'
        'text-decoration:line-through;padding:0 2px;border-radius:2px;">'
    )
    ins_open = (
        '<span style="background-color:#DCFCE7;color:#166534;'
        'text-decoration:underline;font-weight:600;padding:0 2px;border-radius:2px;">'
    )
    span_close = "</span>"

    if not old_text and not new_text:
        return ""
    if not old_text:
        return f"{ins_open}{html.escape(new_text)}{span_close}"
    if not new_text:
        return f"{del_open}{html.escape(old_text)}{span_close}"
    if old_text == new_text:
        return html.escape(new_text)

    old_tokens = _INLINE_TOKEN_RE.findall(old_text)
    new_tokens = _INLINE_TOKEN_RE.findall(new_text)

    matcher = difflib.SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    parts: list[str] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            parts.append(html.escape("".join(old_tokens[i1:i2])))
        elif tag == "delete":
            deleted = html.escape("".join(old_tokens[i1:i2]))
            parts.append(f"{del_open}{deleted}{span_close}")
        elif tag == "insert":
            inserted = html.escape("".join(new_tokens[j1:j2]))
            parts.append(f"{ins_open}{inserted}{span_close}")
        elif tag == "replace":
            deleted = html.escape("".join(old_tokens[i1:i2]))
            inserted = html.escape("".join(new_tokens[j1:j2]))
            parts.append(f"{del_open}{deleted}{span_close}")
            parts.append(f"{ins_open}{inserted}{span_close}")

    return "".join(parts)


def summarize_diff(changes: list[DiffChange]) -> dict[str, int]:
    """Return summary counts of diff changes by type and risk level."""
    summary = {
        "equal": 0,
        "modified": 0,
        "added": 0,
        "deleted": 0,
        "total_changes": 0,
        "high_risk_changes": 0,
        "medium_risk_changes": 0,
    }
    for chg in changes:
        if chg.change_type in summary:
            summary[chg.change_type] += 1
        if chg.change_type != "equal":
            summary["total_changes"] += 1
            if chg.risk_level is not None:
                if chg.risk_level.value == "高风险":
                    summary["high_risk_changes"] += 1
                elif chg.risk_level.value == "中风险":
                    summary["medium_risk_changes"] += 1
    return summary
