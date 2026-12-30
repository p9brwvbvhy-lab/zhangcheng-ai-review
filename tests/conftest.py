from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zhangcheng.engine import ReviewEngine
from zhangcheng.service import ReviewService


@pytest.fixture(scope="session")
def engine() -> ReviewEngine:
    return ReviewEngine()


@pytest.fixture(scope="session")
def sample_texts() -> dict[str, str]:
    return {
        "compliant": (ROOT / "samples" / "01_规范示例_澄明科技有限公司章程.txt").read_text(encoding="utf-8"),
        "risky": (ROOT / "samples" / "02_待整改示例_远航贸易有限公司章程.txt").read_text(encoding="utf-8"),
        "one_person": (ROOT / "samples" / "03_一人公司示例_星河设计工作室有限公司章程.txt").read_text(encoding="utf-8"),
    }


@pytest.fixture
def service(tmp_path) -> ReviewService:
    return ReviewService(output_dir=tmp_path)
