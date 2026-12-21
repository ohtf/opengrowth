# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""opengrowth's UK90 tables against Tim Cole's own copy (R62). Run by check.py.

UK90 belongs to UK Research and Innovation, and Tim Cole fitted its LMS
values. The copy checked here is the UK-WHO table in his sitar R package
(ukwhopt), whose British 1990 rows are the UK90 values that UK-WHO uses:
26 to 42 weeks' gestation, and 4 to 20 years. Every row of opengrowth's
UK90 tables must agree with it, to the places opengrowth gives, and every
one of its rows in a table's range must be there, once.

ukwhopt starts at 26 weeks, but opengrowth's preterm table starts at 23
weeks for weight and head circumference, and 25 for length. Those rows are
checked only against RCPCH's own UK-WHO file in its growth-references
repository, which every preterm row must equal. That file is not
independent of rcpchgrowth, so the check shows only that those rows were
copied faithfully.
"""

import copy
import csv

from common import COLUMNS, MEASUREMENTS, SEXES, Finding, Source, age_finding, row_key, rows, text_lines, within_rounding
from rdata import read_rda

OWNER = "uk90"
TITLE = "UK90 tables against Tim Cole's own copy"
SELF_TEST = "a changed height median is found, and nothing else"
SITAR = "https://raw.githubusercontent.com/statist7/sitar/c6d70481a4a9b09b8dc32f4d1c28c1a3622aee1e/data/"
GROWTH_REFERENCES = "https://raw.githubusercontent.com/rcpch/growth-references/2653ea89924fd07784f87e04beaf5a34db8e86bf/"

SOURCES = [
    Source("ukwhopt.rda", "a289b679aaefdef86a71c0c96e9a1ac14e12220a4818ac77e0a48b25b0024060", SITAR + "ukwhopt.rda"),
    Source("UK_WHO_0_20_preterm.csv", "8ee491db4bf46cc19847e57736ac2f2a41c4ef06dadf67b0199fe392d1679dd2", GROWTH_REFERENCES + "uk-who/UK_WHO_0_20_preterm.csv"),
]
PRETERM, CHILD = "uk90_preterm.json", "uk90_child.json"
TABLE_NAMES = [PRETERM, CHILD]
SITAR_COLUMNS = {"height": "ht", "weight": "wt", "bmi": "bmi", "ofc": "head"}
RCPCH_COLUMNS = {"height": "Height", "weight": "Weight", "bmi": "BMI", "ofc": "OFC"}

# Rows that differ from their sources, by (table, measurement, sex, age in years).
KNOWN = {}


def tim_cole(directory):
    """{(sex, measurement, years to 4 places): (years, (L, M, S))}: the British 1990 rows of sitar's ukwhopt."""
    frame = read_rda(directory / "ukwhopt.rda")["ukwhopt"]
    out = {}
    for i, years in enumerate(frame["years"]):
        if frame["origin"][i] != "British1990":
            continue
        sex = "male" if str(frame["sex"][i]) in ("1", "1.0") else "female"
        for measurement, column in SITAR_COLUMNS.items():
            lms = tuple(frame[f"{k}.{column}"][i] for k in COLUMNS)
            if None in lms:
                continue
            key = (sex, measurement, row_key(years))
            if key in out:
                raise ValueError(f"ukwhopt: two British 1990 rows for {key}")
            out[key] = (years, lms)
    return out


def rcpch_archive(directory):
    """{(sex, measurement, years to 4 places): (years, (L, M, S))}: the British 1990 rows of RCPCH's UK-WHO file,
    which gives its ages to 9 places."""
    lines = text_lines(directory / "UK_WHO_0_20_preterm.csv")
    header = next(csv.reader(lines[:1]))
    at = {name: i for i, name in enumerate(header) if name}
    out = {}
    for fields in csv.reader(lines[1:]):
        if len(fields) <= at["Chart"] or fields[at["Chart"]] != "British1990" or not fields[at["Years"]]:
            continue
        for measurement, prefix in RCPCH_COLUMNS.items():
            for sex, label in (("male", "Male"), ("female", "Female")):
                values = [fields[at[f"{prefix}{label}{k}"]] for k in COLUMNS]
                if all(v.strip() for v in values):
                    years = float(fields[at["Years"]])
                    out[(sex, measurement, row_key(years))] = (years, tuple(float(v) for v in values))
    return out


def check(tables, directory):
    cole, archive = tim_cole(directory), rcpch_archive(directory)
    findings, counts = [], {"cole": 0, "archive only": 0, "archive": 0}
    for name in TABLE_NAMES:
        for measurement in MEASUREMENTS:
            for sex in SEXES:
                ours = rows(tables[name], measurement, sex)
                seen = set()
                for row in ours:
                    key = (sex, measurement, row_key(row["decimal_age"]))
                    where = f"{name} {measurement} {sex}s at {row['decimal_age']} years"

                    def finding(message):
                        findings.append(Finding(name, measurement, sex, key[2], message))

                    if key[2] in seen:
                        finding(f"{where}: two rows at this age")
                    seen.add(key[2])
                    years, theirs = cole.get(key, (None, None))
                    copied_years, copied = archive.get(key, (None, None)) if name == PRETERM else (None, None)
                    if years is not None:
                        moved = age_finding(name, measurement, sex, row["decimal_age"], years, None, where, "ukwhopt's age")
                    elif copied_years is not None:
                        moved = age_finding(name, measurement, sex, row["decimal_age"], copied_years, 9, where, "RCPCH's UK-WHO file's age")
                    else:
                        moved = None
                    if moved:
                        findings.append(moved)
                    if theirs is not None:
                        counts["cole"] += 1
                        if not all(within_rounding(row[c], v) for c, v in zip(COLUMNS, theirs)):
                            finding(f"{where}: {tuple(row[c] for c in COLUMNS)}, where Tim Cole's ukwhopt gives {theirs}")
                    if name == PRETERM:
                        if copied is None:
                            finding(f"{where}: RCPCH's UK-WHO file has no such row")
                        else:
                            counts["archive"] += 1
                            counts["archive only"] += theirs is None
                            if tuple(float(row[c]) for c in COLUMNS) != copied:
                                finding(f"{where}: {tuple(row[c] for c in COLUMNS)}, where RCPCH's UK-WHO file gives {copied}")
                    elif theirs is None:
                        finding(f"{where}: Tim Cole's ukwhopt has no such row")
                if seen:
                    expected = {a for (s, m, a) in cole if s == sex and m == measurement and min(seen) <= a <= max(seen)}
                    for age in sorted(expected - seen):
                        findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: no row at {age} years, which Tim Cole's ukwhopt has"))
    lines = [
        f"{counts['cole']} rows against Tim Cole's ukwhopt, from 26 weeks' gestation to 20 years",
        f"{counts['archive']} preterm rows against RCPCH's UK-WHO file, {counts['archive only']} of them, from 23 to 25 weeks, against it alone",
    ]
    return findings, lines


def self_test(tables, directory):
    """Changing one median must give exactly that row's finding."""
    mutated = copy.deepcopy(tables)
    boys = mutated[CHILD]["height"]["male"]
    row = next(r for r in boys if round(r["decimal_age"] * 12) == 120)
    row["M"] = round(row["M"] + 0.1, 2)
    findings = [f for f in check(mutated, directory)[0] if f.row not in KNOWN]
    if [f.row for f in findings] != [(CHILD, "height", "male", row_key(row["decimal_age"]))]:
        return "changing the boys' height median at 10 years should give exactly one finding, but gave\n  " + "\n  ".join(f.message for f in findings or [])
    return None
