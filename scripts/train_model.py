"""训练本地条款分类器并输出可复核的评估材料。"""

from __future__ import annotations

import csv
import json
import platform
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zhangcheng.classifier import ClauseClassifier
from zhangcheng.taxonomy import CATEGORIES, CATEGORY_MAP


DATA = ROOT / "data" / "clause_corpus.csv"
MODEL_DIR = ROOT / "models"


def classification_metrics(y_true: list[str], y_pred: list[str], labels: list[str]) -> dict:
    rows = {}
    f1_values = []
    for label in labels:
        tp = sum(1 for truth, pred in zip(y_true, y_pred) if truth == label and pred == label)
        fp = sum(1 for truth, pred in zip(y_true, y_pred) if truth != label and pred == label)
        fn = sum(1 for truth, pred in zip(y_true, y_pred) if truth == label and pred != label)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        support = tp + fn
        rows[label] = {
            "name": CATEGORY_MAP[label].name,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": support,
        }
        f1_values.append(f1)
    accuracy = sum(1 for truth, pred in zip(y_true, y_pred) if truth == pred) / len(y_true)
    return {
        "accuracy": round(accuracy, 4),
        "macro_f1": round(float(np.mean(f1_values)), 4),
        "weighted_f1": round(sum(row["f1"] * row["support"] for row in rows.values()) / len(y_true), 4),
        "per_class": rows,
    }


def confusion_matrix(y_true: list[str], y_pred: list[str], labels: list[str]) -> list[list[int]]:
    index = {label: i for i, label in enumerate(labels)}
    matrix = [[0 for _ in labels] for _ in labels]
    for truth, pred in zip(y_true, y_pred):
        matrix[index[truth]][index[pred]] += 1
    return matrix


def write_confusion_markdown(matrix: list[list[int]], labels: list[str], path: Path) -> None:
    header = "| 实际 \\ 预测 | " + " | ".join(CATEGORY_MAP[label].name for label in labels) + " |"
    separator = "| --- | " + " | ".join("---" for _ in labels) + " |"
    lines = [header, separator]
    for label, row in zip(labels, matrix):
        lines.append("| " + CATEGORY_MAP[label].name + " | " + " | ".join(str(value) for value in row) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    if not DATA.exists():
        raise SystemExit("未找到语料，请先运行 python scripts/build_corpus.py")
    with DATA.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    train_rows = [row for row in rows if row["split"] == "train"]
    test_rows = [row for row in rows if row["split"] == "test"]
    labels = [category.key for category in CATEGORIES]

    model = ClauseClassifier.fit(
        [row["text"] for row in train_rows],
        [row["label"] for row in train_rows],
        n_features=4096,
        ngram_range=(2, 4),
        max_iter=500,
        learning_rate=0.08,
        l2=0.002,
        random_state=42,
    )
    predictions = model.predict([row["text"] for row in test_rows])
    y_pred = [item.label for item in predictions]
    y_true = [row["label"] for row in test_rows]
    metrics = classification_metrics(y_true, y_pred, labels)
    probabilities = model.predict_proba([row["text"] for row in test_rows])
    pure_labels = [model.labels[int(index)] for index in probabilities.argmax(axis=1)]
    pure_metrics = classification_metrics(y_true, pure_labels, labels)
    override_count = sum(1 for item in predictions if item.source == "rule_prior")
    override_correct = sum(1 for row, item in zip(test_rows, predictions) if item.source == "rule_prior" and row["label"] == item.label)
    matrix = confusion_matrix(y_true, y_pred, labels)

    model.save(MODEL_DIR / "clause_classifier.npz")
    metrics.update({
        "model": "feature_hashing_tfidf_softmax_regression+domain_rule_prior",
        "pure_model_accuracy": pure_metrics["accuracy"],
        "hybrid_accuracy": metrics["accuracy"],
        "rule_prior_override_count": override_count,
        "rule_prior_override_accuracy": round(override_correct / override_count, 4) if override_count else 0.0,
        "train_size": len(train_rows),
        "test_size": len(test_rows),
        "feature_dimensions": model.n_features,
        "ngram_range": list(model.ngram_range),
        "iterations_run": model.iterations_run,
        "initial_loss": round(float(model.training_loss), 6),
        "final_training_loss": round(float(model.final_loss), 6),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "trained_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    })

    errors = []
    for row, prediction in zip(test_rows, predictions):
        if row["label"] != prediction.label:
            errors.append({
                "text": row["text"],
                "expected": row["label"],
                "predicted": prediction.label,
                "confidence": prediction.confidence,
            })

    confusion_pairs = Counter((truth, pred) for truth, pred in zip(y_true, y_pred) if truth != pred)
    metrics["top_confusions"] = [
        {"expected": expected, "predicted": predicted, "count": count}
        for (expected, predicted), count in confusion_pairs.most_common(8)
    ]
    metrics["test_errors"] = errors

    (MODEL_DIR / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    write_confusion_markdown(matrix, labels, MODEL_DIR / "confusion_matrix.md")
    with (ROOT / "data" / "evaluation_predictions.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["text", "expected", "predicted", "confidence", "correct"])
        writer.writeheader()
        for row, prediction in zip(test_rows, predictions):
            writer.writerow({
                "text": row["text"],
                "expected": row["label"],
                "predicted": prediction.label,
                "confidence": prediction.confidence,
                "correct": int(row["label"] == prediction.label),
            })

    card = f"""# 条款分类模型卡

- 模型名称：章程条款轻量分类器 v1.0
- 模型类型：字符 2—4 gram 特征散列 + TF-IDF + 多项逻辑回归，并叠加法律领域主句规则先验
- 训练框架：NumPy 自实现，完全本地训练与推理
- 模型文件：`models/clause_classifier.npz`
- 语料规模：{len(rows)} 条（训练 {len(train_rows)}，测试 {len(test_rows)}），覆盖 {len(labels)} 类条款
- 纯模型测试集准确率：{pure_metrics['accuracy']:.2%}
- 混合分类器测试集准确率：{metrics['accuracy']:.2%}
- 测试集 Macro-F1：{metrics['macro_f1']:.4f}
- 领域规则覆盖测试样本：{override_count}/{len(test_rows)}

## 预期用途

对公司章程条款进行粗粒度结构分类，为后续规则审查提供条款类别。适合课程演示、小规模离线原型，不替代律师的专业判断。

## 数据说明

语料为开发者自主编写的章程条款句式，不含真实客户、真实公司或真实案件信息。测试集采用固定随机种子的分层划分。语料分布与真实章程可能存在差异，测试集指标不代表真实业务准确率。

## 风险与限制

1. 长条款可能同时包含多个审查主题，模型只输出一个主类别。
2. 对行业特殊条款、股东协议附件、扫描件 OCR 噪声较敏感。
3. 置信度来自 softmax 输出，未经大规模真实数据校准，不应被解释为法律结论正确率。
4. 分类错误可能造成“缺失”误报；所有结果必须保留原文定位与人工复核入口。
"""
    (MODEL_DIR / "model_card.md").write_text(card, encoding="utf-8")

    print(f"训练完成：{len(train_rows)} 条；测试：{len(test_rows)} 条")
    print(f"Accuracy={metrics['accuracy']:.4f} Macro-F1={metrics['macro_f1']:.4f} Weighted-F1={metrics['weighted_f1']:.4f}")
    print(f"迭代次数：{model.iterations_run}；训练损失：{model.training_loss:.4f} → {model.final_loss:.4f}")
    print("主要混淆：", metrics["top_confusions"])
    for error in errors[:10]:
        print("ERROR", error["expected"], "->", error["predicted"], error["text"])


if __name__ == "__main__":
    main()
