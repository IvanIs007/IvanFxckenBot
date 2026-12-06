import asyncio
import json
import unittest
from pathlib import Path
import personality

class PromptFileTests(unittest.IsolatedAsyncioTestCase):
    async def test_bundled_files(self):
        for name in personality.NAMES:
            data=json.loads((personality.ROOT / (name+".json")).read_text(encoding="utf-8"))
            result=await personality.resolve(name,data,personality.read_local_prompt)
            self.assertEqual(personality.validate(name,result),result)
    async def test_legacy_and_array(self):
        async def fail(path):
            raise AssertionError("Unexpected file read")
        data=await personality.resolve("system_prompt",{"default":["a","","b"],"models":{"x":{"prompt":"c"}}},fail)
        self.assertEqual(data["default"],"a\n\nb")
        self.assertEqual(data["models"]["x"]["prompt"],"c")
    async def test_path_validation(self):
        for path in ("../secret.txt","/secret.txt","https://example.com/a.txt","a/../b.txt","a.json"):
            with self.assertRaises(ValueError):
                personality.prompt_path(path)
    async def test_missing_file(self):
        async def missing(path):
            raise FileNotFoundError(path)
        with self.assertRaises(FileNotFoundError):
            await personality.resolve("system_prompt",{"default_file":"missing.txt"},missing)
    async def test_file_takes_precedence(self):
        async def read(path):
            return "line 1\n\nline 2"
        result=await personality.resolve("characters",{"x":{"title":"X","prompt":"old","prompt_file":"characters/x.txt"}},read)
        self.assertEqual(result["x"]["prompt"],"line 1\n\nline 2")
        self.assertNotIn("prompt_file",result["x"])

if __name__=="__main__":
    unittest.main()
