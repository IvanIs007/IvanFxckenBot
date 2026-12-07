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
        self.assertIn('href="tg://user?id=42">42</a>',value)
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

    def test_name_variants(self):
        value=personality.guest_name_context("Кирилл")
        self.assertIn("Киря",value)
        self.assertIn("Кирюша",value)
        self.assertIn("не меняют роль GUEST",value)
    def test_explicit_name(self):
        self.assertEqual(personality.explicit_guest_name("Меня зовут Кирилл"),("name","Кирилл"))
        self.assertEqual(personality.explicit_guest_name("Зови меня Киря"),("preferred","Киря"))
        self.assertIsNone(personality.explicit_guest_name("Его зовут Кирилл"))
        self.assertIsNone(personality.explicit_guest_name("Меня зовут Кирилл?"))
    async def test_persistent_name(self):
        with patch.object(personality,"put",AsyncMock()) as put:
            await personality.remember_guest_name(42,"Меня зовут Кирилл")
            put.assert_awaited_once_with(42,"profile","address_name","Кирилл")
        with patch.object(personality,"get",AsyncMock(side_effect=["Кирилл","Киря"])):
            result=await personality.remembered_guest_context(42,"Telegram")
            self.assertIn("Кирилл",result)
            self.assertIn("Киря",result)

    async def test_profile_backfill(self):
        from types import SimpleNamespace
        row={"redeemed_by":42,"profile_updated_at":None}
        with patch.object(main.bot,"get_chat",AsyncMock(return_value=SimpleNamespace(id=42,type="private",first_name="Кирилл",username="example_user"))),patch.object(storage,"save_telegram_profile",AsyncMock()) as save:
            self.assertTrue(await main.refresh_guest_profiles([row,row]))
            save.assert_awaited_once_with(42,"Кирилл","example_user")
        with patch.object(main.bot,"get_chat",AsyncMock(side_effect=RuntimeError("unavailable"))),patch.object(storage,"save_telegram_profile",AsyncMock()) as save:
            await main.refresh_guest_profiles([row],True)
            save.assert_not_awaited()
    def test_unknown_profile(self):
        row={"redeemed_by":42,"username":None,"first_name":None,"profile_updated_at":None}
        self.assertIn("профиль ещё не получен",main.guest_profile_line(row))
