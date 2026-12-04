"""Safe, bounded extraction of Telegram attachments for AI conversations."""
from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

import httpx
from docx import Document
from pypdf import PdfReader

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TEXT_CHARS = 1200000
MAX_PDF_PAGES = 400
VISION_MODEL = "qwen3-vl:4b"


def extract_document(filename: str, data: bytes) -> str:
    """Extract text only. Never execute content embedded in uploaded files."""
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("Файл слишком большой (максимум 20 МБ).")
    suffix = Path(filename).suffix.casefold()
    if suffix in (".txt", ".md", ".csv", ".json", ".log", ".py"):
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = data.decode("cp1251", errors="replace")
    elif suffix == ".docx":
        doc = Document(io.BytesIO(data))
        lines = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                # python-docx duplicates the same merged XML cell for every grid slot.
                # Reading every slot multiplies large table-based documents many times.
                cells = []
                seen_cells = set()
                for cell in row.cells:
                    cell_key = id(cell._tc)
                    if cell_key in seen_cells:
                        continue
                    seen_cells.add(cell_key)
                    if cell.text.strip():
                        cells.append(cell.text.strip())
                if cells:
                    lines.append(" | ".join(cells))
        content = "\n".join(lines)
    elif suffix == ".pdf":
        reader = PdfReader(io.BytesIO(data), strict=False)
        pages = []
        for i, page in enumerate(reader.pages[:MAX_PDF_PAGES], 1):
            pages.append(f"[Страница {i}]\n{page.extract_text() or ''}")
        content = "\n\n".join(pages)
        if len(reader.pages) > MAX_PDF_PAGES:
            content += f"\n[Обработаны только первые {MAX_PDF_PAGES} страниц.]"
    else:
        raise ValueError("Поддерживаются PDF, DOCX, TXT, MD, CSV, JSON, LOG и PY.")
    if not content.strip():
        raise ValueError("Текст не найден. Возможно, это скан без текстового слоя; нужен OCR.")
    if len(content) > MAX_TEXT_CHARS:
        content = content[:MAX_TEXT_CHARS] + "\n[Текст сокращён до 1 200 000 символов.]"
    return content


def prepare_vision_image(data: bytes, max_side: int = 1600) -> bytes:
    """Validate/normalize a Telegram image to a bounded RGB JPEG for Ollama."""
    if not data:
        raise ValueError("Telegram вернул пустое изображение.")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("Изображение слишком большое (максимум 20 МБ).")
    try:
        with Image.open(io.BytesIO(data)) as original:
            if original.width * original.height > 100_000_000:
                raise ValueError("Слишком большое разрешение изображения.")
            image = ImageOps.exif_transpose(original)
            if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                rgba = image.convert("RGBA")
                background = Image.new("RGB", rgba.size, "white")
                background.paste(rgba, mask=rgba.getchannel("A"))
                image = background
            else:
                image = image.convert("RGB")
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="JPEG", quality=88, optimize=True)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError(f"Файл не является читаемым изображением: {exc}") from exc


async def describe_image(data: bytes, question: str, ollama_url: str,
                         model: str = VISION_MODEL, timeout: int = 240) -> str:
    """Use a local Ollama vision model; do not send image bytes to cloud APIs."""
    normalized = prepare_vision_image(data)
    prompt = (question or "Подробно опиши изображение и перепиши видимый текст. "
              "Если что-то неразборчиво, прямо скажи об этом.")
    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": prompt,
                      "images": [base64.b64encode(normalized).decode("ascii")]}],
        "options": {"num_predict": 1100, "num_ctx": 4096},
        "keep_alive": "5m",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=12.0)) as client:
        response = await client.post(f"{ollama_url}/api/chat", json=payload)
    if response.status_code >= 400:
        if response.status_code == 404:
            raise RuntimeError(f"Модель {model} не установлена в Ollama.")
        raise RuntimeError(f"Ollama вернула HTTP {response.status_code}: {response.text[:200]}")
    content = (response.json().get("message") or {}).get("content", "").strip()
    if not content:
        raise RuntimeError("Визуальная модель вернула пустой ответ.")
    return content


def extract_unregulated_sections(data: bytes):
    """Keep 5-column 'Нерегламентированная деятельность' tables intact per week."""
    doc = Document(io.BytesIO(data))
    result = []
    week = ""
    for table in doc.tables:
        rows = table.rows
        for i, row in enumerate(rows):
            cells = list(dict((id(c._tc), c.text.strip()) for c in row.cells).values())
            if len(cells) == 1 and (cells[0].startswith("НОЯБРЬ.") or cells[0].startswith("ДЕКАБРЬ.")):
                week = " ".join(cells[0].split())
            if len(cells) == 1 and cells[0].casefold() == "нерегламентированная деятельность" and i + 2 < len(rows):
                headings = list(dict((id(c._tc), c.text.strip()) for c in rows[i + 1].cells).values())
                values = list(dict((id(c._tc), c.text.strip()) for c in rows[i + 2].cells).values())
                if len(headings) == len(values) == 5:
                    result.append({
                        "heading": week,
                        "content": "\n\n".join(
                            f"{' '.join(header.split())}:\n{content}"
                            for header, content in zip(headings, values)
                        ),
                    })
    return result
