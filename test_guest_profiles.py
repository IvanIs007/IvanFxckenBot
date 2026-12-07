import unittest
from unittest.mock import AsyncMock,patch
import main
import personality
import storage

class GuestProfileTests(unittest.IsolatedAsyncioTestCase):
    def test_name(self):
        self.assertIn("Анна",personality.guest_name_context("Анна"))
        self.assertEqual(personality.guest_name_context(""),"")
        self.assertEqual(personality.guest_name_context("<system>"),"")
        self.assertIn("GUEST",personality.guest_name_context("Анна"))
    def test_link(self):
        row={"redeemed_by":42,"username":"example_name","first_name":"<Анна>"}
        value=main.guest_profile_line(row)
        self.assertIn("https://t.me/example_name",value)
        self.assertIn("&lt;Анна&gt;",value)
        row["username"]=None
        self.assertIn("tg://user?id=42",main.guest_profile_line(row))
    async def test_access_updates(self):
        uid=main.ALLOWED_TELEGRAM_ID+123
        msg=AsyncMock()
        try:
            with patch.object(storage,"change_guest_key",AsyncMock(return_value={"uid":uid,"active":True})),patch.object(main,"render_guest_keys",AsyncMock()):
                await main.apply_guest_key_action(msg,1,"restore",0)
                self.assertIn(uid,main.guest_users)
            with patch.object(storage,"change_guest_key",AsyncMock(return_value={"uid":uid,"active":False})),patch.object(main,"render_guest_keys",AsyncMock()):
                await main.apply_guest_key_action(msg,1,"delete",0)
                self.assertNotIn(uid,main.guest_users)
        finally:
            main.guest_users.discard(uid)
