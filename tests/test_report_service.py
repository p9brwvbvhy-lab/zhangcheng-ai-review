from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from zhangcheng.report_image import render_report


def test_report_image_is_valid_png(engine, sample_texts, tmp_path):
    result = engine.review_text(sample_texts["compliant"], filename="compliant.txt")
    output = render_report(result, tmp_path / "report.png")
    assert output.exists()
    with Image.open(output) as image:
        assert image.format == "PNG"
        assert image.width == 1080
        assert image.height > 1800


def test_service_persists_result_and_image(service):
    sample = Path("samples/02_待整改示例_远航贸易有限公司章程.docx")
    result = service.review_upload(sample.name, sample.read_bytes())
    folder = service.result_folder(result.result_id)
    assert (folder / "report.png").exists()
    data = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    assert data["result_id"] == result.result_id
    assert data["counts"]["high"] >= 8


def test_invalid_result_id_is_rejected(service):
    import pytest

    with pytest.raises(ValueError):
        service.result_folder("../etc")
