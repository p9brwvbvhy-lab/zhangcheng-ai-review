from __future__ import annotations

import csv
from pathlib import Path

from zhangcheng.classifier import ClauseClassifier, domain_rule_label
from zhangcheng.rules import cn_to_int

ROOT = Path(__file__).resolve().parent.parent


def test_chinese_number_conversion():
    assert cn_to_int("二十") == 20
    assert cn_to_int("三") == 3
    assert cn_to_int("10") == 10
    assert cn_to_int("一百零五") == 105


def test_domain_rule_prior_handles_common_legal_phrases():
    assert domain_rule_label("公司的法定代表人由财务负责人担任。") == "legal_representative"
    assert domain_rule_label("股东会作出决议，应当经代表过半数表决权的股东通过。") == "shareholders_meeting"
    assert domain_rule_label("董事可以自营或者为他人经营与本公司同类的业务。") == "related_party"
    assert domain_rule_label("公司不设董事会，设一名董事。") == "board"


def test_model_evaluation_meets_threshold():
    model = ClauseClassifier.load()
    with (ROOT / "data" / "clause_corpus.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["split"] == "test"]
    predictions = model.predict([row["text"] for row in rows])
    accuracy = sum(row["label"] == prediction.label for row, prediction in zip(rows, predictions)) / len(rows)
    assert accuracy >= 0.90
    assert all(0 <= prediction.confidence <= 1 for prediction in predictions)


def test_fallback_prediction_returns_valid_category():
    from zhangcheng.classifier import fallback_predict

    prediction = fallback_predict("公司名称和住所")
    assert prediction.label == "basic_info"
    assert 0 < prediction.confidence <= 1
