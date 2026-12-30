from __future__ import annotations

import io
from pathlib import Path

from app import app


def test_index_and_health():
    client = app.test_client()
    assert client.get("/").status_code == 200
    health = client.get("/api/health").get_json()
    assert health["ok"] is True
    assert health["model_loaded"] is True
    assert health["category_count"] == 15


def test_meta_contains_taxonomy_and_samples():
    client = app.test_client()
    meta = client.get("/api/meta").get_json()
    assert len(meta["categories"]) == 15
    assert len(meta["dimensions"]) == 5
    assert {item["id"] for item in meta["samples"]} == {"compliant", "risky", "one_person"}


def test_sample_review_api_and_downloads():
    client = app.test_client()
    response = client.post("/api/review", data={"sample_id": "risky"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    result = payload["review"]
    assert result["counts"]["high"] >= 8
    assert client.get(result["image_url"]).status_code == 200
    assert client.get(result["json_url"]).status_code == 200


def test_missing_file_returns_400():
    client = app.test_client()
    response = client.post("/api/review", data={})
    assert response.status_code == 400
    assert response.get_json()["ok"] is False


def test_unsupported_upload_returns_400():
    client = app.test_client()
    response = client.post("/api/review", data={"file": (io.BytesIO(b"abc"), "test.exe")})
    assert response.status_code == 400


def test_pasted_text_is_supported():
    client = app.test_client()
    response = client.post("/api/review", data={"text": "测试有限公司章程\n第一条 公司名称为测试有限公司，住所为上海市。"})
    assert response.status_code == 200
    assert response.get_json()["review"]["stats"]["article_count"] == 1


def test_result_path_traversal_returns_404():
    client = app.test_client()
    assert client.get("/results/../etc/report.png").status_code == 404
