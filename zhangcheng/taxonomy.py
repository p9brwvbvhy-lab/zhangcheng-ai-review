"""审查分类体系：分类名、审查维度与法律依据保持单一来源。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    key: str
    name: str
    dimension: str
    dimension_key: str
    requirement: str
    missing_severity: str
    legal_ref: str
    description: str
    fallback_keywords: tuple[str, ...]


@dataclass(frozen=True)
class Dimension:
    key: str
    name: str
    description: str


DIMENSIONS: tuple[Dimension, ...] = (
    Dimension("foundation", "基础登记", "名称、住所与经营范围是否齐备"),
    Dimension("capital", "资本与股东", "出资安排是否明确，股东权利是否可落地"),
    Dimension("governance", "治理结构", "权力机构、监督机构与法定代表人是否匹配"),
    Dimension("operation", "运营与变更", "分配、担保、关联交易与增减资是否可预期"),
    Dimension("termination", "终止与附则", "退出、清算、修改与生效规则是否完整"),
)


CATEGORIES: tuple[Category, ...] = (
    Category(
        "basic_info", "公司名称与住所", "基础登记", "foundation", "必载", "high",
        "《公司法》第46条第1项、第95条第1项、第7—8条",
        "公司名称应标明组织形态，住所应与主要办事机构所在地一致。",
        ("公司名称", "名称为", "住所", "主要办事机构"),
    ),
    Category(
        "business_scope", "经营范围", "基础登记", "foundation", "必载", "high",
        "《公司法》第46条第2项、第95条第2项、第9条",
        "经营范围应明确；须经批准的项目应在取得批准后开展。",
        ("经营范围", "经营项目", "一般经营项目"),
    ),
    Category(
        "capital_contribution", "注册资本与股东出资", "资本与股东", "capital", "必载", "high",
        "《公司法》第46条第3—5项、第47—54条、第95条第4、6项",
        "注册资本、股东、出资额、出资方式与出资日期应具体明确。",
        ("注册资本", "认缴", "实缴", "出资额", "缴足", "出资方式"),
    ),
    Category(
        "shareholder_rights", "股东权利与义务", "资本与股东", "capital", "倡导", "low",
        "《公司法》第57条、第210条",
        "建议明示知情权、表决权、分红权与出资义务，减少解释争议。",
        ("股东享有", "股东有权", "查阅", "复制", "知情权", "出资义务"),
    ),
    Category(
        "equity_transfer", "股权转让与继承", "资本与股东", "capital", "倡导", "medium",
        "《公司法》第84—90条",
        "建议约定对外转让通知、优先购买权及股东资格继承规则。",
        ("股权转让", "转让股权", "优先购买权", "股东资格继承", "转让其出资"),
    ),
    Category(
        "shareholders_meeting", "股东会", "治理结构", "governance", "必载（一人公司可调整）", "high",
        "《公司法》第46条第6项、第58—66条",
        "应明确股东会组成、职权与议事规则；一人公司可采用股东书面决定。",
        ("股东会", "股东大会", "股东会议", "股东决定"),
    ),
    Category(
        "board", "董事会", "治理结构", "governance", "必载（小型公司可替代）", "high",
        "《公司法》第46条第6项、第67—75条",
        "应明确董事会组成、职权与议事规则；小型公司可设一名董事。",
        ("董事会", "董事任期", "董事成员", "不设董事会", "设一名董事", "执行董事"),
    ),
    Category(
        "supervision", "监督机构", "治理结构", "governance", "条件适用", "high",
        "《公司法》第46条第6项、第69条、第76—83条",
        "可根据公司规模选择监事会、一名监事、审计委员会等法定监督安排。",
        ("监事会", "监事", "审计委员会", "不设监事"),
    ),
    Category(
        "legal_representative", "法定代表人", "治理结构", "governance", "必载", "high",
        "《公司法》第10—11条、第46条第7项、第95条第8项",
        "应明确法定代表人产生、变更办法，并由执行公司事务的董事或经理担任。",
        ("法定代表人", "法人代表"),
    ),
    Category(
        "profit_distribution", "利润分配与公积金", "运营与变更", "operation", "倡导（股份公司必载）", "medium",
        "《公司法》第210—214条、第95条第10项",
        "宜明确实缴出资比例、法定公积金与分配时点，避免与法定规则冲突。",
        ("利润分配", "分配利润", "法定公积金", "弥补亏损", "分取红利"),
    ),
    Category(
        "investment_guarantee", "对外投资与担保", "运营与变更", "operation", "倡导", "medium",
        "《公司法》第15条",
        "建议明确投资、担保的决议机构与限额，并为股东及实际控制人担保设置特别规则。",
        ("对外投资", "对外担保", "提供担保", "担保限额"),
    ),
    Category(
        "related_party", "关联交易与竞业限制", "运营与变更", "operation", "倡导", "low",
        "《公司法》第182—186条",
        "建议约定关联交易报告、审批与回避规则，以及竞业限制的审批程序。",
        ("关联交易", "关联关系", "关联董事", "竞业", "同类业务"),
    ),
    Category(
        "capital_change", "增资与减资", "运营与变更", "operation", "倡导", "low",
        "《公司法》第218—228条",
        "宜明确增减资程序、优先认缴与债权人保护安排。",
        ("增加注册资本", "减少注册资本", "增资", "减资", "新增资本"),
    ),
    Category(
        "dissolution_liquidation", "解散与清算", "终止与附则", "termination", "倡导（股份公司必载）", "medium",
        "《公司法》第229—242条、第95条第11项",
        "宜明确解散事由、清算组组成、债权人通知与剩余财产分配。",
        ("解散", "清算组", "清算", "注销登记", "剩余财产"),
    ),
    Category(
        "amendment_misc", "章程修改与附则", "终止与附则", "termination", "倡导", "low",
        "《公司法》第5条、第66条、第87条",
        "宜明确修改程序、解释、生效、附件与未尽事宜处理。",
        ("本章程的修改", "修改章程", "本章程自", "未尽事宜", "解释权", "附件"),
    ),
)

CATEGORY_MAP: dict[str, Category] = {item.key: item for item in CATEGORIES}
DIMENSION_MAP: dict[str, Dimension] = {item.key: item for item in DIMENSIONS}

SEVERITY_LABELS: dict[str, str] = {
    "high": "高风险",
    "medium": "中风险",
    "low": "提示",
}

SEVERITY_WEIGHTS: dict[str, int] = {
    "high": 16,
    "medium": 8,
    "low": 3,
}
