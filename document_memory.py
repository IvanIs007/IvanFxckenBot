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


def _quoted_titles(text: str):
    """Extract names from Russian quotation marks and quoted activity names."""
    result = []
    used = set()
    pattern = r"«([^»\n]{4,115})»|[\"“]([^\"”\n]{4,115})[\"”]"
    for match in re.finditer(pattern, text):
        raw_title = match.group(1) or match.group(2)
        title = " ".join(raw_title.split())
        key = _normalize_activity(title)
        if key and len(key) >= 6 and key not in used:
            used.add(key)
            result.append((title, key))
    return result


def is_append_activity_categories(query: str) -> bool:
    text = query.casefold()
    return (
        any(token in text for token in ("добав", "дополни", "допиши", "вставь"))
        and any(token in text for token in ("деятельност", "рубри", "категори"))
    )


def append_activity_categories(original: str, categories: list, filename: str) -> str:
    """Preserve the previous response verbatim, append a source-backed appendix."""
    items = ["**Дополнение: виды нерегламентированной деятельности**",
             f"Источник: {filename}"]
    if categories:
        items.extend(
            f"• «{item['title']}»: {item['category'].rstrip(':')} "
            f"({item['week']})"
            for item in categories
        )
        items.append(
            "Указаны только подтверждённые совпадения с исходной таблицей. "
            "Для остальных занятий рубрика не установлена."
        )
    else:
        items.append(
            "Ни для одного из перечисленных занятий не удалось подтвердить "
            "рубрику в таблице соответствующей недели. "
            "Это не означает, что занятия регламентированные."
        )
    return original.rstrip() + "\n\n" + "\n".join(items)


def _legacy_quoted_titles(text: str):
    """Compatibility placeholder for callers preferring guillemet-only matching."""
    result = []
    used = set()
    for match in re.finditer(r"«([^»\n]{4,115})»", text):
        title = " ".join(match.group(1).split())
        key = _normalize_activity(title)
        if key and len(key) >= 6 and key not in used:
            used.add(key)
            result.append((title, key))
    return result


TOPIC_STOP = {
    "найди", "занятия", "занятий", "занятие", "какой", "какие",
    "методички", "методичке", "части", "часть", "связанные",
    "относятся", "расскажи", "покажи", "основные", "детей",
    "второй", "первой", "третьей", "четвертой", "документа",
    "правила", "неделя", "декабрь", "ноябрь",
}


def relevant_sections(sections: list, query: str) -> list:
    """Resolve the target week using heading and the *original* search topic.

    If no heading has convincing topic overlap, fail closed. Never classify
    arbitrary fragments against every week in the document.
    """
    query_stems = {
        token[:5] for token in re.findall(r"[а-яё]{5,}", query.casefold().replace("ё", "е"))
        if token not in TOPIC_STOP
    }
    if not query_stems:
        return []
    scored = []
    for section in sections:
        heading = str(section["heading"]).casefold().replace("ё", "е")
        heading_stems = {w[:5] for w in re.findall(r"[а-я]{5,}", heading)}
        overlap = len(query_stems & heading_stems)
        scored.append((overlap, section))
    best = max((value for value, _ in scored), default=0)
    # Require two topic words when possible, else don't pretend to know.
    minimum = 2 if len(query_stems) >= 2 else 1
    if best < minimum:
        return []
    return [section for score_value, section in scored if score_value == best]


def classify_activity_titles(source_chunks: list, sections: list, max_items: int = 35,
                             *, topic: str = "", answer_text: str = ""):
    """Map named activities to original Word table headings, without invention.

    Use the names quoted in the prior answer, then require *exact* occurrence
    as a quoted title in a table cell belonging to the matching topic/week.
    """
    titles = _quoted_titles(answer_text)
    if not titles:
        return []
    candidate_titles = {key: raw for raw, key in titles}
    # The answer must be tied to the same indexed source excerpts.
    source_titles = {
        key for row in source_chunks
        for _, key in _quoted_titles(str(row["content"]))
    }
    candidate_titles = {
        key: raw for key, raw in candidate_titles.items() if key in source_titles
    }
    chosen_sections = relevant_sections(sections, topic)
    if not chosen_sections or not candidate_titles:
        return []
    results = []
    seen = set()
    for section in chosen_sections:
        for column in str(section["content"]).split("\n\n"):
            header, sep, body = column.partition("\n")
            if not sep or not header.strip() or not body.strip():
                continue
            table_titles = {key for _, key in _quoted_titles(body)}
            for title_key, raw in candidate_titles.items():
                key = (section["heading"], header.strip(), title_key)
                if title_key in table_titles and key not in seen:
                    results.append({
                        "title": raw,
                        "category": header.strip(),
                        "week": section["heading"],
                    })
                    seen.add(key)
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


def wants_activity_skills(query: str) -> bool:
    text = query.casefold()
    return (
        "навык" in text or "умени" in text or "развива" in text
        or "чему они уч" in text
    ) and ("они" in text or "эти" in text or "занят" in text)


def activity_goal_excerpts(sections: list, topic: str, prior_answer: str,
                           limit: int = 9) -> list:
    """Quote objectives from the relevant activity table, never other weeks.

    Requires names explicitly present in previous assistant answer. If no
    unambiguous heading or title exists, return empty rather than guessing.
    """
    allowed = {key for _, key in _quoted_titles(prior_answer)}
    if not allowed:
        return []
    chosen = relevant_sections(sections, topic)
    results = []
    seen = set()
    for section in chosen:
        for column in str(section["content"]).split("\n\n"):
            header, sep, body = column.partition("\n")
            if not sep or not header.strip():
                continue
            marks = list(re.finditer(r"«([^»\n]{4,115})»", body))
            for i, match in enumerate(marks):
                title = " ".join(match.group(1).split())
                key = _normalize_activity(title)
                if key not in allowed or (section["heading"], header, key) in seen:
                    continue
                seen.add((section["heading"], header, key))
                next_mark = marks[i + 1].start() if i + 1 < len(marks) else len(body)
                snippet = body[match.start():min(next_mark, match.start() + 430)].strip()
                # Prefer short evidence; do not extend into unrelated activity goals.
                if "\n*" in snippet:
                    snippet = snippet.split("\n*", 1)[0].strip()
                results.append({
                    "heading": section["heading"],
                    "category": header.strip(),
                    "title": title,
                    "excerpt": snippet,
                })
                if len(results) >= limit:
                    return results
    return results
