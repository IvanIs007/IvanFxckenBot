"""Regression tests for local Telegram image normalization, no Ollama required."""
import io
import unittest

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


if __name__ == "__main__":
    unittest.main()
