"""文档读取与章程条款切分。

只读取上传到内存中的文件；不扫描用户其他目录，也不保存原始上传文件。
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader


class ParseError(ValueError):
    """无法识别或读取章程文本。"""


@dataclass
class RawArticle:
    """尚未进行语义分类的条款。"""

    index: int
    number: str
    text: str
    chapter: str = ""
    chapter_title: str = ""


@dataclass
class ParsedDocument:
    title: str
    articles: list[RawArticle]
    chapters: list[str] = field(default_factory=list)
    source_format: str = "txt"
    character_count: int = 0


ARTICLE_RE = re.compile(
    r"^\s*第\s*([零〇一二三四五六七八九十百千万两\d]+)\s*条"
    r"(?:\s*[、.．:：]?\s*)(.*)$",
    re.MULTILINE,
)
CHAPTER_RE = re.compile(r"^\s*第\s*([零〇一二三四五六七八九十百]+)\s*章\s*(.*)$", re.MULTILINE)
SECTION_RE = re.compile(r"^\s*第\s*([零〇一二三四五六七八九十百]+)\s*节\s*(.*)$", re.MULTILINE)
INLINE_ARTICLE_SPLIT_RE = re.compile(
    r"(?=第\s*[零〇一二三四五六七八九十百千万两\d]+\s*条(?:\s|[、.．:：]))"
)

SUPPORTED_SUFFIXES = {".docx", ".txt", ".md", ".pdf"}
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_TEXT_LENGTH = 300_000


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ParseError("文本编码无法识别，请将文件另存为 UTF-8 编码后重试。")


def _docx_text(data: bytes) -> str:
    try:
        document = DocxDocument(io.BytesIO(data))
    except Exception as exc:  # python-docx 对损坏文件的异常类型较分散
        raise ParseError("Word 文件无法打开，请确认文件未损坏且不是 .doc 旧格式。") from exc

    blocks: list[str] = []
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            text = Paragraph(child, document).text.strip()
            if text:
                blocks.append(text)
        elif child.tag == qn("w:tbl"):
            table = Table(child, document)
            for row in table.rows:
                cells = [cell.text.strip().replace("\n", "；") for cell in row.cells]
                # 合并单元格可能重复，按出现顺序去重。
                unique_cells = list(dict.fromkeys(item for item in cells if item))
                if unique_cells:
                    blocks.append(" | ".join(unique_cells))
    return "\n".join(blocks)


def _pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:
        raise ParseError("PDF 文件无法解析，请检查文件是否加密或损坏。") from exc
    text = "\n".join(pages)
    if not text.strip():
        raise ParseError("未从 PDF 提取到文字，可能是扫描件。请先进行 OCR 或上传 Word 版本。")
    return text


def extract_text(filename: str, data: bytes) -> tuple[str, str]:
    """根据扩展名读取文本，返回 (文本, 来源格式)。"""
    if not data:
        raise ParseError("文件内容为空。")
    if len(data) > MAX_FILE_SIZE:
        raise ParseError("文件超过 10MB，请拆分文件后上传。")

    suffix = Path(filename).suffix.lower()
    if suffix == ".docx":
        text, source = _docx_text(data), "docx"
    elif suffix == ".pdf":
        text, source = _pdf_text(data), "pdf"
    elif suffix in {".txt", ".md"}:
        text, source = _decode_text(data), suffix.lstrip(".")
    else:
        raise ParseError("仅支持 .docx、.pdf、.txt、.md 四种格式。")

    text = normalize_text(text)
    if not text.strip():
        raise ParseError("没有读取到有效文本，请确认文件包含章程正文。")
    if len(text) > MAX_TEXT_LENGTH:
        raise ParseError("章程文本过长，单次审查最多支持 30 万字符。")
    return text, source


def normalize_text(text: str) -> str:
    """统一换行、全角空格和不可见控制字符。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u3000", " ")
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = "".join(char for char in text if char == "\n" or char == "\t" or ord(char) >= 32)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _fallback_split(text: str) -> list[RawArticle]:
    """没有标准条号时，按自然段降级切分，保证审查不直接崩溃。"""
    chunks = [chunk.strip() for chunk in re.split(r"\n\s*\n|\n(?=[一二三四五六七八九十]+、)", text) if chunk.strip()]
    if not chunks:
        chunks = [text.strip()]
    return [
        RawArticle(index=i, number=f"—", text=chunk)
        for i, chunk in enumerate(chunks, start=1)
        if chunk
    ]


def split_articles(text: str) -> tuple[str, list[RawArticle], list[str]]:
    """按“第X条”和章节标题切分。兼容标题与条号同行、PDF 断行等情况。"""
    text = normalize_text(text)
    matches = list(ARTICLE_RE.finditer(text))
    if not matches:
        # PDF 可能把全文挤成一段；仅在完全找不到行头条号时尝试行内切分。
        pieces = INLINE_ARTICLE_SPLIT_RE.split(text)
        if len(pieces) > 1 and all(ARTICLE_RE.match(piece) for piece in pieces):
            text = "\n" + "\n".join(pieces)
            matches = list(ARTICLE_RE.finditer(text))

    if not matches:
        title = next((line for line in text.splitlines()[:5] if line.strip()), "未命名章程")
        return title[:100], _fallback_split(text), []

    # 提取文档标题和章节目录。
    prelude = text[: matches[0].start()].strip()
    title = next((line for line in prelude.splitlines() if line.strip()), "公司章程")
    title = title.strip("# ")[:100]
    chapters = [match.group(2).strip() or match.group(1) for match in CHAPTER_RE.finditer(text)]

    articles: list[RawArticle] = []
    current_chapter = ""
    current_chapter_title = ""
    cursor = 0
    for number, match in enumerate(matches, start=1):
        gap = text[cursor : match.start()]
        chapter_match = None
        for candidate in CHAPTER_RE.finditer(gap):
            chapter_match = candidate
        if chapter_match:
            current_chapter = chapter_match.group(1)
            current_chapter_title = chapter_match.group(2).strip()

        end = matches[number].start() if number < len(matches) else len(text)
        # 条号与正文可能在同一行（group 2），也可能分处两行。
        body = (match.group(2) + "\n" + text[match.end() : end]).strip()
        # 去掉条尾独立的章节/节标题，避免污染条款文本。
        body = re.split(r"\n\s*第\s*[零〇一二三四五六七八九十百]+\s*[章节]", body, maxsplit=1)[0].strip()
        if body:
            articles.append(
                RawArticle(
                    index=len(articles) + 1,
                    number=match.group(1),
                    text=body,
                    chapter=current_chapter,
                    chapter_title=current_chapter_title,
                )
            )
        cursor = match.start()

    if not articles:
        title = title or "公司章程"
        return title, _fallback_split(text), chapters
    return title, articles, chapters


def parse_document(filename: str, data: bytes) -> ParsedDocument:
    text, source_format = extract_text(filename, data)
    title, articles, chapters = split_articles(text)
    return ParsedDocument(
        title=title,
        articles=articles,
        chapters=chapters,
        source_format=source_format,
        character_count=len(text),
    )
