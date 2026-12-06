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

class AdminCallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_open_identity_and_edit(self):
        import main
        from types import SimpleNamespace
        uid=main.ALLOWED_TELEGRAM_ID
        msg=SimpleNamespace(chat=SimpleNamespace(id=uid,type="private"),answer=AsyncMock())
        cb=SimpleNamespace(from_user=SimpleNamespace(id=uid),message=msg,data="adm_open:identity",answer=AsyncMock())
        with patch.object(admin_ui,"current",AsyncMock(return_value="old")),patch.object(admin_ui,"source",AsyncMock(return_value="PostgreSQL")),patch.object(admin_ui,"apply",AsyncMock()) as apply:
            await main.admin_ui_callback(cb)
            markup=msg.answer.await_args.kwargs["reply_markup"]
            edit=next(b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data.startswith("adm_edit:"))
            cb.data=edit
            await main.admin_ui_callback(cb)
            self.assertEqual(main.pending_mode[uid],"admin_prompt_text")
            msg.text="new"
            await main.admin_prompt_input(msg,uid,"admin_prompt_text")
            apply.assert_awaited_once_with("identity","","new")
    async def test_guest_denied(self):
        import main
        from types import SimpleNamespace
        uid=main.ALLOWED_TELEGRAM_ID+1
        msg=SimpleNamespace(chat=SimpleNamespace(id=uid,type="private"),answer=AsyncMock())
        cb=SimpleNamespace(from_user=SimpleNamespace(id=uid),message=msg,data="adm_open:identity",answer=AsyncMock())
        await main.admin_ui_callback(cb)
        msg.answer.assert_not_awaited()
