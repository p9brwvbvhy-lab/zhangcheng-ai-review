from __future__ import annotations

import pytest

from zhangcheng.engine import ReviewEngine


def test_compliant_sample_gets_high_score(engine, sample_texts):
    result = engine.review_text(sample_texts["compliant"], filename="compliant.txt")
    assert result.score >= 95
    assert result.counts["high"] == 0
    assert result.stats["article_count"] == 43
    assert result.stats["chapter_count"] == 10
    assert all(item.status == "已覆盖" for item in result.coverage)


def test_risky_sample_triggers_expected_rules(engine, sample_texts):
    result = engine.review_text(sample_texts["risky"], filename="risky.txt")
    ids = {finding.rule_id for finding in result.findings}
    expected = {"CAP-005", "GOV-001", "GOV-002", "GOV-005", "GOV-006", "REP-004", "FIN-002", "OPS-001", "OPS-004", "DISS-002"}
    assert expected.issubset(ids)
    assert result.score < 60
    assert result.counts["high"] >= 8


def test_one_person_company_alternatives(engine, sample_texts):
    result = engine.review_text(sample_texts["one_person"], filename="one_person.txt")
    assert result.is_one_person
    statuses = {item.key: item.status for item in result.coverage}
    assert statuses["shareholders_meeting"] == "法定调整"
    assert statuses["supervision"] == "替代安排"
    assert result.score >= 95


def test_company_type_detection(engine):
    llc = engine.review_text("示例有限公司章程\n第一条 公司名称为示例有限公司。", filename="llc.txt")
    jsc = engine.review_text("示例股份有限公司章程\n第一条 公司名称为示例股份有限公司。", filename="jsc.txt")
    assert llc.company_type == "有限责任公司"
    assert jsc.company_type == "股份有限公司"


def test_empty_text_is_rejected(engine):
    with pytest.raises(ValueError):
        engine.review_text("", filename="empty.txt")


def test_score_dimensions_are_consistent(engine, sample_texts):
    result = engine.review_text(sample_texts["risky"], filename="risky.txt")
    assert 0 <= result.score <= 100
    assert all(0 <= item.score <= 100 for item in result.dimensions)
    assert sum(result.counts.values()) == len(result.findings)


def test_jsc_missing_profit_and_liquidation_are_high(engine):
    text = "示例股份有限公司章程\n第一条 公司名称为示例股份有限公司，住所为上海市。\n第二条 公司经营范围为技术服务。"
    result = engine.review_text(text, filename="jsc.txt")
    severities = {item.category: item.severity for item in result.findings if item.type == "missing"}
    assert severities["profit_distribution"] == "high"
    assert severities["dissolution_liquidation"] == "high"
