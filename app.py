"""章程智审 Flask 应用入口。

运行：python app.py
默认地址：http://127.0.0.1:5000
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

from zhangcheng.engine import LEGAL_NOTICE
from zhangcheng.parser import ParseError
from zhangcheng.service import ReviewService
from zhangcheng.taxonomy import CATEGORIES, DIMENSIONS


ROOT = Path(__file__).resolve().parent
app = Flask(__name__, template_folder=str(ROOT / "zhangcheng" / "web" / "templates"), static_folder=str(ROOT / "zhangcheng" / "web" / "static"))
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
app.config["JSON_AS_ASCII"] = False
service = ReviewService()


def _sample_registry() -> list[dict]:
    path = ROOT / "samples" / "registry.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify({
        "ok": True,
        "version": "1.0.0",
        "model_loaded": service.engine.model_available,
        "model_warning": service.engine.model_warning,
        "category_count": len(CATEGORIES),
    })


@app.get("/api/meta")
def meta():
    return jsonify({
        "version": "1.0.0",
        "model_loaded": service.engine.model_available,
        "max_upload_mb": 10,
        "legal_notice": LEGAL_NOTICE,
        "dimensions": [item.__dict__ for item in DIMENSIONS],
        "categories": [
            {
                "key": item.key,
                "name": item.name,
                "dimension": item.dimension_key,
                "dimension_name": item.dimension,
                "requirement": item.requirement,
                "legal_ref": item.legal_ref,
                "description": item.description,
            }
            for item in CATEGORIES
        ],
        "samples": _sample_registry(),
    })


@app.post("/api/review")
def review():
    try:
        use_llm = request.form.get("use_llm", "").lower() in {"1", "true", "yes"}
        sample_id = request.form.get("sample_id", "").strip()
        if sample_id:
            sample = next((item for item in _sample_registry() if item["id"] == sample_id), None)
            if not sample:
                return jsonify({"ok": False, "error": "示例不存在。"}), 404
            path = ROOT / "samples" / sample["docx"]
            result = service.review_upload(sample["docx"], path.read_bytes(), use_llm=use_llm)
        else:
            pasted = request.form.get("text", "").strip()
            if pasted:
                result = service.review_text(pasted, filename="粘贴章程.txt", use_llm=use_llm)
            else:
                upload = request.files.get("file")
                if upload is None or not upload.filename:
                    return jsonify({"ok": False, "error": "请选择章程文件，或切换到“粘贴文本”输入。"}), 400
                result = service.review_upload(upload.filename, upload.read(), use_llm=use_llm)
        return jsonify({"ok": True, "review": result.to_dict()})
    except ParseError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except RequestEntityTooLarge:
        return jsonify({"ok": False, "error": "文件超过 10MB，请拆分后上传。"}), 413
    except Exception:
        logging.exception("审查失败")
        return jsonify({"ok": False, "error": "系统处理时发生异常，请查看服务端日志或稍后重试。"}), 500


@app.get("/results/<result_id>/report.png")
def report_image(result_id: str):
    try:
        folder = service.result_folder(result_id)
    except (ValueError, FileNotFoundError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    return send_file(folder / "report.png", mimetype="image/png", conditional=False)


@app.get("/results/<result_id>/result.json")
def result_json(result_id: str):
    try:
        folder = service.result_folder(result_id)
    except (ValueError, FileNotFoundError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    return send_file(folder / "result.json", mimetype="application/json; charset=utf-8", conditional=False)


@app.get("/api/result/<result_id>")
def get_result(result_id: str):
    try:
        folder = service.result_folder(result_id)
    except (ValueError, FileNotFoundError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    data = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    return jsonify({"ok": True, "review": data})


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/api/") or request.path.startswith("/results/"):
        return jsonify({"ok": False, "error": "请求的资源不存在。"}), 404
    return render_template("index.html"), 404


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"ok": False, "error": "文件超过 10MB，请拆分后上传。"}), 413


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app.run(host="127.0.0.1", port=5000, debug=False)
