"""Generate realistic Chinese centralized procurement framework agreement samples (.docx).

Outputs:
1. sample_contracts/01_我方标准集采框架协议模板.docx
2. sample_contracts/02_供应商回传修改版_含典型风险.docx
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


OUTPUT_DIR = Path(__file__).resolve().parent


def _configure_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(10.5)


def _add_title(doc: Document, title: str, subtitle: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(title)
    run.bold = True
    run.font.size = Pt(16)
    run.font.name = "Microsoft YaHei"
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run2 = p2.add_run(subtitle)
    run2.font.size = Pt(10)
    run2.font.color.rgb = RGBColor(0x55, 0x55, 0x55)


def _add_heading_article(doc: Document, text: str) -> None:
    p = doc.add_heading(text, level=2)
    for run in p.runs:
        run.font.name = "Microsoft YaHei"
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        run.font.size = Pt(12)
        run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)


def _add_body(doc: Document, text: str) -> None:
    p = doc.add_paragraph(text)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.25


def _add_price_table(doc: Document, headers: list[str], rows: list[list[str]]) -> None:
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    hdr_cells = table.rows[0].cells
    for idx, text in enumerate(headers):
        hdr_cells[idx].text = text
        for p in hdr_cells[idx].paragraphs:
            for r in p.runs:
                r.bold = True

    for row_idx, row_data in enumerate(rows, start=1):
        cells = table.rows[row_idx].cells
        for col_idx, val in enumerate(row_data):
            cells[col_idx].text = val


def build_standard_template(output_path: Path) -> None:
    doc = Document()
    _configure_styles(doc)

    _add_title(
        doc,
        "集团集中采购框架协议（标准模板）",
        "协议编号：JC-FW-2026-001    版本：V3.2（买方标准版）",
    )

    _add_body(doc, "甲方（采购方）：华东智造集团有限公司（含合并报表范围内下属分子公司及关联主体）")
    _add_body(doc, "法定代表人/授权代表：张明远    联系地址：上海市浦东新区张江高科技园区科苑路888号")
    _add_body(doc, "乙方（供应方）：盛达工业精密设备有限公司")
    _add_body(doc, "法定代表人/授权代表：李建国    联系地址：苏州市工业园区星湖街218号")
    _add_body(doc, "签署日期：2026年04月15日    签署地点：上海市浦东新区")

    _add_body(
        doc,
        "鉴于甲方及其下属各业务单元拟通过集团集中采购方式向乙方采购工业自动化备件及辅材，"
        "根据《中华人民共和国民法典》及相关法律法规，经友好协商，达成如下框架协议：",
    )

    _add_heading_article(doc, "第一条 合作范围与框架协议性质")
    _add_body(
        doc,
        "1.1 本协议为双方就工业自动化备件及辅材集中采购事宜达成的框架性协议，用于确定采购价格上限、"
        "质量标准、交付条件、结算方式及违约责任等通用条款。具体采购品类、数量、交货时间及交货地点"
        "以甲方或其下属公司另行签发的书面《采购订单》为准。",
    )
    _add_body(
        doc,
        "1.2 本协议不构成甲方或任何下属公司的最低采购量承诺或保底采购义务。甲方有权根据实际经营需求"
        "决定是否下达采购订单及具体采购数量，且本协议不具有排他性，甲方有权随时向任何第三方采购同类或替代产品。",
    )

    _add_heading_article(doc, "第二条 适用主体与订单效力")
    _add_body(
        doc,
        "2.1 本协议项下价格及商务条款自动适用于甲方及其全部全资子公司、控股子公司、分公司及甲方书面确认的关联公司"
        "（以下合称“下单主体”）。各下单主体有权直接依据本协议向乙方发出采购订单并独立完成收货、验收与结算。",
    )
    _add_body(
        doc,
        "2.2 各下单主体独立承担其各自采购订单项下的付款及相关合同责任，甲方不对下属子公司或关联公司的订单"
        "承担连带付款责任或担保责任。单个订单与本协议约定不一致的，原则上以本协议为准，但订单明确约定对甲方更有利条件的除外。",
    )

    _add_heading_article(doc, "第三条 价格机制与调价规则")
    _add_body(
        doc,
        "3.1 附件一《集采目录价格表》所列单价为本协议有效期内固定最高限价，均包含13%增值税专用发票税款、"
        "包装费、国内运输费、装卸费、保险费及技术服务费，乙方不得另行收取任何未约定费用。",
    )
    _add_body(
        doc,
        "3.2 协议期内，未经甲方书面同意，乙方不得以原材料波动、汇率变化、人工上涨等任何理由单方提高价格。"
        "如市场同类产品价格下调或乙方给予其他同等规模客户的供货价格低于本协议约定价格的，乙方应自动同步下调"
        "本协议价格，确保甲方始终享有最惠客户待遇。",
    )

    _add_heading_article(doc, "第四条 交付、验收与质量保证")
    _add_body(
        doc,
        "4.1 乙方应在收到采购订单后24小时内书面确认，并严格按照订单约定交货期将货物运抵甲方指定仓库"
        "（上海市浦东新区川沙路168号集团中心仓或订单指定地点），随货提供出厂合格证、检测报告及装箱单。",
    )
    _add_body(
        doc,
        "4.2 甲方应在货物送达后15个工作日内完成数量及外观初步验收。初步验收合格不免除乙方对货物内在质量、"
        "技术参数及隐蔽瑕疵的法定及约定质量责任。货物质量保证期为自终验收合格之日起24个月；质保期内出现质量问题的，"
        "乙方应在24小时内响应并在72小时内免费维修或更换全新合格品，相关往返物流及拆装费用由乙方全额承担。",
    )

    _add_heading_article(doc, "第五条 结算方式与付款条件")
    _add_body(
        doc,
        "5.1 本协议项下无预付款。下单主体于每月25日前与乙方核对上月已终验收合格的到货清单；对账无误后，"
        "乙方应开具税率为13%的合法合规增值税专用发票。下单主体在收到合格发票且货物无质量异议后60日内通过银行转账支付货款。",
    )
    _add_body(
        doc,
        "5.2 如乙方存在逾期交货、质量不合格或其他违约情形，甲方及下单主体有权直接从应付乙方的任意一笔货款中"
        "行使抵销权，扣除相应违约金、赔偿金及返工费用，且不构成甲方逾期付款。",
    )

    _add_heading_article(doc, "第六条 协议期限、变更与解除")
    _add_body(
        doc,
        "6.1 本协议有效期为一年，自2026年05月01日起至2027年04月30日止。有效期届满本协议自动终止，"
        "不实行自动续期；如需续签，须经双方另行协商并签署书面续签协议。本协议终止不影响已生效采购订单的继续履行及质保义务。",
    )
    _add_body(
        doc,
        "6.2 乙方发生实质性违约、连续两次逾期交货超过7日、供应假冒伪劣产品、擅自转包分包、主体资质被吊销"
        "或违反廉洁条款的，甲方有权书面通知立即单方解除本协议及未履行订单，且无需承担任何违约责任。"
        "此外，甲方因业务调整提前30日书面通知乙方的，有权无责终止本协议（便利解除权），仅就已交付验收合格货物结算。",
    )

    _add_heading_article(doc, "第七条 违约责任与损害赔偿")
    _add_body(
        doc,
        "7.1 乙方逾期交货的，每逾期一日应按延迟交付订单总金额的0.5%向甲方支付违约金；逾期超过15日的，"
        "甲方有权取消订单并另行向第三方紧急采购，由此产生的采购差价、加急运费及违约金均由乙方承担。",
    )
    _add_body(
        doc,
        "7.2 因乙方产品质量缺陷、供货中断或违反本协议约定给甲方或下单主体造成损失的，乙方应全额赔偿"
        "包括但不限于直接经济损失、返工费用、替代采购差价、合理的停产停工损失、向第三方支付的违约赔偿"
        "以及甲方维权产生的律师费、诉讼费、鉴定费和差旅费，本协议不对乙方的违约损害赔偿设定责任上限。",
    )

    _add_heading_article(doc, "第八条 知识产权与保密义务")
    _add_body(
        doc,
        "8.1 乙方保证其提供的全部货物、技术资料及软件均拥有合法完整的知识产权，不侵犯任何第三方专利权、"
        "商标权、著作权或商业秘密。若因此导致甲方被第三方索赔或起诉，乙方应负责应诉并全额承担赔偿金、和解费及律师费。",
    )
    _add_body(
        doc,
        "8.2 双方应对在本协议磋商、签署及履行过程中获知的对方商业秘密、采购价格、技术图纸及订单数据严格保密。"
        "未经对方书面许可，不得向任何第三方披露或用于本协议以外用途。本保密义务自协议终止之日起持续有效5年。",
    )

    _add_heading_article(doc, "第九条 廉洁自律与反商业贿赂条款")
    _add_body(
        doc,
        "9.1 乙方承诺严格遵守国家反商业贿赂法律法规及甲方集团廉洁管理制度，严禁以任何形式向甲方及其下属公司"
        "员工或亲属提供回扣、礼金、有价证券、购物卡、宴请、旅游、干股或任何其他不正当利益输送。",
    )
    _add_body(
        doc,
        "9.2 乙方违反廉洁承诺的，甲方有权立即单方解除本协议及全部未履行订单，将乙方列入集团永久黑名单，"
        "并要求乙方支付本协议项下累计订单金额20%（且不低于人民币50万元）的廉洁违约金；涉嫌犯罪的，移交司法机关处理。",
    )

    _add_heading_article(doc, "第十条 不可抗力")
    _add_body(
        doc,
        "10.1 因地震、台风、洪水、战争等不能预见、不能避免且不能克服的法定不可抗力导致本协议无法履行的，"
        "受影响方应在事件发生后48小时内书面通知对方，并在15日内提供有权机关出具的证明文件。"
        "双方明确确认，原材料价格波动、劳动力成本上升、资金周转困难、上游供应商违约等商业经营风险不属于不可抗力。",
    )

    _add_heading_article(doc, "第十一条 法律适用与争议解决")
    _add_body(
        doc,
        "11.1 本协议适用中华人民共和国法律。因本协议或具体采购订单引起的任何争议，双方应首先友好协商解决；"
        "协商不成的，任何一方均有权向甲方所在地有管辖权的人民法院提起诉讼。",
    )

    _add_heading_article(doc, "第十二条 附件与生效")
    _add_body(
        doc,
        "12.1 本协议一式四份，甲乙双方各执两份，自双方法定代表人或授权代表签字并加盖公章之日起生效。"
        "附件一《集采目录价格表》为本协议不可分割的组成部分，具有同等法律效力。",
    )

    _add_heading_article(doc, "附件一：集采目录价格表（含13%增值税专用发票）")
    _add_price_table(
        doc,
        ["序号", "物料编码", "品名与规格型号", "单位", "含税最高限价（元）", "税率"],
        [
            ["1", "MAT-1001", "光电传感器 GX-F12A（IP67）", "个", "185.00", "13%专票"],
            ["2", "MAT-1002", "伺服电机驱动器 SD-750W", "台", "2,450.00", "13%专票"],
            ["3", "MAT-1003", "工业以太网交换机 8口导轨式", "台", "680.00", "13%专票"],
            ["4", "MAT-1004", "高柔性拖链电缆 4x1.5mm²", "米", "18.50", "13%专票"],
        ],
    )

    _add_body(doc, "")
    _add_body(doc, "甲方（盖章）：华东智造集团有限公司        乙方（盖章）：盛达工业精密设备有限公司")
    _add_body(doc, "授权代表签字：张明远                        授权代表签字：李建国")
    _add_body(doc, "日期：2026年04月15日                        日期：2026年04月15日")

    doc.save(str(output_path))


def build_vendor_redlined_risky(output_path: Path) -> None:
    doc = Document()
    _configure_styles(doc)

    _add_title(
        doc,
        "集团集中采购框架协议（供应商修改反馈版）",
        "协议编号：JC-FW-2026-____    版本：乙方修订稿",
    )

    _add_body(doc, "甲方（采购方）：华东智造集团有限公司")
    _add_body(doc, "法定代表人/授权代表：张明远    联系地址：上海市浦东新区张江高科技园区科苑路888号")
    _add_body(doc, "乙方（供应方）：盛达工业精密设备有限公司")
    _add_body(doc, "法定代表人/授权代表：____    联系地址：苏州市工业园区星湖街218号    联系电话：____")
    _add_body(doc, "签署日期：2026年__月__日    签署地点：苏州市工业园区")

    _add_body(
        doc,
        "鉴于甲方及其下属各业务单元拟通过集团集中采购方式向乙方采购工业自动化备件及辅材，"
        "根据《中华人民共和国民法典》及相关法律法规，经友好协商，达成如下框架协议：",
    )

    _add_heading_article(doc, "第一条 合作范围与框架协议性质")
    _add_body(
        doc,
        "1.1 本协议为双方就工业自动化备件及辅材集中采购事宜达成的框架性协议。具体采购品类、数量及交货时间"
        "以甲方或其下属公司另行签发的书面《采购订单》为准，交货地点为____。",
    )
    _add_body(
        doc,
        "1.2 甲方承诺在本协议有效期内向乙方采购金额不低于人民币伍佰万元整（小写：¥4,500,000.00元）"
        "作为保底最低采购量承诺；若协议期满实际采购总额未达到上述最低采购额的，甲方应就差额部分的30%向乙方支付违约补偿金。"
        "同时，在协议有效期内，乙方作为甲方上述品类的独家排他供应商，甲方及其关联公司不得向任何第三方采购相同或可替代产品。",
    )

    _add_heading_article(doc, "第二条 适用主体与订单效力")
    _add_body(
        doc,
        "2.1 本协议项下价格及商务条款适用于甲方及其书面列明的子公司（下单主体）。各下单主体依据本协议下达采购订单。",
    )
    _add_body(
        doc,
        "2.2 甲方对其全部下属子公司、分公司及关联公司在采购订单项下的全部付款义务及违约责任承担不可撤销的连带保证责任。"
        "订单与本协议冲突时，以乙方出具的订单确认书及送货单条款为准。",
    )

    _add_heading_article(doc, "第三条 价格机制与调价规则")
    _add_body(
        doc,
        "3.1 附件一《集采目录价格表》所列单价为基准出厂未税价，不含运费、包装费、保险费及现场技术服务费，"
        "相关运杂费由甲方按实际发生额另行承担。",
    )
    _add_body(
        doc,
        "3.2 协议期内，如主要原材料价格上涨超过5%、汇率波动或市场供需变化，乙方有权提前7日书面通知甲方后"
        "单方上调供货价格；甲方未在收到通知后3日内提出书面异议的，视为甲方同意并接受调整后的新价格。"
        "乙方不承诺给予甲方最惠客户待遇或随市场降价。",
    )

    _add_heading_article(doc, "第四条 交付、验收与质量保证")
    _add_body(
        doc,
        "4.1 乙方在收到采购订单及预付款后安排排产，具体交货期以乙方排产计划为准，不因交货延迟承担违约金。",
    )
    _add_body(
        doc,
        "4.2 货物送达甲方指定地点后3个自然日内，甲方应完成全部验收并出具书面异议；逾期未提出书面异议的，"
        "即视为货物数量及质量完全合格，验收合格后乙方不再承担任何质量瑕疵或隐蔽缺陷责任。"
        "货物质量保证期为自出厂之日起6个月，且仅限乙方工厂内返修，往返运费由甲方承担。",
    )

    _add_heading_article(doc, "第五条 结算方式与付款条件")
    _add_body(
        doc,
        "5.1 每笔采购订单生效后3日内，甲方应先向乙方支付订单总金额30%作为预付款/定金；货物发运前支付50%；"
        "余款20%于货物送达后7日内付清。发票按13%增值税专用发票在收到全额货款后30日内开具。",
    )
    _add_body(
        doc,
        "5.2 甲方及下单主体不得以质量争议、对账未完成或违约金主张为由扣减、抵销或延期支付货款。"
        "若甲方或任一关联公司逾期付款超过5日的，乙方有权立即单方暂停全部订单的生产与供货，并要求按每日千分之二计收逾期违约金，"
        "乙方暂停供货不承担任何违约责任。",
    )

    _add_heading_article(doc, "第六条 协议期限、变更与解除")
    _add_body(
        doc,
        "6.1 本协议有效期为一年，自2026年05月01日起至2027年04月30日止。有效期届满前60日，如任何一方未以书面形式"
        "通知对方终止的，本协议将自动续期一年，且以此类推无限顺延。",
    )
    _add_body(
        doc,
        "6.2 未经乙方书面同意，甲方不得单方提前解除或终止本协议；如甲方单方提前终止的，应向乙方支付剩余预计采购额"
        "25%的违约金并赔偿乙方全部备货损失。乙方如遇产能紧张，提前15日通知甲方即可解除未履行订单且无需担责。",
    )

    _add_heading_article(doc, "第七条 违约责任与损害赔偿")
    _add_body(
        doc,
        "7.1 如因乙方原因逾期交货超过30日的，乙方按延迟交付部分货款总额的每日0.05%支付违约金，且逾期违约金总额"
        "不超过该笔延迟货物金额的2%。",
    )
    _add_body(
        doc,
        "7.2 无论基于合同、侵权或其他任何法律事由，乙方在本协议及全部订单项下承担的累计赔偿责任上限"
        "不得超过对应争议单笔订单已实收货款金额的5%。在任何情况下，乙方均不对甲方的停产损失、预期利润损失、"
        "商誉损失、替代采购差价或第三方索赔等任何间接损失、附带损失或后果性损失承担赔偿责任。",
    )

    _add_heading_article(doc, "第八条 知识产权与保密义务")
    _add_body(
        doc,
        "8.1 乙方仅在其已知范围内声明所供产品不故意侵犯中国境内已公告专利权；如发生第三方知识产权侵权纠纷，"
        "乙方仅在赔偿上限内承担责任，且有权选择替换产品或退还货款作为唯一救济方式。",
    )
    _add_body(
        doc,
        "8.2 双方应对本协议价格予以保密，保密期限仅限于本协议有效期内。甲方同意乙方可在对外宣传材料中"
        "无偿使用甲方公司名称及商标标识作为成功案例展示。",
    )

    # Note: 第九条 廉洁自律与反商业贿赂条款 was intentionally deleted by vendor!

    _add_heading_article(doc, "第九条 不可抗力")
    _add_body(
        doc,
        "9.1 本协议所称不可抗力包括地震、台风、洪水、战争，以及原材料价格大幅上涨、上游芯片及元器件供应短缺、"
        "物流运力紧张、电力限产及乙方内部生产调整等情形。发生上述情形的，乙方免除全部逾期交付及供货不能的违约责任。",
    )

    _add_heading_article(doc, "第十条 法律适用与争议解决")
    _add_body(
        doc,
        "10.1 本协议适用中华人民共和国法律。因本协议或采购订单引起的任何争议，双方协商不成的，"
        "任何一方应向乙方所在地有管辖权的人民法院提起诉讼，诉讼期间甲方仍应继续按期支付未争议货款。",
    )

    _add_heading_article(doc, "第十一条 附件与生效")
    _add_body(
        doc,
        "11.1 本协议一式两份，双方各执一份，自盖章之日起生效。附件一《集采目录价格表》为本协议组成部分。",
    )

    _add_heading_article(doc, "附件一：集采目录价格表（不含税出厂价，另开6%增值税普通发票）")
    _add_price_table(
        doc,
        ["序号", "物料编码", "品名与规格型号", "单位", "不含税单价（元）", "税率说明"],
        [
            ["1", "MAT-1001", "光电传感器 GX-F12A（IP67）", "个", "198.00", "6%普票另计"],
            ["2", "MAT-1002", "伺服电机驱动器 SD-750W", "台", "2,680.00", "6%普票另计"],
            ["3", "MAT-1003", "工业以太网交换机 8口导轨式", "台", "720.00", "6%普票另计"],
            ["4", "MAT-1004", "高柔性拖链电缆 4x1.5mm²", "米", "21.00", "6%普票另计"],
        ],
    )

    _add_body(doc, "")
    _add_body(doc, "甲方（盖章）：华东智造集团有限公司        乙方（盖章）：盛达工业精密设备有限公司")
    _add_body(doc, "授权代表签字：____                          授权代表签字：李建国")
    _add_body(doc, "日期：2026年__月__日                        日期：2026年04月16日")

    doc.save(str(output_path))


def generate_all(output_dir: Path | None = None) -> tuple[Path, Path]:
    target_dir = output_dir or OUTPUT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    standard_path = target_dir / "01_我方标准集采框架协议模板.docx"
    risky_path = target_dir / "02_供应商回传修改版_含典型风险.docx"
    build_standard_template(standard_path)
    build_vendor_redlined_risky(risky_path)
    return standard_path, risky_path


if __name__ == "__main__":
    p1, p2 = generate_all()
    print(f"Generated: {p1}")
    print(f"Generated: {p2}")
