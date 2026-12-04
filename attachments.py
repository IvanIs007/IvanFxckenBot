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


def _vision_content(payload: dict, endpoint: str) -> str:
    """Extract the final answer only; never expose the model's thinking trace."""
    if endpoint == "chat":
        content = (payload.get("message") or {}).get("content") or ""
    else:
        content = payload.get("response") or ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "\n".join(
            part.get("text", "").strip()
            for part in content if isinstance(part, dict)
            and part.get("type") == "text"
        ).strip()
    return ""


async def describe_image(data: bytes, question: str, ollama_url: str,
                         model: str = VISION_MODEL, timeout: int = 240) -> str:
    """Local vision with bounded no-thinking retry and /api/generate fallback.

    All attempts receive the same validated image. No external API is called.
    """
    normalized = prepare_vision_image(data)
    image = base64.b64encode(normalized).decode("ascii")
    prompt = (question or "Опиши изображение и перепиши видимый текст.").strip()
    # Qwen3-VL can consume its generation budget in thinking and produce empty
    # message.content. Explicit think=False reserves output for the final answer.
    visual_prompt = (
        "Ты анализируешь изображение и фиксируешь наблюдаемые факты. "
        "Определи, что изображено: люди, природа, предметы, интерфейс, "
        "схема или другая сцена. Опиши только реально видимые детали. "
        "Если на изображении есть читаемый текст, перепиши важные надписи, "
        "числа и единицы измерения вместе с их точными подписями. "
        "Не смешивай разные подписи и значения; не додумывай невидимое. "
        "Если текст нечитаем, так и укажи. "
        "Не делай выводов и вычислений вместо пользователя. "
        "Отвечай по-русски.\n"
        "Фокус внимания, если полезен: " + prompt[:1400]
    )
    options = {"num_predict": 1400, "num_ctx": 4096, "temperature": 0.2}
    attempts = [
        ("chat", "/api/chat", {
            "model": model, "stream": False, "think": False,
            "messages": [{"role": "user", "content": visual_prompt,
                          "images": [image]}],
            "options": options, "keep_alive": "5m",
        }),
        ("generate", "/api/generate", {
            "model": model, "stream": False, "think": False,
            "prompt": visual_prompt, "images": [image],
            "options": options, "keep_alive": "5m",
        }),
        # Compatibility: older Ollama builds may reject the think property.
        ("chat", "/api/chat", {
            "model": model, "stream": False,
            "messages": [{"role": "user", "content": prompt,
                          "images": [image]}],
            "options": {"num_predict": 1800, "num_ctx": 4096},
            "keep_alive": "5m",
        }),
    ]
    errors = []
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=12.0)
    ) as client:
        for index, (endpoint, path, payload) in enumerate(attempts, start=1):
            try:
                response = await client.post(f"{ollama_url.rstrip('/')}{path}", json=payload)
                if response.status_code == 404:
                    raise RuntimeError(f"Модель {model} не найдена в Ollama.")
                # Some older Ollama builds do not accept think=False: retrying
                # generate may be supported even when chat options differ.
                if response.status_code >= 400:
                    errors.append(
                        f"{endpoint}: HTTP {response.status_code} {response.text[:160]}"
                    )
                    continue
                body = response.json()
                answer = _vision_content(body, endpoint)
                if answer:
                    return answer
                stats = {
                    "done_reason": body.get("done_reason"),
                    "eval_count": body.get("eval_count"),
                    "prompt_eval_count": body.get("prompt_eval_count"),
                }
                errors.append(f"{endpoint}: пустой ответ, stats={stats}")
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(f"{endpoint}: {type(exc).__name__}: {str(exc)[:160]}")
    raise RuntimeError(
        "Визуальная модель не смогла сформировать ответ после повторных попыток: "
        + "; ".join(errors)
    )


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
