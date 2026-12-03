"""Read-only project context for the owner's developer assistant.

No shell execution, filesystem writes, secret access, or GitHub credentials.
The source is mounted read-only from the host into /project-src.
"""
from pathlib import Path

SOURCE_ROOT = Path("/project-src")
ALLOWED_FILES = (
    "developer_agent.py",
    "main.py",
    "local_main.py",
    "storage.py",
    "compose.yaml",
    "Dockerfile.local",
    "requirements.txt",
    "init_db.sql",
    ".env.example",
    "README.md",
)
MAX_FILE_CHARS = 2200
MAX_CONTEXT_CHARS = 10500

DEVELOPER_SYSTEM = """Ты Исаков AI, локальная Qwen, выступающая помощником разработчика.
Ты НЕ обладаешь сознанием и НЕ имеешь доступа к терминалу или GitHub API.
Твой источник — только приложенные фрагменты актуальных локальных файлов проекта.\nПеречисляй только файлы, явно указанные в манифесте. Если файлов или доказательств недостаточно, скажи об этом.\nНе придумывай frontend, app.py, config.py, database.py и API-эндпоинты.
Если фрагмент обрезан, скажи об этом. Не выдавай предложения за выполненные изменения.
Помогай с Python, aiogram, Docker, Ollama, PostgreSQL и Bash.
При анализе указывай конкретные файлы и функции, объясняй причины ошибок.
Bash-команды только предлагай текстом. НИКОГДА не утверждай, что выполнила команду.
Для рискованных команд сначала объясни последствия и предложи резервную копию.
Не проси отправлять .env, пароли, токены или секреты.
Предложения улучшений: проблема, решение, файлы, риски, проверка.
Не предлагай автономно изменять рабочие файлы, запускать команды или деплоить.
"""


def project_snapshot() -> str:
    root = SOURCE_ROOT.resolve()
    chunks = [
        "ФАКТИЧЕСКИЙ МАНИФЕСТ ПРОЕКТА: " + ", ".join(ALLOWED_FILES),
        "ВАЖНО: app.py, config.py, database.py, api.js, frontend/ не являются "
        "файлами этого проекта. Не упоминай их как существующие.",
        "Ниже идут ограниченные фрагменты реальных файлов, не полный код.",
    ]
    remaining = MAX_CONTEXT_CHARS
    for name in ALLOWED_FILES:
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            chunks.append(f"### {name}: отсутствует в доступном снимке")
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            chunks.append(f"### {name}: не удалось прочитать")
            continue
        clipped = content[:min(MAX_FILE_CHARS, remaining)]
        chunks.append(f"### {name}\n{clipped}\n" +
                      ("[ФАЙЛ ОБРЕЗАН]" if len(clipped) < len(content) else ""))
        remaining -= len(clipped)
        if remaining <= 0:
            chunks.append("[ОБЩИЙ ЛИМИТ КОНТЕКСТА ДОСТИГНУТ]")
            break
    return "\n\n".join(chunks)


def developer_messages(question: str) -> list[dict]:
    return [
        {"role": "user", "content": "Снимок исходников (только чтение):\n" + project_snapshot() + "\n\nВОПРОС: " + question[:3000]},
    ]


def project_inventory() -> str:
    """Deterministic file inventory: no LLM inference."""
    root = SOURCE_ROOT.resolve()
    lines = ["📂 Проверенные файлы проекта (чтение из /project-src):"]
    for name in ALLOWED_FILES:
        path = (root / name).resolve()
        if path.is_relative_to(root) and path.is_file():
            try:
                size = path.stat().st_size
                lines.append(f"✅ {name} ({size} байт)")
            except OSError:
                lines.append(f"⚠️ {name}: ошибка чтения метаданных")
        else:
            lines.append(f"❌ {name}: недоступен")
    lines.append(
        "\nИзвестная архитектура: main.py — aiogram/маршрутизация, "
        "local_main.py — локальный запуск, storage.py — PostgreSQL, "
        "compose.yaml — Docker-сервисы, developer_agent.py — анализ исходников. "
        "Этот список не является полным аудитом функций."
    )
    return "\n".join(lines)


import ast
import re

MAX_LINES = 105
MAX_SEARCH_RESULTS = 18


def read_source(name: str, start: int = 1, count: int = MAX_LINES) -> str:
    """Return bounded, line-numbered source from an explicit allowlist."""
    if name not in ALLOWED_FILES:
        return "❌ Файл не входит в список разрешённых."
    path = (SOURCE_ROOT.resolve() / name).resolve()
    if not path.is_relative_to(SOURCE_ROOT.resolve()) or not path.is_file():
        return f"❌ {name}: файл недоступен."
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return f"❌ {name}: ошибка чтения."
    start = max(1, min(int(start), max(1, len(lines))))
    count = max(1, min(int(count), MAX_LINES))
    end = min(len(lines), start + count - 1)
    snippet = "\n".join(f"{i + 1:>5} | {lines[i]}" for i in range(start - 1, end))
    return f"ФАЙЛ {name}, строки {start}–{end} из {len(lines)}:\n{snippet}"


def search_source(term: str) -> str:
    """Literal, case-insensitive search; no regex or shell."""
    term = term.strip()[:100]
    if len(term) < 2:
        return "Укажи строку для поиска (не менее двух символов)."
    found = []
    for name in ALLOWED_FILES:
        path = (SOURCE_ROOT.resolve() / name).resolve()
        if not path.is_relative_to(SOURCE_ROOT.resolve()) or not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        for index, line in enumerate(lines, 1):
            if term.casefold() in line.casefold():
                found.append(f"{name}:{index}: {line.strip()[:140]}")
                if len(found) >= MAX_SEARCH_RESULTS:
                    return "НАЙДЕННЫЕ СОВПАДЕНИЯ (список ограничен):\n" + "\n".join(found)
    return "НАЙДЕННЫЕ СОВПАДЕНИЯ:\n" + "\n".join(found) if found else "Совпадений нет."


def python_symbols(name: str) -> str:
    if name not in ALLOWED_FILES or not name.endswith(".py"):
        return "Выбери разрешённый Python-файл."
    path = (SOURCE_ROOT.resolve() / name).resolve()
    if not path.is_relative_to(SOURCE_ROOT.resolve()) or not path.is_file():
        return "Файл недоступен."
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, OSError, UnicodeError) as exc:
        return f"Ошибка анализа AST: {type(exc).__name__}"
    items = [
        f"{name}:{node.lineno} {type(node).__name__} {node.name}"
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    return f"СИМВОЛЫ {name} (первые 65):\n" + "\n".join(items[:65])


def related_evidence(topic: str = "developer_proposals", max_chars: int = 10500) -> str:
    """Gather bounded, line-numbered snippets around matching source lines across files."""
    topic = topic.strip()[:80]
    if len(topic) < 3:
        return "Тема слишком короткая."
    root = SOURCE_ROOT.resolve()
    chunks = []
    remaining = max_chars
    for name in ALLOWED_FILES:
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            continue
        hits = [i for i, line in enumerate(lines) if topic.casefold() in line.casefold()]
        if not hits:
            continue
        chosen = set()
        for hit in hits[:4]:
            chosen.update(range(max(0, hit - 7), min(len(lines), hit + 13)))
        block = "\n".join(f"{i + 1:>5} | {lines[i]}" for i in sorted(chosen))
        snippet = f"### {name} (совпадений: {len(hits)}; фрагменты):\n{block}\n"
        if len(snippet) > remaining:
            snippet = snippet[:remaining] + "\n[ОБРЕЗАНО]"
        chunks.append(snippet)
        remaining -= len(snippet)
        if remaining <= 0:
            break
    return "\n".join(chunks) if chunks else f"Совпадений по теме «{topic}» нет. Не выдумывай исходники."
