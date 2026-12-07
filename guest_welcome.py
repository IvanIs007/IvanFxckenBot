"""One-time locked guest introduction; no per-visitor AI calls."""
import asyncio
import logging
from aiogram.types import BufferedInputFile
import storage
import voice_output

log=logging.getLogger(__name__)
LIMIT=100
TEXT=(
    "Привеет! Ты попал в Иван Факен Эй Ай. Я Альтушка, твоя будущая ИИ-помо́щница. "
    "Со мной можно болтать, общаться голосом, разбирать фотки и документы, и вообще заниматься полезными штуками. "
    "Но сначала тебе нужен ключик доступа от моего хозяина. "
    "Нажми кнопку «Ввести ключ доступа» внизу и отправь свой ключик. "
    "Если его пока нет, попроси у администратора. Ну, увидимся внутри!"
)
_lock=asyncio.Lock()

async def send_once(message,uid,api_key):
    try:
        if not await storage.claim_guest_welcome(uid,LIMIT):
            return False
        async with _lock:
            file_id=await storage.welcome_voice_file()
            if file_id:
                await message.answer_voice(file_id)
                return True
            if not await storage.reserve_welcome_generation():
                return False
            audio=await voice_output.synthesize(TEXT,api_key)
            ogg=await voice_output.to_voice_ogg(audio)
            sent=await message.answer_voice(BufferedInputFile(ogg,filename="guest_welcome.ogg"))
            if sent.voice and sent.voice.file_id:
                await storage.save_welcome_voice_file(sent.voice.file_id)
            return True
    except Exception:
        # Keep the original text/key flow even when TTS, storage or Telegram fails.
        # Do not log exceptions that may contain credentials or request URLs.
        log.warning("Guest welcome voice unavailable; using normal locked greeting")
        return False
