"""可选的大模型综述增强。

默认完全离线。只有用户显式启用且配置了 API Key 时才访问外部接口；
失败时自动回退到本地模板，不影响审查结果。
"""

from __future__ import annotations

import json
import os
import urllib.request

from .models import ReviewResult


def enhance_summary(result: ReviewResult, use_llm: bool = False) -> tuple[str, str]:
    if not use_llm:
        return result.summary, result.narrative_source
    api_key = os.getenv("ZC_LLM_API_KEY", "").strip()
    if not api_key:
        return result.summary, result.narrative_source + "（未配置密钥）"
    base_url = os.getenv("ZC_LLM_BASE_URL", "https://api.deepseek.com/v1/chat/completions")
    model = os.getenv("ZC_LLM_MODEL", "deepseek-chat")
    top_findings = [
        {"severity": item.severity, "title": item.title, "basis": item.legal_basis}
        for item in result.findings[:8]
    ]
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": "你是中国公司法助理。仅根据给定审查结果写120—180字中文综述，不得新增法条、案例或法律结论，不得声称已尽调完成。",
            },
            {
                "role": "user",
                "content": json.dumps({
                    "company_type": result.company_type,
                    "score": result.score,
                    "counts": result.counts,
                    "findings": top_findings,
                }, ensure_ascii=False),
            },
        ],
    }
    request = urllib.request.Request(
        base_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.loads(response.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"].strip()
        if not content:
            raise ValueError("empty response")
        return content, "大模型增强"
    except Exception:
        return result.summary, result.narrative_source + "（增强失败已回退）"
