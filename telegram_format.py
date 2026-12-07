"""Safe Telegram HTML formatting for model-generated Markdown-like responses."""
import html
import re

HEADER = re.compile(r"(?m)^#{1,6} +(.+?)\\s*$")

TOKEN = re.compile(r"(```[\s\S]*?```|`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|(?<!\*)\*[^*\n]+\*(?!\*)|(?<!_)_[^_\n]+_(?!_))")


def telegram_html(text: str) -> str:
    # Telegram HTML has no heading tag; bold is the closest supported format.
    text = HEADER.sub(lambda m: "**" + m.group(1).strip() + "**", text)
    # Protect underscores inside emoji names from Markdown italic parsing.
    placeholders=[]
    def protect(match):
        placeholders.append(match.group())
        return "\uE000"+str(len(placeholders)-1)+"\uE001"
    text=re.sub(r"\[\s*emoji\s*:\s*[a-z0-9_ -]{1,48}\s*\]",protect,text,flags=re.I)
    pieces = []
    pos = 0
    for match in TOKEN.finditer(text):
        pieces.append(html.escape(text[pos:match.start()]))
        value = match.group()
        if value.startswith("```"):
            body = value[3:-3]
            body = re.sub(r"^[A-Za-z0-9_+-]+\n", "", body)
            pieces.append("<pre>" + html.escape(body.strip("\n")) + "</pre>")
        elif value.startswith("`"):
            pieces.append("<code>" + html.escape(value[1:-1]) + "</code>")
        elif value.startswith(("**", "__")):
            pieces.append("<b>" + html.escape(value[2:-2]) + "</b>")
        else:
            pieces.append("<i>" + html.escape(value[1:-1]) + "</i>")
        pos = match.end()
    pieces.append(html.escape(text[pos:]))
    result="".join(pieces)
    return re.sub(r"\uE000(\d+)\uE001",lambda m:html.escape(placeholders[int(m.group(1))]) if int(m.group(1))<len(placeholders) else m.group(),result)


def chunks(text: str, size: int = 3000):
    """Split raw text first, then format each independently for valid tags."""
    while text:
        if len(text) <= size:
            yield text
            break
        cut = text.rfind("\n", 0, size)
        if cut < size // 3:
            cut = text.rfind(" ", 0, size)
        if cut < size // 3:
            cut = size
        yield text[:cut]
        text = text[cut:].lstrip("\n")
