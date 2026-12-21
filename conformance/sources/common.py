# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared by the checks of opengrowth's reference tables against their sources (R62).

Each owner's module (who.py, cdc.py, uk90.py, trisomy21.py,
trisomy21_aap.py, turner.py) lists the files it compares against, pinned by
URL and SHA-256, and returns findings keyed by the row of opengrowth's table
they concern. check.py runs them. Standard library only.
"""

import hashlib
import json
import math
import os
import sys
import time
import urllib.error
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
# Seconds to wait before each further try at a download that failed.
RETRY_WAITS = (15, 60, 180)


@dataclass(frozen=True)
class Source:
    """A file to compare against, pinned by SHA-256."""

    name: str
    sha256: str
    url: str


@dataclass(frozen=True)
class Finding:
    """A difference, keyed by the row of opengrowth's table it concerns, and
    of one of two kinds: "values", and "age", where a row's age is not its
    source's. A values finding names the row's age to 4 places, and an age
    finding names it exactly, so that a known age excuses only that age.

    Differences between the sources themselves have the table "sources"."""

    table: str
    measurement: str
    sex: str
    age: float
    message: str
    kind: str = "values"

    @property
    def row(self):
        return (self.table, self.measurement, self.sex, self.age)


def row_key(age):
    """A row's age as findings and known differences name it: years, to 4 places."""
    return round(age, 4)


def age_finding(table, measurement, sex, age, theirs, places, where, source):
    """An age finding if a row's age is not `theirs`, its source's, either
    exactly or, with `places`, to the decimal places its table gives ages to;
    otherwise None. The checks match rows to their sources at 4 places, as
    rcpchgrowth's lookups match ages, so this is what finds a row whose age is
    given to fewer places than its table's others, which moves every
    interpolation through it."""
    noise = 4 * sys.float_info.epsilon * max(1.0, abs(theirs))
    if abs(age - theirs) <= (0.0 if places is None else 0.5 * 10.0 ** -places) + noise:
        return None
    shown = repr(theirs) if places is None else f"{theirs:.{places}f}, to the table's {places} places"
    return Finding(table, measurement, sex, age, f"{where}: age {age!r} years, where {source} is {shown}", kind="age")


def download(url):
    """The body at `url`. A refused connection, a timeout, or a busy server
    is tried again, with a growing wait, since the Internet Archive refuses
    bursts of requests for a few minutes."""
    # Some hosts refuse Python's default user agent.
    request = urllib.request.Request(url, headers={"User-Agent": "table-check"})
    for wait in (*RETRY_WAITS, None):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if (error.code != 429 and error.code < 500) or wait is None:
                sys.exit(f"{url}: {error}; cannot download this source")
            problem = error
        except OSError as error:
            if wait is None:
                sys.exit(f"{url}: {error}; cannot download this source")
            problem = error
        print(f"{url}: {problem}; trying again in {wait} seconds", file=sys.stderr, flush=True)
        time.sleep(wait)


def fetch(owner, sources, cache=CACHE):
    """The directory in `cache` holding an owner's sources, downloading any missing."""
    directory = cache / owner
    directory.mkdir(parents=True, exist_ok=True)
    for source in sources:
        path = directory / source.name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == source.sha256:
            continue
        body = download(source.url)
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


def compare(ours, theirs, places=None):
    """How a value of ours compares with a source's: "equal"; "rounded", if
    ours is the source's given to `places` decimal places, by default as many
    as ours has; or "different". A whole number must be equal: it can be a
    value given to no places, but is far more often an exact one, such as an
    L of 1, and a tolerance of 0.5 would hide almost any error in it."""
    ours, theirs = float(ours), float(theirs)
    noise = 4 * sys.float_info.epsilon * max(abs(ours), abs(theirs))
    if abs(ours - theirs) <= noise:
        return "equal"
    places = decimals(ours) if places is None else places
    if places and abs(ours - theirs) <= 0.5 * 10.0 ** -places + noise:
        return "rounded"
    return "different"


def within_rounding(ours, theirs):
    """True if `ours` is `theirs` given to as many decimal places as `ours` has."""
    return compare(ours, theirs) != "different"


def sds(lms, x):
    """The SDS of measurement `x`, by the LMS method."""
    L, M, S = lms
    return math.log(x / M) / S if L == 0 else ((x / M) ** L - 1) / (L * S)


def measurement_at(lms, z):
    """The measurement at SDS `z`, by the LMS method, or None where there is none."""
    L, M, S = lms
    if L == 0:
        return M * math.exp(S * z)
    base = 1 + L * S * z
    return M * base ** (1 / L) if base > 0 else None


def sds_effect(ours, theirs):
    """The largest change in an SDS, at whole SDs from -4 to 4, that using
    LMS values `ours` in place of `theirs` makes."""
    points = [(x, z) for z in range(-4, 5) if (x := measurement_at(theirs, z)) is not None]
    return max(abs(sds(ours, x) - z) for x, z in points)


class Rounding:
    """The values of a table that a source gives to more places: how many in
    each column, and the largest change in an SDS that using them makes.

    A module lists the counts it expects in ROUNDED, by (table, measurement,
    sex, column), so that a value newly given to fewer places, or one given
    to more, fails the check."""

    def __init__(self):
        self.counts = {}
        self.effect = 0.0

    def add(self, table, measurement, sex, columns, ours, theirs):
        """Records a row whose `columns` are rounded, from its (L, M, S) and the source's."""
        for column in columns:
            key = (table, measurement, sex, column)
            self.counts[key] = self.counts.get(key, 0) + 1
        self.effect = max(self.effect, sds_effect(tuple(float(v) for v in ours), theirs))

    def findings(self, expected, source):
        out = []
        for key in sorted(set(self.counts) | set(expected)):
            table, measurement, sex, column = key
            found, listed = self.counts.get(key, 0), expected.get(key, 0)
            if found != listed:
                values = "value" if found == 1 else "values"
                out.append(Finding(table, measurement, sex, None, f"{table} {measurement} {sex}s: {found} {column} {values} given to fewer places than {source}, where ROUNDED lists {listed}"))
        return out

    def line(self, source):
        total = sum(self.counts.values())
        if not total:
            return None
        return f"{total} values given to fewer places than {source}, as ROUNDED lists; the largest change they make to an SDS from -4 to 4 is {self.effect:.2g}"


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
