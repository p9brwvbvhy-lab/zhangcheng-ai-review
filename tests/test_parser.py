from __future__ import annotations

import io

import pytest
from docx import Document

from zhangcheng.parser import ParseError, extract_text, normalize_text, parse_document, split_articles


def test_split_articles_same_line_and_chapters():
    text = "示例有限公司章程\n第一章 总则\n第一条 公司名称为示例有限公司。\n第二条 公司注册资本为人民币10万元。\n第二章 股东会\n第三条 股东会由全体股东组成。"
    title, articles, chapters = split_articles(text)
    assert title == "示例有限公司章程"
    assert [item.number for item in articles] == ["一", "二", "三"]
    assert articles[0].text == "公司名称为示例有限公司。"
    assert articles[2].chapter_title == "股东会"
    assert chapters == ["总则", "股东会"]


def test_split_articles_heading_on_separate_line():
    text = "第一章 总则\n第一条\n公司名称为示例有限公司，住所为上海市。"
    _, articles, _ = split_articles(text)
    assert len(articles) == 1
    assert "公司名称" in articles[0].text


def test_normalize_text_removes_invisible_chars():
    assert normalize_text(" 第一\u200b条\u3000测试\r\n\r\n文本 ") == "第一条 测试\n\n文本"


def test_docx_parser_reads_paragraphs_and_tables():
    document = Document()
    document.add_paragraph("测试有限公司章程")
    document.add_paragraph("第一条 公司名称为测试有限公司。")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "股东甲"
    table.cell(0, 1).text = "货币出资10万元"
    buffer = io.BytesIO()
    document.save(buffer)
    parsed = parse_document("test.docx", buffer.getvalue())
    assert parsed.source_format == "docx"
    assert len(parsed.articles) == 1
    assert "股东甲" in parsed.articles[0].text
    assert "货币出资10万元" in parsed.articles[0].text


def test_unsupported_and_empty_files_raise_parse_error():
    with pytest.raises(ParseError):
        extract_text("test.exe", b"abc")
    with pytest.raises(ParseError):
        extract_text("test.txt", b"")


def test_gbk_text_is_supported():
    text, source = extract_text("test.txt", "第一条 公司名称测试。".encode("gb18030"))
    assert source == "txt"
    assert "公司名称" in text
