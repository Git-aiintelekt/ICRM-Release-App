"""The files changed for some Jira issues as a Word document, for an email or a download: the list of files, or the lines
before and after too. It leaves the company, so passwords, keys and personal details in the lines are hidden
(sensitive.mask), files that hold only secrets are named without their content, and commit messages and authors are left out."""
from pathlib import PurePosixPath

from . import release_docx as word
from . import sensitive

MAX_LINES = 6000  # in the whole document: Word opens larger tables slowly
STATUS = {"added": "New file", "deleted": "Deleted", "renamed": "Renamed", "modified": "Changed"}
SECRET_FILES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".ppk"}

_GREY = '<w:color w:val="59636E"/><w:sz w:val="18"/>'
_CODE = '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:color w:val="1F2937"/><w:sz w:val="15"/>'
_WIDTH = 7285  # half a landscape page, in twentieths of a point


def holds_secrets(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return name.startswith((".env", "id_rsa", "id_ed25519")) or PurePosixPath(name).suffix in SECRET_FILES


def _cell(xml: str, fill: str = "", span: int = 1) -> str:
    return (f'<w:tc><w:tcPr><w:tcW w:w="{_WIDTH * span}" w:type="dxa"/>{f"<w:gridSpan w:val=\"{span}\"/>" if span > 1 else ""}'
            f'{f"<w:shd w:val=\"clear\" w:color=\"auto\" w:fill=\"{fill}\"/>" if fill else ""}</w:tcPr>'
            f'<w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>{xml}</w:p></w:tc>')


def _code(lines: list[str]) -> str:
    return word._run("\n".join((line.replace("\t", "    ") or " ") for line in lines), _CODE) if lines else ""


class _Document:
    def __init__(self, lines: bool):
        self.lines, self.left, self.hidden, self.cut = lines, MAX_LINES, 0, False

    def _mask(self, lines: list[str]) -> list[str]:
        masked, hidden = sensitive.mask(lines)
        self.hidden += hidden
        return masked

    def table(self, hunks: list) -> str:
        rows = [f'<w:tr><w:trPr><w:tblHeader/></w:trPr>{_cell(word._run("Before", "<w:b/>"), "E8EEFB")}{_cell(word._run("After", "<w:b/>"), "E8EEFB")}</w:tr>']
        for hunk in hunks:
            size = sum(max(len(b["before"]), len(b["after"])) for b in hunk)
            if size > self.left:
                self.cut = True
                break
            self.left -= size
            rows.append(f'<w:tr>{_cell(word._run(f"Line {hunk[0]["newStart"] or hunk[0]["oldStart"]}", _GREY), "F6F8FA", 2)}</w:tr>')
            for block in hunk:
                before = self._mask(block["before"])
                after = self._mask(block["after"]) if block["changed"] else before
                fills = (("FDECEC" if before else "F6F8FA"), ("E6F6EA" if after else "F6F8FA")) if block["changed"] else ("", "")
                rows.append(f"<w:tr>{_cell(_code(before), fills[0])}{_cell(_code(after), fills[1])}</w:tr>")
        if len(rows) == 1:
            return ""
        borders = "".join(f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="C5CCD6"/>' for side in ("top", "left", "bottom", "right", "insideV"))
        return (f'<w:tbl><w:tblPr><w:tblW w:w="{_WIDTH * 2}" w:type="dxa"/><w:tblBorders>{borders}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr>'
                f'<w:tblGrid><w:gridCol w:w="{_WIDTH}"/><w:gridCol w:w="{_WIDTH}"/></w:tblGrid>{"".join(rows)}</w:tbl>'
                + word._paragraph("Normal"))

    def file(self, f: dict) -> list[str]:
        about = [STATUS[f["status"]] + (f" from {f['oldPath']}" if f["oldPath"] else "")]
        about.append("not a text file" if f["binary"] else f"{f['added']} lines added, {f['removed']} removed")
        out = [word._paragraph("ListBullet", word._run(f["path"], "<w:b/>"), word._run(f"  {f['repository']} · {' · '.join(about)}", _GREY))]
        if not self.lines or f["binary"]:
            return out
        if holds_secrets(f["path"]):
            return [*out, word._paragraph("ChangeDetails", word._run("Its content is left out: this kind of file holds passwords or keys."))]
        for number, change in enumerate(f["changes"], 1):
            table = self.table(change["hunks"])
            if table and len(f["changes"]) > 1:
                out.append(word._paragraph("ChangeDetails", word._run(f"Change {number} of {len(f['changes'])} · {(change['commit']['date'] or '')[:10]}")))
            out.append(table)
            if change["cut"]:
                out.append(word._paragraph("ChangeDetails", word._run("This file has more changed lines than are shown here.")))
        return out


def build(*, product: str, version: str, issues: list[dict], titles: dict[str, str], lines: bool) -> tuple[bytes, int]:
    """The document, and how many values were hidden in it. issues: code_changes.for_issues; titles: {key: its title}."""
    document = _Document(lines)
    body = [word._paragraph("Title", word._run(f"{product} {version} - code changes")),
            word._paragraph("Subtitle", word._run("Files changed for each Jira issue" + (", with the lines before and after" if lines else "")))]
    for issue in issues:
        body.append(word._paragraph("Heading1", word._run(f"{issue['key']}  {word.without_links(titles.get(issue['key']))}")))
        count = len(issue["files"])
        body.append(word._paragraph("Normal", word._run(f"{count} {'file' if count == 1 else 'files'} changed")))
        for f in issue["files"]:
            body += document.file(f)
        if issue["cut"]:
            body.append(word._paragraph("ChangeDetails", word._run("This issue has more changes than are listed here.")))
    if document.cut:
        body.append(word._paragraph("Normal", word._run("The document is at its longest: some lines before and after are left out.")))
    if document.hidden:
        body.append(word._paragraph("Normal", word._run(f"[hidden] marks a possible password, key or personal detail ({document.hidden}).")))
    return word.package(f"{product} {version} - code changes", "".join(body), landscape=True), document.hidden
