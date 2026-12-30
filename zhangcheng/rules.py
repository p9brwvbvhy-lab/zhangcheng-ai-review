"""章程完整性与法律合规规则。

规则分两层：结构完整性（必载条款是否出现）与风险条款（出现后是否与新法冲突）。
所有规则都保留法条依据和可回看的原文证据，避免“黑箱结论”。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .legal_basis import basis, excerpt
from .models import ClassifiedArticle, Coverage, Evidence, Finding
from .taxonomy import CATEGORY_MAP, DIMENSION_MAP, SEVERITY_LABELS


CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000}


def cn_to_int(value: str) -> int | None:
    value = value.strip()
    if not value:
        return None
    if value.isdigit():
        return int(value)
    if any(char not in CN_DIGITS and char not in CN_UNITS for char in value):
        return None
    total = 0
    current = 0
    for char in value:
        if char in CN_DIGITS:
            current = CN_DIGITS[char]
        else:
            unit = CN_UNITS[char]
            total += (current or 1) * unit
            current = 0
    return total + current


def _percent(value: str) -> int | None:
    value = value.strip()
    if "%" in value:
        digits = re.sub(r"\D", "", value)
        return int(digits) if digits else None
    value = value.removeprefix("百分之")
    return cn_to_int(value)


def _sentences(text: str) -> list[str]:
    return [item.strip() for item in re.split(r"[。；;\n]+", text) if item.strip()]


@dataclass
class RuleContext:
    articles: list[ClassifiedArticle]
    grouped: dict[str, list[ClassifiedArticle]]
    full_text: str
    company_type: str
    is_one_person: bool

    def category_text(self, key: str) -> str:
        return "\n".join(article.text for article in self.grouped.get(key, []))

    def evidence(self, key: str, patterns: tuple[str, ...] = (), limit: int = 3) -> tuple[Evidence, ...]:
        articles = self.grouped.get(key, [])
        if patterns:
            selected = [article for article in articles if any(re.search(pattern, article.text) for pattern in patterns)]
        else:
            selected = articles
        return tuple(
            Evidence(article_number=article.number, text=article.text[:700], confidence=article.confidence)
            for article in selected[:limit]
        )


CATEGORY_BASIS: dict[str, tuple[int, ...]] = {
    "basic_info": (46,),
    "business_scope": (46,),
    "capital_contribution": (46, 47),
    "shareholder_rights": (57,),
    "equity_transfer": (84, 90),
    "shareholders_meeting": (46, 59, 66),
    "board": (46, 67, 68, 70, 75),
    "supervision": (46, 69, 76, 83),
    "legal_representative": (10, 46),
    "profit_distribution": (210,),
    "investment_guarantee": (15,),
    "related_party": (182, 185),
    "capital_change": (224,),
    "dissolution_liquidation": (232, 235, 236),
    "amendment_misc": (5, 66),
}


def completeness_findings(coverage: list[Coverage], company_type: str = "有限责任公司") -> list[Finding]:
    findings: list[Finding] = []
    for item in coverage:
        if item.status != "缺失":
            continue
        category = CATEGORY_MAP[item.key]
        legal_articles = CATEGORY_BASIS[item.key]
        severity = category.missing_severity
        if company_type == "股份有限公司" and item.key in {"profit_distribution", "dissolution_liquidation"}:
            severity = "high"
        if item.key == "supervision":
            description = "未识别到监事会、监事、审计委员会等监督安排。普通有限责任公司原则上应设监事会；规模较小或股东人数较少的公司可依法采用替代安排，但应在章程中写明。"
            suggestion = "根据公司规模和治理需要，选择“监事会 / 一名监事 / 审计委员会 / 经全体股东一致同意不设监事”之一，并写明组成、职权和议事规则。"
        elif item.key == "shareholders_meeting":
            description = "未识别到股东会职权与议事规则。除一人公司依法不设股东会外，有限责任公司应明确权力机构的组成、职权和议事程序。"
            suggestion = "补充股东会组成、职权、召集主持、表决比例、会议记录等规则；如系一人公司，改为明确股东书面决定程序。"
        else:
            description = f"未识别到“{item.name}”相关条款，当前文本在该维度存在结构缺口。{item.requirement}条款应结合公司类型、规模和登记要求人工复核。"
            suggestion = category.description
        findings.append(
            Finding(
                id=f"MISSING-{item.key.upper()}",
                rule_id="STRUCT-001",
                category=item.key,
                category_name=item.name,
                dimension=item.dimension,
                dimension_name=item.dimension_name,
                severity=severity,
                type="missing",
                title=f"缺少“{item.name}”条款",
                description=description,
                legal_basis=basis(*legal_articles),
                legal_excerpt=excerpt(legal_articles[0]),
                suggestion=suggestion,
                confidence=0.90,
            )
        )
    return findings


def _finding(
    ctx: RuleContext,
    *,
    rule_id: str,
    category: str,
    severity: str,
    title: str,
    description: str,
    legal_articles: tuple[int, ...],
    suggestion: str,
    finding_type: str = "compliance",
    patterns: tuple[str, ...] = (),
    confidence: float = 0.96,
) -> Finding:
    category_info = CATEGORY_MAP[category]
    return Finding(
        id=f"{rule_id}-{category.upper()}",
        rule_id=rule_id,
        category=category,
        category_name=category_info.name,
        dimension=category_info.dimension_key,
        dimension_name=DIMENSION_MAP[category_info.dimension_key].name,
        severity=severity,
        type=finding_type,
        title=title,
        description=description,
        legal_basis=basis(*legal_articles),
        legal_excerpt=excerpt(legal_articles[0]),
        suggestion=suggestion,
        evidence=ctx.evidence(category, patterns),
        confidence=confidence,
    )


def run_compliance_checks(ctx: RuleContext) -> list[Finding]:
    findings: list[Finding] = []

    # ---------- 基础登记：有条款但要素不完整 ----------
    text = ctx.category_text("basic_info")
    if text:
        if not re.search(r"住所|地址|主要办事机构", text):
            findings.append(_finding(ctx, rule_id="BASE-002", category="basic_info", severity="medium",
                title="公司住所记载不完整", description="已识别到公司基本信息条款，但未看到住所、地址或主要办事机构所在地表述。",
                legal_articles=(46,), suggestion="补充公司住所，并与营业执照登记地址及主要办事机构保持一致。",
                finding_type="partial"))
        if not re.search(r"名称|名称为", text):
            findings.append(_finding(ctx, rule_id="BASE-003", category="basic_info", severity="medium",
                title="公司名称记载不完整", description="已识别到公司基本信息条款，但未看到明确的公司名称。",
                legal_articles=(46,), suggestion="补充完整公司名称，并核对与营业执照名称一致。",
                finding_type="partial"))

    # ---------- 资本与出资 ----------
    text = ctx.category_text("capital_contribution")
    if text:
        if not re.search(r"注册资本", text):
            findings.append(_finding(ctx, rule_id="CAP-002", category="capital_contribution", severity="medium",
                title="未明确注册资本金额", description="已识别到出资条款，但未看到注册资本金额。",
                legal_articles=(46, 47), suggestion="明确注册资本总额、币种及与营业执照一致。", finding_type="partial"))
        if not re.search(r"货币|实物|知识产权|土地使用权|股权|债权|出资方式|非货币财产", text):
            findings.append(_finding(ctx, rule_id="CAP-003", category="capital_contribution", severity="medium",
                title="未明确出资方式", description="已识别到出资条款，但未看到货币或非货币财产等出资方式。",
                legal_articles=(46, 48), suggestion="逐项列明股东出资方式；非货币出资应依法评估作价并办理财产权转移。", finding_type="partial"))
        has_deadline = re.search(r"\d{4}\s*年\s*\d{1,2}\s*月|(?:[一二三四五六七八九十两\d]{1,3})年内|出资日期|缴足日期", text)
        if not has_deadline:
            findings.append(_finding(ctx, rule_id="CAP-004", category="capital_contribution", severity="medium",
                title="未明确股东出资日期", description="已识别到出资条款，但未看到具体出资日期或可计算的缴足期限。",
                legal_articles=(46, 49), suggestion="为每名股东列明出资额、方式和缴足日期，并确保符合五年缴足规则。", finding_type="partial"))

        if ctx.company_type == "有限责任公司":
            deadline_pattern = re.compile(
                r"(?:出资期限|认缴期限|缴足|缴清|实缴|成立之日起|成立后)[^。；\n]{0,35}?"
                r"(?<!\d)([0-9]{1,2}|[零〇一二三四五六七八九十百两]{1,3})年"
            )
            for match in deadline_pattern.finditer(text):
                raw = match.group(1)
                if "〇" in raw and len(raw) > 2:
                    continue
                years = cn_to_int(raw)
                if years and years > 5:
                    findings.append(_finding(ctx, rule_id="CAP-005", category="capital_contribution", severity="high",
                        title=f"出资期限为{raw}年，超过五年上限",
                        description="2023年修订《公司法》要求有限责任公司全体股东认缴的出资额自公司成立之日起五年内缴足。该期限表述可能超出法定上限。",
                        legal_articles=(47,), suggestion="将出资期限调整为自公司成立之日起五年内缴足；存量公司还应结合国务院注册资本过渡规定另行核查。",
                        patterns=(re.escape(match.group(0)),)))
                    break

    # ---------- 股东会表决 ----------
    text = ctx.category_text("shareholders_meeting")
    if text:
        special_terms = ("修改章程", "修改公司章程", "增加或者减少注册资本", "增加注册资本", "减少注册资本", "合并", "分立", "解散", "变更公司形式")
        lower_terms = ("二分之一以上", "半数以上", "过半数", "1/2以上", "50%以上")
        ordinary_reported = False
        special_reported = False
        for sentence in _sentences(text):
            has_special = any(term in sentence for term in special_terms)
            has_two_thirds = "三分之二" in sentence or "2/3" in sentence
            if has_special and any(term in sentence for term in lower_terms) and not has_two_thirds and not special_reported:
                findings.append(_finding(ctx, rule_id="GOV-001", category="shareholders_meeting", severity="high",
                    title="特别决议事项的表决比例低于三分之二",
                    description="修改章程、增减注册资本、合并、分立、解散、变更公司形式等事项，依法应经代表三分之二以上表决权的股东通过。",
                    legal_articles=(66,), suggestion="将特别决议事项统一调整为“经代表三分之二以上表决权的股东通过”。",
                    patterns=(re.escape(sentence),)))
                special_reported = True
                continue
            if not has_special and re.search(r"股东会|决议", sentence) and any(term in sentence for term in ("二分之一以上", "半数以上", "1/2以上", "50%以上")) and not ordinary_reported:
                findings.append(_finding(ctx, rule_id="GOV-002", category="shareholders_meeting", severity="high",
                    title="普通决议门槛写成了“二分之一以上/半数以上”",
                    description="《公司法》第六十六条要求普通决议经代表“过半数”表决权的股东通过。“以上”包含本数，因此“二分之一以上”可能允许恰好50%赞成即通过，低于法定门槛。",
                    legal_articles=(66,), suggestion="将普通决议门槛改为“经代表过半数表决权的股东通过”，不要使用“二分之一以上”。",
                    patterns=(re.escape(sentence),)))
                ordinary_reported = True
        if re.search(r"决议|表决", text) and not re.search(r"三分之二|2/3", text):
            findings.append(_finding(ctx, rule_id="GOV-003", category="shareholders_meeting", severity="low",
                title="建议明示特别决议的三分之二门槛", description="未在股东会条款中看到三分之二以上表决权的特别决议规则；即使法律已有兜底，明示有助于减少会议争议。",
                legal_articles=(66,), suggestion="列明修改章程、增减资、合并、分立、解散、变更公司形式的特别决议门槛。",
                finding_type="quality", confidence=0.82))
        if "决定公司的经营方针和投资计划" in text:
            findings.append(_finding(ctx, rule_id="GOV-004", category="shareholders_meeting", severity="low",
                title="沿用旧法“决定经营方针和投资计划”表述",
                description="新《公司法》第五十九条未再列举股东会“决定公司的经营方针和投资计划”，董事会职权中规定“决定公司的经营计划和投资方案”。章程可授予其他职权，但建议避免旧模板无意识沿用。",
                legal_articles=(59, 67), suggestion="结合治理架构，将经营计划与投资方案的决策权限明确配置给董事会，或在章程中说明保留该职权的商业理由。",
                finding_type="quality", confidence=0.86))

    # ---------- 董事会与监督机构 ----------
    text = ctx.category_text("board")
    if text:
        for match in re.finditer(r"董事(?:会成员)?[^。；\n]{0,12}?任期[^。；\n]{0,15}?([0-9]{1,2}|[零〇一二三四五六七八九十百两]{1,3})年", text):
            years = cn_to_int(match.group(1))
            if years and years > 3:
                findings.append(_finding(ctx, rule_id="GOV-005", category="board", severity="high",
                    title=f"董事任期为{ match.group(1) }年，超过三年上限",
                    description="董事任期由公司章程规定，但每届任期不得超过三年。",
                    legal_articles=(70,), suggestion="将董事每届任期调整为不超过三年，并可约定连选连任。",
                    patterns=(re.escape(match.group(0)),)))
                break
        for match in re.finditer(r"董事会(?:由|成员为|设)?\s*([0-9]{1,2}|[一二两三四五六七八九十百]+)(?:名|位)?董事", text):
            count = cn_to_int(match.group(1))
            if count and count < 3 and not re.search(r"不设董事会[，,]\s*设一名董事", text):
                findings.append(_finding(ctx, rule_id="GOV-006", category="board", severity="high",
                    title="董事会人数少于三人", description="有限责任公司董事会成员应为三人以上；规模较小或股东人数较少的公司可以依法不设董事会、设一名董事。",
                    legal_articles=(68, 75), suggestion="将董事会调整为三人以上，或明确采用“不设董事会、设一名董事”的法定替代安排。",
                    patterns=(re.escape(match.group(0)),)))
                break
        if "执行董事" in text:
            findings.append(_finding(ctx, rule_id="GOV-007", category="board", severity="low",
                title="沿用“执行董事”旧称", description="新《公司法》第七十五条使用“不设董事会，设一名董事”的表述，不再使用“执行董事”概念。",
                legal_articles=(75,), suggestion="如章程选择简化治理结构，建议改为“不设董事会，设一名董事”，并同步明确其职权。",
                finding_type="quality", confidence=0.88))

    text = ctx.category_text("supervision")
    if text:
        if "不设监事会" in text and not re.search(r"设一名监事|设监事一名|审计委员会|经全体股东一致同意[，,]?\s*不设监事", text):
            findings.append(_finding(ctx, rule_id="GOV-008", category="supervision", severity="medium",
                title="仅约定不设监事会，替代监督安排不完整", description="不设监事会并不当然等于不设监事。规模较小或股东人数较少的公司可设一名监事，或经全体股东一致同意不设监事，也可在董事会设审计委员会。",
                legal_articles=(69, 76, 83), suggestion="明确选择一名监事、审计委员会或经全体股东一致同意不设监事，并完善对应职权。",
                finding_type="partial"))
        if re.search(r"不设监事(?!会)", text) and "全体股东一致同意" not in text:
            findings.append(_finding(ctx, rule_id="GOV-009", category="supervision", severity="medium",
                title="不设监事缺少全体股东一致同意安排", description="规模较小或股东人数较少的有限责任公司不设监事，应经全体股东一致同意。",
                legal_articles=(83,), suggestion="补充“经全体股东一致同意，公司不设监事”的明确决议与章程衔接安排。",
                finding_type="partial"))
        for match in re.finditer(r"监事(?:会成员)?[^。；\n]{0,12}?任期[^。；\n]{0,15}?([0-9]{1,2}|[零〇一二三四五六七八九十百两]{1,3})年", text):
            years = cn_to_int(match.group(1))
            if years and years != 3:
                findings.append(_finding(ctx, rule_id="GOV-010", category="supervision", severity="high",
                    title=f"监事任期为{ match.group(1) }年，与法定三年不符",
                    description="监事任期每届为三年，任期届满可以连选连任。",
                    legal_articles=(77,), suggestion="将监事每届任期调整为三年。",
                    patterns=(re.escape(match.group(0)),)))
                break

    # ---------- 法定代表人 ----------
    text = ctx.category_text("legal_representative")
    if text:
        if not re.search(r"产生|选举|聘任|担任|委派|指定", text):
            findings.append(_finding(ctx, rule_id="REP-002", category="legal_representative", severity="medium",
                title="未明确法定代表人产生办法", description="章程应载明法定代表人的产生、变更办法。",
                legal_articles=(10, 46), suggestion="明确由代表公司执行公司事务的董事或经理担任，并写明选举、聘任或委派程序。",
                finding_type="partial"))
        if not re.search(r"变更|更换|辞任|接任|继任|补选", text):
            findings.append(_finding(ctx, rule_id="REP-003", category="legal_representative", severity="medium",
                title="未明确法定代表人变更办法", description="已识别到法定代表人条款，但未看到辞任后的变更、补任或接任程序。",
                legal_articles=(10, 46), suggestion="补充法定代表人辞任、变更决议、登记变更及交接程序。",
                finding_type="partial"))
        for sentence in _sentences(text):
            if "法定代表人" in sentence and re.search(r"监事|财务负责人|会计|出纳|由股东担任|股东出任", sentence) and not re.search(r"董事|经理", sentence):
                findings.append(_finding(ctx, rule_id="REP-004", category="legal_representative", severity="high",
                    title="法定代表人的任职角色不符合新法", description="法定代表人应由代表公司执行公司事务的董事或者经理担任，不能由监事、财务负责人等不承担执行公司事务职责的角色担任。",
                    legal_articles=(10,), suggestion="改为“由代表公司执行公司事务的董事/经理担任”，并明确产生和变更程序。",
                    patterns=(re.escape(sentence),)))
                break
        if re.search(r"由股东会(?:选举|任命|聘任|推举)", text) and not re.search(r"董事|经理", text) and not re.search(r"监事|财务负责人|会计|出纳|由股东担任|股东出任", text):
            findings.append(_finding(ctx, rule_id="REP-005", category="legal_representative", severity="medium",
                title="仅写股东会选举，未明确法定代表人的任职角色", description="章程可以规定选举程序，但还应明确法定代表人由代表公司执行公司事务的董事或经理担任。",
                legal_articles=(10,), suggestion="补充“由代表公司执行公司事务的董事/经理担任”，再衔接股东会选举或董事会聘任程序。",
                finding_type="partial"))

    # ---------- 利润分配 ----------
    text = ctx.category_text("profit_distribution")
    if text:
        if re.search(r"按(?:照)?(?:股东)?认缴(?:的)?出资比例分配|按认缴出资比例", text) and not re.search(r"全体股东(?:一致同意|约定|另行)", text):
            findings.append(_finding(ctx, rule_id="FIN-001", category="profit_distribution", severity="medium",
                title="利润分配比例使用“认缴出资比例”", description="新《公司法》以实缴出资比例为有限责任公司利润分配的默认规则；全体股东另有约定的除外。按认缴比例分配应确保全体股东形成有效一致约定。",
                legal_articles=(210,), suggestion="改为“按照股东实缴的出资比例分配利润”，或明确全体股东一致约定按认缴比例分配。",
                patterns=(r"认缴.{0,12}(出资比例|分配利润)",)))
        reserve_skip = re.search(r"(?:不提取|无需提取|免提)法定公积金", text)
        reserve_before = re.search(r"(百分之[0-9零〇一二三四五六七八九十两]+|\d+%)\s*(?:列入|提取)[^。；\n]{0,8}法定公积金", text)
        reserve_match = re.search(r"法定公积金[^。；\n]{0,25}?(百分之[0-9零〇一二三四五六七八九十两]+|\d+%|不提取|无需提取)", text)
        if reserve_skip or reserve_before or reserve_match:
            value = reserve_skip.group(0) if reserve_skip else reserve_before.group(1) if reserve_before else reserve_match.group(1)
            if reserve_skip or "不提取" in value or "无需提取" in value or (_percent(value) is not None and _percent(value) < 10):
                findings.append(_finding(ctx, rule_id="FIN-002", category="profit_distribution", severity="high",
                    title="法定公积金提取安排低于法定比例", description="公司分配当年税后利润时，应当提取利润的10%列入法定公积金；累计额达到注册资本50%以上的，可以不再提取。",
                    legal_articles=(210,), suggestion="明确“按当年税后利润的10%提取法定公积金，累计额达注册资本50%以上后可不再提取”。",
                    patterns=(re.escape(reserve_skip.group(0) if reserve_skip else reserve_before.group(0) if reserve_before else reserve_match.group(0)),)))
        elif "公积金" not in text:
            findings.append(_finding(ctx, rule_id="FIN-003", category="profit_distribution", severity="low",
                title="建议补充法定公积金提取规则", description="利润分配条款未提及法定公积金。法律已有强制规定，但在章程中明示有助于避免直接分配税后利润的误操作。",
                legal_articles=(210,), suggestion="补充10%法定公积金、50%累计上限及弥补亏损的先后顺序。",
                finding_type="quality", confidence=0.80))

    # ---------- 对外担保 ----------
    text = ctx.category_text("investment_guarantee")
    if text and "担保" in text:
        for sentence in _sentences(text):
            if re.search(r"股东|实际控制人", sentence) and "担保" in sentence and "董事会" in sentence and "股东会" not in sentence:
                findings.append(_finding(ctx, rule_id="OPS-001", category="investment_guarantee", severity="high",
                    title="为股东或实际控制人担保的决议机构错误", description="公司为公司股东或者实际控制人提供担保的，应当经股东会决议，不能仅由董事会决议。",
                    legal_articles=(15,), suggestion="将股东及实际控制人担保设为股东会特别决议事项，并完善关联股东回避。",
                    patterns=(re.escape(sentence),)))
                break
        if "董事会" in text and "股东会" not in text and not re.search(r"股东|实际控制人", text):
            findings.append(_finding(ctx, rule_id="OPS-002", category="investment_guarantee", severity="medium",
                title="担保决策权限建议补充股东会特别程序", description="章程可由董事会或股东会决议一般担保事项，但为股东或实际控制人提供担保依法必须经股东会决议。",
                legal_articles=(15,), suggestion="在董事会一般担保权限之外，明确股东及实际控制人担保须经股东会决议，并可设置担保限额。",
                finding_type="quality", confidence=0.88))

    # ---------- 关联交易与竞业 ----------
    text = ctx.category_text("related_party")
    if text:
        if re.search(r"关联交易|关联董事", text) and not re.search(r"回避|不参与表决|不得参与表决|弃权", text):
            findings.append(_finding(ctx, rule_id="OPS-003", category="related_party", severity="low",
                title="建议明确关联董事回避规则", description="关联交易由董事会决议时，关联董事依法不得参与表决。章程未写明并不排除法律适用，但明示可降低程序争议。",
                legal_articles=(182, 185), suggestion="补充关联交易报告、审批及关联董事回避条款。",
                finding_type="quality", confidence=0.82))
        if re.search(r"(?:董事|高级管理人员)[^。；\n]{0,20}(?:可以|有权)[^。；\n]{0,20}(?:自营|经营)[^。；\n]{0,20}同类.{0,3}业务", text) and not re.search(r"(?:董事会|股东会)[^。；\n]{0,20}(?:同意|批准|决议)", text):
            findings.append(_finding(ctx, rule_id="OPS-004", category="related_party", severity="high",
                title="竞业限制条款缺少法定审批程序", description="董事、高级管理人员未向董事会或股东会报告并经决议通过，不得自营或为他人经营同类业务。",
                legal_articles=(182, 185), suggestion="改为“经董事会或股东会报告并决议通过后，方可自营或为他人经营同类业务”，并明确回避规则。"))

    # ---------- 股权转让旧法表述 ----------
    text = ctx.category_text("equity_transfer")
    if text:
        if "视为同意转让" in text:
            findings.append(_finding(ctx, rule_id="EQ-001", category="equity_transfer", severity="low",
                title="沿用“视为同意转让”的旧法表述", description="新法下其他股东逾期未答复，视为放弃优先购买权，而非直接视为同意转让。章程可另行规定，但建议与新法衔接。",
                legal_articles=(84,), suggestion="改为“自接到书面通知之日起三十日内未答复的，视为放弃优先购买权”。",
                finding_type="quality", confidence=0.90))
        elif re.search(r"(?:须|应当|需)经其他股东过半数同意", text):
            findings.append(_finding(ctx, rule_id="EQ-002", category="equity_transfer", severity="low",
                title="保留旧法“其他股东过半数同意”表述", description="新法对外部转让采用书面通知与优先购买权机制；第八十四条同时允许章程另有规定，因此该约定不当然无效，但应确认其商业必要性。",
                legal_articles=(84,), suggestion="确认是否仍需设置同意权；如不需要，改为通知、三十日答复与优先购买权规则。",
                finding_type="quality", confidence=0.86))

    # ---------- 减资与清算 ----------
    text = ctx.category_text("capital_change")
    if text and re.search(r"减少注册资本|减资", text) and re.search(r"无需通知债权人|不通知债权人|无需公告|不公告", text):
        findings.append(_finding(ctx, rule_id="CAP-006", category="capital_change", severity="high",
            title="减资条款排除债权人通知或公告程序", description="公司减资应编制资产负债表及财产清单，并依法通知和公告债权人。",
            legal_articles=(224,), suggestion="补充减资决议后十日内通知债权人、三十日内公告及债权人清偿/担保请求权的处理规则。",
            patterns=(r"无需通知债权人|不通知债权人|无需公告|不公告",)))

    text = ctx.category_text("dissolution_liquidation")
    if text:
        if re.search(r"(?:股东|监事|经理|财务负责人)(?:为|是|担任|作为).{0,8}清算义务人", text):
            findings.append(_finding(ctx, rule_id="DISS-002", category="dissolution_liquidation", severity="high",
                title="清算义务人表述与新法不符", description="新《公司法》明确董事为公司清算义务人。清算组可以由章程另行约定组成人员，但不能据此排除董事的法定清算义务。",
                legal_articles=(232,), suggestion="保留“董事为清算义务人”的法定表述；清算组组成另行依法约定。",
                patterns=(r"(?:股东|监事|经理|财务负责人)(?:为|是|担任|作为).{0,8}清算义务人",)))
        elif "清算组由股东" in text and "董事" not in text:
            findings.append(_finding(ctx, rule_id="DISS-003", category="dissolution_liquidation", severity="low",
                title="清算组由股东组成，需衔接法定清算义务人", description="章程可以另行规定清算组组成，但新法同时规定董事为清算义务人，建议避免被误读为仅股东承担清算责任。",
                legal_articles=(232,), suggestion="补充“董事为法定清算义务人；清算组由股东会/章程另选人员组成”的衔接表述。",
                finding_type="quality", confidence=0.86))
        if "清算" not in text:
            findings.append(_finding(ctx, rule_id="DISS-004", category="dissolution_liquidation", severity="medium",
                title="仅约定解散事由，未约定清算办法", description="股份有限公司章程应载明解散事由与清算办法；有限责任公司虽非第四十六条必载事项，也建议明确清算衔接。",
                legal_articles=(232, 235, 236), suggestion="补充清算义务人、清算组组成、债权人通知公告及剩余财产分配规则。",
                finding_type="partial"))

    # ---------- 股份公司的额外必载事项 ----------
    if ctx.company_type == "股份有限公司":
        if "利润分配" not in ctx.category_text("profit_distribution"):
            # 缺失项已由完整性检查处理，此处不再重复。
            pass
        if not re.search(r"设立方式|发起设立|募集设立", ctx.full_text):
            findings.append(_finding(ctx, rule_id="JSC-001", category="basic_info", severity="medium",
                title="股份有限公司未载明设立方式", description="股份有限公司章程应当载明公司设立方式。",
                legal_articles=(95,), suggestion="明确公司采用发起设立或募集设立，并核对股份发行信息。",
                finding_type="partial", confidence=0.86))
        if not re.search(r"通知和公告|通知公告|公告办法", ctx.full_text):
            findings.append(_finding(ctx, rule_id="JSC-002", category="amendment_misc", severity="medium",
                title="股份有限公司未载明通知和公告办法", description="股份有限公司章程应当载明公司的通知和公告办法。",
                legal_articles=(95,), suggestion="补充通知和公告的方式、期限及送达规则。",
                finding_type="partial", confidence=0.86))

    # 稳定排序：高风险优先，其次中风险、提示；同级别按规则编号。
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda item: (order[item.severity], item.rule_id, item.id))
    return findings
