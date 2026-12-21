# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""opengrowth's AAP Down syndrome tables against the paper's supplement (R62). Run by check.py.

trisomy_21_aap_infants.json and trisomy_21_aap_children.json give the US
references for children with Down syndrome from Zemel BS, Pipan M, Stallings
VA, et al. Growth charts for children with Down syndrome in the United
States. Pediatrics 2015;136(5):e1204-e1211. The paper's online supplement
gives their L, M, and S, to 3 places, in Supplemental Tables 4 to 19:
weight, length, head circumference, and weight for length from birth to 36
months, and weight, height, head circumference, and BMI from 2 to 20 years.
The copy read here is the one in CDC's Stacks library, read by pdftext.py.

Every row must equal the supplement's row for the same measurement, sex, and
age or length, and every row of the supplement must be there, once, except
for boys' head circumference from 2 to 20 years. An erratum, Pediatrics
2022;150(5):e2022059568, replaced that table, Supplemental Table 18, and
opengrowth's 37 rows there differ from the 2015 table. The erratum's PDF
cannot be downloaded automatically, so those rows are checked against the
copy of its values in the pedi-growth project, whose author transcribed them
from the erratum, independently of RCPCH, to 6 places. Every row must agree
with that copy to 3 places, and every row of the copy must be there, once.

The supplement also gives each row's centiles, to 1 place, and these must
agree with its own L, M, and S, to within the rounding of both, which checks
the reading of every row. They do in every row if the columns headed 10th
and 90th are taken at SDS -4/3 and 4/3, which are the 9th and 91st centiles,
and those headed 2nd, 25th, 75th, and 98th at SDS -2, -2/3, 2/3, and 2, as in
Cole's nine-centile format. opengrowth calculates centiles from L, M, and S,
so the headings do not affect it.
"""

import copy
import functools
import json
import re
from statistics import NormalDist

import pdftext
from common import COLUMNS, Finding, Source, age_finding, compare, measurement_at, row_key, rows

OWNER = "trisomy-21-aap"
TITLE = "AAP Down syndrome tables against the paper's supplement"
SELF_TEST = "a changed BMI median is found, and nothing else; so is a changed head circumference median from the erratum, and a changed centile in the supplement"
SUPPLEMENT, ERRATUM_COPY = "zemel-2015-supplement.pdf", "ds-hcfa-boys-0-18.json"
SOURCES = [
    Source(SUPPLEMENT, "e92fa51014cdb6646ccb97e4f2fe47a94dc4ab875db339a79439a85b42aff6cc", "https://web.archive.org/web/20251208010937id_/https://stacks.cdc.gov/view/cdc/45951/cdc_45951_DS2.pdf"),
    Source(ERRATUM_COPY, "0dbc06e7369164fd6586b28afc80f13291a1c70d07d2257834c9ee5888d0d807", "https://raw.githubusercontent.com/iurileao-hub/pedi-growth/39567d8ba9c6619d10ee94132e4da9f93ccf8ac5/src/data/ds-hcfa-boys-0-18.json"),
]
INFANTS, CHILDREN = "trisomy_21_aap_infants.json", "trisomy_21_aap_children.json"
TABLE_NAMES = [INFANTS, CHILDREN]
# The supplement draws its minus signs as code "2" in this symbol font.
SYMBOLS = {"AdvPS586B": {"2": "-"}}
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")
HEADINGS = {"Age (mo)": INFANTS, "Length (cm)": INFANTS, "Age (y)": CHILDREN}
CENTILES = ["2nd", "5th", "10th", "25th", "50th", "75th", "90th", "95th", "98th"]
FIFTH = NormalDist().inv_cdf(0.05)
# The SDS at which the supplement gives each centile.
SDS = dict(zip(CENTILES, (-2, FIFTH, -4 / 3, -2 / 3, 0, 2 / 3, 4 / 3, -FIFTH, 2)))
# Boys' head circumference from 2 to 20 years, which the 2022 erratum
# replaced, and the places to which opengrowth gives it.
ERRATUM, ERRATUM_PLACES = (CHILDREN, "ofc", "male"), 3

# Rows that differ from their sources, by (table, measurement, sex, age in
# years, or length in cm for weight for length).
KNOWN = {}


def identify(title, heading):
    """(table, measurement, sex) for a supplemental table, from its title and
    the heading of its first column."""
    sex = {"Girls": "female", "Boys": "male"}.get(next((w for w in ("Girls", "Boys") if f"for {w} " in title), None))
    measurement = next((m for prefix, m in (("Weight (Kilograms) for Length", "weight_height"), ("Weight", "weight"), ("Length", "height"), ("Height", "height"), ("Head Circumference", "ofc"), ("BMI", "bmi")) if title.startswith(prefix)), None)
    table = HEADINGS.get(heading)
    span = INFANTS if title.endswith("36 Months") else CHILDREN if title.endswith("20 Years") else None
    if None in (sex, measurement, table) or table != span or (measurement == "weight_height") != (heading == "Length (cm)"):
        raise ValueError(f"{SUPPLEMENT}: cannot tell which table this is: {title!r}, first column {heading!r}")
    return table, measurement, sex


@functools.cache
def read_supplement(path):
    """{(table, measurement, sex): (number, {key: cells})} from Supplemental
    Tables 4 to 19, one to a page, where cells are a row's L, M, S, and
    centiles, as text, and key is its age in months or years, or its length
    in cm."""
    out = {}
    for page in pdftext.pages(path, symbols=SYMBOLS):
        starts = [n for n, cells in enumerate(page) if cells[0].startswith("SUPPLEMENTAL TABLE")]
        if not starts or int(page[starts[0]][0].split()[-1]) < 4:
            continue
        start = starts[0]
        number = int(page[start][0].split()[-1])
        header = next((n for n, cells in enumerate(page) if n > start and cells[1:] == ["L", "M", "S", "Percentile"]), None)
        if len(starts) != 1 or header is None or page[header + 1] != CENTILES:
            raise ValueError(f"{SUPPLEMENT}: Supplemental Table {number} is not laid out as expected")
        title = " ".join(page[start][1:] + [cell for cells in page[start + 1:header] for cell in cells])
        heading = page[header][0]
        key = identify(title, heading)
        table = {}
        for cells in page[header + 2:]:
            if not all(NUMBER.match(cell) for cell in cells):
                continue
            if len(cells) != 4 + len(CENTILES):
                raise ValueError(f"{SUPPLEMENT}: Supplemental Table {number} has a row of {len(cells)} numbers: {cells}")
            at = int(cells[0]) if heading == "Age (mo)" else float(cells[0]) if heading == "Length (cm)" else row_key(float(cells[0]))
            if at in table:
                raise ValueError(f"{SUPPLEMENT}: Supplemental Table {number} has two rows at {cells[0]}")
            table[at] = cells[1:]
        if key in out:
            raise ValueError(f"{SUPPLEMENT}: Supplemental Tables {out[key][0]} and {number} are both {key}")
        out[key] = (number, table)
    return out


def read_erratum_copy(directory):
    """{years: (L, M, S)}: pedi-growth's copy of the 2022 erratum's table,
    which it keys by days of age, rounded."""
    out = {}
    for row in json.loads((directory / ERRATUM_COPY).read_text()):
        if row["age"] < 730:
            continue
        years = round(row["age"] / 365.25 * 2) / 2
        if abs(row["age"] - years * 365.25) > 1 or row_key(years) in out:
            raise ValueError(f"{ERRATUM_COPY}: unexpected row at {row['age']} days")
        out[row_key(years)] = tuple(row[c] for c in COLUMNS)
    return out


def half_unit(text):
    """Half a unit in the last place of a number given as text."""
    return 0.5 * 10.0 ** -(len(text.split(".")[1]) if "." in text else 0)


def centile_range(cells, z):
    """The lowest and highest measurement at SDS `z` from L, M, and S given
    as text, anywhere within their rounding."""
    ranges = [(float(t) - half_unit(t), float(t) + half_unit(t)) for t in cells]
    corners = [measurement_at((L, M, S), z) for L in ranges[0] for M in ranges[1] for S in ranges[2]]
    corners = [x for x in corners if x is not None]
    return min(corners), max(corners)


def locate(table, measurement, row):
    """A row's key in the supplement, its key in findings, and how messages name it."""
    if measurement == "weight_height":
        return float(row["height"]), float(row["height"]), f"{row['height']} cm"
    years = row_key(row["decimal_age"])
    if table == INFANTS:
        months = row["decimal_age"] * 12
        whole = round(months)
        return (whole if abs(months - whole) < 1e-3 else months), years, f"{months:g} months"
    return years, years, f"{row['decimal_age']} years"


def check(tables, directory, supplement=None):
    published = supplement or read_supplement(directory / SUPPLEMENT)
    erratum = read_erratum_copy(directory)
    findings = []
    counts = {"supplement": 0, "erratum": 0, "superseded": 0, "centiles": 0, "disagreeing": 0}

    for (name, measurement, sex), (number, table) in sorted(published.items()):
        for at, cells in table.items():
            for label, text in zip(CENTILES, cells[3:]):
                counts["centiles"] += 1
                low, high = centile_range(cells[:3], SDS[label])
                if not low - half_unit(text) <= float(text) <= high + half_unit(text):
                    counts["disagreeing"] += 1
                    findings.append(Finding("sources", measurement, sex, None, f"Supplemental Table {number} at {at}: its {label} centile, {text}, is not the one its L, M, and S give, {low:.2f} to {high:.2f}"))

    for name in TABLE_NAMES:
        for measurement, by_sex in tables[name].items():
            for sex in by_sex:
                if rows(tables[name], measurement, sex) and (name, measurement, sex) not in published:
                    findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: the supplement has no such table"))

    for (name, measurement, sex), (number, table) in sorted(published.items()):
        replaced = (name, measurement, sex) == ERRATUM
        seen = {}
        for row in rows(tables[name], measurement, sex):
            at, key, label = locate(name, measurement, row)
            where = f"{name} {measurement} {sex}s at {label}"

            def finding(message):
                findings.append(Finding(name, measurement, sex, key, f"{where}: {message}"))

            seen[at] = seen.get(at, 0) + 1
            if measurement != "weight_height":
                # The infants' table gives ages in years to 9 places, and the
                # supplement gives the children's to 1.
                months = round(row["decimal_age"] * 12)
                exact, places, source = (months / 12, 9, f"{months} months") if name == INFANTS else (float(at), None, "the supplement's age")
                moved = age_finding(name, measurement, sex, row["decimal_age"], exact, places, where, source)
                if moved:
                    findings.append(moved)
            if replaced:
                theirs = erratum.get(at)
                if theirs is None:
                    finding("pedi-growth's copy of the 2022 erratum has no such row")
                    continue
                counts["erratum"] += 1
                if any(compare(row[c], v, ERRATUM_PLACES) == "different" for c, v in zip(COLUMNS, theirs)):
                    finding(f"{tuple(row[c] for c in COLUMNS)}, where pedi-growth's copy of the 2022 erratum gives {theirs}")
                superseded = table.get(at)
                if superseded and any(compare(t, v, ERRATUM_PLACES) == "different" for t, v in zip(superseded[:3], theirs)):
                    counts["superseded"] += 1
                continue
            theirs = table.get(at)
            if theirs is None:
                finding(f"Supplemental Table {number} has no such row")
                continue
            counts["supplement"] += 1
            for column, text in zip(COLUMNS, theirs[:3]):
                if compare(row[column], text) != "equal":
                    finding(f"{column} {row[column]}, where Supplemental Table {number} gives {text}")
        expected = erratum if replaced else table
        source = "pedi-growth's copy of the 2022 erratum" if replaced else f"Supplemental Table {number}"
        for at in sorted(set(expected) - set(seen)):
            findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: no row at {at}, which {source} has"))
        for at in sorted(a for a, n in seen.items() if n > 1):
            findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: {seen[at]} rows at {at}"))

    agreement = "all agree" if not counts["disagreeing"] else f"{counts['disagreeing']} disagree"
    lines = [
        f"the supplement's {counts['centiles']} centiles against its own L, M, and S, taking those headed 10th and 90th as the 9th and 91st: {agreement}",
        f"{counts['supplement']} rows against Supplemental Tables 4 to 19 of the 2015 paper",
        f"{counts['erratum']} rows of boys' head circumference from 2 to 20 years against pedi-growth's copy of the 2022 erratum, to 3 places; the 2015 table differs from the erratum in {counts['superseded']} of them",
    ]
    return findings, lines


def self_test(tables, directory):
    """Changing a median checked against the supplement, or one checked
    against the erratum, must give exactly that row's finding; changing a
    centile in the supplement must give exactly one finding about it."""
    for name, measurement, sex in ((CHILDREN, "bmi", "female"), ERRATUM):
        mutated = copy.deepcopy(tables)
        row = next(r for r in mutated[name][measurement][sex] if r["decimal_age"] == 10)
        row["M"] = round(row["M"] + 0.01, 3)
        found = [f.row for f in check(mutated, directory)[0]]
        if found != [(name, measurement, sex, 10.0)]:
            return f"changing {name}'s {measurement} median for {sex}s at 10 years should give exactly one finding, for that row, but gave them for {found}"
    supplement = copy.deepcopy(read_supplement(directory / SUPPLEMENT))
    number, table = supplement[(INFANTS, "weight", "female")]
    cells = table[2]
    at = 3 + CENTILES.index("10th")
    cells[at] = f"{float(cells[at]) + 0.1:.1f}"
    found = [f.row for f in check(tables, directory, supplement=supplement)[0]]
    if found != [("sources", "weight", "female", None)]:
        return f"changing the 10th centile at 2 months in Supplemental Table {number} should give exactly one finding, but gave them for {found}"
    return None
