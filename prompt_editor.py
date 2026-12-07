"""Private prompt library and owner-only explicit publication."""
import os
import json
import base64
import secrets
import httpx
import personality
import storage

CATEGORIES = {"custom":"Системный промпт", "characters":"Характер", "style":"Стиль", "goals":"Цель", "directions":"Направление", "roleplay":"Ролевой системный промпт", "rp_characters":"Характер", "rp_directions":"Направление", "model":"Промпт модели", "global":"Общий промпт GitHub"}
API = "https://api.github.com/repos/IvanIs007/IvanFxckenBot/contents/prompts/"
BRANCH = "local-server"

def target(category, dialog):
    if category == "roleplay":
        return "roleplay", "system"
    return "dialog:"+dialog, category

async def current(uid, dialog, model, category):
    if category in ("model","global"):
        await personality.load_cached()
        if category=="global":
            return await personality.get(0,"prompt_override","global",personality.config.get("system_prompt",{}).get("default",""))
        return await personality.get(0,"prompt_override","model:"+model,personality.model_settings(model).get("prompt",""))
    scope,key=target(category,dialog)
    return await personality.get(uid,scope,key,"") or ""

async def apply(uid, dialog, category, text):
    if category in ("global","model"):
        raise ValueError("Use owner override explicitly")
    scope,key=target(category,dialog)
    await personality.put(uid,scope,key,personality.prompt_text(text))

async def save(uid, category, name, text):
    name=name.strip()
    if not name or len(name)>60 or not text:
        raise ValueError("Название: 1–60 символов; промпт не должен быть пустым.")
    key=secrets.token_hex(8)
    await personality.put(uid,"saved:"+category,key,{"name":name,"text":personality.prompt_text(text)})
    return key

async def saved(uid, category, page=0):
    rows=await storage.pool.fetch("SELECT key,value FROM personality_settings WHERE owner_id=$1 AND scope=$2 AND value <> 'null'::jsonb ORDER BY key LIMIT 11 OFFSET $3",uid,"saved:"+category,page*10)
    return [(r["key"],json.loads(r["value"])) for r in rows]

async def publish(category, model, text):
    """Only call after explicit owner authorization. No guest text is published."""
    token=os.getenv("GITHUB_PROMPT_TOKEN","").strip()
    if not token:
        raise RuntimeError("GITHUB_PROMPT_TOKEN не настроен.")
    text=personality.prompt_text(text)
    headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    async with httpx.AsyncClient(timeout=20,headers=headers) as client:
        r=await client.get(API+"system_prompt.json",params={"ref":BRANCH})
        r.raise_for_status()
        mapping=json.loads(base64.b64decode(r.json()["content"]))
        if category=="global":
            path=mapping.get("default_file")
        elif category=="model":
            path=mapping.get("models",{}).get(model,{}).get("prompt_file")
        else:
            raise ValueError("Недопустимый раздел публикации")
        path=personality.prompt_path(path)
        # Restrict writes to pre-existing system TXT files, never arbitrary repo paths.
        if category=="model" and not path.startswith("models/"):
            raise ValueError("Неверный путь модели")
        if category=="global" and path!="global_prompt.txt":
            raise ValueError("Неверный путь общего промпта")
        r=await client.get(API+path,params={"ref":BRANCH})
        r.raise_for_status()
        old=r.json()
        if old.get("type")!="file":
            raise ValueError("Не файл")
        r=await client.put(API+path,json={"message":"Update prompt via owner Telegram editor","content":base64.b64encode(text.encode()).decode(),"sha":old["sha"],"branch":BRANCH})
        r.raise_for_status()
    # Do not silently report successful synchronization if refresh fails.
    return await personality.refresh(True)

async def override(category, model, text):
    if category not in ("global","model"):
        raise ValueError("Invalid override")
    await personality.put(0,"prompt_override","global" if category=="global" else "model:"+model,personality.prompt_text(text))

async def clear_override(category, model):
    if category not in ("global","model"):
        raise ValueError("Invalid override")
    await storage.pool.execute("DELETE FROM personality_settings WHERE owner_id=0 AND scope='prompt_override' AND key=$1","global" if category=="global" else "model:"+model)

async def export_saved(category, key, item):
    """Export a named owner preset as a public TXT; personal DB state remains private."""
    import re
    if category not in CATEGORIES or not re.fullmatch(r"[0-9a-f]{16}",key):
        raise ValueError("Invalid export target")
    token=os.getenv("GITHUB_PROMPT_TOKEN","").strip()
    if not token:
        raise RuntimeError("Missing GITHUB_PROMPT_TOKEN")
    path=personality.prompt_path("saved/"+category+"/"+key+".txt")
    content=personality.prompt_text(item["text"])
    headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    async with httpx.AsyncClient(timeout=20,headers=headers) as client:
        r=await client.get(API+path,params={"ref":BRANCH})
        payload={"message":"Export named prompt via Telegram","content":base64.b64encode(content.encode()).decode(),"branch":BRANCH}
        if r.status_code!=404:
            r.raise_for_status()
            payload["sha"]=r.json()["sha"]
        result=await client.put(API+path,json=payload)
        result.raise_for_status()
    return "prompts/"+path
