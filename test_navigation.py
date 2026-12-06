import unittest
from unittest.mock import AsyncMock, patch
import main

class NavigationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.uid=main.ALLOWED_TELEGRAM_ID
        main.dialogs.pop(self.uid,None)
        main.ensure_user(self.uid)
    def test_tokens(self):
        name=main.active_dialog[self.uid]
        token=main.dialog_token(self.uid,name)
        self.assertEqual(main.dialog_from_token(self.uid,token),name)
        self.assertIsNone(main.dialog_from_token(self.uid,"0"))
        main.dialog_tokens[self.uid].pop(name)
        self.assertIsNone(main.dialog_from_token(self.uid,token))
    async def test_rp_new_chat(self):
        uid=self.uid
        old=main.active_dialog[uid]
        main.dialogs[uid][old].append({"role":"user","content":"old"})
        model=main.RP_MODEL_OPTIONS["deepseek_rp"]["model"]
        with patch.object(main.storage,"document_dialog_names",AsyncMock(return_value=[])),patch.object(main.personality,"remove",AsyncMock()),patch.object(main.storage,"clear_document_session_context",AsyncMock()),patch.object(main.storage,"clear_visual_observation",AsyncMock()):
            new=await main.create_dialog(uid,model)
            self.assertNotEqual(old,new)
            self.assertEqual(main.dialogs[uid][new],[])
            self.assertEqual(main.selected_model[uid],model)
            main.activate_dialog(uid,old)
            self.assertEqual(main.dialogs[uid][old][0]["content"],"old")
            self.assertFalse(main.roleplay_config(main.selected_model[uid]))
            main.activate_dialog(uid,new)
            self.assertEqual(main.selected_model[uid],model)
            normal=await main.choose_chat_model(uid,main.DEFAULT_MODEL)
            self.assertNotEqual(normal,new)
    def test_guest_tools(self):
        buttons=[b.text for row in main.tools_keyboard(987654321).keyboard for b in row]
        self.assertNotIn("🖼 Генерация изображений",buttons)
        self.assertNotIn("🎬 Генерация видео",buttons)
