import unittest
from unittest.mock import AsyncMock,patch
from types import SimpleNamespace
import guest_welcome as w

class WelcomeTests(unittest.IsolatedAsyncioTestCase):
    async def test_cap_or_duplicate(self):
        msg=AsyncMock()
        with patch.object(w.storage,"claim_guest_welcome",AsyncMock(return_value=False)),patch.object(w.voice_output,"synthesize",AsyncMock()) as tts:
            self.assertFalse(await w.send_once(msg,42,"test"))
            tts.assert_not_awaited()
            msg.answer_voice.assert_not_awaited()
    async def test_cached_voice(self):
        msg=AsyncMock()
        with patch.object(w.storage,"claim_guest_welcome",AsyncMock(return_value=True)),patch.object(w.storage,"welcome_voice_file",AsyncMock(return_value="file")),patch.object(w.voice_output,"synthesize",AsyncMock()) as tts:
            self.assertTrue(await w.send_once(msg,42,"test"))
            msg.answer_voice.assert_awaited_once_with("file")
            tts.assert_not_awaited()
    async def test_generate_and_cache(self):
        msg=AsyncMock()
        msg.answer_voice.return_value=SimpleNamespace(voice=SimpleNamespace(file_id="saved"))
        with patch.object(w.storage,"claim_guest_welcome",AsyncMock(return_value=True)),patch.object(w.storage,"welcome_voice_file",AsyncMock(return_value=None)),patch.object(w.storage,"reserve_welcome_generation",AsyncMock(return_value=True)),patch.object(w.voice_output,"synthesize",AsyncMock(return_value=b"audio")),patch.object(w.voice_output,"to_voice_ogg",AsyncMock(return_value=b"ogg")),patch.object(w.storage,"save_welcome_voice_file",AsyncMock()) as save:
            self.assertTrue(await w.send_once(msg,42,"test"))
            save.assert_awaited_once_with("saved")
    async def test_failure_does_not_block(self):
        with patch.object(w.storage,"claim_guest_welcome",AsyncMock(side_effect=RuntimeError("database"))):
            self.assertFalse(await w.send_once(AsyncMock(),42,"test"))

    async def test_start_existing_guest(self):
        import main
        uid=main.ALLOWED_TELEGRAM_ID+12345
        msg=AsyncMock()
        msg.from_user=SimpleNamespace(id=uid,is_bot=False,first_name="Guest",username=None)
        msg.chat=SimpleNamespace(type="private")
        main.guest_users.add(uid)
        try:
            with patch.object(main.storage,"record_guest_start",AsyncMock()),patch.object(main.guest_welcome,"send_once",AsyncMock()) as welcome,patch.object(main.personality,"template",AsyncMock()) as template:
                await main.start_handler(msg)
                welcome.assert_awaited_once_with(msg,uid,main.OPENROUTER_API_KEY)
                self.assertEqual(template.await_args.args[1],"guest_greeting")
        finally:
            main.guest_users.discard(uid)
