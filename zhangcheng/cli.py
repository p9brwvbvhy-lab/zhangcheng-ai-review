"""章程智审命令行入口。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .service import ReviewService


def main() -> None:
    parser = argparse.ArgumentParser(description="章程智审：本地公司章程辅助审查")
    subparsers = parser.add_subparsers(dest="command", required=True)
    review_parser = subparsers.add_parser("review", help="审查一份章程文件")
    review_parser.add_argument("file", type=Path, help="章程文件（.docx/.pdf/.txt/.md）")
    review_parser.add_argument("--out", type=Path, default=Path("outputs"), help="结果输出目录")
    review_parser.add_argument("--use-llm", action="store_true", help="启用可选大模型综述（需配置密钥）")
    args = parser.parse_args()

    if args.command == "review":
        service = ReviewService(output_dir=args.out)
        result = service.review_upload(args.file.name, args.file.read_bytes(), use_llm=args.use_llm)
        print(f"公司：{result.company_name}")
        print(f"类型：{result.company_type}；条款：{result.stats['article_count']} 条")
        print(f"得分：{result.score}（{result.grade_label}）")
        print(f"风险：高 {result.counts['high']} / 中 {result.counts['medium']} / 提示 {result.counts['low']}")
        print("\n综述：")
        print(result.summary)
        print("\n主要发现：")
        for finding in result.findings:
            print(f"- [{finding.severity}] {finding.rule_id} {finding.title}")
        print(f"\n报告图：{args.out / result.result_id / 'report.png'}")
        print(f"JSON：{args.out / result.result_id / 'result.json'}")


if __name__ == "__main__":
    main()
