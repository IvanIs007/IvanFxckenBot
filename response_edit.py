"""Edit existing document answers instead of accidentally running a new search.

Only deterministic transformations alter original goal cards. Other editing
requests can be routed to a constrained model, never to document retrieval.
"""
from __future__ import annotations

import re

GOAL_HEADER = re.compile(r"(?m)^\s*(?:\*\*)?«([^»\n]{3,160})»(?:\*\*)?\s*$")
FIELD = re.compile(r"(?m)^(Рубрика|Неделя|Из документа|Цель)\s*:\s*(.*)$")


def edit_intent(request: str) -> str | None:
    text = request.casefold().replace("ё", "е")
    verbs = ("остав", "убер", "удал", "сократ", "добав", "дополн", "допиш",
             "встав", "перепиш", "передел", "оформ", "измени", "замени",
             "сделай", "выведи")
    if not any(w in text for w in verbs):
        return None
    target = any(w in text for w in (
        "текст", "ответ", "список", "результат", "выше", "предыдущ",
        "эти занятия", "названи", "рубри", "цел", "формат",
    ))
    if not target:
        return None
    keep = any(w in text for w in ("остав", "убер", "удал", "только", "сократ", "выведи"))
    rubric = "рубри" in text or "деятельност" in text
    goal = "цел" in text or "задач" in text
    if keep and rubric and goal and ("только" in text or "остав" in text):
        return "rubric_goal_only"
    if any(w in text for w in ("добав", "дополн", "встав", "допиш")) and "назван" in text:
        return "include_names"
    return "other_edit"


def parse_goal_cards(source: str) -> list[dict]:
    """Parse saved source-grounded goals, maintaining order and duplicate titles."""
    matches = list(GOAL_HEADER.finditer(source))
    cards = []
    for i, match in enumerate(matches):
        block = source[match.end():matches[i + 1].start() if i + 1 < len(matches) else len(source)]
        rubric = re.search(r"(?m)^Рубрика:\s*(.+)$", block)
        if not rubric:
            continue
        goal = re.search(r"(?m)^Цель:\s*(.*(?:\n(?!\w[^:\n]{0,40}:).*)*)", block)
        if goal:
            goal_text = goal.group(1).strip()
            # A generated source snippet can include multiple activities; keep
            # this card's goal only, stop at structural paragraph boundaries.
            goal_text = goal_text.split("\n\n", 1)[0].strip()
        else:
            goal_text = ""
        cards.append({
            "name": match.group(1).strip(),
            "rubric": rubric.group(1).strip(),
            "goal": goal_text,
        })
    return cards


def find_source_cards(history: list[dict]) -> list[dict]:
    """Get most recent source-grounded structured result, not a random document."""
    for message in reversed(history):
        if message.get("role") != "assistant":
            continue
        cards = parse_goal_cards(str(message.get("content", "")))
        if cards:
            return cards
    return []


def render_goal_cards(cards: list[dict], include_names: bool) -> str:
    lines = []
    for i, card in enumerate(cards, 1):
        block = [f"{i}."]
        if include_names:
            block.append(f"Название занятия: «{card['name']}»")
        block.append(f"Рубрика: {card['rubric']}")
        block.append(f"Цель: {card['goal'] or 'Не указана в доступном отрывке'}")
        lines.append("\n".join(block))
    return "\n\n".join(lines)


def edit_goal_response(history: list[dict], request: str) -> str | None:
    intent = edit_intent(request)
    if intent not in ("rubric_goal_only", "include_names"):
        return None
    cards = find_source_cards(history)
    if not cards:
        return None
    return render_goal_cards(cards, include_names=(intent == "include_names"))
