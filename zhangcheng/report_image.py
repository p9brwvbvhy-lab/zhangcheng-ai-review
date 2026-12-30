"""生成中文审查报告长图。

使用 Pillow 以 2 倍分辨率绘制后降采样，避免中文与图表边缘锯齿。
不依赖外部模板服务，所有样式、字体回退与版式均可在本地复现。
"""

from __future__ import annotations

import math
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .models import Finding, ReviewResult
from .taxonomy import SEVERITY_LABELS


WIDTH = 1080
SCALE = 2

COLORS = {
    "paper": "#F6F1E7",
    "card": "#FFFDF8",
    "ink": "#17233B",
    "muted": "#6E7280",
    "line": "#E4DCCD",
    "red": "#C44536",
    "red_soft": "#F8E8E3",
    "gold": "#C79A3B",
    "gold_soft": "#F7EEDB",
    "jade": "#2F6F5E",
    "jade_soft": "#E4F0EA",
    "blue": "#4E6E8E",
    "blue_soft": "#E8EEF5",
    "white": "#FFFFFF",
}

SEVERITY_COLORS = {"high": COLORS["red"], "medium": COLORS["gold"], "low": COLORS["muted"]}
STATUS_COLORS = {
    "已覆盖": COLORS["jade"],
    "缺失": COLORS["red"],
    "替代安排": COLORS["gold"],
    "法定调整": COLORS["blue"],
    "待复核": COLORS["gold"],
}


def _find_font(bold: bool) -> str:
    env_name = "ZC_FONT_BOLD" if bold else "ZC_FONT_REGULAR"
    if os.getenv(env_name):
        return os.environ[env_name]
    candidates = [
        "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf" if bold else "C:/Windows/Fonts/simsun.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if bold else "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return candidate
    raise RuntimeError("未找到中文字体。请安装微软雅黑/思源黑体，或设置 ZC_FONT_REGULAR 与 ZC_FONT_BOLD 环境变量。")


class ReportRenderer:
    def __init__(self) -> None:
        self.regular_path = _find_font(False)
        self.bold_path = _find_font(True)
        self._font_cache: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}

    def font(self, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
        key = (size, bold)
        if key not in self._font_cache:
            self._font_cache[key] = ImageFont.truetype(self.bold_path if bold else self.regular_path, size * SCALE)
        return self._font_cache[key]

    @staticmethod
    def p(value: float) -> int:
        return int(round(value * SCALE))

    def measure(self, text: str, size: int, bold: bool = False) -> float:
        return self.font(size, bold).getlength(text) / SCALE

    def wrap(self, text: str, size: int, max_width: float, bold: bool = False) -> list[str]:
        lines: list[str] = []
        for paragraph in str(text).split("\n"):
            if not paragraph:
                lines.append("")
                continue
            current = ""
            for char in paragraph:
                if current and self.measure(current + char, size, bold) > max_width:
                    lines.append(current)
                    current = char
                else:
                    current += char
            if current:
                lines.append(current)
        return lines or [""]

    def ellipsis(self, text: str, size: int, max_width: float, bold: bool = False) -> str:
        if self.measure(text, size, bold) <= max_width:
            return text
        result = ""
        for char in text:
            if self.measure(result + char + "…", size, bold) > max_width:
                break
            result += char
        return result + "…"

    def text(self, draw: ImageDraw.ImageDraw, x: float, y: float, text: str, size: int, fill: str, bold: bool = False, anchor: str = "lt") -> None:
        draw.text((self.p(x), self.p(y)), str(text), font=self.font(size, bold), fill=fill, anchor=anchor)

    def rect(self, draw: ImageDraw.ImageDraw, box: tuple[float, float, float, float], fill: str, radius: float = 0, outline: str | None = None, width: float = 1) -> None:
        scaled = tuple(self.p(value) for value in box)
        draw.rounded_rectangle(scaled, radius=self.p(radius), fill=fill, outline=outline, width=max(1, self.p(width)))

    def line(self, draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], fill: str, width: float = 1) -> None:
        draw.line([(self.p(x), self.p(y)) for x, y in points], fill=fill, width=max(1, self.p(width)))

    def paragraph(self, draw: ImageDraw.ImageDraw, x: float, y: float, text: str, size: int, max_width: float, fill: str, line_height: float, bold: bool = False, max_lines: int | None = None) -> float:
        lines = self.wrap(text, size, max_width, bold)
        if max_lines is not None and len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = self.ellipsis(lines[-1], size, max_width, bold)
        for index, line in enumerate(lines):
            self.text(draw, x, y + index * line_height, line, size, fill, bold)
        return len(lines) * line_height

    def pill(self, draw: ImageDraw.ImageDraw, x: float, y: float, text: str, fg: str, bg: str, size: int = 14) -> float:
        width = self.measure(text, size, True) + 24
        self.rect(draw, (x, y, x + width, y + 28), bg, radius=14)
        self.text(draw, x + width / 2, y + 14, text, size, fg, True, anchor="mm")
        return width

    def draw_header(self, draw: ImageDraw.ImageDraw, result: ReviewResult) -> None:
        self.rect(draw, (0, 0, WIDTH, 300), COLORS["ink"])
        # 克制的装饰线，模拟法律文书的边栏与印章。
        for offset in range(0, 5):
            self.line(draw, [(760 + offset * 52, 0), (930 + offset * 52, 300)], "#22314D", 1)
        self.rect(draw, (60, 58, 108, 106), COLORS["red"], radius=8)
        self.text(draw, 84, 82, "章", 26, COLORS["white"], True, anchor="mm")
        self.text(draw, 126, 59, "章程智审", 27, COLORS["white"], True)
        self.text(draw, 127, 94, "ZHANGCHENG AI REVIEW", 12, "#C9CFDB")
        self.text(draw, 1020, 66, result.created_at[:10], 14, "#C9CFDB", anchor="rt")

        self.text(draw, 60, 136, result.company_name, 38, COLORS["white"], True)
        self.text(draw, 60, 188, result.filename, 16, "#C9CFDB")

        chip_x = 60.0
        chips = [result.company_type]
        if result.is_one_person:
            chips.append("一人公司")
        chips.extend([f"{result.stats['article_count']} 条条款", f"覆盖 {result.stats['covered_count']}/15 维度"])
        for chip in chips:
            width = self.pill(draw, chip_x, 231, chip, COLORS["white"], "#2A3954", 13)
            chip_x += width + 10

        score_color = COLORS["jade"] if result.score >= 90 else COLORS["gold"] if result.score >= 80 else COLORS["red"]
        cx, cy, radius = 936, 168, 73
        self.rect(draw, (cx - radius, cy - radius, cx + radius, cy + radius), "#24324D", radius=radius)
        draw.arc(
            (self.p(cx - radius + 7), self.p(cy - radius + 7), self.p(cx + radius - 7), self.p(cy + radius - 7)),
            start=-90, end=-90 + 360 * result.score / 100, fill=score_color, width=self.p(9),
        )
        self.text(draw, cx, cy - 9, result.score, 46, COLORS["white"], True, anchor="mm")
        self.text(draw, cx, cy + 36, f"{result.grade} · {result.grade_label}", 13, "#D8DEE9", anchor="mm")

    def draw_summary(self, draw: ImageDraw.ImageDraw, result: ReviewResult, y: float) -> float:
        lines = self.wrap(result.summary, 18, 870)
        height = 76 + len(lines) * 31
        self.rect(draw, (60, y, 1020, y + height), COLORS["card"], radius=18, outline=COLORS["line"])
        self.text(draw, 88, y + 25, "审查综述", 16, COLORS["red"], True)
        grade_bg = COLORS["jade_soft"] if result.score >= 80 else COLORS["red_soft"]
        grade_fg = COLORS["jade"] if result.score >= 80 else COLORS["red"]
        self.pill(draw, 190, y + 19, result.grade_label, grade_fg, grade_bg, 13)
        self.paragraph(draw, 88, y + 61, result.summary, 18, 870, COLORS["ink"], 31)
        return y + height

    def draw_stats(self, draw: ImageDraw.ImageDraw, result: ReviewResult, y: float) -> float:
        items = [
            ("高风险", result.counts["high"], COLORS["red"], COLORS["red_soft"]),
            ("中风险", result.counts["medium"], COLORS["gold"], COLORS["gold_soft"]),
            ("提示", result.counts["low"], COLORS["muted"], "#EEEDE9"),
            ("识别条款", result.stats["article_count"], COLORS["ink"], "#ECEFf4"),
        ]
        gap = 16
        card_width = (960 - gap * 3) / 4
        for index, (label, value, fg, bg) in enumerate(items):
            x = 60 + index * (card_width + gap)
            self.rect(draw, (x, y, x + card_width, y + 112), bg, radius=16)
            self.text(draw, x + 20, y + 18, label, 14, COLORS["muted"], True)
            self.text(draw, x + 20, y + 46, value, 34, fg, True)
        return y + 112

    def draw_radar(self, draw: ImageDraw.ImageDraw, result: ReviewResult, x: float, y: float, width: float, height: float) -> None:
        self.rect(draw, (x, y, x + width, y + height), COLORS["card"], radius=18, outline=COLORS["line"])
        self.text(draw, x + 24, y + 22, "五维风险画像", 18, COLORS["ink"], True)
        self.text(draw, x + 24, y + 50, "分数越高，当前维度越完整", 12, COLORS["muted"])
        cx, cy = x + width / 2, y + 190
        radius = 86
        angles = [-math.pi / 2 + i * 2 * math.pi / 5 for i in range(5)]

        def point(ratio: float, angle: float) -> tuple[float, float]:
            return cx + math.cos(angle) * radius * ratio, cy + math.sin(angle) * radius * ratio

        for level in (0.25, 0.5, 0.75, 1.0):
            polygon = [point(level, angle) for angle in angles]
            self.line(draw, polygon + [polygon[0]], COLORS["line"], 1)
        for angle in angles:
            self.line(draw, [(cx, cy), point(1, angle)], COLORS["line"], 1)
        values = [dimension.score / 100 for dimension in result.dimensions]
        polygon = [point(value, angle) for value, angle in zip(values, angles)]
        overlay = Image.new("RGBA", draw._image.size, (0, 0, 0, 0))
        overlay_draw = ImageDraw.Draw(overlay)
        scaled_polygon = [(self.p(px), self.p(py)) for px, py in polygon]
        overlay_draw.polygon(scaled_polygon, fill=(196, 69, 54, 45))
        draw._image.alpha_composite(overlay)
        self.line(draw, polygon + [polygon[0]], COLORS["red"], 2)
        for px, py in polygon:
            draw.ellipse((self.p(px - 3), self.p(py - 3), self.p(px + 3), self.p(py + 3)), fill=COLORS["red"])
        for dimension, angle in zip(result.dimensions, angles):
            lx, ly = point(1.27, angle)
            self.text(draw, lx, ly, dimension.name, 12, COLORS["muted"], anchor="mm")

    def draw_dimensions(self, draw: ImageDraw.ImageDraw, result: ReviewResult, x: float, y: float, width: float, height: float) -> None:
        self.rect(draw, (x, y, x + width, y + height), COLORS["card"], radius=18, outline=COLORS["line"])
        self.text(draw, x + 24, y + 22, "分维度得分", 18, COLORS["ink"], True)
        start_y = y + 63
        for index, dimension in enumerate(result.dimensions):
            row_y = start_y + index * 48
            self.text(draw, x + 24, row_y, dimension.name, 14, COLORS["ink"])
            self.text(draw, x + width - 24, row_y, f"{dimension.score}", 18, COLORS["ink"], True, anchor="rt")
            bar_x, bar_y, bar_width = x + 120, row_y + 7, width - 180
            self.rect(draw, (bar_x, bar_y, bar_x + bar_width, bar_y + 8), "#EEEAE1", radius=4)
            color = COLORS["jade"] if dimension.score >= 85 else COLORS["gold"] if dimension.score >= 65 else COLORS["red"]
            self.rect(draw, (bar_x, bar_y, bar_x + bar_width * dimension.score / 100, bar_y + 8), color, radius=4)

    def draw_coverage(self, draw: ImageDraw.ImageDraw, result: ReviewResult, y: float) -> float:
        self.text(draw, 60, y, "条款覆盖矩阵", 23, COLORS["ink"], True)
        self.text(draw, 60, y + 34, "绿色为已识别，红色为缺失，金色/蓝色为法定替代安排", 13, COLORS["muted"])
        grid_y = y + 66
        gap_x, gap_y = 14, 14
        card_width = (960 - gap_x * 2) / 3
        card_height = 80
        for index, item in enumerate(result.coverage):
            row, col = divmod(index, 3)
            x = 60 + col * (card_width + gap_x)
            cy = grid_y + row * (card_height + gap_y)
            self.rect(draw, (x, cy, x + card_width, cy + card_height), COLORS["card"], radius=12, outline=COLORS["line"])
            color = STATUS_COLORS.get(item.status, COLORS["muted"])
            draw.ellipse((self.p(x + 16), self.p(cy + 18), self.p(x + 24), self.p(cy + 26)), fill=color)
            self.text(draw, x + 34, cy + 13, item.name, 15, COLORS["ink"], True)
            if item.status == "已覆盖":
                detail = f"第 {', '.join(item.article_numbers[:3])} 条 · {item.article_count} 条"
            else:
                detail = item.status
            self.text(draw, x + 16, cy + 47, self.ellipsis(detail, 12, card_width - 32), 12, COLORS["muted"])
        return grid_y + 5 * (card_height + gap_y)

    def _finding_height(self, finding: Finding) -> float:
        desc_lines = len(self.wrap(finding.description, 16, 860))
        evidence_lines = 0
        if finding.evidence:
            evidence_text = f"原文第{finding.evidence[0].article_number}条：{finding.evidence[0].text}"
            evidence_lines = min(2, len(self.wrap(evidence_text, 13, 860)))
        suggestion_lines = len(self.wrap("建议：" + finding.suggestion, 15, 860))
        return 52 + desc_lines * 25 + (evidence_lines * 22 + 8 if evidence_lines else 0) + suggestion_lines * 24 + 24

    def draw_findings(self, draw: ImageDraw.ImageDraw, result: ReviewResult, y: float) -> float:
        self.text(draw, 60, y, "重点风险与整改建议", 23, COLORS["ink"], True)
        self.text(draw, 60, y + 34, "按风险等级排序，保留法条依据与原文定位", 13, COLORS["muted"])
        current_y = y + 68
        top_findings = result.findings[:5]
        if not top_findings:
            self.rect(draw, (60, current_y, 1020, current_y + 130), COLORS["jade_soft"], radius=16)
            self.text(draw, 88, current_y + 28, "未触发已配置的缺失与合规规则", 20, COLORS["jade"], True)
            self.text(draw, 88, current_y + 66, "仍建议结合最新监管要求、行业准入与登记实践进行人工复核。", 15, COLORS["ink"])
            return current_y + 130
        for finding in top_findings:
            height = self._finding_height(finding)
            self.rect(draw, (60, current_y, 1020, current_y + height), COLORS["card"], radius=16, outline=COLORS["line"])
            color = SEVERITY_COLORS[finding.severity]
            self.pill(draw, 84, current_y + 18, SEVERITY_LABELS[finding.severity], color, COLORS["red_soft"] if finding.severity == "high" else COLORS["gold_soft"] if finding.severity == "medium" else "#EEEDE9", 12)
            self.text(draw, 168, current_y + 23, finding.rule_id, 12, COLORS["muted"])
            self.text(draw, 84, current_y + 55, finding.title, 19, COLORS["ink"], True)
            cursor = current_y + 86
            cursor += self.paragraph(draw, 84, cursor, finding.description, 16, 860, COLORS["ink"], 25, max_lines=3)
            if finding.evidence:
                evidence = finding.evidence[0]
                evidence_text = f"原文第{evidence.article_number}条：{evidence.text}"
                self.rect(draw, (84, cursor + 6, 996, cursor + 14), COLORS["gold_soft"], radius=4)
                cursor += 14
                cursor += self.paragraph(draw, 84, cursor, evidence_text, 13, 860, COLORS["muted"], 22, max_lines=2)
            cursor += 8
            self.paragraph(draw, 84, cursor, "建议：" + finding.suggestion, 15, 860, COLORS["jade"], 24, max_lines=3)
            current_y += height + 16
        if len(result.findings) > 5:
            self.text(draw, 60, current_y + 4, f"另有 {len(result.findings) - 5} 项发现，请查看网页版完整报告或下载 JSON。", 14, COLORS["muted"])
            current_y += 34
        return current_y

    def render(self, result: ReviewResult, output_path: Path) -> Path:
        # 先以较小画布测量正文高度，再一次性绘制，避免二次 IO。
        measure_image = Image.new("RGBA", (self.p(WIDTH), self.p(100)), COLORS["paper"])
        measure_draw = ImageDraw.Draw(measure_image)
        summary_lines = len(self.wrap(result.summary, 18, 870))
        summary_height = 76 + summary_lines * 31
        findings_height = 68 + sum(self._finding_height(item) + 16 for item in result.findings[:5])
        if not result.findings:
            findings_height = 198
        if len(result.findings) > 5:
            findings_height += 34
        total_height = 300 + 28 + summary_height + 20 + 112 + 20 + 330 + 30 + 66 + 5 * 94 + 36 + findings_height + 130

        image = Image.new("RGBA", (self.p(WIDTH), self.p(total_height)), COLORS["paper"])
        draw = ImageDraw.Draw(image)
        self.draw_header(draw, result)
        y = 328.0
        y = self.draw_summary(draw, result, y) + 20
        y = self.draw_stats(draw, result, y) + 20
        self.draw_radar(draw, result, 60, y, 424, 330)
        self.draw_dimensions(draw, result, 504, y, 516, 330)
        y += 330 + 30
        y = self.draw_coverage(draw, result, y) + 36
        y = self.draw_findings(draw, result, y) + 28

        self.line(draw, [(60, y), (1020, y)], COLORS["line"], 1)
        self.paragraph(draw, 60, y + 18, result.legal_notice, 12, 960, COLORS["muted"], 20, max_lines=3)
        self.text(draw, 60, total_height - 30, f"报告编号 {result.result_id} · 本地生成 · {result.created_at}", 11, COLORS["muted"])
        self.text(draw, 1020, total_height - 30, "章程智审 v1.0", 11, COLORS["muted"], anchor="rt")

        image = image.convert("RGB").resize((WIDTH, int(total_height)), Image.Resampling.LANCZOS)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(output_path, format="PNG", optimize=True)
        return output_path


def render_report(result: ReviewResult, output_path: Path) -> Path:
    return ReportRenderer().render(result, output_path)
