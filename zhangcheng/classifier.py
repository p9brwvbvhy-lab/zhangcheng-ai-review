"""可解释的轻量级中文条款分类器。

实现方式：字符 2—4 gram 特征散列（feature hashing）+ TF-IDF + 多项逻辑回归。
不依赖深度学习框架或在线 API，模型在本地训练、加载和推理。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

from .taxonomy import CATEGORY_MAP


DEFAULT_MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "clause_classifier.npz"


def _ngram_counts(text: str, ngram_range: tuple[int, int] = (2, 4), n_features: int = 4096) -> dict[int, float]:
    text = " ".join(text.lower().split())
    counts: dict[int, float] = {}
    min_n, max_n = ngram_range
    for n in range(min_n, max_n + 1):
        for i in range(max(0, len(text) - n + 1)):
            token = f"{n}:{text[i:i+n]}".encode("utf-8")
            bucket = int.from_bytes(token[:8], "big") % n_features
            counts[bucket] = counts.get(bucket, 0.0) + 1.0
    return counts


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)
    exp = np.exp(shifted)
    return exp / exp.sum(axis=1, keepdims=True)


@dataclass(frozen=True)
class Prediction:
    label: str
    label_name: str
    confidence: float
    top3: tuple[tuple[str, float], ...]
    source: str = "model"


def domain_rule_label(text: str) -> str | None:
    """法律领域主句规则：仅在出现强指征时覆盖模型，降低结构缺失误报。"""
    if "法定代表人" in text:
        return "legal_representative"
    if re.search(r"经营范围|一般经营项目|经营项目", text):
        return "business_scope"
    if re.match(r"^(股东会|股东大会)", text):
        if re.search(r"股东会(?:作出分配利润|审议批准利润分配方案)", text):
            return "profit_distribution"
        return "shareholders_meeting"
    if re.search(r"召开股东会会议", text) or re.search(r"公司设股东会|股东会由全体股东", text):
        return "shareholders_meeting"
    if re.search(r"关联交易|关联董事|竞业|同类.{0,3}业务|关联关系|商业机会|忠实义务|利益冲突", text):
        return "related_party"
    if re.match(r"^董事会", text) or re.search(r"公司(?:不)?设董事会|^董事(?:每届)?任期|董事任期|董事会成员", text):
        return "board"
    if re.match(r"^(监事会|监事|公司设监事会|公司设审计委员会|公司可以在董事会中设置|公司不设监事会|公司不设监事|公司监督机构|监督机构)", text):
        return "supervision"
    if re.match(r"^(股东享有|股东有权)", text) or re.search(r"股东在公司登记事项", text):
        return "shareholder_rights"
    if re.match(r"^股东应", text) and re.search(r"不得虚假|抽逃|配合|义务|遵守", text):
        return "shareholder_rights"
    if re.search(r"股权转让|转让股权|转让出资|优先购买权|股东资格.{0,6}继承|继承股东资格|受让人|转让方", text):
        return "equity_transfer"
    if re.search(r"对外投资|对外担保|提供担保|担保限额", text):
        return "investment_guarantee"
    if re.search(r"利润分配|分配利润|法定公积金|弥补亏损|分取红利|分红规划|分配顺序", text):
        return "profit_distribution"
    if re.search(r"解散|清算|剩余财产", text):
        return "dissolution_liquidation"
    if re.search(r"增加注册资本|减少注册资本|增资|减资|注册资本变更", text):
        if re.search(r"缴纳出资的有关规定", text):
            return "capital_contribution"
        return "capital_change"
    if re.search(r"注册资本|认缴|实缴|缴足|出资方式|出资日期|抽逃出资|出资额|货币出资|债权出资|缴纳出资|出资情况|催缴书|失权", text):
        return "capital_contribution"
    if re.search(r"公司名称|住所|名称为|主要办事机构", text):
        return "basic_info"
    if re.search(r"本章程|章程的修改|修改公司章程|未尽事宜|解释权|附件", text):
        return "amendment_misc"
    return None


class ClauseClassifier:
    """自定义 softmax 回归分类器，支持 NPZ 模型持久化。"""

    def __init__(
        self,
        weights: np.ndarray,
        intercept: np.ndarray,
        idf: np.ndarray,
        labels: Sequence[str],
        n_features: int = 4096,
        ngram_range: tuple[int, int] = (2, 4),
        l2: float = 0.002,
        temperature: float = 1.0,
    ) -> None:
        self.weights = weights
        self.intercept = intercept
        self.idf = idf
        self.labels = tuple(labels)
        self.n_features = int(n_features)
        self.ngram_range = ngram_range
        self.l2 = float(l2)
        self.temperature = float(temperature)

    @classmethod
    def fit(
        cls,
        texts: Sequence[str],
        labels: Sequence[str],
        *,
        n_features: int = 4096,
        ngram_range: tuple[int, int] = (2, 4),
        max_iter: int = 500,
        learning_rate: float = 0.08,
        l2: float = 0.002,
        random_state: int = 42,
    ) -> "ClauseClassifier":
        if len(texts) != len(labels) or not texts:
            raise ValueError("训练文本与标签数量必须一致且不能为空。")
        class_names = tuple(sorted(set(labels)))
        if len(class_names) < 2:
            raise ValueError("至少需要两个类别。")
        label_to_index = {label: i for i, label in enumerate(class_names)}

        counts = [_ngram_counts(text, ngram_range, n_features) for text in texts]
        df = np.zeros(n_features, dtype=np.float64)
        for item in counts:
            for bucket in item:
                df[bucket] += 1
        idf = np.log((1 + len(texts)) / (1 + df)) + 1.0

        matrix = np.zeros((len(texts), n_features), dtype=np.float64)
        for row, item in enumerate(counts):
            for bucket, count in item.items():
                matrix[row, bucket] = (1 + np.log(count)) * idf[bucket]
            norm = np.linalg.norm(matrix[row])
            if norm > 0:
                matrix[row] /= norm

        y = np.array([label_to_index[label] for label in labels], dtype=np.int64)
        one_hot = np.eye(len(class_names))[y]
        rng = np.random.default_rng(random_state)
        weights = rng.normal(0, 0.01, size=(n_features, len(class_names)))
        intercept = np.zeros(len(class_names), dtype=np.float64)

        m_w = np.zeros_like(weights)
        v_w = np.zeros_like(weights)
        m_b = np.zeros_like(intercept)
        v_b = np.zeros_like(intercept)
        beta1, beta2, eps = 0.9, 0.999, 1e-8
        loss_history: list[float] = []

        for step in range(1, max_iter + 1):
            probs = _softmax(matrix @ weights + intercept)
            loss = -np.log(np.clip(probs[np.arange(len(y)), y], 1e-12, 1)).mean()
            loss += 0.5 * l2 * float(np.square(weights).sum())
            loss_history.append(float(loss))

            delta = (probs - one_hot) / len(texts)
            grad_w = matrix.T @ delta + l2 * weights
            grad_b = delta.sum(axis=0)
            m_w = beta1 * m_w + (1 - beta1) * grad_w
            v_w = beta2 * v_w + (1 - beta2) * grad_w * grad_w
            m_b = beta1 * m_b + (1 - beta1) * grad_b
            v_b = beta2 * v_b + (1 - beta2) * grad_b * grad_b
            weights -= learning_rate * (m_w / (1 - beta1**step)) / (np.sqrt(v_w / (1 - beta2**step)) + eps)
            intercept -= learning_rate * (m_b / (1 - beta1**step)) / (np.sqrt(v_b / (1 - beta2**step)) + eps)

            if step > 80 and abs(loss_history[-20] - loss) < 1e-7:
                break

        model = cls(
            weights=weights,
            intercept=intercept,
            idf=idf,
            labels=class_names,
            n_features=n_features,
            ngram_range=ngram_range,
            l2=l2,
        )
        model.training_loss = loss_history[0]
        model.final_loss = loss_history[-1]
        model.iterations_run = len(loss_history)
        return model

    def _vectorize_one(self, text: str) -> np.ndarray:
        vector = np.zeros(self.n_features, dtype=np.float64)
        for bucket, count in _ngram_counts(text, self.ngram_range, self.n_features).items():
            vector[bucket] = (1 + np.log(count)) * self.idf[bucket]
        norm = np.linalg.norm(vector)
        if norm > 0:
            vector /= norm
        return vector

    def predict_proba(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.empty((0, len(self.labels)))
        matrix = np.stack([self._vectorize_one(text) for text in texts])
        return _softmax((matrix @ self.weights + self.intercept) / self.temperature)

    def predict(self, texts: Sequence[str]) -> list[Prediction]:
        if not texts:
            return []
        probabilities = self.predict_proba(texts)
        results: list[Prediction] = []
        for text, probs in zip(texts, probabilities):
            top_indices = np.argsort(probs)[::-1][:3]
            model_label = self.labels[int(top_indices[0])]
            rule_label = domain_rule_label(text)
            if rule_label:
                label = rule_label
                confidence = round(max(float(probs[top_indices[0]]), 0.86), 4)
                source = "rule_prior"
                remaining = [(self.labels[int(i)], round(float(probs[i]), 4)) for i in top_indices if self.labels[int(i)] != label]
                top3 = ((label, confidence), *remaining[:2])
            else:
                label = model_label
                confidence = round(float(probs[top_indices[0]]), 4)
                source = "model"
                top3 = tuple((self.labels[int(i)], round(float(probs[i]), 4)) for i in top_indices)
            results.append(
                Prediction(
                    label=label,
                    label_name=CATEGORY_MAP[label].name,
                    confidence=confidence,
                    top3=top3,
                    source=source,
                )
            )
        return results

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            path,
            weights=self.weights,
            intercept=self.intercept,
            idf=self.idf,
            labels=np.array(self.labels),
            n_features=np.array(self.n_features),
            ngram_min=np.array(self.ngram_range[0]),
            ngram_max=np.array(self.ngram_range[1]),
            l2=np.array(self.l2),
            temperature=np.array(self.temperature),
        )

    @classmethod
    def load(cls, path: Path = DEFAULT_MODEL_PATH) -> "ClauseClassifier":
        if not path.exists():
            raise FileNotFoundError(f"未找到模型文件：{path}，请先运行 python scripts/train_model.py")
        with np.load(path, allow_pickle=False) as data:
            return cls(
                weights=data["weights"],
                intercept=data["intercept"],
                idf=data["idf"],
                labels=tuple(str(item) for item in data["labels"]),
                n_features=int(data["n_features"]),
                ngram_range=(int(data["ngram_min"]), int(data["ngram_max"])),
                l2=float(data["l2"]),
                temperature=float(data["temperature"]),
            )


def fallback_predict(text: str) -> Prediction:
    """模型缺失时的关键词兜底，仅用于保证提示可读，不作为正式审查依据。"""
    scores = []
    for category in CATEGORY_MAP.values():
        score = sum(1.5 for keyword in category.fallback_keywords if keyword in text)
        scores.append((score, category.key))
    scores.sort(reverse=True)
    best_score, best_label = scores[0]
    if best_score <= 0:
        return Prediction("amendment_misc", CATEGORY_MAP["amendment_misc"].name, 0.20, ())
    confidence = min(0.55, 0.25 + best_score * 0.05)
    return Prediction(best_label, CATEGORY_MAP[best_label].name, round(confidence, 4), tuple((k, 0.0) for k, _ in scores[:3]))
