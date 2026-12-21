# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""opengrowth's UK Down syndrome table against RCPCH's workbook of it (R62). Run by check.py.

trisomy_21.json gives the UK and Republic of Ireland reference for children
with Down syndrome, from birth to 20 years: Styles ME, Cole TJ, Dennis J,
Preece MA. New cross sectional stature, weight, and head circumference
references for Down's syndrome in the UK and Republic of Ireland. Arch Dis
Child 2002;87:104-108, with BMI added in 2013. The paper draws its centiles
but gives no LMS values, and no other copy of them has been found: neither
Tim Cole's sitar package nor childsds has the reference, and in December
2026 GitHub's code search found its values only in rcpchgrowth.

So the check shows only that the table was copied faithfully from RCPCH's
workbook in its growth-references repository, LMS_Downs.xlsx: every row must
equal the workbook's row for the same measurement, sex, and age, and every
row of the workbook must be there, once. Some BMI values are given to 6
significant figures where the workbook gives 7; ROUNDED lists how many in
each column, and the check reports the largest change they make to an SDS.
"""

import copy

from common import COLUMNS, MEASUREMENTS, SEXES, Finding, Rounding, Source, age_finding, compare, row_key, rows, xlsx_rows

OWNER = "trisomy-21"
TITLE = "UK Down syndrome table against RCPCH's workbook of it"
SELF_TEST = "a changed height median is found, and nothing else; so is a height median given to fewer places"
GROWTH_REFERENCES = "https://raw.githubusercontent.com/rcpch/growth-references/2653ea89924fd07784f87e04beaf5a34db8e86bf/"
SOURCES = [
    Source("LMS_Downs.xlsx", "553a3665d6b4cfecb2ded0891606849b31ae52e000a43c4565201db5d189d036", GROWTH_REFERENCES + "trisomy21/UKReference/LMS_Downs.xlsx"),
]
TABLE = "trisomy_21.json"
TABLE_NAMES = [TABLE]
WORKBOOK = "RCPCH's workbook"
# Each measurement's block of columns in the workbook, and its heading: the
# boys' L, M, and S, then the girls'.
BLOCKS = {
    "height": (1, "Height (cm)"),
    "weight": (7, "Weight (kg)"),
    "ofc": (13, "Head circumference (cm)"),
    "bmi": (19, "Body mass index(kg/m2)"),
}
WIDTH = 25

# Values given to fewer places than the workbook, by (table, measurement, sex, column).
ROUNDED = {
    (TABLE, "bmi", "male", "L"): 10,
    (TABLE, "bmi", "male", "M"): 206,
    (TABLE, "bmi", "male", "S"): 33,
    (TABLE, "bmi", "female", "L"): 28,
}
# Rows that differ from their sources, by (table, measurement, sex, age in years).
KNOWN = {}


def workbook(directory):
    """{(measurement, sex, years): (L, M, S)} from RCPCH's workbook."""
    found = [row + [None] * (WIDTH - len(row)) for row in xlsx_rows(directory / "LMS_Downs.xlsx")]
    headings, sexes, header = found[1:4]
    if header != ["Age", *COLUMNS * 8]:
        raise ValueError(f"LMS_Downs.xlsx: unexpected header {header}")
    for measurement, (first, heading) in BLOCKS.items():
        if (headings[first], sexes[first], sexes[first + 3]) != (heading, "Boys", "Girls"):
            raise ValueError(f"LMS_Downs.xlsx: unexpected headings for {measurement}: {headings[first]}, {sexes[first]}, {sexes[first + 3]}")
    out = {}
    for row in found[4:]:
        if not isinstance(row[0], float):
            raise ValueError(f"LMS_Downs.xlsx: unexpected row {row}")
        for measurement, (first, _) in BLOCKS.items():
            for sex, start in (("male", first), ("female", first + 3)):
                values = row[start:start + 3]
                if values == [None] * 3:
                    continue
                key = (measurement, sex, row_key(row[0]))
                if not all(isinstance(v, float) for v in values) or key in out:
                    raise ValueError(f"LMS_Downs.xlsx: unexpected values for {key}: {values}")
                out[key] = tuple(values)
    return out


def check(tables, directory):
    book = workbook(directory)
    doc = tables[TABLE]
    findings, rounding, compared = [], Rounding(), 0
    for measurement in MEASUREMENTS:
        for sex in SEXES:
            seen = {}
            for row in rows(doc, measurement, sex):
                age = row_key(row["decimal_age"])
                where = f"{TABLE} {measurement} {sex}s at {row['decimal_age']} years"
                seen[age] = seen.get(age, 0) + 1
                theirs = book.get((measurement, sex, age))
                if theirs is None:
                    findings.append(Finding(TABLE, measurement, sex, age, f"{where}: {WORKBOOK} has no such row"))
                    continue
                # The workbook gives its ages to 2 places, so its age is the row's key.
                moved = age_finding(TABLE, measurement, sex, row["decimal_age"], age, None, where, f"{WORKBOOK}'s age")
                if moved:
                    findings.append(moved)
                compared += 1
                outcomes = [compare(row[c], v) for c, v in zip(COLUMNS, theirs)]
                if "different" in outcomes:
                    findings.append(Finding(TABLE, measurement, sex, age, f"{where}: {tuple(row[c] for c in COLUMNS)}, where {WORKBOOK} gives {theirs}"))
                elif "rounded" in outcomes:
                    rounded = [c for c, outcome in zip(COLUMNS, outcomes) if outcome == "rounded"]
                    rounding.add(TABLE, measurement, sex, rounded, tuple(row[c] for c in COLUMNS), theirs)
            expected = {a for (m, s, a) in book if (m, s) == (measurement, sex)}
            for age in sorted(expected - set(seen)):
                findings.append(Finding(TABLE, measurement, sex, None, f"{TABLE} {measurement} {sex}s: no row at {age} years, which {WORKBOOK} has"))
            for age in sorted(a for a, n in seen.items() if n > 1):
                findings.append(Finding(TABLE, measurement, sex, None, f"{TABLE} {measurement} {sex}s: {seen[age]} rows at {age} years"))
    findings += rounding.findings(ROUNDED, WORKBOOK)
    lines = [f"{TABLE}: {compared} rows against {WORKBOOK}, the only copy found"]
    if line := rounding.line(WORKBOOK):
        lines.append(line)
    return findings, lines


def self_test(tables, directory):
    """Changing one median must give exactly that row's finding, and giving
    one to fewer places exactly one finding about ROUNDED's count."""
    for change, expected in ((lambda m: round(m + 0.1, 4), 10.0), (lambda m: round(m, 2), None)):
        mutated = copy.deepcopy(tables)
        row = next(r for r in mutated[TABLE]["height"]["male"] if r["decimal_age"] == 10)
        before, row["M"] = row["M"], change(row["M"])
        if row["M"] == before:
            return f"the self-test's change to the boys' height median at 10 years, {before}, changes nothing"
        found = [f.row for f in check(mutated, directory)[0]]
        if found != [(TABLE, "height", "male", expected)]:
            return f"changing the boys' height median at 10 years from {before} to {row['M']} should give exactly one finding, but gave them for {found}"
    return None
