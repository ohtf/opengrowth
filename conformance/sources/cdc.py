# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""opengrowth's CDC tables against CDC's own files (R62). Run by check.py.

- cdc2-20.json: CDC's 2000 LMS files for 2 to 20 years (statage, wtage,
  bmiagerev), and its 2022 extended BMI file for each BMI row's sigma.
- cdc_infants.json: CDC's infant files (lenageinf, wtageinf, hcageinf), to
  36 months. A row at an age the infant file lacks is compared with the 2 to
  20 years file for the same measurement.

cdc.gov refuses automated downloads, so CDC's files come from the Internet
Archive's copies, each pinned by snapshot and SHA-256. Every row's L, M, and
S, and sigma, must equal CDC's, and every CDC row within a table's range
must be there, once. As a second copy, every row must also agree, to the
places opengrowth gives, with the CDC 2000 table in Tim Cole's sitar
package, transcribed separately from CDC's spreadsheets.
"""

import copy
import csv

from common import COLUMNS, SEXES, Finding, Source, age_finding, row_key, rows, text_lines, within_rounding
from rdata import read_rda

OWNER = "cdc"
TITLE = "CDC tables against CDC's own files"
SELF_TEST = "a changed BMI median is found, against CDC and sitar, and nothing else"
ARCHIVE = "https://web.archive.org/web/{}id_/https://www.cdc.gov/growthcharts/data/"
SITAR = "https://raw.githubusercontent.com/statist7/sitar/c6d70481a4a9b09b8dc32f4d1c28c1a3622aee1e/data/"

SOURCES = [
    Source("statage.csv", "45130d2a9d7c50c54a47e7ba626b66c61d4554bc2d901198cedd9419a53f7251", ARCHIVE.format("20251122002940") + "zscore/statage.csv"),
    Source("wtage.csv", "3406c9d125bcb69c062a9e84eb8c0209bfe9346542bdc1d308643750dcc241b7", ARCHIVE.format("20251122002941") + "zscore/wtage.csv"),
    Source("bmiagerev.csv", "cbeea0e8d500ee15c652f3fdc45bcd02cb9c15d4d1e86f4d8048bbfea8d166e5", ARCHIVE.format("20251122002943") + "zscore/bmiagerev.csv"),
    Source("lenageinf.csv", "a334b86bc0ecde80d12cdc172dde17b4390ca53ac372b26dd0d72d8502ac2687", ARCHIVE.format("20251122002940") + "zscore/lenageinf.csv"),
    Source("wtageinf.csv", "73221dd4de82eb9a70c1e6dd45c9b9e285fa1a3d7fff4971c3b85c1be6e5feed", ARCHIVE.format("20251122002940") + "zscore/wtageinf.csv"),
    Source("hcageinf.csv", "bf7e2d7af8fdb336f0b159e480414842136da960ea6a730b7e73d1060b4549e9", ARCHIVE.format("20251122002942") + "zscore/hcageinf.csv"),
    Source("bmi-age-2022.csv", "7f416a213157a5209bb6cbfd1b19292510248f3f31fe43c9ff63f6d8e39f7890", ARCHIVE.format("20221215155738") + "extended-bmi/bmi-age-2022.csv"),
    Source("cdc2000.rda", "6e005763a145f0d15abdcc828641199e88fa1c019341f26d94742e7654f3a33c", SITAR + "cdc2000.rda"),
]

# (opengrowth's table, measurement): CDC's file, and the file to try for an
# age the first lacks.
TABLES = {
    ("cdc_infants.json", "height"): ("lenageinf.csv", "statage.csv"),
    ("cdc_infants.json", "weight"): ("wtageinf.csv", "wtage.csv"),
    ("cdc_infants.json", "ofc"): ("hcageinf.csv", None),
    ("cdc2-20.json", "height"): ("statage.csv", None),
    ("cdc2-20.json", "weight"): ("wtage.csv", None),
    ("cdc2-20.json", "bmi"): ("bmiagerev.csv", None),
}
TABLE_NAMES = sorted({name for name, _ in TABLES})
SITAR_COLUMNS = {"height": "ht", "weight": "wt", "bmi": "bmi", "ofc": "head"}

UNSOURCED_LENGTH = (
    "not one of CDC's rows: CDC's infant length file goes from 23.5 to 24.5 "
    "months, and its 2 to 20 years file's 24-month row is standing height; "
    "the source of this row is unknown, and no calculation reads the CDC "
    "infant table's length rows, since the CDC reference takes length and "
    "height from WHO before 2 years and from the 2 to 20 years table after"
)
# Rows that differ from CDC's, by (table, measurement, sex, age in years).
KNOWN = {
    ("cdc_infants.json", "height", "male", 2.0): UNSOURCED_LENGTH,
    ("cdc_infants.json", "height", "female", 2.0): UNSOURCED_LENGTH,
}


def cdc_file(path):
    """{(sex, months): {column: value}} from one of CDC's files, which can
    repeat their header and start with a byte-order mark."""
    lines = text_lines(path)
    header = [h.strip().lower() for h in next(csv.reader(lines[:1]))]
    out = {}
    for fields in csv.reader(lines[1:]):
        if fields[0].strip().lower() == "sex":
            continue
        values = dict(zip(header, fields))
        key = ("male" if int(float(values["sex"])) == 1 else "female", float(values["agemos"]))
        if key in out:
            raise ValueError(f"{path.name}: two rows for {key}")
        out[key] = {k: float(v) for k, v in values.items() if v.strip() and k != "sex"}
    return out


def sitar_rows(directory):
    """{(sex, measurement, years to 6 places): (L, M, S)} from sitar's cdc2000."""
    frame = read_rda(directory / "cdc2000.rda")["cdc2000"]
    out = {}
    for i, years in enumerate(frame["years"]):
        sex = "male" if str(frame["sex"][i]) in ("1", "1.0") else "female"
        for measurement, column in SITAR_COLUMNS.items():
            lms = tuple(frame[f"{k}.{column}"][i] for k in COLUMNS)
            if None not in lms:
                out[(sex, measurement, round(years, 6))] = lms
    return out


def check(tables, directory):
    files = {source.name: cdc_file(directory / source.name) for source in SOURCES if source.name.endswith(".csv")}
    sitar = sitar_rows(directory)
    findings, lines = [], []
    compared = {name: 0 for name in TABLE_NAMES}
    seconded = {name: 0 for name in TABLE_NAMES}
    for (name, measurement), (primary, fallback) in TABLES.items():
        for sex in SEXES:
            seen = {}
            for row in rows(tables[name], measurement, sex):
                months = round(row["decimal_age"] * 12, 4)
                where = f"{name} {measurement} {sex}s, {months:g} months"

                def finding(message):
                    findings.append(Finding(name, measurement, sex, row_key(row["decimal_age"]), message))

                # The tables give ages in years to 8 places, or 9 below 10 years.
                moved = age_finding(name, measurement, sex, row["decimal_age"], months / 12, 8, where, f"{months:g} months")
                if moved:
                    findings.append(moved)
                source, theirs = primary, files[primary].get((sex, months))
                if theirs is None and fallback:
                    source, theirs = fallback, files[fallback].get((sex, months))
                if theirs is None:
                    finding(f"{where}: CDC's {primary} has no such row")
                else:
                    compared[name] += 1
                    seen[months] = seen.get(months, 0) + 1
                    for column in COLUMNS:
                        if float(row[column]) != theirs[column.lower()]:
                            finding(f"{where}: {column} {row[column]}, where CDC's {source} gives {theirs[column.lower()]}")
                    if "sigma" in row:
                        extended = files["bmi-age-2022.csv"].get((sex, months), {}).get("sigma")
                        if extended is None or float(row["sigma"]) != extended:
                            finding(f"{where}: sigma {row['sigma']}, where CDC's bmi-age-2022.csv gives {extended}")
                # sitar's table stops at 239.5 months; rows beyond have no second copy.
                second = sitar.get((sex, measurement, round(months / 12, 6)))
                if second is not None:
                    seconded[name] += 1
                    if not all(within_rounding(row[c], v) for c, v in zip(COLUMNS, second)):
                        finding(f"{where}: {tuple(row[c] for c in COLUMNS)}, where sitar's cdc2000 gives {second}")
            expected = {m for (s, m) in files[primary] if s == sex and seen and min(seen) <= m <= max(seen)}
            for months in sorted(expected - set(seen)):
                findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: no row for {months:g} months, which CDC's {primary} has"))
            for months in sorted(m for m, c in seen.items() if c > 1):
                findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: {seen[months]} rows for {months:g} months"))
    for name in TABLE_NAMES:
        lines.append(f"{name}: {compared[name]} rows against CDC's own files, {seconded[name]} of them also against Tim Cole's sitar")
    return findings, lines


def self_test(tables, directory):
    """Changing one BMI median must give exactly that row's two findings."""
    mutated = copy.deepcopy(tables)
    girls = mutated["cdc2-20.json"]["bmi"]["female"]
    row = next(r for r in girls if round(r["decimal_age"] * 12, 6) == 120.5)
    row["M"] = round(row["M"] + 0.1, 8)
    findings, _ = check(mutated, directory)
    rows_found = {f.row for f in findings if f.row not in KNOWN}
    if rows_found != {("cdc2-20.json", "bmi", "female", row_key(row["decimal_age"]))} or len([f for f in findings if f.row not in KNOWN]) != 2:
        return "changing the girls' BMI median at 120.5 months should give exactly two findings for that row, but gave\n  " + "\n  ".join(f.message for f in findings if f.row not in KNOWN)
    return None
