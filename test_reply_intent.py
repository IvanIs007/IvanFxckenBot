import os
import unittest
from unittest.mock import AsyncMock,patch
for k,v in {"TELEGRAM_BOT_TOKEN":"123456:TEST_TOKEN","OPENROUTER_API_KEY":"test","ALLOWED_TELEGRAM_ID":"1","WEBHOOK_SECRET":"test"}.items():
    os.environ.setdefault(k,v)
import reply_intent as ri
import main

class IntentTests(unittest.IsolatedAsyncioTestCase):
    def test_direct(self):
        for phrase in ("Перейди на голос","Давай теперь голосом","Альтушка, отвечай мне голосом","Включи голосовой режим","Переключись на голосовые ответы"):
            self.assertEqual(ri.fast_mode(phrase),"voice",phrase)
        for phrase in ("Перейди на текст","Теперь отвечай текстом","Пиши мне текстом","Переключись обратно на текстовый режим"):
            self.assertEqual(ri.fast_mode(phrase),"text",phrase)
    def test_non_commands(self):
        for phrase in ("Как работает голосовой режим?","Не переключайся на голос","Переведи «перейди на голос»","Перейди на голос и расскажи о погоде","Я вчера сказал перейди на текст","Если я скажу перейди на голос"):
            self.assertIsNone(ri.fast_mode(phrase),phrase)
    def test_context_and_validation(self):
        self.assertTrue(ri.should_classify("Давай так",[{"role":"assistant","content":"Перейдём на голос?"}]))
        self.assertFalse(ri.should_classify("Давай так",[]))
        self.assertEqual(ri.parse_result('{"mode":"text","continue_chat":true}'),("text",True))
        self.assertIsNone(ri.parse_result('{"mode":"shell","continue_chat":false}'))
    async def test_dispatch(self):
        uid=main.ALLOWED_TELEGRAM_ID
        main.ensure_user(uid)
        main.pending_mode[uid]=None
        msg=AsyncMock()
        with patch.object(main,"set_reply_mode",AsyncMock()) as switch,patch.object(main,"process_prompt",AsyncMock()) as chat,patch.object(main,"ask_ai",AsyncMock(return_value='{"mode":"voice","continue_chat":true}')) as ask,patch.object(main.voice_output,"mode",AsyncMock(return_value="text")):
            await main.process_conversation_input(msg,uid,"Перейди на голос")
            switch.assert_awaited_once_with(msg,uid,"voice")
            ask.assert_not_awaited()
            chat.assert_not_awaited()
            switch.reset_mock()
            await main.process_conversation_input(msg,uid,"Перейди на голос и расскажи анекдот")
            switch.assert_awaited_once_with(msg,uid,"voice")
            chat.assert_awaited_once()
