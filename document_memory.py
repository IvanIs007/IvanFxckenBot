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


WEEK_STEMS = {
    "перв": "первая", "втор": "вторая", "трет": "третья",
    "четвер": "четвертая", "пят": "пятая",
}
WEEK_NUMBERS = {
    "1": "первая", "2": "вторая", "3": "третья",
    "4": "четвертая", "5": "пятая",
}
MONTH_STEMS = {"ноябр": "ноябрь", "декабр": "декабрь"}


def parse_week_request(query: str):
    """Return requested month, week and unsupported ordinal from user's wording."""
    text = query.casefold().replace("ё", "е")
    month = next((name for stem, name in MONTH_STEMS.items() if stem in text), None)
    matched_week = None
    for stem, week in WEEK_STEMS.items():
        if stem in text:
            matched_week = week
            break
    if matched_week is None:
        match = re.search(r"\b([1-9])\s*(?:-?й|-?ю|-?ую)?\s+недел", text)
        if match:
            matched_week = WEEK_NUMBERS.get(match.group(1))
    unsupported = bool(re.search(r"\b(?:шест\w*|седьм\w*|восьм\w*|девят\w*|десят\w*)\s+недел", text))
    return month, matched_week, unsupported


def is_week_followup(query: str) -> bool:
    text = query.casefold()
    return "недел" in text or any(stem in text for stem in MONTH_STEMS)


def match_week_section(heading: str, month: str | None, week: str | None) -> bool:
    text = heading.casefold().replace("ё", "е")
    if month and month not in text:
        return False
    if week and week not in text:
        return False
    return True


def unregulated_context(history: list, current_text: str) -> bool:
    """Keep prior user's document-extraction topic across short followups."""
    if "нерегламентированн" in current_text.casefold():
        return True
    if not is_week_followup(current_text):
        return False
    previous_user = [
        str(item.get("content", "")).casefold()
        for item in history[:-1]
        if item.get("role") == "user"
    ][-8:]
    return any("нерегламентированн" in item for item in previous_user)


EXACT_FRAGMENT = re.compile(
    r"(?i)\b(?:фрагмент|отрывок|кусок)\s*(?:№|#|номер\s*)?(\d{1,5})\b"
)
FOLLOWUP = (
    "эти занятия", "этих занятий", "эти упражнения", "из них", "по ним",
    "к какой", "к каким", "какой деятельности", "какому виду",
    "из найденного", "из предыдущего", "покажи второй", "покажи первый",
    "раскрой подробнее", "объясни подробнее", "это занятие",
    "они развивают", "они формируют", "они помогают", "их развивают",
    "какие навыки", "чему они", "что они", "для чего они", "их цели",
    "в предыдущем ответе",
)


def exact_fragment_number(query: str):
    """Recognize requests to show a numbered source verbatim, not casual citations."""
    text = query.casefold()
    if not any(w in text for w in (
        "покажи", "выведи", "приведи", "целиком", "полностью",
        "дословно", "оригинал", "текст", "прочитай", "дай",
    )):
        return None
    match = EXACT_FRAGMENT.search(text)
    return int(match.group(1)) if match else None


def is_search_followup(query: str) -> bool:
    text = query.casefold()
    return any(s in text for s in FOLLOWUP) or bool(re.search(
        r"(?i)^(?:а\s+)?(?:теперь|далее)\s+(?:объясни|расскажи|поясни)", text
    ))


def is_structured_week_request(query: str) -> bool:
    """Only extraction of an actual week should trigger table-only handling."""
    text = query.casefold()
    if any(s in text for s in (
        "относят", "относится", "относятся", "какой деятельности", "какому виду",
        "эти занятия", "данные занятия", "объясни", "сравни", "проанализир",
    )):
        return False
    return is_week_followup(query)


def wants_activity_categories(query: str) -> bool:
    """Distinguish a source-based table classification from general definitions."""
    text = query.casefold()
    return (
        ("деятельност" in text or "рубри" in text or "категори" in text)
        and any(w in text for w in (
            "какой", "каким", "относят", "распредел", "классифицир",
            "эти занятия", "какие", "где",
        ))
    )


def _normalize_activity(value: str) -> str:
    return " ".join(re.findall(r"[\wа-яё]+", value.casefold().replace("ё", "е")))


def classify_activity_titles(source_chunks: list, sections: list, max_items: int = 35):
    """Match quoted source titles to the ORIGINAL table column, not model guesses.

    A result is only evidence that the quoted title exists inside a saved
    'Нерегламентированная деятельность' cell. Other titles are not classified.
    """
    source_text = "\n".join(str(row["content"]) for row in source_chunks)
    titles = []
    seen_titles = set()
    for match in re.finditer(r"«([^»\n]{4,115})»", source_text):
        raw = " ".join(match.group(1).split())
        key = _normalize_activity(raw)
        if key and key not in seen_titles and len(key) >= 6:
            titles.append((raw, key))
            seen_titles.add(key)
    results = []
    matches_seen = set()
    for section in sections:
        for column in str(section["content"]).split("\n\n"):
            header, sep, body = column.partition("\n")
            if not sep or not header.strip() or not body.strip():
                continue
            body_normalized = _normalize_activity(body)
            for raw, title in titles:
                key = (section["heading"], header.strip(), title)
                if title in body_normalized and key not in matches_seen:
                    results.append({
                        "title": raw,
                        "category": header.strip(),
                        "week": section["heading"],
                    })
                    matches_seen.add(key)
                    if len(results) >= max_items:
                        return results
    return results


PART_NAMES = {
    "перв": 1, "втор": 2, "трет": 3, "четвер": 4,
    "пят": 5, "шест": 6,
}


def requested_document_part(query: str) -> int | None:
    """Resolve explicit 'во второй части' to a source file, not just RAG ranking."""
    text = query.casefold().replace("ё", "е")
    for stem, number in PART_NAMES.items():
        if re.search(r"\b(?:в|во|из)\s+" + stem + r"\w*\s+част[ьи]", text):
            return number
    match = re.search(r"\bчаст[ьи]\s*(?:№|#)?\s*(\d{1,2})\b", text)
    return int(match.group(1)) if match else None


def filename_matches_part(filename: str, part: int) -> bool:
    value = filename.casefold()
    return bool(re.search(r"(?:_|-)" + str(part) + r"(?:_|-)(?:chast|part)\b", value))
