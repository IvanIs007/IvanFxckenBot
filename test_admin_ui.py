import unittest
from unittest.mock import AsyncMock, patch
import admin_ui
import personality
import prompt_editor

class AdminPanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_identity_read_write(self):
        with patch.object(personality,"put",AsyncMock()) as put:
            await admin_ui.apply("identity","","test")
            put.assert_awaited_once_with(0,"global","system","test")
        with patch.object(personality,"get",AsyncMock(return_value="test")) as get:
            self.assertEqual(await admin_ui.current("identity"),"test")
            get.assert_awaited_once_with(0,"global","system","")
    async def test_global_read_no_remote(self):
        with patch.object(personality,"load_cached",AsyncMock()),patch.object(personality,"refresh",AsyncMock(side_effect=AssertionError("network"))),patch.object(personality,"get",AsyncMock(return_value="global text")):
            self.assertEqual(await admin_ui.current("global"),"global text")
    async def test_model_override(self):
        with patch.object(prompt_editor,"override",AsyncMock()) as put:
            await admin_ui.apply("model","x","text")
            put.assert_awaited_once_with("model","x","text")
    def test_preview(self):
        self.assertIn("Полный текст",admin_ui.preview("x"*3000))
