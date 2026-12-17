"""Structured legal review checklist for centralized procurement framework agreements."""

from __future__ import annotations

import re
from typing import Optional

from src.models import ChecklistItem, ContractDocument, ReviewFinding


# Mapping from checklist item ID -> (related rule IDs, positive regexes indicating pass if no finding, auto_pass_allowed)
_CHECKLIST_MAPPING: dict[str, tuple[list[str], list[str], bool]] = {
    "CK01": (["R003"], [r"法定代表人", r"统一社会信用代码|联系地址|住所"], False),
    "CK02": (["R001", "R002"], [r"子公司|分公司|关联(?:公司|方|主体)"], True),
    "CK03": (["R054"], [r"不对[^。；\n]{0,24}?承担连带|独立承担"], True),
    "CK04": (["R005", "R006"], [r"不承诺[^。；\n]{0,14}?最低|不构成[^。；\n]{0,20}?最低采购量"], True),
    "CK05": (["R007", "R008"], [r"非排他|不具有排他|非独家|有权[^。；\n]{0,10}?向(?:任何)?第三方采购"], True),
    "CK06": (["R009"], [r"以本协议为准|优先顺序|效力优先"], True),
    "CK07": (["R010", "R011"], [r"最高限价|未经甲方[^。；\n]{0,12}?书面同意[^。；\n]{0,24}?不得[^。；\n]{0,24}?(?:提高|上调|涨价)"], True),
    "CK08": (["R012", "R013", "R053"], [r"增值税专用发票"], True),
    "CK09": (["R015", "R016", "R017"], [r"确认|交货期|逾期交货"], True),
    "CK10": (["R018", "R019", "R020"], [r"初步验收|不免除乙方[^。；\n]{0,20}?(?:质量|隐蔽瑕疵)"], True),
    "CK11": (["R021", "R022", "R026"], [r"无预付款|收到(?:合格|合规|合法有效)?(?:增值税)?(?:专用)?发票"], True),
    "CK12": (["R024", "R025"], [r"对账|银行转账|付款"], True),
    "CK13": (["R027", "R028", "R029", "R030", "R031"], [r"质保期|质量保证期"], True),
    "CK14": (["R032", "R033", "R034"], [r"不对乙方[^。；\n]{0,16}?设定(?:赔偿|责任)上限|全额赔偿|不设(?:赔偿)?上限"], True),
    "CK15": (["R035", "R036", "R037"], [r"抵销权|直接[^。；\n]{0,12}?扣除"], True),
    "CK16": (["R038", "R039", "R040", "R041"], [r"不(?:实行|适用)?自动续期|到期自动终止"], True),
    "CK17": (["R042", "R055", "R043"], [r"不侵犯(?:任何)?第三方|知识产权"], True),
    "CK18": (["R044", "R045", "R046"], [r"廉洁|反商业贿赂|商业贿赂"], True),
    "CK19": (["R047", "R048", "R056"], [r"甲方所在地[^。；\n]{0,16}?人民法院"], True),
    "CK20": (["R051", "R052", "R053"], [r"盖章|签字"], False),
}


def get_default_checklist() -> list[ChecklistItem]:
    """Return 20 structured review checklist items tailored for part-time procurement legal reviewers."""
    return [
        ChecklistItem(
            id="CK01",
            category="主体与适用范围",
            title="核验签约主体全称、营业执照及供应商准入资质",
            guidance="确认乙方名称与中标/准入主体、开票收款账户完全一致，核验营业执照、特种行业许可及授权委托书。",
            redline=False,
        ),
        ChecklistItem(
            id="CK02",
            category="主体与适用范围",
            title="确认集团分子公司及关联方均可按同等条件直接下单",
            guidance="检查是否允许甲方下属分子公司、控股子公司及指定关联方直接适用本框架价格与条款下单采购。",
            redline=False,
        ),
        ChecklistItem(
            id="CK03",
            category="主体与适用范围",
            title="【红线】确认甲方不对下属公司/关联方订单承担连带保证责任",
            guidance="严禁约定集团总部为分子公司独立订单提供连带付款或不可撤销连带保证担保。",
            redline=True,
        ),
        ChecklistItem(
            id="CK04",
            category="框架性质与采购量",
            title="【红线】确认无保底采购量/最低采购额承诺",
            guidance="核实合同明确写明“不承诺最低采购量/金额，以实际订单为准”，不存在未达标补差或违约追责条款。",
            redline=True,
        ),
        ChecklistItem(
            id="CK05",
            category="框架性质与采购量",
            title="【红线】确认协议为非排他性，不限制向第三方采购",
            guidance="严禁约定独家供应商或排他采购义务，确保甲方有权随时向第三方询价及切换供应。",
            redline=True,
        ),
        ChecklistItem(
            id="CK06",
            category="框架性质与采购量",
            title="确认框架协议与采购订单（PO）冲突时以框架协议为准",
            guidance="防范条款被修改为“以乙方订单确认书/送货单为准”，确保框架风控底线不被单笔订单覆盖。",
            redline=False,
        ),
        ChecklistItem(
            id="CK07",
            category="价格与税费机制",
            title="【红线】确认价格锁定，严禁供应商单方涨价或默示调价",
            guidance="核查协议期内价格为最高限价，未经甲方书面同意不得上调；建议具备市场降价联动或最惠国待遇条款。",
            redline=True,
        ),
        ChecklistItem(
            id="CK08",
            category="价格与税费机制",
            title="【红线】确认含税全包价、增值税专票税率及正文附件口径一致",
            guidance="核对价格包含运费包装保险，明确开具指定税率增值税专用发票，且正文与附件价格表税率/票种一致。",
            redline=True,
        ),
        ChecklistItem(
            id="CK09",
            category="订单与交付验收",
            title="确认订单响应时限、明确交货期及逾期交货违约金",
            guidance="检查接单确认时限、标准交期约定（严禁“以乙方排产为准”）及合理逾期违约金（不宜设≤5%极低上限）。",
            redline=False,
        ),
        ChecklistItem(
            id="CK10",
            category="订单与交付验收",
            title="【红线】确认合理验收期，排除“签收即合格”及隐蔽瑕疵免责",
            guidance="到货初验期建议不少于7-15个工作日，严禁“3日内未异议视为合格”及“验收后免除隐蔽缺陷责任”。",
            redline=True,
        ),
        ChecklistItem(
            id="CK11",
            category="结算与付款风险",
            title="【红线】确认无高额预付款（≤30%且定金≤20%）且严格先票后款",
            guidance="优先货到验收合格后月结；严禁先款后票，必须明确乙方未提供合规专票时甲方有权顺延付款且不违约。",
            redline=True,
        ),
        ChecklistItem(
            id="CK12",
            category="结算与付款风险",
            title="【红线】确认排除供应商单方停供权，且甲方逾期违约金合理",
            guidance="严禁约定因个别争议或逾期即暂停全部订单供货；甲方逾期付款违约金不应超过LPR或日0.05%。",
            redline=True,
        ),
        ChecklistItem(
            id="CK13",
            category="质量保证与售后",
            title="确认质保期（≥12个月自验收日起算）、退换货费用及替代采购权",
            guidance="核对质保起算点为终验合格日而非出厂日，质量退换往返费用由乙方承担，且具备紧急替代采购差价追偿权。",
            redline=False,
        ),
        ChecklistItem(
            id="CK14",
            category="违约与责任限制",
            title="【红线】确认未设低比例供应商赔偿上限，且未排除间接/停产损失",
            guidance="严禁将乙方总赔偿上限压至合同/订单额100%以下（如5%/10%）或免除停产损失、替代采购差价等间接损失。",
            redline=True,
        ),
        ChecklistItem(
            id="CK15",
            category="违约与责任限制",
            title="确认乙方无单方任意解约权，且甲方享有货款直接抵扣权",
            guidance="防止乙方因产能紧张单方通知解约，并保留甲方直接从应付货款中扣减违约金与赔偿款的权利。",
            redline=False,
        ),
        ChecklistItem(
            id="CK16",
            category="期限续签与退出",
            title="【红线】确认协议期满不自动续期，具备甲方无因退出及在途订单衔接",
            guidance="严禁静默自动续期或无限顺延；确认甲方可提前30日书面通知无责终止，并明确终止后在途订单处理。",
            redline=True,
        ),
        ChecklistItem(
            id="CK17",
            category="知产保密与合规",
            title="【红线】确认完整第三方知识产权不侵权担保及双向保密义务",
            guidance="严禁将知产担保限缩为“已知范围/不故意”或套用赔偿上限；确认双向保密且未经许可不得使用甲方商号宣传。",
            redline=True,
        ),
        ChecklistItem(
            id="CK18",
            category="知产保密与合规",
            title="【红线】确认具备廉洁/反商业贿赂条款且禁止擅自转包分包",
            guidance="集团集采强制红线：必须包含廉洁反腐败一票否决条款及禁止供应商擅自转包/分包条款。",
            redline=True,
        ),
        ChecklistItem(
            id="CK19",
            category="不可抗力与争议解决",
            title="【红线】确认甲方所在地法院管辖，且不可抗力未不当纳入商业风险",
            guidance="严禁接受乙方所在地法院管辖；严禁将原材料涨价、芯片缺料、电力限产或排产调整塞入不可抗力免责范围。",
            redline=True,
        ),
        ChecklistItem(
            id="CK20",
            category="形式与文本完整性",
            title="人工终核：消除空白占位符、核对大小写金额/中标目录价及签章页",
            guidance="提交用印前逐项核对下划线/待填项、大小写金额一致性、附件价格表与招采中标底稿一致及双栏签署页完整。",
            redline=False,
        ),
    ]


def auto_prefill_checklist(
    doc: Optional[ContractDocument],
    findings: list[ReviewFinding],
    checklist: list[ChecklistItem] | None = None,
    overwrite_existing: bool = True,
) -> list[ChecklistItem]:
    """Prefill checklist statuses and notes based on automated scan findings.

    Args:
        doc: The reviewed ContractDocument (may be None if only findings are passed).
        findings: Automated review findings from RuleEngine.analyze().
        checklist: Existing checklist items to update; creates defaults if None.
        overwrite_existing: If False, skips items already manually marked by reviewer.

    Returns:
        Updated list of ChecklistItem objects.
    """
    items = checklist if checklist is not None else get_default_checklist()
    active_findings = [f for f in findings if f.status != "已忽略"]
    findings_by_rule: dict[str, list[ReviewFinding]] = {}
    for f in active_findings:
        findings_by_rule.setdefault(f.rule_id, []).append(f)

    full_text = ""
    if doc is not None:
        full_text = doc.full_text or "\n".join(p.text for p in doc.paragraphs)

    for item in items:
        if not overwrite_existing and item.result != "未核查":
            continue

        mapping = _CHECKLIST_MAPPING.get(item.id)
        if not mapping:
            continue

        rule_ids, positive_patterns, auto_pass_allowed = mapping
        matched_findings: list[ReviewFinding] = []
        for rid in rule_ids:
            matched_findings.extend(findings_by_rule.get(rid, []))

        # Redline items should only be flagged "存在风险" by HIGH/MEDIUM or redline findings,
        # not by minor LOW/INFO optimization hints.
        effective_findings = (
            [
                mf
                for mf in matched_findings
                if mf.escalate_to_legal or mf.risk_level.severity_rank >= 2
            ]
            if item.redline
            else matched_findings
        )

        if effective_findings:
            names = []
            for mf in effective_findings:
                if mf.rule_name not in names:
                    names.append(mf.rule_name)
            item.result = "存在风险"
            item.checked = True
            item.note = f"[自动预填] 命中 {len(effective_findings)} 项风险：{'；'.join(names[:3])}"
            continue

        # No mapped finding triggered
        has_positive = any(re.search(pat, full_text) for pat in positive_patterns) if full_text else False
        if auto_pass_allowed and has_positive:
            item.result = "通过"
            item.checked = True
            item.note = "[自动预填] 自动扫描已检出保护条款且未命中风险，建议人工终核确认。"
        elif auto_pass_allowed and not full_text:
            item.result = "未核查"
            item.checked = False
            item.note = ""
        else:
            item.result = "未核查"
            item.checked = False
            item.note = "[需人工核查] 涉及营业执照/中标价/用印等线下核验要素，请人工确认。"

    return items
