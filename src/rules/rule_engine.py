"""Rule engine for centralized procurement framework agreement legal review."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Iterable, Optional

from src.models import (
    ChecklistItem,
    ContractDocument,
    ContractParagraph,
    DiffChange,
    ReviewFinding,
    ReviewRule,
    RiskLevel,
    get_resource_path,
)
from src.rules.clause_splitter import annotate_clauses

_SENTENCE_SPLIT_RE = re.compile(r"[^。！？\n]+[。！？]?")

# Chinese numeral conversion helpers
_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "壹": 1,
    "二": 2,
    "贰": 2,
    "两": 2,
    "三": 3,
    "叁": 3,
    "四": 4,
    "肆": 4,
    "五": 5,
    "伍": 5,
    "六": 6,
    "陆": 6,
    "七": 7,
    "柒": 7,
    "八": 8,
    "捌": 8,
    "九": 9,
    "玖": 9,
}
_CN_SMALL_UNITS = {
    "十": 10,
    "拾": 10,
    "百": 100,
    "佰": 100,
    "千": 1000,
    "仟": 1000,
}
_CN_LARGE_UNITS = {
    "万": 10_000,
    "亿": 100_000_000,
}

# Protection clauses monitored when vendor deletes or alters template text in diff mode
_PROTECTIVE_DIFF_CHECKS: list[tuple[str, RiskLevel, str]] = [
    (
        r"廉洁|反商业贿赂|商业贿赂|不正当利益",
        RiskLevel.HIGH,
        "供应商删除或削弱了廉洁/反商业贿赂红线条款",
    ),
    (
        r"不承诺[^。；\n]{0,16}?最低采购|不构成[^。；\n]{0,20}?最低采购量",
        RiskLevel.HIGH,
        "供应商删除或修改了“不承诺最低采购量”核心保护声明",
    ),
    (
        r"非排他|不具有排他|非独家",
        RiskLevel.HIGH,
        "供应商删除或修改了“非排他性”采购保护声明",
    ),
    (
        r"不对[^。；\n]{0,24}?承担连带|不承担(?:任何)?连带",
        RiskLevel.HIGH,
        "供应商删除或修改了“甲方不对下属公司订单承担连带责任”保护",
    ),
    (
        r"甲方(?:所在地|住所地)[^。；\n]{0,16}?人民法院",
        RiskLevel.HIGH,
        "供应商修改或删除了甲方所在地法院管辖条款",
    ),
    (
        r"不(?:实行|适用)?自动续期",
        RiskLevel.HIGH,
        "供应商删除或修改了“不自动续期”保护条款",
    ),
    (
        r"不对乙方[^。；\n]{0,16}?设定(?:赔偿|责任)上限|不设(?:定)?(?:赔偿|责任)?上限",
        RiskLevel.HIGH,
        "供应商删除了“不对乙方设赔偿责任上限”保护条款",
    ),
    (
        r"知识产权[^。；\n]{0,25}?不侵犯|不侵犯(?:任何)?第三方专利",
        RiskLevel.HIGH,
        "供应商删除或限缩了第三方知识产权不侵权担保条款",
    ),
    (
        r"不属于不可抗力|不构成不可抗力",
        RiskLevel.HIGH,
        "供应商删除了“商业经营风险不属于不可抗力”排除条款",
    ),
    (
        r"无预付款|不支付预付款",
        RiskLevel.HIGH,
        "供应商删除或修改了“无预付款”付款保护条款",
    ),
    (
        r"13\s*[%％]\s*增值税专用发票|含税(?:最高限价|单价|综合)",
        RiskLevel.HIGH,
        "供应商变更了含税价或13%增值税专用发票要求",
    ),
    (
        r"未经甲方(?:事先)?书面同意[^。；\n]{0,24}?不得[^。；\n]{0,24}?(?:提高|上调|涨价)",
        RiskLevel.HIGH,
        "供应商删除或削弱了禁止单方涨价锁价条款",
    ),
    (
        r"不免除乙方[^。；\n]{0,20}?(?:隐蔽瑕疵|质量)",
        RiskLevel.HIGH,
        "供应商删除了隐蔽瑕疵质量责任不免除条款",
    ),
    (
        r"行使抵销权|直接[^。；\n]{0,12}?扣除",
        RiskLevel.MEDIUM,
        "供应商删除或修改了甲方违约金直接抵扣权条款",
    ),
    (
        r"便利解除|提前\d+日书面通知乙方[^。；\n]{0,18}?(?:解除|终止)",
        RiskLevel.MEDIUM,
        "供应商删除或限制了甲方提前通知无因解除权",
    ),
    (
        r"最惠(?:国|客户)|同步下调",
        RiskLevel.MEDIUM,
        "供应商删除了最惠国待遇或市场降价联动条款",
    ),
    (
        r"另行向第三方(?:紧急)?采购|替代采购",
        RiskLevel.MEDIUM,
        "供应商删除了质量/断供替代采购及差价追偿条款",
    ),
]


def parse_chinese_number(text: str) -> Optional[float]:
    """Parse an Arabic or Chinese number string (including 壹贰叁拾佰仟万亿 and 半)."""
    s = text.strip().replace(",", "").replace("，", "")
    if not s:
        return None

    # Direct Arabic float/int
    try:
        return float(s)
    except ValueError:
        pass

    if s == "半":
        return 0.5

    # Clean currency suffix characters
    s = re.sub(r"[整正元圆人民币￥¥]", "", s).strip()
    if not s:
        return None

    # Handle decimal part like 角/分
    decimal_val = 0.0
    jiao_match = re.search(r"([零〇一壹二贰三叁四肆五伍六陆七柒八捌九玖])角", s)
    if jiao_match:
        decimal_val += _CN_DIGITS[jiao_match.group(1)] * 0.1
        s = s[: jiao_match.start()] + s[jiao_match.end() :]
    fen_match = re.search(r"([零〇一壹二贰三叁四肆五伍六陆七柒八捌九玖])分", s)
    if fen_match:
        decimal_val += _CN_DIGITS[fen_match.group(1)] * 0.01
        s = s[: fen_match.start()] + s[fen_match.end() :]

    if not s:
        return decimal_val if decimal_val > 0 else None

    total = 0.0
    section = 0.0
    number = 0.0
    has_digit = False

    for ch in s:
        if ch in _CN_DIGITS:
            number = float(_CN_DIGITS[ch])
            has_digit = True
        elif ch in _CN_SMALL_UNITS:
            unit = _CN_SMALL_UNITS[ch]
            if number == 0 and not has_digit and unit == 10:
                number = 1.0
            elif number == 0 and unit == 10 and section == 0:
                number = 1.0
            section += number * unit
            number = 0.0
            has_digit = True
        elif ch in _CN_LARGE_UNITS:
            unit = _CN_LARGE_UNITS[ch]
            section += number
            if section == 0:
                section = 1.0
            total += section * unit
            section = 0.0
            number = 0.0
            has_digit = True
        elif ch == "半":
            number += 0.5
            has_digit = True
        else:
            return None

    if not has_digit:
        return None

    return total + section + number + decimal_val


def _parse_numeric_directive(pattern_spec: str) -> tuple[Optional[str], Optional[float], Optional[str], str]:
    """Parse `op:threshold:unit::regex` directive; returns (op, threshold, unit, regex)."""
    if "::" not in pattern_spec:
        return None, None, None, pattern_spec
    header, regex = pattern_spec.split("::", 1)
    parts = header.split(":")
    if len(parts) < 2:
        return None, None, None, pattern_spec
    op = parts[0].strip().lower()
    try:
        threshold = float(parts[1].strip())
    except ValueError:
        return None, None, None, pattern_spec
    unit = parts[2].strip().lower() if len(parts) >= 3 else "num"
    return op, threshold, unit, regex


def _extract_numeric_value(match: re.Match[str], unit: str) -> Optional[tuple[float, str]]:
    """Extract normalized float value and human-readable label from regex match."""
    matched = match.group(0)

    if unit == "daily_pct":
        # Check 万分之X
        m_wan = re.search(r"万分之\s*([\d\.一二三四五六七八九十零半]+)", matched)
        if m_wan:
            v = parse_chinese_number(m_wan.group(1))
            if v is not None:
                return v / 100.0, f"日{v / 100.0:.4g}%（万分之{m_wan.group(1)}）"
        # Check 千分之X
        m_qian = re.search(r"千分之\s*([\d\.一二三四五六七八九十零半]+)", matched)
        if m_qian:
            v = parse_chinese_number(m_qian.group(1))
            if v is not None:
                return v / 10.0, f"日{v / 10.0:.4g}%（千分之{m_qian.group(1)}）"
        # Check ‰
        m_permille = re.search(r"(\d+(?:\.\d+)?)\s*‰", matched)
        if m_permille:
            v = float(m_permille.group(1))
            return v / 10.0, f"日{v / 10.0:.4g}%（{v}‰）"
        # Check %
        m_pct = re.search(r"(\d+(?:\.\d+)?)\s*[%％]", matched)
        if m_pct:
            v = float(m_pct.group(1))
            return v, f"日{v:.4g}%"
        return None

    if unit == "months":
        m_dur = re.search(r"(\d+(?:\.\d+)?)\s*(个?月|年)", matched)
        if m_dur:
            v = float(m_dur.group(1))
            if m_dur.group(2) == "年":
                return v * 12.0, f"{v:g}年（{v * 12:g}个月）"
            return v, f"{v:g}个月"
        return None

    # Default / pct / num: check capturing groups first
    for group in match.groups():
        if group is not None:
            v = parse_chinese_number(group)
            if v is not None:
                label = f"{v:g}%" if unit == "pct" else f"{v:g}"
                return v, label

    m_any = re.search(r"(\d+(?:\.\d+)?)", matched)
    if m_any:
        v = float(m_any.group(1))
        label = f"{v:g}%" if unit == "pct" else f"{v:g}"
        return v, label
    return None


def _compare_threshold(value: float, op: str, threshold: float) -> bool:
    if op == "gt":
        return value > threshold
    if op == "ge":
        return value >= threshold
    if op == "lt":
        return value < threshold
    if op == "le":
        return value <= threshold
    return False


def _find_containing_sentence(text: str, start: int, end: int) -> str:
    """Return the sentence containing [start, end) inside text."""
    for m in _SENTENCE_SPLIT_RE.finditer(text):
        if m.start() <= start and end <= m.end():
            return m.group(0)
    # Fallback: local window
    left = max(0, start - 40)
    right = min(len(text), end + 40)
    return text[left:right]


def _matches_any(patterns: Iterable[str], text: str) -> bool:
    for pat in patterns:
        if not pat:
            continue
        try:
            if re.search(pat, text, flags=re.IGNORECASE):
                return True
        except re.error:
            continue
    return False


def _make_context(text: str, max_len: int = 240) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 1] + "…"


class RuleEngine:
    """Deterministic + heuristic legal review rule engine for framework agreements."""

    def __init__(self, default_rules_path: str | Path | None = None) -> None:
        self._default_rules_path = Path(default_rules_path) if default_rules_path else None
        self._cached_rules: list[ReviewRule] | None = None

    def _resolve_default_rules_path(self) -> Path:
        if self._default_rules_path is not None:
            return self._default_rules_path
        res_path = get_resource_path("src/rules/default_rules.json")
        if res_path.exists():
            return res_path
        return Path(__file__).resolve().parent / "default_rules.json"

    def load_rules(
        self,
        custom_rules_path: str | Path | None = None,
        override_rules: list[ReviewRule] | None = None,
    ) -> list[ReviewRule]:
        """Load built-in default rules and optionally merge custom rule overrides."""
        default_path = self._resolve_default_rules_path()
        raw_items = json.loads(default_path.read_text(encoding="utf-8"))
        rules = [ReviewRule.from_dict(item) for item in raw_items]

        if custom_rules_path:
            cpath = Path(custom_rules_path)
            if cpath.exists():
                custom_raw = json.loads(cpath.read_text(encoding="utf-8"))
                custom_list = [ReviewRule.from_dict(item) for item in custom_raw]
                rules = self.merge_rules(rules, custom_list)

        if override_rules:
            rules = self.merge_rules(rules, override_rules)

        self._cached_rules = rules
        return rules

    @staticmethod
    def merge_rules(
        base_rules: list[ReviewRule],
        override_rules: list[ReviewRule],
    ) -> list[ReviewRule]:
        """Merge custom/override rules onto base rules by rule ID."""
        by_id: dict[str, ReviewRule] = {r.id: r for r in base_rules}
        order: list[str] = [r.id for r in base_rules]
        for custom in override_rules:
            if custom.id not in by_id:
                order.append(custom.id)
            by_id[custom.id] = custom
        return [by_id[rid] for rid in order]

    def analyze(
        self,
        doc: ContractDocument,
        rules: list[ReviewRule] | None = None,
    ) -> list[ReviewFinding]:
        """Run all enabled rules against a ContractDocument and return prioritized findings."""
        active_rules = rules if rules is not None else (self._cached_rules or self.load_rules())

        # Ensure clause sections are annotated
        if doc.paragraphs and all(not p.section for p in doc.paragraphs):
            annotate_clauses(doc)

        findings: list[ReviewFinding] = []
        seen_keys: set[tuple[str, int]] = set()

        for rule in active_rules:
            if not rule.enabled:
                continue

            rtype = rule.rule_type.strip().lower()
            if rtype in ("pattern", "regex_match"):
                rule_findings = self._eval_pattern_rule(doc, rule)
            elif rtype == "missing":
                rule_findings = self._eval_missing_rule(doc, rule)
            elif rtype == "placeholder":
                rule_findings = self._eval_placeholder_rule(doc, rule)
            elif rtype == "numeric":
                rule_findings = self._eval_numeric_rule(doc, rule)
            elif rtype == "consistency":
                rule_findings = self._eval_consistency_rule(doc, rule)
            else:
                rule_findings = self._eval_pattern_rule(doc, rule)

            for f in rule_findings:
                key = (f.rule_id, f.paragraph_index)
                if rtype != "consistency" and key in seen_keys:
                    continue
                seen_keys.add(key)
                findings.append(f)

        # Prioritize: HIGH -> MEDIUM -> LOW -> INFO, then redlines, then document order
        findings.sort(
            key=lambda f: (
                -f.risk_level.severity_rank,
                0 if f.escalate_to_legal else 1,
                1 if f.paragraph_index < 0 else 0,
                f.paragraph_index,
                f.rule_id,
            )
        )
        return findings

    def _build_finding(
        self,
        rule: ReviewRule,
        paragraph_index: int,
        section: str,
        matched_text: str,
        context_text: str,
        issue_summary: str | None = None,
    ) -> ReviewFinding:
        return ReviewFinding(
            id=f"FND-{uuid.uuid4().hex[:10].upper()}",
            rule_id=rule.id,
            rule_name=rule.name,
            category=rule.category,
            risk_level=rule.risk_level,
            paragraph_index=paragraph_index,
            section=section or "合同正文",
            matched_text=matched_text,
            context_text=_make_context(context_text),
            issue_summary=issue_summary or rule.description,
            legal_basis=rule.legal_basis,
            suggestion=rule.suggestion,
            sample_clause=rule.sample_clause,
            escalate_to_legal=rule.escalate_to_legal,
            status="待处理",
            reviewer_note="",
            source="rule",
        )

    def _eval_pattern_rule(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        results: list[ReviewFinding] = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            matched_snippet: Optional[str] = None
            for pat in rule.patterns:
                try:
                    for m in re.finditer(pat, text, flags=re.IGNORECASE):
                        sentence = _find_containing_sentence(text, m.start(), m.end())
                        if rule.exclude_patterns and _matches_any(rule.exclude_patterns, sentence):
                            continue
                        matched_snippet = m.group(0).strip()
                        break
                except re.error:
                    continue
                if matched_snippet:
                    break
            if matched_snippet:
                results.append(
                    self._build_finding(
                        rule=rule,
                        paragraph_index=para.index,
                        section=para.section,
                        matched_text=matched_snippet,
                        context_text=text,
                    )
                )
        return results

    def _eval_missing_rule(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        # Check whether ANY sentence across the entire document satisfies the required protection
        # without being negated by exclude_patterns.
        paragraphs = doc.paragraphs or [ContractParagraph(index=0, text=doc.full_text)]
        for para in paragraphs:
            text = para.text.strip()
            if not text:
                continue
            sentences = [m.group(0) for m in _SENTENCE_SPLIT_RE.finditer(text)] or [text]
            for sent in sentences:
                if _matches_any(rule.patterns, sent):
                    if rule.exclude_patterns and _matches_any(rule.exclude_patterns, sent):
                        continue
                    return []

        return [
            self._build_finding(
                rule=rule,
                paragraph_index=-1,
                section="全文缺失条款",
                matched_text="（全文未检测到对应买方保护条款）",
                context_text=f"经全文扫描，未发现【{rule.name}】对应的保护性表述，建议补充标准条款。",
            )
        ]

    def _eval_placeholder_rule(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        results: list[ReviewFinding] = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            if rule.exclude_patterns and _matches_any(rule.exclude_patterns, text):
                # Still check if substantive blanks remain outside signature labels
                pass
            hits: list[str] = []
            for pat in rule.patterns:
                try:
                    for m in re.finditer(pat, text):
                        tok = m.group(0).strip()
                        if tok and tok not in hits:
                            hits.append(tok)
                except re.error:
                    continue
            if hits:
                snippet = "、".join(hits[:4])
                results.append(
                    self._build_finding(
                        rule=rule,
                        paragraph_index=para.index,
                        section=para.section,
                        matched_text=snippet,
                        context_text=text,
                        issue_summary=f"检测到未填写的空白占位符（{snippet}）。{rule.description}",
                    )
                )
        return results

    def _eval_numeric_rule(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        results: list[ReviewFinding] = []
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            hit_info: Optional[tuple[str, str]] = None
            for spec in rule.patterns:
                op, threshold, unit, regex = _parse_numeric_directive(spec)
                try:
                    for m in re.finditer(regex, text, flags=re.IGNORECASE):
                        sentence = _find_containing_sentence(text, m.start(), m.end())
                        if rule.exclude_patterns and _matches_any(rule.exclude_patterns, sentence):
                            continue
                        if op is None or threshold is None:
                            hit_info = (m.group(0).strip(), "")
                            break
                        extracted = _extract_numeric_value(m, unit or "num")
                        if extracted is None:
                            continue
                        val, label = extracted
                        if _compare_threshold(val, op, threshold):
                            hit_info = (m.group(0).strip(), label)
                            break
                except re.error:
                    continue
                if hit_info:
                    break

            if hit_info:
                matched_text, val_label = hit_info
                summary = (
                    f"【触发数值阈值：检测到 {val_label}】{rule.description}"
                    if val_label
                    else rule.description
                )
                results.append(
                    self._build_finding(
                        rule=rule,
                        paragraph_index=para.index,
                        section=para.section,
                        matched_text=matched_text,
                        context_text=text,
                        issue_summary=summary,
                    )
                )
        return results

    def _eval_consistency_rule(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        checks = set(rule.patterns) if rule.patterns else {
            "tax_rate",
            "payment_days",
            "warranty_months",
            "amount_cn_arabic",
        }
        results: list[ReviewFinding] = []

        if "amount_cn_arabic" in checks:
            results.extend(self._check_amount_cn_arabic(doc, rule))
        if "tax_rate" in checks:
            results.extend(self._check_tax_rate_consistency(doc, rule))
        if "warranty_months" in checks:
            results.extend(self._check_warranty_consistency(doc, rule))
        if "payment_days" in checks:
            results.extend(self._check_payment_days_consistency(doc, rule))

        return results

    def _check_amount_cn_arabic(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        """Detect mismatches between Chinese uppercase amounts and nearby Arabic numerals."""
        findings: list[ReviewFinding] = []
        cn_amount_re = re.compile(
            r"(?:人民币)?([壹贰叁肆伍陆柒捌玖拾佰仟万亿零]+(?:元|圆)(?:[壹贰叁肆伍陆柒捌玖零角分]*)(?:整|正)?)"
        )
        arabic_amount_re = re.compile(
            r"(?:小写[：:\s]*)?(?:人民币|RMB|￥|¥)?\s*([\d,]+(?:\.\d{1,2})?)\s*(万)?(?:元|圆)?"
        )

        for para in doc.paragraphs:
            text = para.text
            for m_cn in cn_amount_re.finditer(text):
                cn_str = m_cn.group(1)
                cn_val = parse_chinese_number(cn_str)
                if cn_val is None or cn_val <= 0:
                    continue
                # Look within 35 chars after Chinese amount (e.g. "（小写：¥4,500,000.00元）")
                after = text[m_cn.end() : m_cn.end() + 40]
                m_ar = re.search(
                    r"[（(]\s*(?:小写[：:\s]*)?(?:人民币|RMB|￥|¥)?\s*([\d,]+(?:\.\d{1,2})?)\s*(万)?(?:元|圆)?\s*[)）]",
                    after,
                )
                if not m_ar:
                    continue
                ar_num_str = m_ar.group(1).replace(",", "")
                try:
                    ar_val = float(ar_num_str)
                except ValueError:
                    continue
                if m_ar.group(2) == "万":
                    ar_val *= 10_000.0
                if abs(cn_val - ar_val) > 0.01:
                    matched = text[m_cn.start() : m_cn.end() + m_ar.end()]
                    findings.append(
                        self._build_finding(
                            rule=rule,
                            paragraph_index=para.index,
                            section=para.section,
                            matched_text=matched,
                            context_text=text,
                            issue_summary=(
                                f"【大小写金额不一致】中文大写“{cn_str}”（折合 {cn_val:,.2f} 元）"
                                f"与小写金额（{ar_val:,.2f} 元）存在明显冲突，签署前必须核实统一！"
                            ),
                        )
                    )
        return findings

    def _check_tax_rate_consistency(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        """Detect conflicting VAT tax rates across contract body and annexes."""
        tax_re = re.compile(
            r"(?:税率为?\s*(\d{1,2})\s*[%％]|(\d{1,2})\s*[%％]\s*(?:的)?(?:合法|合规)?(?:增值税)?(?:专用发票|普通发票|专票|普票))"
        )
        seen_rates: dict[int, list[ContractParagraph]] = {}
        valid_vat_rates = {0, 1, 3, 5, 6, 9, 13}

        for para in doc.paragraphs:
            text = para.text
            if "税率调整" in text or "税收政策调整" in text:
                continue
            for m in tax_re.finditer(text):
                raw_rate = m.group(1) or m.group(2)
                if not raw_rate:
                    continue
                rate = int(raw_rate)
                if rate not in valid_vat_rates:
                    continue
                seen_rates.setdefault(rate, [])
                if not any(p.index == para.index for p in seen_rates[rate]):
                    seen_rates[rate].append(para)

        if len(seen_rates) >= 2:
            rates_sorted = sorted(seen_rates.keys(), reverse=True)
            desc_parts = []
            first_para: Optional[ContractParagraph] = None
            for r in rates_sorted:
                p0 = seen_rates[r][0]
                if first_para is None:
                    first_para = p0
                sec_name = p0.section or f"第{p0.index + 1}段"
                desc_parts.append(f"{r}%（见【{sec_name}】）")
            assert first_para is not None
            return [
                self._build_finding(
                    rule=rule,
                    paragraph_index=first_para.index,
                    section=first_para.section,
                    matched_text=" vs ".join(f"{r}%" for r in rates_sorted),
                    context_text=first_para.text,
                    issue_summary=(
                        f"【税率前后不一致】合同中同时出现多个不同增值税税率：{'、'.join(desc_parts)}，"
                        "请核对正文与附件价格表的税率及票种口径是否统一！"
                    ),
                )
            ]
        return []

    def _check_warranty_consistency(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        """Detect conflicting warranty periods across paragraphs."""
        war_re = re.compile(
            r"(?:质保期|质量保证期|质量保修期|保修期)[^。；\n]{0,20}?(\d+(?:\.\d+)?)\s*(个?月|年)"
        )
        seen_months: dict[float, ContractParagraph] = {}
        for para in doc.paragraphs:
            text = para.text
            if "易损件" in text or "耗材" in text:
                continue
            for m in war_re.finditer(text):
                val = float(m.group(1))
                months = val * 12.0 if m.group(2) == "年" else val
                seen_months.setdefault(months, para)

        if len(seen_months) >= 2:
            sorted_m = sorted(seen_months.keys())
            first_para = seen_months[sorted_m[0]]
            labels = [f"{m:g}个月（{seen_months[m].section}）" for m in sorted_m]
            return [
                self._build_finding(
                    rule=rule,
                    paragraph_index=first_para.index,
                    section=first_para.section,
                    matched_text=" vs ".join(f"{m:g}个月" for m in sorted_m),
                    context_text=first_para.text,
                    issue_summary=(
                        f"【质保期前后不一致】合同不同位置约定了不同的质保期限：{'、'.join(labels)}，请核对统一。"
                    ),
                )
            ]
        return []

    def _check_payment_days_consistency(
        self,
        doc: ContractDocument,
        rule: ReviewRule,
    ) -> list[ReviewFinding]:
        """Detect conflicting settlement/payment cycle days across separate paragraphs."""
        pay_re = re.compile(
            r"(?:收到(?:合格|合规|合法有效)?(?:增值税)?(?:专用)?发票|对账(?:确认|无误))[^。；\n]{0,16}?后\s*(\d+)\s*(?:个?工作日|个?自然日|日|天)内(?:支付|付款|付清)"
        )
        seen_days: dict[int, ContractParagraph] = {}
        for para in doc.paragraphs:
            text = para.text
            for m in pay_re.finditer(text):
                days = int(m.group(1))
                seen_days.setdefault(days, para)

        if len(seen_days) >= 2:
            sorted_d = sorted(seen_days.keys())
            first_para = seen_days[sorted_d[0]]
            labels = [f"{d}日（{seen_days[d].section}）" for d in sorted_d]
            return [
                self._build_finding(
                    rule=rule,
                    paragraph_index=first_para.index,
                    section=first_para.section,
                    matched_text=" vs ".join(f"{d}日" for d in sorted_d),
                    context_text=first_para.text,
                    issue_summary=(
                        f"【付款账期前后不一致】合同不同条款存在冲突的付款账期：{'、'.join(labels)}，请核对统一。"
                    ),
                )
            ]
        return []

    def evaluate_escalation(
        self,
        findings: list[ReviewFinding],
        checklist: list[ChecklistItem] | None = None,
    ) -> tuple[bool, list[str], str]:
        """Determine whether the part-time reviewer must escalate to full-time legal counsel.

        Returns:
            (needs_legal_escalation, escalation_reasons, overall_recommendation)
        """
        active_findings = [f for f in findings if f.status != "已忽略"]

        reasons: list[str] = []
        seen_reason_keys: set[str] = set()

        high_findings = [f for f in active_findings if f.risk_level == RiskLevel.HIGH]
        medium_findings = [f for f in active_findings if f.risk_level == RiskLevel.MEDIUM]

        # 1. Explicit redline rule triggers or manually marked "转法务"
        for f in active_findings:
            if f.escalate_to_legal or f.status == "转法务":
                reason = f"触发红线条款：{f.rule_name}（{f.section}）"
                key = f"{f.rule_id}:{f.rule_name}"
                if key not in seen_reason_keys:
                    seen_reason_keys.add(key)
                    reasons.append(reason)

        # 2. High-risk concentration threshold
        if len(high_findings) >= 3:
            reasons.append(f"累计检出 {len(high_findings)} 项高风险问题（达到 ≥3 项强制复核阈值）")

        # 3. Redline checklist items flagged as risky
        if checklist:
            for item in checklist:
                if item.redline and item.result == "存在风险":
                    reason = f"自检清单红线项存在风险：{item.title}"
                    if reason not in reasons:
                        reasons.append(reason)

        needs_escalation = len(reasons) > 0

        if needs_escalation:
            recommendation = "触发红线-必须转专职法务复核"
        elif len(high_findings) >= 1:
            recommendation = "高风险-建议退回修改"
        elif len(medium_findings) >= 1:
            recommendation = "修改后通过"
        else:
            recommendation = "可直接通过"

        return needs_escalation, reasons, recommendation

    def assess_diff_risk(
        self,
        diff_changes: list[DiffChange],
        rules: list[ReviewRule] | None = None,
    ) -> list[DiffChange]:
        """Tag vendor modifications in template-vs-vendor diff with risk levels and reasons."""
        active_rules = rules if rules is not None else (self._cached_rules or self.load_rules())
        clause_rules = [
            r
            for r in active_rules
            if r.enabled and r.rule_type.strip().lower() in ("pattern", "regex_match", "numeric", "placeholder")
        ]

        for change in diff_changes:
            if change.change_type == "equal":
                change.risk_level = None
                change.risk_reason = ""
                continue

            reasons: list[str] = []
            highest: Optional[RiskLevel] = None

            def _raise(level: RiskLevel, msg: str) -> None:
                nonlocal highest
                if highest is None or level.severity_rank > highest.severity_rank:
                    highest = level
                if msg not in reasons:
                    reasons.append(msg)

            tpl_text = (change.template_text or "").strip()
            vnd_text = (change.vendor_text or "").strip()

            # 1. Check if vendor text triggers any risky rule (that template did not trigger)
            if vnd_text:
                vnd_doc = ContractDocument(
                    file_path="",
                    file_name="vendor_clause",
                    file_type="txt",
                    paragraphs=[ContractParagraph(index=0, text=vnd_text, section="比对条款")],
                )
                vnd_findings = self.analyze(vnd_doc, rules=clause_rules)

                tpl_rule_ids: set[str] = set()
                if tpl_text:
                    tpl_doc = ContractDocument(
                        file_path="",
                        file_name="template_clause",
                        file_type="txt",
                        paragraphs=[ContractParagraph(index=0, text=tpl_text, section="模板条款")],
                    )
                    tpl_rule_ids = {f.rule_id for f in self.analyze(tpl_doc, rules=clause_rules)}

                for f in vnd_findings:
                    if f.rule_id not in tpl_rule_ids:
                        _raise(f.risk_level, f"引入风险：{f.rule_name}")

            # 2. Check if critical buyer protections present in template were removed in vendor text
            if tpl_text:
                for prot_pat, prot_level, prot_msg in _PROTECTIVE_DIFF_CHECKS:
                    if re.search(prot_pat, tpl_text) and not re.search(prot_pat, vnd_text):
                        _raise(prot_level, prot_msg)

            # 3. Fallback heuristics for substantive deletions or numeric/pricing edits
            if highest is None:
                if change.change_type == "deleted" and len(tpl_text) >= 15:
                    _raise(RiskLevel.MEDIUM, "供应商删除了我方模板条款，请核对是否影响买方权益")
                elif change.change_type == "modified":
                    tpl_nums = re.findall(r"\d+(?:\.\d+)?\s*[%％元天日月年]?", tpl_text)
                    vnd_nums = re.findall(r"\d+(?:\.\d+)?\s*[%％元天日月年]?", vnd_text)
                    if tpl_nums != vnd_nums:
                        _raise(RiskLevel.MEDIUM, "条款涉及金额、税率、比例或期限数值变更，请重点核对")
                    else:
                        _raise(RiskLevel.LOW, "条款文字发生改动，建议人工复核语义变化")
                elif change.change_type == "added" and len(vnd_text) >= 10:
                    _raise(RiskLevel.LOW, "供应商新增条款，请核实是否增加甲方额外义务")

            change.risk_level = highest
            change.risk_reason = "；".join(reasons[:3])

        return diff_changes
