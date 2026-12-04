"""Regression tests for local Telegram image normalization, no Ollama required."""
import io
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

import attachments


class VisionPreparationTests(unittest.TestCase):
    def make_png(self, size=(2400, 1200), mode="RGBA"):
        image = Image.new(mode, size, (0, 90, 200, 125) if mode == "RGBA" else "blue")
        out = io.BytesIO()
        image.save(out, format="PNG")
        return out.getvalue()

    def test_png_rgba_is_converted_to_jpeg(self):
        image_bytes = attachments.prepare_vision_image(self.make_png())
        with Image.open(io.BytesIO(image_bytes)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.mode, "RGB")
            self.assertLessEqual(max(image.size), 1600)

    def test_plain_jpeg_still_works(self):
        original = Image.new("RGB", (800, 600), "white")
        out = io.BytesIO()
        original.save(out, format="JPEG")
        result = attachments.prepare_vision_image(out.getvalue())
        with Image.open(io.BytesIO(result)) as normalized:
            self.assertEqual(normalized.size, (800, 600))

    def test_invalid_images_are_rejected(self):
        for payload in (b"", b"not an image", b"some fake JPEG data"):
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    attachments.prepare_vision_image(payload)

    def test_image_size_limit(self):
        with self.assertRaises(ValueError):
            attachments.prepare_vision_image(b"z" * (attachments.MAX_FILE_BYTES + 1))


class VisionRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_chat_uses_generate_fallback(self):
        image = Image.new("RGB", (20, 20), "white")
        image_stream = io.BytesIO()
        image.save(image_stream, format="PNG")
        first = MagicMock(status_code=200)
        first.json.return_value = {"message": {"content": ""},
                                   "done_reason": "length"}
        second = MagicMock(status_code=200)
        second.json.return_value = {"response": "На экране баланс $9.87."}
        client = MagicMock()
        client.post = AsyncMock(side_effect=[first, second])
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=client)
        cm.__aexit__ = AsyncMock(return_value=False)
        with patch("attachments.httpx.AsyncClient", return_value=cm):
            result = await attachments.describe_image(
                image_stream.getvalue(), "Какой баланс?", "http://ollama:11434"
            )
        self.assertIn("$9.87", result)
        self.assertEqual(client.post.await_count, 2)
        first_payload = client.post.await_args_list[0].kwargs["json"]
        second_payload = client.post.await_args_list[1].kwargs["json"]
        self.assertFalse(first_payload["think"])
        self.assertFalse(second_payload["think"])
        self.assertEqual(first_payload["messages"][0]["images"][0],
                         second_payload["images"][0])

    async def test_legacy_fallback_when_think_unsupported(self):
        image = Image.new("RGB", (20, 20), "white")
        data = io.BytesIO()
        image.save(data, format="PNG")
        unsupported = MagicMock(status_code=400, text="unknown field think")
        success = MagicMock(status_code=200)
        success.json.return_value = {
            "message": {"content": "На фото таблица с числами."}
        }
        client = MagicMock()
        client.post = AsyncMock(side_effect=[unsupported, unsupported, success])
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=client)
        cm.__aexit__ = AsyncMock(return_value=False)
        with patch("attachments.httpx.AsyncClient", return_value=cm):
            result = await attachments.describe_image(
                data.getvalue(), "Что это?", "http://ollama:11434"
            )
        self.assertIn("таблица", result)
        self.assertEqual(client.post.await_count, 3)
        self.assertNotIn(
            "think", client.post.await_args_list[2].kwargs["json"]
        )

    def test_extract_only_final_content(self):
        payload = {"message": {"thinking": "скрытые рассуждения", "content": "9.87"}}
        self.assertEqual(attachments._vision_content(payload, "chat"), "9.87")
        self.assertEqual(
            attachments._vision_content({"response": "12"}, "generate"), "12"
        )


if __name__ == "__main__":
    unittest.main()
