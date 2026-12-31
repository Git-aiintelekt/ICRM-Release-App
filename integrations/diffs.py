"""Unified diffs (git's own format, as Bitbucket and GitHub return them) -> files with their lines before and after.

A file: {path, oldPath (renamed only), status: added | deleted | renamed | modified, binary, added, removed, cut, hunks}.
A hunk is a list of blocks {changed, oldStart, newStart, before: [lines], after: [lines]}: the unchanged lines around a
change (before = after), and the change itself. cut: some of the file's lines are left out (it is too long).
"""
import re

MAX_FILE_LINES = 1500  # shown of one file in one commit; the added and removed lines are counted in full
MAX_LINE = 500

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}


def _new_file(path: str = "") -> dict:
    return {"path": path, "oldPath": None, "status": "modified", "binary": False, "added": 0, "removed": 0, "cut": False,
            "hunks": []}


def _unquote(name: str) -> str:
    """git writes a name with special characters as "a/caf\\303\\251.txt"."""
    if not (len(name) > 1 and name[0] == name[-1] == '"'):
        return name
    out, i, inner = bytearray(), 0, name[1:-1]
    while i < len(inner):
        if inner[i] == "\\" and re.match(r"[0-7]{3}", inner[i + 1:i + 4]):
            out.append(int(inner[i + 1:i + 4], 8) & 0xFF)
            i += 4
        elif inner[i] == "\\" and i + 1 < len(inner):
            out += _ESCAPES.get(inner[i + 1], inner[i + 1]).encode()
            i += 2
        else:
            out += inner[i].encode()
            i += 1
    return out.decode("utf-8", errors="replace")


def _name(text: str) -> str | None:
    """'a/src/x.py' -> 'src/x.py'; /dev/null -> None."""
    name = _unquote(text.rstrip("\r").rstrip("\t"))
    return None if name == "/dev/null" else name[2:] if name[:2] in ("a/", "b/") else name


def _git_line_name(rest: str) -> str:
    """The name in 'diff --git a/x b/x' (the only place a binary or empty file has it): both halves are the same."""
    half = (len(rest) - 1) // 2
    return (_name(rest[:half]) if rest[:half][2:] == rest[half + 1:][2:] or rest.startswith('"') else _name(rest.split(" b/")[-1])) or rest


def _read_hunk(lines: list[str], i: int, file: dict, kept: int) -> tuple[int, int]:
    """Reads the hunk whose @@ line is lines[i] into `file`. Its header says how many lines it has, so a removed line
    that looks like a header ('--- x') is still a line. Returns (the next line's index, lines kept so far)."""
    old_at, old_left, new_at, new_left = (int(n) if n else 1 for n in _HUNK.match(lines[i]).groups())
    i += 1
    blocks = []
    while i < len(lines) and (old_left > 0 or new_left > 0):
        kind, text = lines[i][:1] or " ", lines[i][1:].rstrip("\r")
        i += 1
        if kind == "\\":  # "\ No newline at end of file"
            continue
        if kind not in " +-":
            i -= 1
            break
        file["added"] += kind == "+"
        file["removed"] += kind == "-"
        if kept < MAX_FILE_LINES:
            kept += 1
            text = text if len(text) <= MAX_LINE else text[:MAX_LINE] + "…"
            changed = kind != " "
            if not blocks or blocks[-1]["changed"] != changed:
                blocks.append({"changed": changed, "oldStart": old_at, "newStart": new_at, "before": [], "after": []})
            if kind != "+":
                blocks[-1]["before"].append(text)
            if kind != "-":
                blocks[-1]["after"].append(text)
        else:
            file["cut"] = True
        if kind != "+":
            old_at, old_left = old_at + 1, old_left - 1
        if kind != "-":
            new_at, new_left = new_at + 1, new_left - 1
    if blocks:
        file["hunks"].append(blocks)
    return i, kept


def parse_diff(text: str) -> list[dict]:
    """A whole diff: every file in it."""
    lines, files, file, kept, i = text.split("\n"), [], None, 0, 0
    while i < len(lines):
        line = lines[i].rstrip("\r")
        if line.startswith("diff --git "):
            file, kept = _new_file(_git_line_name(line[11:])), 0
            files.append(file)
        elif file is None:
            pass
        elif _HUNK.match(line):
            i, kept = _read_hunk(lines, i, file, kept)
            continue
        elif line.startswith("new file mode"):
            file["status"] = "added"
        elif line.startswith("deleted file mode"):
            file["status"] = "deleted"
        elif line.startswith("rename from "):
            file["status"], file["oldPath"] = "renamed", _unquote(line[12:])
        elif line.startswith("rename to "):
            file["path"] = _unquote(line[10:])
        elif line.startswith(("--- ", "+++ ")):
            file["path"] = _name(line[4:]) or file["path"]
        elif line.startswith(("Binary files ", "GIT binary patch")):
            file["binary"] = True
        i += 1
    return files


GITHUB_STATUS = {"added": "added", "copied": "added", "removed": "deleted", "renamed": "renamed"}


def from_github(raw: dict) -> dict:
    """One of a GitHub commit's "files". GitHub leaves the patch out for a binary file and for a very large change."""
    file = _new_file(raw.get("filename") or "")
    file["status"] = GITHUB_STATUS.get(raw.get("status"), "modified")
    file["oldPath"] = raw.get("previous_filename") if file["status"] == "renamed" else None
    if raw.get("patch"):
        lines, i, kept = raw["patch"].split("\n"), 0, 0
        while i < len(lines):
            if _HUNK.match(lines[i]):
                i, kept = _read_hunk(lines, i, file, kept)
            else:
                i += 1
    elif raw.get("changes"):
        file["cut"] = True
    else:
        file["binary"] = file["status"] != "renamed"
    file["added"], file["removed"] = raw.get("additions") or file["added"], raw.get("deletions") or file["removed"]
    return file
