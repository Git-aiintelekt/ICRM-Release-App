"""Finds sensitive information in the text of a change: passwords and keys, server addresses, customers' details.

Jira descriptions are pasted from emails, logs and API samples, so they can hold things a client must not see. A change
with a finding is hidden (release_json.visible) until an admin edits the text or marks it as safe. It is a check by
patterns: it can flag harmless text, and it can miss something, so approving a change is still a person's decision.
"""
import hashlib
import re
from functools import lru_cache

_CARD = re.compile(r"(?<![\w.-])(?:\d[ -]?){14,15}\d(?![\w-])")
_OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"

PATTERNS = [
    ("Password or secret key", re.compile(
        r"\b(?:password|passwd|pwd|passphrase|secret(?:[ _-]?key)?|api[ _-]?key|access[ _-]?key|(?:access|auth|bearer)?[ _-]?token)"
        r"[\"']?\s*[:=]\s*[\"']?[^\s\"'<>,;]{3,}", re.I)),
    ("Password or secret key", re.compile(r"<(\w*(?:password|passwd|secret|token|api_?key)\w*)>[^<\s][^<]*</", re.I)),
    ("Password or secret key", re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9+/=._-]{16,}")),
    ("Password or secret key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\beyJ[\w-]{10,}\.[\w-]{10,}|\bgh[pousr]_\w{20,}"
                                          r"|\bsk-[\w-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Password or secret key", re.compile(r"\b[a-z][a-z0-9+.-]{1,20}://[^\s:/@]{1,80}:[^\s:/@]{1,80}@[^\s]+", re.I)),
    ("Server address", re.compile(rf"(?<![\w.])(?<!version )(?<!release )(?!127\.0\.0\.1|0\.0\.0\.0)(?:{_OCTET}\.){{3}}{_OCTET}(?!\.?\w)", re.I)),
    ("Email address", re.compile(r"(?<![\w.+-])[\w.+-]{1,64}@(?!example\.)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
    ("Phone number", re.compile(r"(?<![\w.-])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])|(?<!\w)\+\d{10,14}\b")),
    ("Phone number", re.compile(r"\bphone\w*[\"']?\s*[>:=]\s*[\"']?\d{10,11}\b", re.I)),
    ("Social security number", re.compile(r"(?<![\w-])(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\w-])")),
    # Name and address tags of an API sample, with a value.
    ("Customer details", re.compile(
        r"<((?:first|last|full|customer)_?name|address_?(?:line)?_?[12]?|street\w*|birth_?date|date_of_birth|dob)>\s*[^<\s][^<]*</", re.I)),
]


def _is_card(text: str) -> bool:
    digits = [int(c) for c in text if c.isdigit()]
    if digits[0] not in (3, 4, 5, 6):
        return False
    total = sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(reversed(digits)))
    return total % 10 == 0


@lru_cache(maxsize=5000)  # the release list is read often and its text seldom changes
def _find(text: str) -> tuple[tuple[str, str], ...]:
    found = {}
    for kind, pattern in PATTERNS:
        if kind == "Email address" and "@" not in text:
            continue
        for match in pattern.finditer(text):
            found.setdefault(match.group(0), kind)
    for match in _CARD.finditer(text):
        if _is_card(match.group(0)):
            found.setdefault(match.group(0), "Card number")
    return tuple((kind, value) for value, kind in found.items())


def find(title: str | None, description: str | None) -> list[dict]:
    """[{kind, text}]: what was found and the exact text, each once."""
    return [{"kind": kind, "text": value} for kind, value in _find(f"{title or ''}\n{description or ''}")]


def fingerprint(title: str | None, description: str | None) -> str:
    return hashlib.sha256(f"{title or ''}\n{description or ''}".encode()).hexdigest()


def is_cleared(item) -> bool:
    """An admin marked exactly this text as safe."""
    return bool(item.sensitive_cleared) and item.sensitive_cleared == fingerprint(item.title, item.description)


def unchecked(item) -> list[dict]:
    """The findings that hide this ReleaseItem; none once an admin marked its text as safe."""
    return [] if is_cleared(item) else find(item.title, item.description)


_KEPT = re.compile(r"^(<\w+>|[^:=<>]{1,60}[:=]\s*[\"']?)")  # what comes before the value: "password=", "<token>"
_KEY_LINE = re.compile(r"^\s*[A-Za-z0-9+/=]{60,}\s*$")  # a line of a certificate or private key


def mask(lines: list[str]) -> tuple[list[str], int]:
    """Lines of code with every finding replaced by [hidden], and how many were. Line by line, so none is lost."""
    out, count, in_key = [], 0, False
    for line in lines:
        starts = "-----BEGIN" in line and "PRIVATE KEY" in line
        if in_key or starts or _KEY_LINE.match(line):
            in_key = (in_key or starts) and "-----END" not in line
            out.append("[hidden]")
            count += 1
            continue
        for _, value in sorted(_find.__wrapped__(line), key=lambda f: -len(f[1])):
            if value in line:
                kept = _KEPT.match(value)
                line = line.replace(value, (kept.group(1) if kept else "") + "[hidden]" + ("</" if value.endswith("</") else ""))
                count += 1
        out.append(line)
    return out, count
