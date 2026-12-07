"""Offline regression checks for guest permissions and key generation."""
import os
import unittest
from unittest.mock import patch
for k,v in {"TELEGRAM_BOT_TOKEN":"123456:TEST_TOKEN","OPENROUTER_API_KEY":"test","ALLOWED_TELEGRAM_ID":"1","WEBHOOK_SECRET":"test"}.items():
    os.environ.setdefault(k,v)
import main

class GuestAccessTest(unittest.TestCase):
    def setUp(self):
        self.uid=987654321
        main.guest_users.discard(self.uid)
    def tearDown(self):
        main.guest_users.discard(self.uid)
    def test_locked(self):
        self.assertFalse(main.is_allowed(self.uid))
        self.assertFalse(main.user_has_model(self.uid,main.DEFAULT_MODEL))
    def test_guest(self):
        main.guest_users.add(self.uid)
        self.assertTrue(main.is_allowed(self.uid))
        for model in main.guest_model_ids():
            self.assertTrue(main.user_has_model(self.uid,model))
        self.assertFalse(main.user_has_model(self.uid,main.IMAGE_MODEL))
        for item in main.VIDEO_MODELS.values():
            self.assertFalse(main.user_has_model(self.uid,item["model"]))
        self.assertFalse(main.user_has_model(self.uid,"unknown/model"))
        buttons=[b.text for row in main.main_keyboard(self.uid).keyboard for b in row]
        self.assertNotIn("🖼 Генерация изображений",buttons)
        self.assertNotIn("🎬 Генерация видео",buttons)
    def test_deepseek_modes(self):
        normal = main.MODEL_OPTIONS["deepseek"]["model"]
        rp = main.RP_MODEL_OPTIONS["deepseek_rp"]["model"]
        self.assertNotEqual(normal, rp)
        self.assertEqual(normal.removeprefix("chat/"), rp)
        self.assertIsNone(main.roleplay_config(normal))
        self.assertIsNotNone(main.roleplay_config(rp))
        self.assertIn(normal, main.guest_model_ids())
        self.assertIn(rp, main.guest_model_ids())

    def test_guest_tiers(self):
        main.guest_users.add(self.uid)
        owner=main.ALLOWED_TELEGRAM_ID
        guest_categories=[b.callback_data for row in main.models_keyboard(self.uid).inline_keyboard for b in row]
        self.assertEqual(guest_categories,["ui_models:cheap"])
        owner_categories=[b.callback_data for row in main.models_keyboard(owner).inline_keyboard for b in row]
        self.assertEqual(set(owner_categories),{"ui_models:cheap","ui_models:medium","ui_models:expensive"})
        for key,item in main.MODEL_OPTIONS.items():
            self.assertTrue(main.user_has_model(owner,item["model"]))
            if item["tier"]!="cheap":
                self.assertFalse(main.user_has_model(self.uid,item["model"]))
                self.assertEqual(main.valid_dialog_model(self.uid,item["model"]),main.default_chat_model(self.uid))
                buttons=[b.callback_data for row in main.models_keyboard(self.uid,item["tier"]).inline_keyboard for b in row]
                self.assertNotIn("model:"+key,buttons)
            else:
                self.assertTrue(main.user_has_model(self.uid,item["model"]))

    def test_owner(self):
        self.assertTrue(main.user_has_model(main.ALLOWED_TELEGRAM_ID,main.IMAGE_MODEL))
    def test_keys(self):
        keys={main.generate_access_code() for _ in range(100)}
        self.assertEqual(len(keys),100)
        self.assertTrue(all(k.isalnum() and k==k.lower() for k in keys))

if __name__=="__main__":
    unittest.main()
