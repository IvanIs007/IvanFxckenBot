"""Fish Audio speech output through OpenRouter. No paid fallback."""
import os
import re
import httpx
import personality

MODEL = "fish-audio/s3-pro:free"
URL = "https://openrouter.ai/api/v1/audio/speech"
MAX_CHARS = 1800
MAX_AUDIO_BYTES = 12 * 1024 * 1024
VOICE_GUIDANCE = (
    "Сейчас пользователь выбрал голосовой ответ. Пиши естественной разговорной речью, "
    "передавай эмоциональность словами, пунктуацией и паузами. "
    "Не добавляй ремарки о том, как произносить текст, и не используй управляющие теги. "
    "Если задача требует кода, таблицы или подробной инструкции, не сокращай содержание ради озвучки."
)

async def mode(uid,dialog):
    value=await personality.get(uid,"dialog:"+dialog,"reply_mode","text")
    return value if value in ("text","voice") else "text"

async def set_mode(uid,dialog,value):
    if value not in ("text","voice"):
        raise ValueError("Invalid reply mode")
    await personality.put(uid,"dialog:"+dialog,"reply_mode",value)

def prepare(text):
    """Return None for answers better delivered as readable text. Never truncate."""
    if len(text)>MAX_CHARS or "```" in text or re.search(r"(?m)^\s*\|.*\|\s*$",text):
        return None
    if re.search(r"https?://|\b(?:sudo|docker compose|git pull)\b",text):
        return None
    text=re.sub(r"\[emoji:[a-z0-9_]+\]","",text)
    text=re.sub(r"\*\*|__|(?m:^[#]+\s*)","",text)
    text=re.sub(r"[*`_]","",text)
    # Strip pictographic emoji, keeping punctuation and spoken words.
    text=re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]","",text)
    text=text.strip()
    return text if text and len(text)<=MAX_CHARS else None

def payload(text,voice_id=None):
    value={"model":MODEL,"input":text,"response_format":"mp3","provider":{"only":["fish-audio"],"allow_fallbacks":False}}
    if voice_id:
        value["voice"]=voice_id
    return value

async def synthesize(text,api_key):
    text=prepare(text)
    if not text:
        raise ValueError("Answer not suitable for speech")
    voice_id=os.getenv("FISH_AUDIO_VOICE","").strip()
    headers={"Authorization":"Bearer "+api_key,"Content-Type":"application/json","X-Title":"IvanFxckenBot"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0,connect=10.0)) as client:
        async with client.stream("POST",URL,json=payload(text,voice_id),headers=headers) as response:
            response.raise_for_status()
            content_type=response.headers.get("content-type","").split(";")[0].lower()
            if content_type not in ("audio/mpeg","audio/mp3","audio/x-mp3","application/octet-stream"):
                raise ValueError("Unexpected speech response format")
            chunks=[]
            total=0
            async for chunk in response.aiter_bytes():
                total+=len(chunk)
                if total>MAX_AUDIO_BYTES:
                    raise ValueError("Speech response too large")
                chunks.append(chunk)
    audio=b"".join(chunks)
    if len(audio)<32 or not (audio.startswith(b"ID3") or (audio[0]==255 and audio[1]&224==224)):
        raise ValueError("Invalid MP3 response")
    return audio
