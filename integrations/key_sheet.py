"""The Jira IDs in an imported Excel (.xlsx) or CSV file: one column of them, read with the standard library.

The column is the one whose heading says Jira, else the first; a heading isn't needed.
"""
import csv
import io
import re
import zipfile
from xml.etree import ElementTree

MAX_BYTES = 2 * 1024 * 1024
MAX_PART_BYTES = 30 * 1024 * 1024  # one unzipped part of the workbook
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,49}-[1-9][0-9]{0,9}$")


class SheetError(ValueError):
    pass


def _part(book: zipfile.ZipFile, name: str):
    if book.getinfo(name).file_size > MAX_PART_BYTES:
        raise SheetError("The Excel file is too large.")
    return ElementTree.fromstring(book.read(name))


def _texts(element) -> str:
    return "".join(t.text or "" for t in element.iter(f"{S}t"))


def _excel_rows(data: bytes):
    """(row number, {column number: text}) of the workbook's first sheet."""
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        first = _part(book, "xl/workbook.xml").find(f"{S}sheets/{S}sheet").get(f"{R}id")
        target = next(r.get("Target") for r in _part(book, "xl/_rels/workbook.xml.rels") if r.get("Id") == first)
        name = target.lstrip("/") if target.startswith("/") else f"xl/{target}"
        shared = ([_texts(si) for si in _part(book, "xl/sharedStrings.xml").findall(f"{S}si")]
                  if "xl/sharedStrings.xml" in book.namelist() else [])
        for index, row in enumerate(_part(book, name).iter(f"{S}row"), start=1):
            cells = {}
            for position, cell in enumerate(row.findall(f"{S}c"), start=1):
                letters = re.match(r"[A-Z]*", cell.get("r") or "").group()
                column = 0
                for letter in letters:
                    column = column * 26 + ord(letter) - 64
                value = cell.findtext(f"{S}v") or ""
                if cell.get("t") == "s" and value:
                    value = shared[int(value)]
                elif cell.get("t") == "inlineStr":
                    value = _texts(cell)
                cells[column or position] = value.strip()
            yield int(row.get("r") or index), cells


def _csv_rows(data: bytes):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    delimiter = max(",;\t", key=text.partition("\n")[0].count)
    for number, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), start=1):
        yield number, {i: value.strip() for i, value in enumerate(row, start=1)}


def read(name: str, data: bytes) -> list[tuple[int, str]]:
    """[(row number, what the Jira ID cell says)], without empty cells and the heading."""
    if len(data) > MAX_BYTES:
        raise SheetError("The file is larger than 2 MB.")
    kind = name.rsplit(".", 1)[-1].lower()
    if kind not in ("xlsx", "csv"):
        raise SheetError("Choose an Excel (.xlsx) or CSV file. Save an old .xls file as .xlsx first.")
    try:
        rows = [(n, cells) for n, cells in (_excel_rows(data) if kind == "xlsx" else _csv_rows(data)) if any(cells.values())]
    except SheetError:
        raise
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, StopIteration, RuntimeError, AttributeError, IndexError,
            ValueError, csv.Error) as exc:
        raise SheetError("The file can't be read. Open it in Excel, save it as .xlsx and try again.") from exc
    if not rows:
        return []
    heading = rows[0][1]
    column = next((c for c, text in sorted(heading.items()) if "jira" in text.lower()), None)
    if column is not None:
        rows = rows[1:]
    else:
        column = 1
        if not KEY_RE.match(heading.get(1, "").upper()) and re.fullmatch(r"(issue|ticket)?\s*(id|ids|key|keys|no|number)?", heading.get(1, "").lower()):
            rows = rows[1:]  # "Key", "Issue ID": a heading, not a wrong Jira ID
    return [(n, cells[column]) for n, cells in rows if cells.get(column)]
