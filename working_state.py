"""Structured, source-grounded working lists for document conversations.

The source items never change when a user changes the *view*. No model is
allowed to invent missing goal/category fields while editing.
"""
from __future__ import annotations

import copy
import re

import document_memory as dm

FIELDS = ("name", "rubric", "goal", "week")
MAX_ITEMS = 60
MAX_GOAL = 1000


def _norm(value: str) -> str:
    return dm._normalize_activity(value)


def _extract_goal(body: str, start: int, end: int) -> str:
    """Get first goal after this quoted title, stopping at next activity marker."""
    fragment = body[start:min(end, start + MAX_GOAL + 200)]
    # Only examine text belonging to this item; a following unquoted bullet
    # may introduce a different activity with its own goal.
    fragment = re.split(r"\n\s*[*•]\s*", fragment, maxsplit=1)[0]
    match = re.search(r"(?i)\b(?:цель|мэта)\s*:\s*", fragment)
    if not match:
        return ""
    after = fragment[match.end():]
    # Avoid swallowing the next item or a different activity's objective.
    after = re.split(r"\n\s*[*•]\s*", after, maxsplit=1)[0]
    after = re.split(r"\n\n", after, maxsplit=1)[0]
    return " ".join(after.strip().split())[:MAX_GOAL]


def make_workspace(document_id: int, filename: str, topic: str, answer: str,
                   sections: list) -> dict | None:
    """Build cards only for names present in a model answer AND source tables.

    Does not assume a model-generated fragment number is a real source pointer.
    Items with the same title in two different rubric columns remain distinct.
    """
    # Only use names that appeared in the previous answer.
    mentioned = {key for _, key in dm._quoted_titles(answer)}
    if not mentioned:
        return None
    target_sections = dm.relevant_sections(sections, topic)
    if not target_sections:
        return None
    items = []
    used = set()
    for section in target_sections:
        heading = str(section["heading"])
        section_no = dict(section).get("section_no")
        for column in str(section["content"]).split("\n\n"):
            rubric, sep, body = column.partition("\n")
            if not sep or not rubric.strip():
                continue
            marks = list(re.finditer(r"«([^»\n]{3,160})»", body))
            for i, match in enumerate(marks):
                name = " ".join(match.group(1).split())
                normalized = _norm(name)
                if normalized not in mentioned:
                    continue
                identity = (heading, rubric.strip(), normalized)
                if identity in used:
                    continue
                used.add(identity)
                next_start = marks[i + 1].start() if i + 1 < len(marks) else len(body)
                items.append({
                    "name": name,
                    "rubric": rubric.strip().rstrip(":"),
                    "goal": _extract_goal(body, match.end(), next_start),
                    "week": heading,
                    "source": {
                        "document_id": document_id,
                        "filename": filename,
                        "section_no": section_no,
                        "quoted_title": name,
                    },
                })
                if len(items) >= MAX_ITEMS:
                    break
            if len(items) >= MAX_ITEMS:
                break
        if len(items) >= MAX_ITEMS:
            break
    if not items:
        return None
    return {
        "type": "activities",
        "topic": topic[:700],
        "filename": filename,
        "document_id": document_id,
        "items": items,
        "visible_fields": ["name", "rubric", "goal"],
        "quote_names": False,
    }


def formatting_instruction(query: str) -> str | None:
    """Styling a saved list is different from selecting its fields."""
    t = query.casefold().replace("ё", "е")
    refers_to_names = any(x in t for x in ("назван", "наименован", "имен", "заголовк"))
    refers_to_quotes = any(x in t for x in ("кавыч", "ковыч", "«", "»"))
    if not (refers_to_names and refers_to_quotes):
        return None
    if any(x in t for x in ("убер", "удал", "сними", "без кавыч", "без ковыч")):
        return "quotes_off"
    if any(x in t for x in ("сделай", "возьми", "заключи", "оформ",
                           "добав", "постав", "выдели", "пиши")):
        return "quotes_on"
    return None


def instruction(query: str) -> tuple[str, list[str] | None] | None:
    """Resolve common edit instructions without consulting model history."""
    t = query.casefold().replace("ё", "е")
    # Fresh document searches must never be treated as edits of an old list.
    if re.match(r"^\s*(?:найди|отыщи|поищи|разыщи|найдите)\b", t):
        return None
    if formatting_instruction(query):
        return "format", None
    edit_verb = any(x in t for x in (
        "остав", "убер", "удал", "покаж", "вывед", "добав", "верни",
        "скрой", "только", "показыв", "без ", "сделай",
    ))
    edit_context = any(x in t for x in (
        "тексте", "тексту", "текст", "списке", "список",
        "предыдущ", "ответ", "только", "поля", "назван",
        "остав", "удал", "убер", "скрой", "верни", "добавь к",
        "дополни",
    ))
    if not edit_context:
        return None
    fields = {
        "name": any(x in t for x in ("назван", "наименован")),
        "rubric": any(x in t for x in ("рубри", "деятельност", "категори")),
        "goal": any(x in t for x in ("цел", "задач")),
        "week": any(x in t for x in ("недел", "период")),
    }
    if edit_verb and ("верни все" in t or "покажи все поля" in t
                      or "полный список" in t):
        return "set", ["name", "rubric", "goal", "week"]
    if not edit_verb or not any(fields.values()):
        return None
    requested = [field for field in FIELDS if fields[field]]
    if any(x in t for x in ("остав", "только", "вывед", "покажи", "показыв")):
        return "set", requested
    if any(x in t for x in ("добав", "верни")):
        return "add", requested
    if any(x in t for x in ("убер", "удал", "скрой", "без ")):
        return "remove", requested
    return None


def apply(workspace: dict, query: str) -> dict | None:
    action = instruction(query)
    if action is None:
        return None
    op, fields = action
    result = copy.deepcopy(workspace)
    if op == "format":
        result["quote_names"] = formatting_instruction(query) == "quotes_on"
        return result
    view = [key for key in FIELDS if key in workspace.get("visible_fields", [])]
    if op == "set":
        view = fields
    elif op == "add":
        view = [key for key in FIELDS if key in view or key in fields]
    else:
        view = [key for key in view if key not in fields]
    if not view:
        return None
    result["visible_fields"] = view
    return result


def is_goal_question(text: str) -> bool:
    t = text.casefold()
    if not any(s in t for s in ("какие цели", "какова цель", "какие навыки",
                               "какие умения", "что развивают", "чему учат")):
        return False
    # A new question about a different subject should use ordinary RAG.
    return any(s in t for s in ("этих занят", "эти занят", "они", "их ",
                              "у них", "у этих", "те занятия", "эти игры")) or len(t) < 38


def is_rubric_question(text: str) -> bool:
    t = text.casefold()
    return (
        ("деятельност" in t or "рубри" in t or "категори" in t)
        and any(s in t for s in ("к какой", "к каким", "относят", "какие", "по рубрикам"))
        and any(s in t for s in ("эти", "они", "занят", "их"))
    )


def view_for_question(workspace: dict, question: str) -> dict:
    result = copy.deepcopy(workspace)
    result["visible_fields"] = ["name", "goal"]
    return result


def render(workspace: dict) -> str:
    view = workspace.get("visible_fields") or ["name", "rubric", "goal"]
    items = workspace.get("items") or []
    labels = {"name": "название", "rubric": "рубрика",
              "goal": "цель", "week": "неделя"}
    lines = [
        f"📚 Рабочий список: {workspace.get('topic', 'занятия')}",
        f"Документ: {workspace.get('filename', 'не указан')}",
        f"Подтверждённых занятий: {len(items)}. Поля: {', '.join(labels[f] for f in view)}.",
        "",
    ]
    names = {"name": "Название", "rubric": "Рубрика",
             "goal": "Цель", "week": "Неделя"}
    for i, item in enumerate(items, 1):
        block = [f"{i}."]
        for field in view:
            value = str(item.get(field) or "").strip()
            if not value:
                value = "Не указано в подтверждённом источнике"
            if field == "name" and workspace.get("quote_names", False):
                value = "«" + value.strip("«»") + "»"
            block.append(f"{names[field]}: {value}")
        lines.append("\n".join(block))
    lines.append(
        "\nДанные подтверждены исходными колонками таблицы. "
        "Изменение видимых полей не удаляет исходные сведения."
    )
    return "\n\n".join(lines)
