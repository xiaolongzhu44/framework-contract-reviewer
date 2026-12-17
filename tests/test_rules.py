"""Comprehensive unit tests for clause splitter, rule engine, checklist, and diff risk assessment."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from docx import Document

from src.models import (
    ChecklistItem,
    ContractDocument,
    ContractParagraph,
    DiffChange,
    ReviewFinding,
    ReviewRule,
    RiskLevel,
)
from src.rules import (
    RuleEngine,
    annotate_clauses,
    auto_prefill_checklist,
    detect_heading,
    get_default_checklist,
    parse_chinese_number,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = PROJECT_ROOT / "sample_contracts"


def _make_doc(texts: list[str], name: str = "test.docx") -> ContractDocument:
    paragraphs = [ContractParagraph(index=i, text=t) for i, t in enumerate(texts)]
    doc = ContractDocument(file_path=name, file_name=name, file_type="docx", paragraphs=paragraphs)
    return annotate_clauses(doc)


def _load_sample_docx(path: Path) -> ContractDocument:
    d = Document(str(path))
    paras: list[ContractParagraph] = []
    idx = 0
    for p in d.paragraphs:
        if p.text.strip():
            paras.append(ContractParagraph(index=idx, text=p.text.strip()))
            idx += 1
    for t in d.tables:
        for row in t.rows:
            row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
            if row_txt:
                paras.append(ContractParagraph(index=idx, text=row_txt))
                idx += 1
    doc = ContractDocument(file_path=str(path), file_name=path.name, file_type="docx", paragraphs=paras)
    return annotate_clauses(doc)


class TestDefaultRulesIntegrity:
    def test_rule_count_categories_and_schema(self) -> None:
        engine = RuleEngine()
        rules = engine.load_rules()
        assert len(rules) >= 45

        expected_categories = {
            "主体与适用范围",
            "框架性质与采购量",
            "价格与税费机制",
            "订单与交付验收",
            "结算与付款风险",
            "质量保证与售后",
            "违约与责任限制",
            "期限续签与退出",
            "知产保密与合规",
            "不可抗力与争议解决",
            "形式与文本完整性",
        }
        actual_categories = {r.category for r in rules}
        assert expected_categories.issubset(actual_categories)

        seen_ids: set[str] = set()
        for rule in rules:
            assert rule.id not in seen_ids, f"Duplicate rule ID: {rule.id}"
            seen_ids.add(rule.id)
            assert rule.name.strip()
            assert rule.description.strip()
            assert rule.legal_basis.strip()
            assert rule.suggestion.strip()
            assert rule.sample_clause.strip()
            assert isinstance(rule.risk_level, RiskLevel)
            assert rule.rule_type in {"pattern", "missing", "placeholder", "numeric", "consistency"}
            # Validate all regexes compile cleanly
            if rule.rule_type != "consistency":
                for pat in rule.patterns:
                    regex = pat.split("::", 1)[1] if "::" in pat else pat
                    re.compile(regex)
                for excl in rule.exclude_patterns:
                    re.compile(excl)

    def test_custom_rules_override_and_append(self, tmp_path: Path) -> None:
        custom_file = tmp_path / "custom_rules.json"
        custom_data = [
            {
                "id": "R005",
                "name": "自定义保底红线名称",
                "category": "框架性质与采购量",
                "risk_level": "高风险",
                "rule_type": "pattern",
                "patterns": ["保底采购"],
                "enabled": False,
                "escalate_to_legal": True,
            },
            {
                "id": "C001",
                "name": "企业自定义禁用品牌条款",
                "category": "主体与适用范围",
                "risk_level": "中风险",
                "rule_type": "pattern",
                "patterns": ["禁止指定品牌"],
                "description": "自定义规则测试",
                "enabled": True,
                "escalate_to_legal": False,
            },
        ]
        custom_file.write_text(json.dumps(custom_data, ensure_ascii=False), encoding="utf-8")

        engine = RuleEngine()
        rules = engine.load_rules(custom_rules_path=custom_file)
        by_id = {r.id: r for r in rules}
        assert by_id["R005"].name == "自定义保底红线名称"
        assert by_id["R005"].enabled is False
        assert "C001" in by_id

        doc = _make_doc(["第一条 品牌约定", "乙方主张禁止指定品牌。"])
        findings = engine.analyze(doc, rules)
        assert any(f.rule_id == "C001" for f in findings)


class TestClauseSplitter:
    def test_detect_various_chinese_headings(self) -> None:
        cases = [
            ("第一条 合作范围与框架性质", True, 1),
            ("第1条 采购标的", True, 1),
            ("一、价格与税费机制", True, 1),
            ("1. 交付与验收", True, 1),
            ("1.1 适用主体", True, 2),
            ("（一）质量标准", True, 2),
            ("附件一：集采目录价格表", True, 1),
            ("签署盖章页", True, 1),
        ]
        for text, expected_heading, expected_level in cases:
            is_h, level, title = detect_heading(text)
            assert is_h is expected_heading, f"Failed on {text}"
            assert level == expected_level, f"Wrong level on {text}"
            assert title

    def test_body_paragraph_inherits_section_and_not_heading(self) -> None:
        doc = _make_doc(
            [
                "甲方：测试集团公司",
                "第一条 价格与税费",
                "1.1 本协议约定单价为含税最高限价，包含13%增值税专用发票税款、运费及包装费。",
                "1.2 税率调整",
                "如遇国家法定税率调整，以不含税单价不变为原则重新核算。",
                "附件一：目录清单",
                "序号 | 品名 | 单价",
            ]
        )
        assert doc.paragraphs[0].section == "合同首部/前言"
        assert doc.paragraphs[0].is_heading is False

        assert doc.paragraphs[1].is_heading is True
        assert doc.paragraphs[1].section == "第一条 价格与税费"

        # Long numbered body clause must NOT be marked as a pure heading
        assert doc.paragraphs[2].is_heading is False
        assert doc.paragraphs[2].section == "第一条 价格与税费"

        assert doc.paragraphs[3].is_heading is True
        assert "1.2 税率调整" in doc.paragraphs[3].section
        assert doc.paragraphs[4].section == doc.paragraphs[3].section

        assert doc.paragraphs[5].is_heading is True
        assert "附件一" in doc.paragraphs[5].section
        assert doc.paragraphs[6].section == doc.paragraphs[5].section


class TestPositiveDetection:
    def setup_method(self) -> None:
        self.engine = RuleEngine()
        self.rules = self.engine.load_rules()

    def _rule_ids(self, texts: list[str]) -> set[str]:
        doc = _make_doc(texts)
        return {f.rule_id for f in self.engine.analyze(doc, self.rules)}

    def test_framework_redlines_positive(self) -> None:
        ids = self._rule_ids(
            [
                "第一条 采购量与排他",
                "甲方承诺年度最低采购额不少于500万元，未达到最低采购额的应补足差额。",
                "本协议为排他性框架协议，乙方为甲方独家供应商，甲方不得向第三方采购同类产品。",
                "甲方对其全部下属子公司在采购订单项下的全部付款义务承担不可撤销的连带保证责任。",
            ]
        )
        assert {"R005", "R007", "R054"}.issubset(ids)

    def test_pricing_delivery_settlement_positive(self) -> None:
        ids = self._rule_ids(
            [
                "第二条 价格与付款",
                "本协议报价为不含税出厂价，开具增值税普通发票，税费由甲方另行承担。",
                "原材料价格上涨超过5%时，乙方有权提前7日书面通知甲方后单方上调供货价格。",
                "具体交货期以乙方排产计划为准，不因交货延迟承担违约金。",
                "货物送达后3个自然日内甲方应完成验收；逾期未提出书面异议的视为质量合格，验收合格后乙方不再承担任何质量责任。",
                "订单生效后甲方须支付40%预付款，收到全额货款后30日内开具发票。",
                "甲方逾期付款超过5日的，乙方有权立即单方暂停全部订单供货，并按每日千分之二计收逾期违约金。",
                "质保期为自出厂之日起6个月，退换货往返运费由甲方承担。",
            ]
        )
        assert {"R013", "R010", "R016", "R017", "R018", "R019", "R020", "R021", "R022", "R024", "R025", "R028", "R029"}.issubset(ids)

    def test_liability_term_compliance_dispute_positive(self) -> None:
        ids = self._rule_ids(
            [
                "第三条 违约与退出",
                "乙方累计赔偿责任上限不得超过单笔订单金额的10%，且乙方均不对甲方的间接损失、停产损失或预期利润损失承担责任。",
                "乙方提前15日通知甲方即可解除未履行订单。协议有效期届满前未书面通知终止的自动续期一年。",
                "乙方仅在其已知范围内声明不故意侵犯专利，且退还货款作为唯一救济。",
                "乙方有权自行将本协议部分供货转包给第三方。",
                "不可抗力包括原材料价格大幅上涨、上游芯片供应短缺及电力限产。",
                "发生争议协商不成的，向乙方所在地有管辖权的人民法院提起诉讼。",
            ]
        )
        assert {"R032", "R033", "R034", "R035", "R036", "R038", "R045", "R047", "R055", "R056"}.issubset(ids)

    def test_placeholder_and_consistency_positive(self) -> None:
        doc = _make_doc(
            [
                "协议编号：JC-2026-____，交货地点：【待填】，联系人：XX。",
                "第一条 采购额为人民币伍佰万元整（小写：¥4,500,000.00元）。",
                "第二条 乙方应开具13%增值税专用发票。",
                "第三条 附件单价另开6%增值税普通发票。",
                "第四条 货物质量保证期为24个月。",
                "第五条 特殊条款约定质保期为6个月。",
                "第六条 收到合格发票后60日内付款。",
                "第七条 补充条款：收到合格发票后15日内付款。",
            ]
        )
        findings = self.engine.analyze(doc, self.rules)
        ids = {f.rule_id for f in findings}
        assert "R051" in ids
        assert "R053" in ids

        consistency_summaries = [f.issue_summary for f in findings if f.rule_id == "R053"]
        assert any("大小写金额不一致" in s for s in consistency_summaries)
        assert any("税率前后不一致" in s for s in consistency_summaries)
        assert any("质保期前后不一致" in s for s in consistency_summaries)
        assert any("付款账期前后不一致" in s for s in consistency_summaries)

    def test_missing_clauses_and_negated_protection(self) -> None:
        # Short barebones doc missing anti-bribery, IP warranty, and containing negated MFN
        doc = _make_doc(
            [
                "第一条 合作内容",
                "甲方向乙方采购办公用品，乙方不承诺给予甲方最惠客户待遇。",
            ]
        )
        ids = {f.rule_id for f in self.engine.analyze(doc, self.rules)}
        assert "R044" in ids  # missing anti-bribery
        assert "R042" in ids  # missing IP warranty
        assert "R011" in ids  # negated MFN should still trigger missing MFN!
        assert "R001" in ids  # missing subsidiary clause
        assert "R027" in ids  # missing warranty period


class TestNoFalsePositives:
    def setup_method(self) -> None:
        self.engine = RuleEngine()
        self.rules = self.engine.load_rules()

    def test_buyer_friendly_clauses_do_not_trigger_risk_rules(self) -> None:
        doc = _make_doc(
            [
                "第一条 框架性质",
                "本协议不承诺任何最低采购量或保底采购金额，不构成甲方的保底采购义务。",
                "本协议为非排他性框架协议，不具有排他性，甲方有权随时向任何第三方采购同类产品。",
                "甲方不对下属子公司或关联公司的订单承担连带付款责任或担保责任。",
                "第二条 价格与验收",
                "未经甲方事先书面同意，乙方不得以原材料涨价等任何理由单方上调价格。",
                "货物送达后15个工作日内甲方完成初步验收；签收仅确认外包装，不视为质量验收合格，不免除乙方对隐蔽瑕疵的质量责任。",
                "本协议无预付款（或预付款20%），货到验收合格且收到13%增值税专用发票后60日内付款。",
                "如甲方逾期付款，按每日万分之三计算违约金。",
                "乙方不得以任何理由擅自暂停供货。质保期为24个月，质量退换货往返运费由乙方全部承担。",
                "第三条 违约与退出",
                "本协议不对乙方的违约损害赔偿设定责任上限，甲方不承担任何间接损失。",
                "本协议有效期届满自动终止，不实行自动续期。",
                "未经甲方事先书面同意，乙方不得擅自转包或分包。",
                "原材料涨价、上游缺料等商业经营风险不属于不可抗力。",
                "争议协商不成的，向甲方所在地有管辖权的人民法院提起诉讼。",
                "第四条 金额校验",
                "框架参考规模人民币伍佰万元整（小写：¥5,000,000.00元），统一适用13%增值税专用发票。",
            ]
        )
        findings = self.engine.analyze(doc, self.rules)
        triggered_ids = {f.rule_id for f in findings}

        must_not_trigger = {
            "R005", "R007", "R010", "R013", "R018", "R019", "R020",
            "R021", "R022", "R024", "R025", "R028", "R029", "R032",
            "R033", "R034", "R035", "R038", "R045", "R047", "R053",
            "R054", "R056",
        }
        false_positives = triggered_ids & must_not_trigger
        assert not false_positives, f"Unexpected false positives triggered: {false_positives}"


class TestChineseNumberParser:
    def test_parse_chinese_numbers(self) -> None:
        assert parse_chinese_number("二") == 2.0
        assert parse_chinese_number("五") == 5.0
        assert parse_chinese_number("十") == 10.0
        assert parse_chinese_number("十五") == 15.0
        assert parse_chinese_number("伍佰万元整") == 5_000_000.0
        assert parse_chinese_number("肆佰伍拾万元") == 4_500_000.0
        assert parse_chinese_number("壹仟贰佰叁拾肆元伍角") == 1234.5


class TestEscalationAndChecklist:
    def setup_method(self) -> None:
        self.engine = RuleEngine()

    def _dummy_finding(
        self,
        rule_id: str,
        level: RiskLevel,
        escalate: bool = False,
        status: str = "待处理",
    ) -> ReviewFinding:
        return ReviewFinding(
            id=f"F-{rule_id}",
            rule_id=rule_id,
            rule_name=f"规则{rule_id}",
            category="测试分类",
            risk_level=level,
            paragraph_index=1,
            section="第一条",
            matched_text="测试",
            context_text="测试上下文",
            issue_summary="测试说明",
            legal_basis="测试依据",
            suggestion="测试建议",
            sample_clause="测试条款",
            escalate_to_legal=escalate,
            status=status,
        )

    def test_escalation_levels(self) -> None:
        # Clean
        esc, reasons, rec = self.engine.evaluate_escalation([], [])
        assert esc is False and reasons == [] and rec == "可直接通过"

        # Medium only
        esc, reasons, rec = self.engine.evaluate_escalation(
            [self._dummy_finding("M1", RiskLevel.MEDIUM)], []
        )
        assert esc is False and rec == "修改后通过"

        # 1 non-redline High
        esc, reasons, rec = self.engine.evaluate_escalation(
            [self._dummy_finding("H1", RiskLevel.HIGH, escalate=False)], []
        )
        assert esc is False and rec == "高风险-建议退回修改"

        # >= 3 High triggers escalation
        esc, reasons, rec = self.engine.evaluate_escalation(
            [
                self._dummy_finding("H1", RiskLevel.HIGH),
                self._dummy_finding("H2", RiskLevel.HIGH),
                self._dummy_finding("H3", RiskLevel.HIGH),
            ],
            [],
        )
        assert esc is True and rec == "触发红线-必须转专职法务复核"

        # 1 Redline triggers escalation, unless marked 已忽略
        redline = self._dummy_finding("R005", RiskLevel.HIGH, escalate=True)
        esc, reasons, rec = self.engine.evaluate_escalation([redline], [])
        assert esc is True and rec == "触发红线-必须转专职法务复核"

        redline.status = "已忽略"
        esc, reasons, rec = self.engine.evaluate_escalation([redline], [])
        assert esc is False and rec == "可直接通过"

        # Redline checklist item marked 存在风险 triggers escalation
        cl = get_default_checklist()
        assert 18 <= len(cl) <= 22
        redline_item = next(c for c in cl if c.redline)
        redline_item.result = "存在风险"
        esc, reasons, rec = self.engine.evaluate_escalation([], cl)
        assert esc is True and any(redline_item.title in r for r in reasons)

    def test_checklist_prefill(self) -> None:
        doc = _make_doc(
            [
                "第一条 甲方承诺最低采购额500万元，乙方为独家供应商。",
                "第二条 争议向甲方所在地人民法院提起诉讼。",
            ]
        )
        findings = self.engine.analyze(doc)
        checklist = auto_prefill_checklist(doc, findings, get_default_checklist())
        by_id = {c.id: c for c in checklist}
        assert by_id["CK04"].result == "存在风险"
        assert by_id["CK05"].result == "存在风险"
        assert by_id["CK18"].result == "存在风险"  # missing anti-bribery
        assert by_id["CK19"].result == "通过"  # buyer jurisdiction present, no dispute risk


class TestDiffRiskAssessment:
    def test_assess_diff_risk_tags_dangerous_vendor_edits(self) -> None:
        engine = RuleEngine()
        changes = [
            DiffChange(
                change_type="equal",
                template_index=0,
                vendor_index=0,
                template_text="第一条 合作范围",
                vendor_text="第一条 合作范围",
            ),
            DiffChange(
                change_type="deleted",
                template_index=10,
                vendor_index=-1,
                template_text="第九条 乙方承诺严格遵守反商业贿赂及廉洁管理制度。",
                vendor_text="",
            ),
            DiffChange(
                change_type="modified",
                template_index=12,
                vendor_index=11,
                template_text="争议协商不成的，向甲方所在地有管辖权的人民法院提起诉讼。",
                vendor_text="争议协商不成的，向乙方所在地有管辖权的人民法院提起诉讼。",
            ),
            DiffChange(
                change_type="added",
                template_index=-1,
                vendor_index=15,
                template_text="",
                vendor_text="乙方累计赔偿责任上限不得超过争议订单金额的5%。",
            ),
            DiffChange(
                change_type="modified",
                template_index=20,
                vendor_index=20,
                template_text="单价为185.00元。",
                vendor_text="单价为198.00元。",
            ),
        ]
        assessed = engine.assess_diff_risk(changes)
        assert assessed[0].risk_level is None
        assert assessed[1].risk_level == RiskLevel.HIGH
        assert "廉洁" in assessed[1].risk_reason
        assert assessed[2].risk_level == RiskLevel.HIGH
        assert assessed[3].risk_level == RiskLevel.HIGH
        assert assessed[4].risk_level == RiskLevel.MEDIUM


class TestRealSampleContracts:
    def test_standard_template_clean_no_false_escalation(self) -> None:
        tpl_path = SAMPLE_DIR / "01_我方标准集采框架协议模板.docx"
        if not tpl_path.exists():
            pytest.skip("Sample standard template not generated")

        engine = RuleEngine()
        doc = _load_sample_docx(tpl_path)
        findings = engine.analyze(doc)
        checklist = auto_prefill_checklist(doc, findings, get_default_checklist())
        esc, reasons, rec = engine.evaluate_escalation(findings, checklist)

        high_findings = [f for f in findings if f.risk_level == RiskLevel.HIGH]
        assert len(high_findings) == 0, f"False positive HIGH findings: {[f.rule_name for f in high_findings]}"
        assert esc is False, f"Unexpected escalation on clean template: {reasons}"
        assert rec == "可直接通过"

    def test_vendor_redline_catches_all_key_traps_and_escalates(self) -> None:
        risky_path = SAMPLE_DIR / "02_供应商回传修改版_含典型风险.docx"
        if not risky_path.exists():
            pytest.skip("Sample vendor redline not generated")

        engine = RuleEngine()
        doc = _load_sample_docx(risky_path)
        findings = engine.analyze(doc)
        checklist = auto_prefill_checklist(doc, findings, get_default_checklist())
        esc, reasons, rec = engine.evaluate_escalation(findings, checklist)

        rule_ids = {f.rule_id for f in findings}
        expected_traps = {
            "R005",  # 保底采购量
            "R007",  # 排他独家
            "R010",  # 单方涨价
            "R013",  # 未税/6%普票
            "R018",  # 3日验收期过短
            "R019",  # 逾期未异议视为合格
            "R020",  # 隐蔽瑕疵免责
            "R021",  # 30%定金
            "R022",  # 先款后票
            "R024",  # 单方停供
            "R025",  # 每日千分之二违约金
            "R028",  # 6个月质保期
            "R029",  # 返修运费甲方承担
            "R032",  # 5%责任上限
            "R034",  # 排除间接损失
            "R038",  # 自动续期
            "R044",  # 缺失廉洁条款
            "R047",  # 乙方所在地管辖
            "R051",  # 空白占位符
            "R053",  # 大小写金额与税率前后不一致
            "R054",  # 集团连带保证责任
            "R055",  # 知识产权担保限缩
            "R056",  # 不可抗力扩大
        }
        missing_traps = expected_traps - rule_ids
        assert not missing_traps, f"Missed expected vendor traps: {missing_traps}"
        assert esc is True
        assert rec == "触发红线-必须转专职法务复核"
        assert len(reasons) >= 10
