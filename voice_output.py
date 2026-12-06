"""Fish Audio speech output through OpenRouter. No paid fallback."""
import asyncio
import os
import re
import httpx
import personality

MODEL = "fish-audio/s3-pro:free"
URL = "https://openrouter.ai/api/v1/audio/speech"
DEFAULT_VOICE = "a7b8d6d0a7b84fe093822d5d2877b002"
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
    # The free model slug itself selects the free endpoint. No paid model fallback.
    value={"model":MODEL,"input":text,"response_format":"mp3"}
    if voice_id:
        value["voice"]=voice_id
    return value

class SpeechError(RuntimeError):
    pass

def voice_id():
    return os.getenv("FISH_AUDIO_VOICE","").strip() or DEFAULT_VOICE

def http_failure(status, body):
    # Limit diagnostic details and redact common credential formats.
    try:
        import json
        data=json.loads(body)
        error=data.get("error",{})
        detail=error.get("message","") if isinstance(error,dict) else str(error)
        if not detail:
            detail=data.get("message","")
        detail=str(detail)
    except (ValueError,TypeError,AttributeError):
        detail=""
    detail=re.sub(r"(?i)(?:bearer\s+|sk-or-v1-)[A-Za-z0-9._-]+","[redacted]",detail)
    return SpeechError(f"OpenRouter TTS HTTP {status}"+(": "+detail[:350] if detail else ""))

async def synthesize(text,api_key):
    text=prepare(text)
    if not text:
        raise ValueError("Answer not suitable for speech")
    chosen_voice=voice_id()
    headers={"Authorization":"Bearer "+api_key,"Content-Type":"application/json","X-Title":"IvanFxckenBot"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0,connect=10.0)) as client:
        async with client.stream("POST",URL,json=payload(text,chosen_voice),headers=headers) as response:
            if response.status_code>=400:
                error_bytes=bytearray()
                async for chunk in response.aiter_bytes():
                    error_bytes.extend(chunk[:max(0,8192-len(error_bytes))])
                    if len(error_bytes)>=8192:
                        break
                raise http_failure(response.status_code,bytes(error_bytes))
            content_type=response.headers.get("content-type","").split(";")[0].lower()
            if content_type not in ("audio/mpeg","audio/mp3","audio/x-mp3","application/octet-stream"):
                raise SpeechError("Unexpected audio content type: "+content_type[:80])
            chunks=[]
            total=0
            async for chunk in response.aiter_bytes():
                total+=len(chunk)
                if total>MAX_AUDIO_BYTES:
                    raise ValueError("Speech response too large")
                chunks.append(chunk)
    audio=b"".join(chunks)
    if len(audio)<32 or not (audio.startswith(b"ID3") or (audio[0]==255 and audio[1]&224==224)):
        raise SpeechError("Invalid MP3 response")
    return audio

async def to_voice_ogg(audio):
    """Decode provider audio and re-encode as a single-channel Telegram voice note."""
    if not audio or len(audio)>MAX_AUDIO_BYTES:
        raise SpeechError("Invalid input audio size")
    try:
        proc=await asyncio.create_subprocess_exec(
            "ffmpeg","-hide_banner","-loglevel","error","-nostdin",
            "-i","pipe:0","-map","0:a:0","-vn","-ac","1","-ar","48000",
            "-c:a","libopus","-b:a","48k","-application","voip",
            "-f","ogg","pipe:1",stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        raise SpeechError("FFmpeg not installed") from None
    try:
        output,err=await asyncio.wait_for(proc.communicate(audio),timeout=30)
    except (asyncio.TimeoutError,asyncio.CancelledError):
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode!=0:
        raise SpeechError("FFmpeg could not decode provider audio: "+err.decode("utf-8","replace")[:200])
    if not output.startswith(b"OggS") or b"OpusHead" not in output[:256] or len(output)>MAX_AUDIO_BYTES:
        raise SpeechError("Invalid OGG/Opus output")
    return output

def telegram_detail(exc):
    # TelegramBadRequest.message contains the server explanation, not the
    # request URL, bot token, or original user text.
    detail=str(getattr(exc,"message","") or type(exc).__name__)
    detail=re.sub(r"(?i)(?:bearer\s+|sk-or-v1-)[A-Za-z0-9._-]+","[redacted]",detail)
    detail=re.sub(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b","[redacted]",detail)
    return detail[:350]

def voice_forbidden(detail):
    upper=detail.upper()
    return any(s in upper for s in ("VOICE_MESSAGES_FORBIDDEN","CHAT_SEND_VOICES_FORBIDDEN","VOICE MESSAGES ARE FORBIDDEN","VOICE MESSAGES FORBIDDEN"))

if __name__=="__main__":
    import asyncio
    import sys
    async def probe():
        print("Model:",MODEL,"Voice:",voice_id(),flush=True)
        try:
            audio=await synthesize("Привет! Как настроение?",os.environ["OPENROUTER_API_KEY"])
            print("TTS OK: MP3,",len(audio),"bytes",flush=True)
            ogg=await to_voice_ogg(audio)
            print("Conversion OK: OGG/Opus,",len(ogg),"bytes")
        except Exception as exc:
            print("TTS FAILED:",type(exc).__name__,str(exc)[:500])
            sys.exit(1)
    asyncio.run(probe())
