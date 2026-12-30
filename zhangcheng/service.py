"""审查服务：串联引擎、报告图与结果文件持久化。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .engine import ReviewEngine
from .models import ReviewResult
from .narrative import enhance_summary
from .report_image import render_report


ROOT = Path(__file__).resolve().parent.parent
RESULT_ID_RE = re.compile(r"^[a-f0-9]{12}$")


class ReviewService:
    def __init__(self, output_dir: Path = ROOT / "outputs", model_path: Path | None = None) -> None:
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.engine = ReviewEngine(model_path) if model_path else ReviewEngine()

    def review_upload(self, filename: str, data: bytes, *, use_llm: bool = False) -> ReviewResult:
        result = self.engine.review_bytes(filename, data)
        return self._persist(result, use_llm=use_llm)

    def review_text(self, text: str, *, filename: str = "粘贴章程.txt", use_llm: bool = False) -> ReviewResult:
        result = self.engine.review_text(text, filename=filename)
        return self._persist(result, use_llm=use_llm)

    def _persist(self, result: ReviewResult, *, use_llm: bool) -> ReviewResult:
        result.summary, result.narrative_source = enhance_summary(result, use_llm=use_llm)
        folder = self.output_dir / result.result_id
        folder.mkdir(parents=True, exist_ok=True)
        render_report(result, folder / "report.png")
        (folder / "result.json").write_text(
            json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return result

    def result_folder(self, result_id: str) -> Path:
        if not RESULT_ID_RE.match(result_id):
            raise ValueError("结果编号无效。")
        folder = self.output_dir / result_id
        if not folder.exists():
            raise FileNotFoundError("审查结果不存在或已清理。")
        return folder

    def load_result(self, result_id: str) -> ReviewResult:
        path = self.result_folder(result_id) / "result.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        return ReviewResult(**data)
