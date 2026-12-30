"""将纯文本示例转换为 Word 示例，并生成前端示例清单。"""

from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt


ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"

META = {
    "01_规范示例_澄明科技有限公司章程.txt": {
        "id": "compliant",
        "title": "规范示例 · 澄明科技",
        "description": "15 类核心条款齐备，适合查看完整报告版式。",
        "expected": "高分示例，重点展示报告长图与五维画像。",
    },
    "02_待整改示例_远航贸易有限公司章程.txt": {
        "id": "risky",
        "title": "待整改示例 · 远航贸易",
        "description": "包含出资期限、表决比例、法定代表人、公积金等典型问题。",
        "expected": "高风险示例，适合查看规则命中与原文定位。",
    },
    "03_一人公司示例_星河设计工作室有限公司章程.txt": {
        "id": "one_person",
        "title": "一人公司 · 星河设计",
        "description": "不设股东会、设一名董事并经全体股东一致同意不设监事。",
        "expected": "验证一人公司与法定替代安排的识别能力。",
    },
}


def set_cn_font(run, name: str = "宋体", size: float = 12, bold: bool = False) -> None:
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.bold = bold


def convert(path: Path) -> Path:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    document = Document()
    section = document.sections[0]
    section.top_margin = Cm(2.4)
    section.bottom_margin = Cm(2.4)
    section.left_margin = Cm(2.8)
    section.right_margin = Cm(2.8)
    normal = document.styles["Normal"]
    normal.font.name = "宋体"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    normal.font.size = Pt(12)

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_cn_font(title.add_run(lines[0]), "黑体", 20, True)
    title.paragraph_format.space_after = Pt(24)

    for line in lines[1:]:
        if line.startswith("第") and "章" in line[:8]:
            paragraph = document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.space_before = Pt(12)
            paragraph.paragraph_format.space_after = Pt(8)
            set_cn_font(paragraph.add_run(line), "黑体", 15, True)
        else:
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.first_line_indent = Pt(24)
            paragraph.paragraph_format.line_spacing = 1.5
            paragraph.paragraph_format.space_after = Pt(4)
            set_cn_font(paragraph.add_run(line), "宋体", 12)

    output = path.with_suffix(".docx")
    document.save(output)
    return output


def main() -> None:
    registry = []
    for filename, meta in META.items():
        path = SAMPLES / filename
        if not path.exists():
            raise FileNotFoundError(path)
        docx_path = convert(path)
        registry.append({
            "id": meta["id"],
            "title": meta["title"],
            "description": meta["description"],
            "expected": meta["expected"],
            "docx": docx_path.name,
            "txt": filename,
        })
    (SAMPLES / "registry.json").write_text(json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {len(registry)} 份 Word 示例与 registry.json")


if __name__ == "__main__":
    main()
