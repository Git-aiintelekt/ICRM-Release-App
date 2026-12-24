"""A commit message's text without the line breaks its writer's editor put in every 72 or so characters.

Changes made from GitHub commits keep the message as it was written; shown with those breaks, the text stops halfway
across the page (and the Word document). Lines end where the writer meant them to: paragraphs, lists and code stay.
"""
import re

from . import code_blocks

WRAPPED_AT = 68  # a line that had room for the next word up to here was ended on purpose
MAX_LINE = 82  # text with a longer line isn't wrapped by an editor
_ITEM = re.compile(r"^\s*(?:[-*•+]|\d+[.)])\s")


def unwrap(text: str | None) -> str | None:
    lines = (text or "").split("\n")
    if len(lines) < 2 or max(map(len, lines)) > MAX_LINE or any(p["kind"] == "code" for p in code_blocks.parts(text)):
        return text
    out, last = [], ""  # last: the line above, as written
    for line in lines:
        word = line.split(maxsplit=1)[0] if line.strip() else ""
        full = len(last.rstrip()) + 1 + len(word) > WRAPPED_AT
        if word and last.strip() and full and not _ITEM.match(line):
            out[-1] = f"{out[-1].rstrip()} {line.strip()}"
        else:
            out.append(line)
        last = line
    return "\n".join(out)
