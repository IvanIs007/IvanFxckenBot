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
