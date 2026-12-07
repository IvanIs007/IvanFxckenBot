"""Owner panel: menu presentation and prompt persistence, no network on open."""
import os
import personality
import prompt_editor

LABELS={
    "global":"🌐 Общий системный промпт",
    "identity":"🎭 Системный промпт IvanFucken AI",
    "model":"🧠 Промпт модели",
}
TEMPLATES={
    "owner_greeting":"Приветствие владельца","guest_greeting":"Приветствие гостя",
    "key_prompt":"Ввод ключа","guest_locked":"Нет доступа","key_success":"Ключ активирован",
    "waiting":"Ожидание ответа","new_dialog":"Новый диалог","document":"Чтение документа",
    "vision":"Анализ фото","image":"Генерация изображения","voice":"Распознавание голоса",
}

async def current(category,model=""):
    if category=="identity":
        return await personality.get(0,"global","system","") or ""
    if category in ("global","model"):
        return await prompt_editor.current(0,"",model,category) or ""
    raise ValueError("Invalid admin prompt")

async def apply(category,model,text):
    if category=="identity":
        await personality.put(0,"global","system",personality.prompt_text(text))
    elif category in ("global","model"):
        await prompt_editor.override(category,model,text)
    else:
        raise ValueError("Invalid admin prompt")

async def source(category,model=""):
    if category=="identity":
        return "PostgreSQL · общая личность"
    key="global" if category=="global" else "model:"+model
    value=await personality.get(0,"prompt_override",key,None)
    return "PostgreSQL · локальная версия" if value is not None else "GitHub TXT · последняя загруженная версия"

def preview(text):
    return text if len(text)<=2500 else text[:2500]+"\n\n… Полный текст доступен через «Показать полностью»."

def sync_ready():
    return bool(os.getenv("GITHUB_PROMPT_TOKEN","").strip())
