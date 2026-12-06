"""Runtime personality settings, isolated from conversation memory."""
import asyncio
import json
import logging
import html
import re
import time
from pathlib import Path
import httpx
import storage
from aiogram.types import MessageEntity

log = logging.getLogger(__name__)
ROOT = Path(__file__).parent / "prompts"
NAMES = ("system_prompt", "characters", "goals", "directions", "roleplay", "personalities", "emoji")
TEMPLATE_KEYS = ("owner_greeting","guest_greeting","waiting","new_dialog","document","vision","image","voice","key_prompt","guest_locked","key_success")
BASE = "https://raw.githubusercontent.com/IvanIs007/IvanFxckenBot/local-server/prompts/"
config = {}
last_check = 0
lock = asyncio.Lock()

def validate(name, data):
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    if name == "system_prompt":
        if not isinstance(data.get("models", {}), dict):
            raise ValueError("Invalid models")
        if not isinstance(data.get("enabled", True), bool):
            raise ValueError("Invalid enabled flag")
        for value in data.get("models", {}).values():
            if not isinstance(value, dict) or not isinstance(value.get("prompt", ""), str):
                raise ValueError("Invalid model prompt")
        if not isinstance(data.get("default", ""), str):
            raise ValueError("Invalid default")
    else:
        for key, value in data.items():
            if not isinstance(value, dict) or not isinstance(value.get("title"), str) or not isinstance(value.get("prompt"), str):
                raise ValueError("Invalid preset: " + key)
    return data

async def refresh(force=False):
    global last_check
    async with lock:
        if not config:
            for name in NAMES:
                try:
                    config[name] = validate(name, json.loads((ROOT / (name + ".json")).read_text(encoding="utf-8")))
                except (OSError, ValueError, TypeError):
                    log.exception("Invalid bundled prompt file: %s.json; using safe defaults", name)
                    config[name] = {}
            try:
                cached = await get(0, "github", "config", {})
                if isinstance(cached, dict):
                    for name, value in cached.items():
                        if name in NAMES:
                            try:
                                config[name] = validate(name, value)
                            except (ValueError, TypeError):
                                log.warning("Invalid cached prompt: %s.json", name)
            except Exception:
                log.exception("Cannot load cached prompts; using bundled configuration")
        if not force and time.monotonic() - last_check < 60 and last_check:
            return True
        last_check = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                results = await asyncio.gather(*(client.get(BASE + n + ".json", headers={"Cache-Control": "no-cache"}) for n in NAMES))
            candidate = {}
            for name, response in zip(NAMES, results):
                response.raise_for_status()
                try:
                    candidate[name] = validate(name, response.json())
                except (ValueError, TypeError):
                    log.exception("Invalid remote prompt file: %s.json", name)
                    raise
            await put(0, "github", "config", candidate)
            config.update(candidate)
            return True
        except Exception:
            log.warning("Prompt sync failed; retaining last valid configuration")
            return False

async def get(uid, scope, key, default=None):
    if storage.pool is None:
        return default
    value = await storage.pool.fetchval("SELECT value FROM personality_settings WHERE owner_id=$1 AND scope=$2 AND key=$3", uid, scope, key)
    return json.loads(value) if value is not None else default

async def put(uid, scope, key, value):
    await storage.pool.execute("""INSERT INTO personality_settings(owner_id,scope,key,value)
        VALUES($1,$2,$3,$4::jsonb) ON CONFLICT(owner_id,scope,key)
        DO UPDATE SET value=EXCLUDED.value""", uid, scope, key, json.dumps(value, ensure_ascii=False))

async def rename(uid, old, new):
    await storage.pool.execute("UPDATE personality_settings SET scope=$3 WHERE owner_id=$1 AND scope=$2", uid, "dialog:"+old, "dialog:"+new)

async def remove(uid, dialog):
    await storage.pool.execute("DELETE FROM personality_settings WHERE owner_id=$1 AND scope=$2", uid, "dialog:"+dialog)

def model_settings(model):
    root = config.get("system_prompt", {})
    return root.get("models", {}).get(model, root.get("models", {}).get(model.removeprefix("chat/"), {})) if root.get("enabled", True) else {}

async def compose(base, uid, dialog, model, roleplay=False):
    await refresh()
    root = config.get("system_prompt", {})
    opts = model_settings(model)
    scope = "dialog:" + dialog
    parts = [base]
    if root.get("enabled", True):
        parts.append(root.get("default", ""))
        if opts.get("enabled", True):
            parts.append(opts.get("prompt", ""))
    if opts.get("inherit_personality", True):
        parts.append(await get(0, "global", "system", ""))
    if opts.get("allow_user_prompt", True):
        if roleplay:
            parts.append(await get(uid, "roleplay", "system", ""))
        else:
            for key in ("characters", "goals", "directions", "custom"):
                parts.append(await get(uid, scope, key, ""))
    if opts.get("premium_emoji", True):
        entries = await emoji_entries()
        if entries:
            parts.append("Используй по смыслу, не чаще необходимого, специальные метки эмодзи: " + "; ".join("[emoji:"+k+"] — "+v["description"] for k,v in entries.items()))
    return "\n\n".join(p for p in parts if p)

async def template(message, key, fallback, **kwargs):
    try:
        item = await get(0, "templates", key)
    except Exception:
        log.exception("Cannot load template %s; using default", key)
        item = None
    if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"]:
        return await message.answer(fallback, **kwargs)
    try:
        return await message.answer(item["text"], entities=[MessageEntity.model_validate(e) for e in item["entities"]], parse_mode=None, **kwargs)
    except Exception:
        log.warning("Template rendering failed; using plain text")
        return await message.answer(item["text"], parse_mode=None, **kwargs)

def capture(message):
    return {"text": message.text, "entities": [e.model_dump(mode="json", exclude_none=True) for e in (message.entities or [])]}

async def emoji_entries():
    if storage.pool is None:
        return {}
    rows = await storage.pool.fetch("SELECT key,value FROM personality_settings WHERE owner_id=0 AND scope='emoji' ORDER BY key LIMIT 100")
    return {r["key"]: json.loads(r["value"]) for r in rows if json.loads(r["value"]) is not None}

EMOJI_TOKEN = re.compile(r"\[emoji:([a-z0-9_]{1,32})\]")

async def render_emoji(rendered):
    entries = await emoji_entries()
    def replace(match):
        item = entries.get(match.group(1))
        if not item:
            return ""
        return '<tg-emoji emoji-id="' + html.escape(item["id"], quote=True) + '">' + html.escape(item["fallback"]) + '</tg-emoji>'
    # Do not insert custom emoji inside code or pre blocks.
    return "".join(part if part.startswith(("<code>","<pre>")) else EMOJI_TOKEN.sub(replace,part) for part in re.split(r"(<code>.*?</code>|<pre>.*?</pre>)",rendered,flags=re.S))

async def plain_emoji(text):
    entries = await emoji_entries()
    return EMOJI_TOKEN.sub(lambda m: entries.get(m.group(1),{}).get("fallback",""),text)
