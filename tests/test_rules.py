from __future__ import annotations

import pytest

from zhangcheng.engine import ReviewEngine


def review(text: str, engine: ReviewEngine):
    return engine.review_text(text, filename="test.txt")


def rule_ids(result) -> set[str]:
    return {finding.rule_id for finding in result.findings}


def test_five_year_deadline_rule(engine, sample_texts):
    result = review(sample_texts["risky"], engine)
    assert "CAP-005" in rule_ids(result)
    assert any("二十年" in finding.title for finding in result.findings if finding.rule_id == "CAP-005")


def test_exact_five_year_deadline_is_not_flagged(engine):
    text = "测试有限公司章程\n第一条 公司注册资本为人民币100万元，股东甲以货币出资，自公司成立之日起五年内缴足。"
    assert "CAP-005" not in rule_ids(review(text, engine))


def test_legal_representative_role_rule(engine):
    text = "测试有限公司章程\n第一条 公司的法定代表人由财务负责人担任，由股东会选举产生。"
    result = review(text, engine)
    assert "REP-004" in rule_ids(result)
    assert "REP-005" not in rule_ids(result)


def test_resolution_threshold_rules(engine, sample_texts):
    ids = rule_ids(review(sample_texts["risky"], engine))
    assert "GOV-001" in ids
    assert "GOV-002" in ids


def test_supervision_alternative_rules(engine):
    only_board = review("测试有限公司章程\n第一条 公司不设监事会。", engine)
    assert "GOV-008" in rule_ids(only_board)

    one_supervisor = review("测试有限公司章程\n第一条 公司不设监事会，设一名监事，行使监事会职权。", engine)
    assert "GOV-008" not in rule_ids(one_supervisor)
    assert "GOV-009" not in rule_ids(one_supervisor)

    no_supervisor = review("测试有限公司章程\n第一条 经全体股东一致同意，公司不设监事。", engine)
    assert "GOV-009" not in rule_ids(no_supervisor)


def test_profit_reserve_rule(engine):
    low_reserve = review("测试有限公司章程\n第一条 公司分配税后利润时，按百分之五提取法定公积金。", engine)
    assert "FIN-002" in rule_ids(low_reserve)
    lawful_reserve = review("测试有限公司章程\n第一条 公司分配税后利润时，按百分之十提取法定公积金。", engine)
    assert "FIN-002" not in rule_ids(lawful_reserve)


def test_shareholder_guarantee_rule(engine):
    text = "测试有限公司章程\n第一条 公司为股东或者实际控制人提供担保的，由董事会决议。"
    assert "OPS-001" in rule_ids(review(text, engine))


def test_missing_supervision_is_high_risk(engine):
    text = "测试有限公司章程\n第一条 公司名称为测试有限公司，住所为上海市。"
    result = review(text, engine)
    finding = next(item for item in result.findings if item.category == "supervision")
    assert finding.severity == "high"
    assert finding.type == "missing"
