import unittest
from unittest.mock import AsyncMock, patch
import prompt_editor
import personality

class EditorTests(unittest.IsolatedAsyncioTestCase):
    async def test_private_target(self):
        with patch.object(personality,"put",new_callable=AsyncMock) as put:
            await prompt_editor.apply(42,"A","style","my style")
            put.assert_awaited_once_with(42,"dialog:A","style","my style")
    async def test_roleplay_target(self):
        with patch.object(personality,"put",new_callable=AsyncMock) as put:
            await prompt_editor.apply(42,"A","roleplay","story")
            put.assert_awaited_once_with(42,"roleplay","system","story")
    async def test_global_private_apply_rejected(self):
        with self.assertRaises(ValueError):
            await prompt_editor.apply(42,"A","global","x")
    async def test_save(self):
        with patch.object(personality,"put",new_callable=AsyncMock) as put:
            key=await prompt_editor.save(42,"style","Test","text")
            put.assert_awaited_once_with(42,"saved:style",key,{"name":"Test","text":"text"})
    async def test_override(self):
        with patch.object(personality,"put",new_callable=AsyncMock) as put:
            await prompt_editor.override("global","unused","new")
            put.assert_awaited_once_with(0,"prompt_override","global","new")
    async def test_invalid_export(self):
        with self.assertRaises(ValueError):
            await prompt_editor.export_saved("style","../bad",{"text":"x"})

class SharedPromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_owner_and_guest_inherit_both(self):
        async def read(uid, scope, key, default=""):
            if (uid, scope, key)==(0,"prompt_override","global"):
                return "SHARED"
            if (uid, scope, key)==(0,"global","system"):
                return "IDENTITY"
            if scope=="dialog:A" and key=="custom":
                return f"PRIVATE_{uid}"
            return default
        config={"system_prompt":{"enabled":True,"models":{"x":{"inherit_personality":False}}}}
        with patch.object(personality,"config",config),patch.object(personality,"refresh",AsyncMock()),patch.object(personality,"get",side_effect=read),patch.object(personality,"emoji_entries",AsyncMock(return_value={})):
            for uid in (42,43):
                result=await personality.compose("BASE",uid,"A","x")
                self.assertIn("SHARED",result)
                self.assertIn("IDENTITY",result)
                self.assertIn(f"PRIVATE_{uid}",result)
                self.assertNotIn(f"PRIVATE_{85-uid}",result)
            doc=await personality.compose("BASE",43,"A","x",document_task=True)
            self.assertIn("SHARED",doc)
            self.assertIn("IDENTITY",doc)
            self.assertNotIn("PRIVATE_",doc)
    async def test_independent_lookup_failure(self):
        async def read(uid,scope,key,default=""):
            if scope=="prompt_override" and key=="global":
                raise RuntimeError("lookup failed")
            if scope=="global":
                return "IDENTITY"
            return default
        with patch.object(personality,"config",{"system_prompt":{"default":"TXT"}}),patch.object(personality,"refresh",AsyncMock()),patch.object(personality,"get",side_effect=read),patch.object(personality,"emoji_entries",AsyncMock(return_value={})):
            result=await personality.compose("BASE",43,"A","x")
            self.assertIn("TXT",result)
            self.assertIn("IDENTITY",result)

class VerifiedRelationshipTests(unittest.TestCase):
    def test_owner(self):
        value=personality.verified_relationship(True)
        self.assertIn("ВЛАДЕЛЕЦ (OWNER)",value)
        self.assertNotIn("ГОСТЬ (GUEST)",value)
    def test_guest(self):
        value=personality.verified_relationship(False)
        self.assertIn("ГОСТЬ (GUEST)",value)
        self.assertIn("по умолчанию не называй",value)
        self.assertIn("сам этот гость явно попросил",value)
        self.assertIn("не как признание реального владения",value)
        self.assertNotIn("ВЛАДЕЛЕЦ (OWNER)",value)

class RoleplayIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_personal_roleplay_fields(self):
        async def read(uid,scope,key,default=""):
            self.assertEqual(uid,42)
            return {("roleplay","system"):"MY ROLE",("dialog:A","rp_characters"):"MY CHARACTER",("dialog:A","rp_directions"):"MY DIRECTION"}.get((scope,key),default)
        with patch.object(personality,"get",side_effect=read),patch.object(personality,"refresh",AsyncMock()) as refresh:
            value=await personality.compose("MEMORY",42,"A","x",True)
            self.assertEqual(value,"MY ROLE\n\nMY CHARACTER\n\nMY DIRECTION\n\nMEMORY")
            refresh.assert_not_awaited()
    async def test_empty_roleplay(self):
        with patch.object(personality,"get",AsyncMock(return_value="")):
            self.assertEqual(await personality.compose("",42,"A","x",True),"")
    async def test_roleplay_character_target(self):
        with patch.object(personality,"put",AsyncMock()) as put:
            await prompt_editor.apply(42,"A","rp_characters","character")
            put.assert_awaited_once_with(42,"dialog:A","rp_characters","character")
