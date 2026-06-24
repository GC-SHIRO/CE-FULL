# 修改时间：2026-06-03
# 代码说明：附件文档解析（PDF/Word/Excel/CSV/HTML）、文本分块与关键词检索工具
"""文档抽取与简单 chunk 检索工具。"""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path
from typing import Any


MAX_CHARS = 180_000
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 180


def _normalize_text(text: str) -> str:
    text = html.unescape(text or "")
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _safe_read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _extract_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts: list[str] = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            parts.append(f"[Page {index}]\n{text}")
    return "\n\n".join(parts)


def _extract_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table_index, table in enumerate(doc.tables, start=1):
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            parts.append(f"[Table {table_index}]\n" + "\n".join(rows))
    return "\n\n".join(parts)


def _extract_xlsx(path: Path) -> str:
    from openpyxl import load_workbook

    wb = load_workbook(str(path), read_only=True, data_only=True)
    parts: list[str] = []
    for ws in wb.worksheets:
        rows: list[str] = []
        for row in ws.iter_rows(values_only=True):
            values = ["" if value is None else str(value) for value in row]
            if any(value.strip() for value in values):
                rows.append(" | ".join(values))
            if len(rows) >= 300:
                rows.append("[truncated]")
                break
        if rows:
            parts.append(f"[Sheet {ws.title}]\n" + "\n".join(rows))
    return "\n\n".join(parts)


def _extract_csv(path: Path) -> str:
    text = _safe_read_text(path)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample)
    except csv.Error:
        dialect = csv.excel
    rows: list[str] = []
    for index, row in enumerate(csv.reader(text.splitlines(), dialect), start=1):
        rows.append(" | ".join(row))
        if index >= 500:
            rows.append("[truncated]")
            break
    return "\n".join(rows)


def _extract_html(path: Path) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(_safe_read_text(path), "html.parser")
    for node in soup(["script", "style", "noscript"]):
        node.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    text = soup.get_text("\n")
    return f"{title}\n\n{text}" if title else text


def extract_text(path: Path, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        text = _extract_pdf(path)
    elif suffix == ".docx":
        text = _extract_docx(path)
    elif suffix in {".xlsx", ".xlsm"}:
        text = _extract_xlsx(path)
    elif suffix == ".csv":
        text = _extract_csv(path)
    elif suffix in {".html", ".htm"}:
        text = _extract_html(path)
    else:
        text = _safe_read_text(path)
    return _normalize_text(text)[:MAX_CHARS]


def chunk_text(text: str) -> list[dict[str, Any]]:
    normalized = _normalize_text(text)
    if not normalized:
        return []
    chunks: list[dict[str, Any]] = []
    start = 0
    while start < len(normalized):
        end = min(len(normalized), start + CHUNK_SIZE)
        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append({"index": len(chunks), "text": chunk})
        if end == len(normalized):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


def search_chunks(
    attachments: list[dict[str, Any]],
    query: str,
    limit: int,
) -> list[dict[str, Any]]:
    terms = [t.lower() for t in re.findall(r"[\w\u4e00-\u9fff]+", query or "") if len(t) > 1]
    if not terms:
        terms = [query.lower()] if query else []
    scored: list[tuple[int, dict[str, Any]]] = []
    for attachment in attachments:
        for chunk in attachment.get("chunks", []):
            text = str(chunk.get("text", ""))
            lowered = text.lower()
            score = sum(lowered.count(term) for term in terms)
            if terms and score <= 0:
                continue
            scored.append((
                score,
                {
                    "attachmentId": attachment.get("id"),
                    "filename": attachment.get("filename"),
                    "chunkIndex": chunk.get("index"),
                    "text": text,
                    "score": score,
                },
            ))
    if not scored and attachments:
        for attachment in attachments:
            for chunk in attachment.get("chunks", [])[: max(1, limit)]:
                scored.append((
                    0,
                    {
                        "attachmentId": attachment.get("id"),
                        "filename": attachment.get("filename"),
                        "chunkIndex": chunk.get("index"),
                        "text": str(chunk.get("text", "")),
                        "score": 0,
                    },
                ))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [item for _score, item in scored[:limit]]
