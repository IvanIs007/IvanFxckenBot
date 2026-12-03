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
MAX_FILE_CHARS = 14000
MAX_CONTEXT_CHARS = 42000

DEVELOPER_SYSTEM = """Ты Исаков AI, локальная Qwen, выступающая помощником разработчика.
Ты НЕ обладаешь сознанием и НЕ имеешь доступа к терминалу или GitHub API.
Твой источник — только приложенные фрагменты актуальных локальных файлов проекта.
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
    chunks = []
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
        chunks.append(f"### {name}\\n{clipped}\\n" +
                      ("[ФАЙЛ ОБРЕЗАН]" if len(clipped) < len(content) else ""))
        remaining -= len(clipped)
        if remaining <= 0:
            chunks.append("[ОБЩИЙ ЛИМИТ КОНТЕКСТА ДОСТИГНУТ]")
            break
    return "\\n\\n".join(chunks)


def developer_messages(question: str) -> list[dict]:
    return [
        {"role": "user", "content": "Снимок исходников (только чтение):\\n" + project_snapshot()},
        {"role": "user", "content": question[:5000]},
    ]
