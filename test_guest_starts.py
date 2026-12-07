import os
import unittest
from unittest.mock import AsyncMock,patch
from types import SimpleNamespace
from datetime import datetime,timezone
for k,v in {"TELEGRAM_BOT_TOKEN":"123456:TEST_TOKEN","OPENROUTER_API_KEY":"test","ALLOWED_TELEGRAM_ID":"1","WEBHOOK_SECRET":"test"}.items():
    os.environ.setdefault(k,v)
import main
import storage

class GuestStartsTests(unittest.IsolatedAsyncioTestCase):
    async def test_locked_start_recorded_even_when_no_voice(self):
        uid=main.ALLOWED_TELEGRAM_ID+12345
        main.guest_users.discard(uid)
        msg=AsyncMock()
        msg.from_user=SimpleNamespace(id=uid,is_bot=False,first_name="Кирилл",username="test_user")
        msg.chat=SimpleNamespace(type="private")
        with patch.object(storage,"record_guest_start",AsyncMock()) as record,patch.object(main.guest_welcome,"send_once",AsyncMock(return_value=False)),patch.object(main.personality,"template",AsyncMock()) as template:
            await main.start_handler(msg)
            record.assert_awaited_once_with(uid,"Кирилл","test_user")
            self.assertEqual(template.await_args.args[1],"guest_locked")
    async def test_guest_cannot_open_admin_list(self):
        cb=AsyncMock()
        cb.from_user=SimpleNamespace(id=main.ALLOWED_TELEGRAM_ID+12345)
        cb.message=SimpleNamespace(chat=SimpleNamespace(type="private"))
        cb.data="unkeyed_guests:0"
        with patch.object(main,"render_unkeyed_guests",AsyncMock()) as render:
            await main.unkeyed_guests_handler(cb)
            render.assert_not_awaited()
    async def test_list_renders_profile_and_count(self):
        now=datetime.now(timezone.utc)
        row={"redeemed_by":42,"first_name":"Кирилл","username":"example_user","profile_updated_at":now,"first_started_at":now,"last_started_at":now,"has_revoked_key":False}
        msg=AsyncMock()
        with patch.object(storage,"list_unkeyed_guests",AsyncMock(return_value=(1,[row]))),patch.object(main,"refresh_guest_profiles",AsyncMock(return_value=False)):
            await main.render_unkeyed_guests(msg)
        text=msg.edit_text.await_args.args[0]
        self.assertIn("Всего без действующего доступа: 1",text)
        self.assertIn("tg://user?id=42",text)
        self.assertIn("https://t.me/example_user",text)
    def test_admin_menu(self):
        buttons=[b.callback_data for row in main.admin_panel_keyboard().inline_keyboard for b in row]
        self.assertIn("unkeyed_guests:0",buttons)
