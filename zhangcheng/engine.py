"""审查编排：解析 → 分类 → 覆盖判断 → 规则检查 → 评分 → 结果对象。"""

from __future__ import annotations

import re
import secrets
from datetime import datetime
from pathlib import Path

from .classifier import ClauseClassifier, DEFAULT_MODEL_PATH, fallback_predict
from .models import ClassifiedArticle, Coverage, DimensionScore, ReviewResult
from .parser import normalize_text, split_articles
from .rules import RuleContext, completeness_findings, run_compliance_checks
from .taxonomy import CATEGORIES, DIMENSIONS, SEVERITY_LABELS, SEVERITY_WEIGHTS


LEGAL_NOTICE = (
    "本报告由“章程智审”基于有限规则库与本地文本分类模型生成，仅用于辅助审查和风险提示，"
    "不构成正式法律意见书。具体结论应结合公司类型、成立时间、行业准入、登记机关要求及最新法规，"
    "由执业律师人工复核。"
)


def detect_company_type(text: str) -> str:
    jsc_hits = len(re.findall(r"股份有限公司|股份公司", text))
    llc_hits = len(re.findall(r"有限责任公司|(?<!股份)有限公司|一人有限公司", text))
    return "股份有限公司" if jsc_hits > llc_hits else "有限责任公司"


def detect_one_person(text: str) -> bool:
    return bool(re.search(r"唯一股东|一人有限责任公司|一人有限公司|自然人独资|法人独资|单个股东", text))


def extract_company_name(title: str, text: str) -> str:
    patterns = (
        r"公司名称\s*[：:]\s*([^\n；。]{2,60})",
        r"公司名称为\s*([^\n，。；]{2,60})",
        r"名称为\s*([^\n，。；]{2,60})",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            name = match.group(1).strip(" ，,；;")
            return re.sub(r"(?:本公司)?公司章程$", "", name)[:60]
    name = re.sub(r"\s*(?:公司章程|章程)$", "", title).strip()
    return name[:60] or "未识别公司名称"


class ReviewEngine:
    def __init__(self, model_path: Path = DEFAULT_MODEL_PATH) -> None:
        self.model_available = True
        self.model_warning = ""
        try:
            self.classifier = ClauseClassifier.load(model_path)
        except Exception as exc:
            self.classifier = None
            self.model_available = False
            self.model_warning = str(exc)

    def _classify(self, articles) -> list[ClassifiedArticle]:
        if self.model_available and self.classifier is not None:
            predictions = self.classifier.predict([article.text for article in articles])
            return [
                ClassifiedArticle(
                    index=article.index,
                    number=article.number,
                    text=article.text,
                    chapter=article.chapter,
                    chapter_title=article.chapter_title,
                    category=prediction.label,
                    category_name=prediction.label_name,
                    confidence=prediction.confidence,
                    top3=prediction.top3,
                    classification_source=prediction.source,
                )
                for article, prediction in zip(articles, predictions)
            ]
        results: list[ClassifiedArticle] = []
        for article in articles:
            prediction = fallback_predict(article.text)
            results.append(
                ClassifiedArticle(
                    index=article.index,
                    number=article.number,
                    text=article.text,
                    chapter=article.chapter,
                    chapter_title=article.chapter_title,
                    category=prediction.label,
                    category_name=prediction.label_name,
                    confidence=prediction.confidence,
                    top3=prediction.top3,
                    classification_source=prediction.source,
                )
            )
        return results

    def review_text(
        self,
        text: str,
        *,
        filename: str = "未命名章程",
        title: str | None = None,
        result_id: str | None = None,
    ) -> ReviewResult:
        text = normalize_text(text)
        if not text:
            raise ValueError("章程正文不能为空。")
        parsed_title, raw_articles, chapters = split_articles(text)
        if not raw_articles:
            raise ValueError("未识别到可审查的条款，请上传标准公司章程。")
        articles = self._classify(raw_articles)

        company_type = detect_company_type(text)
        is_one_person = company_type == "有限责任公司" and detect_one_person(text)
        grouped = {category.key: [] for category in CATEGORIES}
        for article in articles:
            grouped[article.category].append(article)

        coverage: list[Coverage] = []
        for category in CATEGORIES:
            found = grouped[category.key]
            status = "已覆盖"
            if not found:
                if category.key == "supervision" and re.search(r"审计委员会|设一名监事|设监事一名|不设监事(?!会)", text):
                    status = "替代安排"
                elif category.key == "shareholders_meeting" and is_one_person and re.search(r"股东决定|股东书面决定|书面决定", text):
                    status = "法定调整"
                else:
                    status = "缺失"
            confidence = round(sum(article.confidence for article in found) / len(found), 4) if found else 0.0
            coverage.append(
                Coverage(
                    key=category.key,
                    name=category.name,
                    dimension=category.dimension_key,
                    dimension_name=category.dimension,
                    requirement=category.requirement,
                    status=status,
                    article_count=len(found),
                    confidence=confidence,
                    legal_ref=category.legal_ref,
                    description=category.description,
                    article_numbers=tuple(article.number for article in found),
                )
            )

        ctx = RuleContext(
            articles=articles,
            grouped=grouped,
            full_text=text,
            company_type=company_type,
            is_one_person=is_one_person,
        )
        findings = completeness_findings(coverage, company_type=company_type) + run_compliance_checks(ctx)

        counts = {"high": 0, "medium": 0, "low": 0}
        for finding in findings:
            counts[finding.severity] += 1

        dimensions: list[DimensionScore] = []
        for dimension in DIMENSIONS:
            relevant = [finding for finding in findings if finding.dimension == dimension.key]
            deduction = sum(SEVERITY_WEIGHTS[finding.severity] for finding in relevant)
            dimensions.append(
                DimensionScore(
                    key=dimension.key,
                    name=dimension.name,
                    description=dimension.description,
                    score=max(0, 100 - deduction),
                    high=sum(1 for finding in relevant if finding.severity == "high"),
                    medium=sum(1 for finding in relevant if finding.severity == "medium"),
                    low=sum(1 for finding in relevant if finding.severity == "low"),
                )
            )
        score = max(0, 100 - sum(SEVERITY_WEIGHTS[finding.severity] for finding in findings))
        grade, grade_label = ("A", "结构清晰") if score >= 90 else ("B", "整体良好") if score >= 80 else ("C", "待完善") if score >= 60 else ("D", "优先整改")
        narrative_source = "模板综述" if self.model_available else "关键词兜底"
        summary = self._build_summary(score, grade_label, counts, findings, len(chapters), len(articles))

        result_id = result_id or secrets.token_hex(6)
        return ReviewResult(
            result_id=result_id,
            filename=filename,
            title=parsed_title if title is None else title,
            company_name=extract_company_name(parsed_title if title is None else title, text),
            company_type=company_type,
            is_one_person=is_one_person,
            created_at=datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            score=score,
            grade=grade,
            grade_label=grade_label,
            summary=summary,
            narrative_source=narrative_source,
            counts=counts,
            stats={
                "article_count": len(articles),
                "chapter_count": len(chapters),
                "character_count": len(text),
                "covered_count": sum(1 for item in coverage if item.status == "已覆盖"),
                "missing_count": sum(1 for item in coverage if item.status == "缺失"),
                "model_available": int(self.model_available),
                "low_confidence_articles": sum(1 for article in articles if article.confidence < 0.45),
            },
            dimensions=dimensions,
            coverage=coverage,
            findings=findings,
            articles=articles,
            image_url=f"/results/{result_id}/report.png",
            json_url=f"/results/{result_id}/result.json",
            legal_notice=LEGAL_NOTICE,
        )

    def review_bytes(self, filename: str, data: bytes) -> ReviewResult:
        from .parser import extract_text

        text, _ = extract_text(filename, data)
        return self.review_text(text, filename=filename)

    @staticmethod
    def _build_summary(score: int, grade_label: str, counts: dict[str, int], findings, chapter_count: int, article_count: int) -> str:
        if not findings:
            return (
                f"系统识别到 {chapter_count} 个章节、{article_count} 条条款，15 类核心审查维度均已覆盖，"
                "未触发已配置的缺失与合规规则，综合得分 100 分。建议在正式使用前由执业律师结合最新监管要求复核。"
            )
        high_titles = "；".join(finding.title for finding in findings if finding.severity == "high")[:180]
        priority = f"优先处理：{high_titles}。" if high_titles else "未触发高风险规则，建议继续完善中风险与提示项。"
        return (
            f"系统识别到 {chapter_count} 个章节、{article_count} 条条款，"
            f"发现 {counts['high']} 项高风险、{counts['medium']} 项中风险、{counts['low']} 项提示，"
            f"综合得分 {score} 分（{grade_label}）。{priority}"
        )
