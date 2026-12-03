"""Read-only project context for the owner's developer assistant.

No shell execution, filesystem writes, secret access, or GitHub credentials.
The source is mounted read-only from the host into /project-src.
"""
from pathlib import Path

SOURCE_ROOT = Path("/project-src")
ALLOWED_FILES = (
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
