import unittest
from unittest.mock import AsyncMock,patch
import main
import personality
import telegram_format

class RegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_emoji_variants(self):
        with patch.object(personality,"emoji_entries",AsyncMock(return_value={"black_heart":{"id":"123","fallback":"🖤"}})):
            rendered=telegram_format.telegram_html("[emoji:black_heart] [emoji:BlackHeart] [emoji:pinklips] [emoji:unknown]")
            result=await personality.render_emoji(rendered)
            self.assertEqual(result.count('emoji-id="123"'),2)
            self.assertIn("💋",result)
            self.assertNotIn("[emoji:",result)
            self.assertEqual(await personality.plain_emoji("[emoji:blackheart]"),"🖤")
    async def test_selected_model(self):
        uid=main.ALLOWED_TELEGRAM_ID
        model=main.MODEL_OPTIONS["deepseek"]["model"]
        with patch.object(personality,"compose",AsyncMock(return_value="personality")),patch.object(main,"ask_ai",AsyncMock(return_value="answer")) as ask:
            answer=await main.reason_about_visual_observation("visible facts","question",user_id=uid,dialog="A",model_id=model)
            self.assertEqual(answer,"answer")
            self.assertEqual(ask.await_args.args[1],model)
            self.assertIn("visible facts",ask.await_args.args[0][0]["content"])
            self.assertIn("personality",ask.await_args.kwargs["system_prompt"])
    def test_roleplay_only_deepseek(self):
        self.assertEqual(set(main.RP_MODEL_OPTIONS),{"deepseek_rp"})
        self.assertEqual(main.valid_dialog_model(main.ALLOWED_TELEGRAM_ID,"local/roleplay"),main.RP_MODEL_OPTIONS["deepseek_rp"]["model"])

    async def test_visual_verified_role_even_without_personality(self):
        owner=main.ALLOWED_TELEGRAM_ID
        guest=owner+1
        model=main.MODEL_OPTIONS["deepseek"]["model"]
        main.guest_users.add(guest)
        try:
            with patch.object(personality,"compose",AsyncMock(side_effect=RuntimeError("unavailable"))),patch.object(main,"ask_ai",AsyncMock(return_value="answer")) as ask:
                for uid,role in ((owner,"ВЛАДЕЛЕЦ (OWNER)"),(guest,"ГОСТЬ (GUEST)")):
                    await main.reason_about_visual_observation("facts","question",user_id=uid,dialog="A",model_id=model)
                    system=ask.await_args.kwargs["system_prompt"]
                    self.assertIn(role,system)
        finally:
            main.guest_users.discard(guest)
