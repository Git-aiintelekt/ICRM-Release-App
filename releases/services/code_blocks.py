"""Splits a change's description into prose and code, so the page and the Word document show code in a box.

parts(text) -> [{"kind": "text" | "code" | "inline", "text": ...}]: "code" is a block of its own lines (SQL, XML, JSON,
Java, shell commands, stack traces), "inline" a short piece inside a sentence. Jira's {code} / {noformat} and ``` marks
are followed; without them code is recognised by how its lines look.
"""
import re
from functools import lru_cache

_FENCE = re.compile(r"\{(code|noformat)(?::[^}\n]*)?\}(.*?)(?:\{\1\}|\Z)|```[\w-]*\n?(.*?)(?:```|\Z)", re.S)

_NAME = r"[`\"\w.$]+"
_SQL = re.compile(
    rf"\bSELECT\b(?=[^\n]*\bFROM\s+{_NAME})|\bSELECT\s+(?:DISTINCT\s+)?(?:\*|{_NAME}(?:\s*,\s*{_NAME})*)\s*,?\s*$"
    rf"|\bINSERT\s+(?:IGNORE\s+)?INTO\s+{_NAME}|\bUPDATE\s+{_NAME}\s+SET\b|\bUPDATE\s+[`\w]+[._]{_NAME}\s*$|\bDELETE\s+FROM\s+{_NAME}"
    rf"|\b(?:ALTER|DROP|TRUNCATE)\s+TABLE\s+{_NAME}|\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?{_NAME}\s*(?:\(|$)"
    rf"|\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+{_NAME}\s+ON\b")
_SQL_LOWER = re.compile(r"^\s*(?:select\s+\*\s+from\s+\S|select\s+[\w.`]+(?:\s*,\s*[\w.`]+)+\s+from\s+\S|select\s+\S.*\sfrom\s+\S+\s+where\s+\S+\s*(?:=|<|>|in\b|like\b)|insert\s+into\s+\S+\s*(?:\(|values)|update\s+\S+\s+set\s+\S+\s*=|delete\s+from\s+\S+\s+where\s)", re.I)
_SQL_MORE = re.compile(r"^\s*(?:FROM|WHERE|AND|OR|ON|SET|VALUES|(?:LEFT |RIGHT |INNER |OUTER |CROSS )*JOIN|ORDER BY|GROUP BY|HAVING|LIMIT"
                       r"|UNION|ADD|DROP|MODIFY|CHANGE|ENGINE|PRIMARY KEY|KEY|[()])(?:\b|$|(?<=[()]))")
# A SQL statement inside a sentence ends at ; or where the prose goes on ("... = 5 - In this table", ">> Next step").
_SQL_END = re.compile(r";|\s+(?=>>)|\s+(?=[-–—]\s+[A-Z][a-z])")

_TAG = r"</?[A-Za-z_][\w:.-]*(?:\s[^<>]*)?/?>"
_XML_LINE = re.compile(rf"^\s*(?:<\?xml\b|<!--|<!\[CDATA|<!DOCTYPE\b|{_TAG})")
_XML_OPEN = re.compile(r"^\s*<[A-Za-z_][\w:.-]*(?:\s+[\w:.-]+\s*=[^<>]*)$")  # a tag whose attributes go on, on the next line
_XML_PAIR = re.compile(r"<([A-Za-z_][\w:.-]*)(?:\s[^<>]*)?>[^<>\n]*</\1>?")

_JSON_START = re.compile(r"^\s*(?:\{\s*$|\[\s*$|[{\[]+\s*\"[^\"\n]*\"\s*[:,\]}])")
_JSON_PIECE = re.compile(r"\{\s*\"[^\"\n]+\"\s*:[^\n]*\}")

_CODE_LINE = re.compile(
    r"^\s*(?:(?:public|private|protected)\s+(?:static\s+|final\s+|abstract\s+)*[\w<>\[\], ]+[({;=]"
    r"|import\s+(?:static\s+)?[\w.*]+;|package\s+[\w.]+;|(?:else\s+)?if\s*\(.*\)\s*\{|(?:for|while|switch|catch)\s*\(.*\)\s*\{|try\s*\{"
    r"|\}\s*(?:else|catch|finally)\b.*\{|function\s+\w*\s*\(.*\)\s*\{|(?:const|let|var)\s+\w+\s*=|def\s+\w+\(.*\)\s*:"
    r"|return\b[^\n]*;\s*$|@(?:Override|Test|Autowired|Transactional)\b"
    r"|[\w.<>\[\], ]+\s=\s[^\n]*;\s*$|[\w.]+\([^\n]*\)\s*;\s*$|[\w.]+\([^\n]*\)\s*\{\s*$"
    r"|at\s+[\w.$]+\([\w.: ]+\)\s*$|Caused by:\s"
    r"|\$\s+\S|sudo\s+\S|curl\s+(?:-|http)|cd\s+[/~.]\S*\s*$|python3?\s+(?:-m\s+\S|\S+\.py\b)|pip3?\s+install\s|npm\s+(?:run|install|ci)\b"
    r"|git\s+(?:clone|checkout|pull|push|cherry-pick|merge)\s+[\w./:-]+\s*$)")
_COMMENT = re.compile(r"^\s*(?:--\s|//|/\*|\*/|\*\s)")
_PUNCTUATION = re.compile(r"^[\s{}\[\](),;.…]+$")


def _balance(line: str, pairs: str) -> int:
    return sum(line.count(c) for c in pairs[::2]) - sum(line.count(c) for c in pairs[1::2])


def _inline(line: str) -> list[tuple[str, str]]:
    """A line of prose with short XML or JSON pieces in it."""
    out, at = [], 0
    pieces = sorted([m.span() for m in _XML_PAIR.finditer(line)] + [m.span() for m in _JSON_PIECE.finditer(line)])
    for start, end in pieces:
        if start < at:
            continue
        out += [("text", line[at:start]), ("inline", line[start:end])]
        at = end
    return [(k, t) for k, t in [*out, ("text", line[at:])] if t]


def _lines(text: str) -> list[tuple[str, str]]:
    """[(kind, piece)]; a "\\n" is part of the piece it ends."""
    out: list[tuple[str, str]] = []
    mode, depth = None, 0  # inside: "sql" (until ; or the brackets close), "json" (brackets), "tag" (an unfinished <tag)
    for line in text.splitlines(keepends=True):
        bare = line.replace("\xa0", " ").rstrip()
        if not bare.strip():
            out.append(("blank", line))
            mode = None if mode == "sql" and depth <= 0 else mode
            continue
        if mode == "tag":
            out.append(("code", line))
            mode = None if ">" in bare else "tag"
            continue
        if mode == "json":
            out.append(("code", line))
            depth += _balance(bare, "{}[]")
            mode = "json" if depth > 0 else None
            continue
        if mode == "sql":
            if depth > 0 or _SQL_MORE.match(bare):
                out.append(("code", line))
                depth += _balance(bare, "()")
                mode = None if depth <= 0 and bare.endswith(";") else "sql"
                continue
            mode = None
        sql = _SQL.search(bare) or _SQL_LOWER.match(bare)
        if sql:
            end = _SQL_END.search(bare, sql.start())
            stop = len(bare) if end is None else (end.end() if end.group(0) == ";" else end.start())
            before, statement, after = line[:sql.start()], line[sql.start():stop], line[stop:]
            if before.strip():
                out.append(("text", before))
                before = ""
            if after.strip():
                out += [("code", before + statement), *_inline(after)]
            else:
                out.append(("code", before + statement + after))
                depth = _balance(statement, "()")
                mode = "sql" if depth > 0 or not statement.rstrip().endswith(";") else None
        elif _XML_OPEN.match(bare):
            out.append(("code", line))
            mode = "tag"
        elif _XML_LINE.match(bare) or _CODE_LINE.match(bare):
            out.append(("code", line))
        elif _JSON_START.match(bare):
            out.append(("code", line))
            depth = _balance(bare, "{}[]")
            mode = "json" if depth > 0 else None
        elif _COMMENT.match(bare) or _PUNCTUATION.match(bare):
            out.append(("maybe", line))  # code when it is next to code
        elif bare.lstrip().startswith("</") and out and out[-1][0] == "code":
            out.append(("code", line))  # a closing tag cut off by the length limit
        else:
            out += _inline(line)
    # Comments and brackets beside code, and blank lines between code, belong to the block.
    for i, (kind, piece) in enumerate(out):
        if kind == "maybe":
            following = next((k for k, _ in out[i + 1:] if k not in ("maybe", "blank")), None)
            previous = out[i - 1][0] if i else None
            is_code = following == "code" or (previous == "code" and not _COMMENT.match(piece))
            out[i] = ("code" if is_code else "text", piece)
    for i, (kind, piece) in enumerate(out):
        if kind == "blank":
            following = next((k for k, _ in out[i + 1:] if k != "blank"), None)
            out[i] = ("code" if i and out[i - 1][0] == "code" and following == "code" else "text", piece)
    return out


def parts(text: str | None) -> list[dict]:
    return [{"kind": kind, "text": piece} for kind, piece in _parts(text or "")]


@lru_cache(maxsize=5000)  # the release list is read often and its text seldom changes
def _parts(text: str) -> tuple[tuple[str, str], ...]:
    text = text.replace("\r\n", "\n")
    pieces: list[tuple[str, str]] = []
    at = 0
    for fence in _FENCE.finditer(text):
        content = fence.group(2) if fence.group(2) is not None else fence.group(3) or ""
        pieces += _lines(text[at:fence.start()])
        pieces.append(("code" if "\n" in content.strip() or not pieces or pieces[-1][1].endswith("\n") else "inline", content))
        at = fence.end()
    pieces += _lines(text[at:])

    merged: list[list[str]] = []
    for kind, piece in pieces:
        if merged and merged[-1][0] == kind and kind != "inline":
            merged[-1][1] += piece
        else:
            merged.append([kind, piece])
    out = []
    for kind, piece in merged:
        if kind == "code":
            piece = piece.strip("\n").rstrip()
        if piece.strip():
            out.append((kind, piece))
    return tuple(out)


def has_code(split: list[dict]) -> bool:
    return any(p["kind"] != "text" for p in split)
