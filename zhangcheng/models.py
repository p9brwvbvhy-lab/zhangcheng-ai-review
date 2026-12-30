"""审查结果领域模型与序列化。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ClassifiedArticle:
    index: int
    number: str
    text: str
    chapter: str
    chapter_title: str
    category: str
    category_name: str
    confidence: float
    top3: tuple[tuple[str, float], ...] = field(default_factory=tuple)
    classification_source: str = "model"


@dataclass
class Evidence:
    article_number: str
    text: str
    confidence: float


@dataclass
class Finding:
    id: str
    rule_id: str
    category: str
    category_name: str
    dimension: str
    dimension_name: str
    severity: str
    type: str
    title: str
    description: str
    legal_basis: tuple[str, ...]
    legal_excerpt: str
    suggestion: str
    evidence: tuple[Evidence, ...] = field(default_factory=tuple)
    confidence: float = 0.95


@dataclass
class Coverage:
    key: str
    name: str
    dimension: str
    dimension_name: str
    requirement: str
    status: str
    article_count: int
    confidence: float
    legal_ref: str
    description: str
    article_numbers: tuple[str, ...] = field(default_factory=tuple)


@dataclass
class DimensionScore:
    key: str
    name: str
    description: str
    score: int
    high: int
    medium: int
    low: int


@dataclass
class ReviewResult:
    result_id: str
    filename: str
    title: str
    company_name: str
    company_type: str
    is_one_person: bool
    created_at: str
    score: int
    grade: str
    grade_label: str
    summary: str
    narrative_source: str
    counts: dict[str, int]
    stats: dict[str, int]
    dimensions: list[DimensionScore]
    coverage: list[Coverage]
    findings: list[Finding]
    articles: list[ClassifiedArticle]
    image_url: str
    json_url: str
    legal_notice: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
