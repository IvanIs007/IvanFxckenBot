"""Chunk and rank extracted document text without external services."""
from __future__ import annotations

import re

CHUNK_SIZE = 3600
OVERLAP = 220
MAX_CHUNKS = 3000
WORD = re.compile(r"[\wа-яё]{3,}", re.IGNORECASE)
STOP = {"это", "как", "для", "что", "или", "при", "его", "она", "они", "все", "the", "and", "with", "где", "какие", "пункт", "документ", "подробнее", "расскажи"}


def split_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = OVERLAP):
    """Preserve text positions; split on paragraph/sentence boundaries when possible."""
    if not text.strip():
        return []
    result = []
    pos = 0
    while pos < len(text):
        end = min(pos + chunk_size, len(text))
        if end < len(text):
            for separator in ("\n\n", "\n", ". "):
                cut = text.rfind(separator, pos + chunk_size // 2, end)
                if cut > pos:
                    end = cut + len(separator)
                    break
        result.append((pos, text[pos:end]))
        if end == len(text):
            break
        pos = max(pos + 1, end - overlap)
    if len(result) > MAX_CHUNKS:
        raise ValueError("Документ слишком большой для текущего лимита индексации.")
    return result


def query_terms(query: str):
    return set(WORD.findall(query.casefold())) - STOP


def score(query: str, chunk: str) -> float:
    terms = query_terms(query)
    if not terms:
        return 0
    words = WORD.findall(chunk.casefold())
    counts = {w: 0 for w in terms}
    for w in words:
        if w in counts and counts[w] < 3:
            counts[w] += 1
    return sum(min(3, counts[w]) * (2 if len(w) > 6 else 1) for w in terms)


def choose_chunks(query: str, rows: list, limit: int = 4):
    """Simple lexical retrieval, stable tie-breaking by original document order."""
    ranked = sorted(rows, key=lambda row: (-score(query, row["content"]), row["id"]))
    return ranked[:limit]


# Document-wide structural questions must not be answered from arbitrary top-K chunks.
WEEK_HEADING = re.compile(
    r"(?im)^[ \t]*((?:ЯНВАРЬ|ФЕВРАЛЬ|МАРТ|АПРЕЛЬ|МАЙ|ИЮНЬ|ИЮЛЬ|"
    r"АВГУСТ|СЕНТЯБРЬ|ОКТЯБРЬ|НОЯБРЬ|ДЕКАБРЬ)"
    r"\.\s*(?:Первая|Вторая|Третья|Четвертая|Четвёртая|Пятая)"
    r"\s+неделя\.\s*Тема(?:\s+недели)?:\s*[^\n|]+)"
)


def is_outline_request(query: str) -> bool:
    text = query.casefold()
    return (
        any(x in text for x in ("раздел", "оглавлен", "содержани", "структур", "темы", "тематическ"))
        and any(x in text for x in ("перечисл", "основн", "все ", "какие", "покажи", "полный", "назови", "список"))
    )


def extract_outline(rows: list) -> list[str]:
    """Collect all weekly headings throughout a document, including its last pages."""
    seen = set()
    result = []
    for row in rows:
        for match in WEEK_HEADING.finditer(row["content"]):
            title = " ".join(match.group(1).split())
            key = title.casefold()
            if key not in seen:
                seen.add(key)
                result.append(title)
    return result
