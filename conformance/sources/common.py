# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared by the checks of opengrowth's reference tables against their sources (R62).

Each owner's module (who.py, cdc.py, uk90.py) lists the files it compares
against, pinned by URL and SHA-256, and returns findings keyed by the row of
opengrowth's table they concern. check.py runs them. Standard library only.
"""

import hashlib
import json
import os
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ.get("OPENGROWTH_TABLE_SOURCES") or Path.home() / ".cache" / "opengrowth" / "table-sources")
MEASUREMENTS = ("height", "weight", "bmi", "ofc")
SEXES = ("male", "female")
COLUMNS = ("L", "M", "S")


@dataclass(frozen=True)
class Source:
    """A file to compare against, pinned by SHA-256."""

    name: str
    sha256: str
    url: str


@dataclass(frozen=True)
class Finding:
    """A difference, keyed by the row of opengrowth's table it concerns.

    Differences between the sources themselves have the table "sources"."""

    table: str
    measurement: str
    sex: str
    age: float
    message: str

    @property
    def row(self):
        return (self.table, self.measurement, self.sex, self.age)


def row_key(age):
    """A row's age as findings and known differences name it: years, to 4 places."""
    return round(age, 4)


def fetch(owner, sources):
    """The cache directory holding an owner's sources, downloading any missing."""
    directory = CACHE / owner
    directory.mkdir(parents=True, exist_ok=True)
    for source in sources:
        path = directory / source.name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == source.sha256:
            continue
        # Some hosts refuse Python's default user agent.
        request = urllib.request.Request(source.url, headers={"User-Agent": "table-check"})
        with urllib.request.urlopen(request, timeout=180) as response:
            body = response.read()
        digest = hashlib.sha256(body).hexdigest()
        if digest != source.sha256:
            sys.exit(f"{source.url} now has SHA-256 {digest}, not the pinned {source.sha256}: it has changed; review the change before updating the digest")
        partial = path.with_name(path.name + ".partial")
        partial.write_bytes(body)
        partial.replace(path)
    return directory


def load_tables(data, names):
    """opengrowth's tables, by file name, as their `measurement` objects."""
    return {name: json.loads((data / name).read_text())["measurement"] for name in names}


def rows(doc, measurement, sex):
    """A table's rows that have numeric L, M, and S."""
    found = (doc.get(measurement) or {}).get(sex) or []
    return [r for r in found if all(isinstance(r.get(c), (int, float)) for c in COLUMNS)]


def decimals(x):
    """Decimal places in the shortest representation of `x`: those a table gives."""
    text = repr(float(x))
    if "e" in text:
        mantissa, exponent = text.split("e")
        fraction = mantissa.split(".")[1] if "." in mantissa else ""
        return max(0, len("" if fraction == "0" else fraction) - int(exponent))
    fraction = text.split(".")[1]
    return 0 if fraction == "0" else len(fraction)


def within_rounding(ours, theirs):
    """True if `ours` is `theirs` given to as many decimal places as `ours` has."""
    half = 0.5 * 10.0 ** -decimals(ours)
    return abs(float(ours) - float(theirs)) <= half + 4 * sys.float_info.epsilon * max(abs(ours), abs(theirs))


MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
PACKAGE_RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DOCUMENT_RELS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def column_index(reference):
    index = 0
    for letter in reference:
        if not letter.isalpha():
            break
        index = index * 26 + ord(letter.upper()) - ord("A") + 1
    return index - 1


def xlsx_rows(path):
    """The first worksheet of an .xlsx file, as lists of cell values."""
    with zipfile.ZipFile(path) as book:
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            for item in ET.fromstring(book.read("xl/sharedStrings.xml")).iter(MAIN + "si"):
                strings.append("".join(t.text or "" for t in item.iter(MAIN + "t")))
        first = next(ET.fromstring(book.read("xl/workbook.xml")).iter(MAIN + "sheet"))
        rid = first.get(DOCUMENT_RELS + "id")
        rels = ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels.iter(PACKAGE_RELS + "Relationship") if r.get("Id") == rid)
        sheet = target.lstrip("/") if target.startswith("/") else "xl/" + target
        found = []
        for row in ET.fromstring(book.read(sheet)).iter(MAIN + "row"):
            cells = {}
            for cell in row.iter(MAIN + "c"):
                kind, v = cell.get("t"), cell.find(MAIN + "v")
                if kind == "s":
                    value = strings[int(v.text)]
                elif kind == "inlineStr":
                    value = "".join(t.text or "" for t in cell.iter(MAIN + "t"))
                elif v is None:
                    continue
                elif kind in ("str", "e"):
                    value = v.text
                else:
                    value = float(v.text)
                reference = cell.get("r")
                cells[column_index(reference) if reference else len(cells)] = value
            if cells:
                found.append([cells.get(i) for i in range(max(cells) + 1)])
        return found


def text_lines(path):
    """A text file's non-empty lines, whatever its line endings and byte-order mark."""
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    return [line for line in text.split("\n") if line.strip()]
