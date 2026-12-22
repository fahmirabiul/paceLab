import html
import re
from typing import Optional


def format_minutes_hm(minutes: Optional[int]) -> str:
    """Format duration in minutes into 'X jam Y menit'."""
    if minutes is None:
        return "-"
    hrs, mins = divmod(int(minutes), 60)
    return f"{hrs} jam {mins} menit"


def to_telegram_html(text: str) -> str:
    """Convert AI markdown (**bold**, *italic*, `code`) into safe Telegram HTML."""
    if not text:
        return ""
    escaped = html.escape(text, quote=False)
    # Bold: **text**
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    # Italic: *text* (only single asterisk pairs not spanning newlines)
    escaped = re.sub(r"(?<!\*)\*([^\*\n]+?)\*(?!\*)", r"<i>\1</i>", escaped)
    # Inline code: `text`
    escaped = re.sub(r"`([^`\n]+?)`", r"<code>\1</code>", escaped)
    return escaped


def split_telegram_message(text: str, max_len: int = 4000) -> list[str]:
    """Split long messages cleanly at newline boundaries to stay under Telegram 4096 char limit."""
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.splitlines(keepends=True):
        if current_len + len(line) > max_len and current:
            chunks.append("".join(current).rstrip())
            current = []
            current_len = 0
        current.append(line)
        current_len += len(line)
    if current:
        chunks.append("".join(current).rstrip())
    return chunks
