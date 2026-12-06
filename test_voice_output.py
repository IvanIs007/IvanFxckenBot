import unittest
from unittest.mock import AsyncMock, patch
import voice_output
import personality

class VoiceTests(unittest.IsolatedAsyncioTestCase):
    def test_payload(self):
        p=voice_output.payload("Привет","voice-id")
        self.assertEqual(p["model"],"fish-audio/s3-pro:free")
        self.assertEqual(p["voice"],"voice-id")
        self.assertEqual(p["response_format"],"mp3")
        self.assertNotIn("provider",p)
        self.assertNotIn("voice",voice_output.payload("test"))
    def test_cleanup(self):
        self.assertEqual(voice_output.prepare("**Привет!** [emoji:heart] 🖤"),"Привет!")
        self.assertIsNone(voice_output.prepare("```python\nprint(1)\n```"))
        self.assertIsNone(voice_output.prepare("x"*1801))
        self.assertIsNone(voice_output.prepare("| a | b |"))
    async def test_mode(self):
        with patch.object(personality,"put",AsyncMock()) as put:
            await voice_output.set_mode(12,"A","voice")
            put.assert_awaited_once_with(12,"dialog:A","reply_mode","voice")
        with patch.object(personality,"get",AsyncMock(return_value="voice")):
            self.assertEqual(await voice_output.mode(12,"A"),"voice")
        with self.assertRaises(ValueError):
            await voice_output.set_mode(12,"A","invalid")

    def test_http_failure(self):
        exc=voice_output.http_failure(400,b'{"error":{"message":"voice required"}}')
        self.assertIn("HTTP 400",str(exc))
        self.assertIn("voice required",str(exc))
    def test_voice_default(self):
        with patch.dict("os.environ",{"FISH_AUDIO_VOICE":""}):
            self.assertEqual(voice_output.voice_id(),voice_output.DEFAULT_VOICE)

    async def test_real_conversion(self):
        import io
        import wave
        import math
        import struct
        import shutil
        self.assertIsNotNone(shutil.which("ffmpeg"),"FFmpeg must be installed in the bot image")
        buf=io.BytesIO()
        with wave.open(buf,"wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"".join(struct.pack("<h",int(3000*math.sin(2*math.pi*440*i/16000))) for i in range(4000)))
        ogg=await voice_output.to_voice_ogg(buf.getvalue())
        self.assertTrue(ogg.startswith(b"OggS"))
        self.assertIn(b"OpusHead",ogg[:256])
    async def test_invalid_audio(self):
        with self.assertRaises(voice_output.SpeechError):
            await voice_output.to_voice_ogg(b"not audio")
    def test_telegram_diagnostic(self):
        from types import SimpleNamespace
        e=SimpleNamespace(message="Bad Request: VOICE_MESSAGES_FORBIDDEN")
        self.assertTrue(voice_output.voice_forbidden(voice_output.telegram_detail(e)))
