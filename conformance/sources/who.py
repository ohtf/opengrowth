# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""opengrowth's WHO tables against WHO's own publications (R62). Run by check.py.

opengrowth's four WHO tables, copied from rcpchgrowth, draw on WHO's own
publications of the 2006 growth standard and the 2007 growth reference:

- who/who_infants.json and who/who_children.json: daily, birth to 1,856 days.
  WHO publishes these values twice: in its anthro software, to 1,826 days,
  and in its expanded tables, to 1,856.
- who/pre_2025/who_infants.json: WHO's weekly table, birth to 13 weeks, and
  its monthly table, birth to 24 months.
- who/who_2007_children.json: monthly, 5 to 19 years, from WHO's anthroplus
  software.

Every row is matched to WHO's row for the same sex and day, week, or month,
and its L, M, and S must equal WHO's; every WHO row within a table's range
must be there, once. Its age must be that day's, week's, or month's in
years, to the places its table gives ages to. WHO's publications must agree
where they overlap.
"""

import copy

from common import COLUMNS, MEASUREMENTS, SEXES, Finding, Source, age_finding, row_key, rows, text_lines, xlsx_rows

OWNER = "who"
ANTHRO = "https://raw.githubusercontent.com/WorldHealthOrganization/anthro/b776d8a12b1c97369c748b561159fd2ec4f4db58/data-raw/growthstandards/"
ANTHROPLUS = "https://raw.githubusercontent.com/WorldHealthOrganization/anthroplus/7cfcdb39026e9a55de55732bc3cf14c82261bcf7/data-raw/growthstandards/"
WHO_CDN = "https://cdn.who.int/media/docs/default-source/child-growth/child-growth-standards/indicators/"

# (publication, measurement, sex, SHA-256, URL). A sex of None: the file holds
# both sexes, coded 1 and 2.
FILES = [
    ("anthro", "height", None, "709f7a11881451daf7820f022d363d5bdb93746b5361d6bd9218af6ff838e0c2", ANTHRO + "lenanthro.txt"),
    ("anthro", "weight", None, "bc15a6a623dd1d5beaeed1497666332aa54bc4ccd15ff9658c487d79694ab77b", ANTHRO + "weianthro.txt"),
    ("anthro", "bmi", None, "78a4364e99303114fb2c458d28d64c6d10ac33832a5d5b2d437bc5cea1c93a0d", ANTHRO + "bmianthro.txt"),
    ("anthro", "ofc", None, "e794e46f06b91223ad2c6435148dc08794a1d75b67613a652c3151201a98bf7c", ANTHRO + "hcanthro.txt"),
    ("anthroplus", "height", None, "9ac02aa4908f8ec3c6ba2362a4c7e1356043408b2873548ca22eedc016c235ad", ANTHROPLUS + "hfawho2007.txt"),
    ("anthroplus", "weight", None, "9234dc640ba54001a9afd42ef15ab675b211a721c8f3c0a07c3431fd9cea0e1c", ANTHROPLUS + "wfawho2007.txt"),
    ("anthroplus", "bmi", None, "70ef3260df08e48ce560c28cff4e733db78fb952cbd881eba63c9d3a15f38a6a", ANTHROPLUS + "bfawho2007.txt"),
    ("expanded", "height", "male", "c4b1c9029ab9751a5f0888e32f35c7c0287a16d361885cf911ecf23b3f7f6b4f", WHO_CDN + "length-height-for-age/expandable-tables/lhfa-boys-zscore-expanded-tables.xlsx?sfvrsn=7b4a3428_12"),
    ("expanded", "height", "female", "6aa2876319449a6b1f4d825848128902114ff53c67b92b86a0c5140846013059", WHO_CDN + "length-height-for-age/expandable-tables/lhfa-girls-zscore-expanded-tables.xlsx?sfvrsn=27f1e2cb_10"),
    ("expanded", "weight", "male", "b5b4748c6bfa5230e2eddafa1767629c349178b08d457f400b59422b8bfef86c", WHO_CDN + "weight-for-age/expanded-tables/wfa-boys-zscore-expanded-tables.xlsx?sfvrsn=65cce121_10"),
    ("expanded", "weight", "female", "ee3ae12cb96c6c5541cdf43665c03ce6c984f877859a183a5f6104eb06a49a6e", WHO_CDN + "weight-for-age/expanded-tables/wfa-girls-zscore-expanded-tables.xlsx?sfvrsn=f01bc813_10"),
    ("expanded", "bmi", "male", "58dcb2abea0e04b1c4f8ad3511d05ec1bea03741f230ac127b93f929e4cc6fc8", WHO_CDN + "body-mass-index-for-age/expanded-tables/bfa-boys-zscore-expanded-tables.xlsx?sfvrsn=f8e1fbe2_10"),
    ("expanded", "bmi", "female", "d3817262a383cdd02553b004f1c6110527d30b729c70501d032e71caadc17529", WHO_CDN + "body-mass-index-for-age/expanded-tables/bfa-girls-zscore-expanded-tables.xlsx?sfvrsn=ae4cb8d1_12"),
    ("expanded", "ofc", "male", "89a657bc466e85f6c8f2e5e7f4635e969bdcf982bb71e519273e43896a1c3314", WHO_CDN + "head-circumference-for-age/expanded-tables/hcfa-boys-zscore-expanded-tables.xlsx?sfvrsn=2ab1bec8_8"),
    ("expanded", "ofc", "female", "8eec3770d1027ce1b3b96a7b89fd1e77070558a7791b17b4462cda8a813324a3", WHO_CDN + "head-circumference-for-age/expanded-tables/hcfa-girls-zscore-expanded-tables.xlsx?sfvrsn=3a34b8b0_8"),
    ("weekly", "height", "male", "7f9a305010e56765bfdb9c7fac991aabb2e7c3b12fc35e0e0d4a8325f11d218f", WHO_CDN + "length-height-for-age/lhfa_boys_0-to-13-weeks_zscores.xlsx?sfvrsn=70682dcc_9"),
    ("weekly", "height", "female", "b5553e66992073eba51163f9385c1ea8e12dd333154295783355fc207b61694b", WHO_CDN + "length-height-for-age/lhfa_girls_0-to-13-weeks_zscores.xlsx?sfvrsn=a2c6650e_11"),
    ("weekly", "weight", "male", "eac5c0eebccdacec6e8b4c09e58823f1bb065c1fe7dc647f82c5f7ec3391024e", WHO_CDN + "weight-for-age/wfa_boys_0-to-13-weeks_zscores.xlsx?sfvrsn=6e3a980f_7"),
    ("weekly", "weight", "female", "df731cbdfe797d4ebd9d626ae19c16eec639f04137ae52aec4c00347b78186ed", WHO_CDN + "weight-for-age/wfa_girls_0-to-13-weeks_zscores.xlsx?sfvrsn=c4f4ba9f_7"),
    ("weekly", "bmi", "male", "366d4e1b46d7027326cf91dbb4c5d42d7c56fe7513267a6c379ae66d21be8049", WHO_CDN + "body-mass-index-for-age/bmi_boys_0-to-13-weeks_zscores.xlsx?sfvrsn=8eff3d30_7"),
    ("weekly", "bmi", "female", "60f7202fc5c1dde9d7dcfc3e491f90b3e95e984506a6da8746963184bc319e17", WHO_CDN + "body-mass-index-for-age/bmi_girls_0-to-13-weeks_zscores.xlsx?sfvrsn=7668918a_7"),
    ("weekly", "ofc", "male", "70169d624d270a089ba81f2202f3517ec91947b6a1cd6c624121dc9cdaa6f264", WHO_CDN + "head-circumference-for-age/hcfa-boys-0-13-zscores.xlsx?sfvrsn=b6bd79e9_8"),
    ("weekly", "ofc", "female", "4e21122bad207356494111f0f01f03b318b6af0ab1971d0c6af385d000c89959", WHO_CDN + "head-circumference-for-age/hcfa-girls-0-13-zscores.xlsx?sfvrsn=f5795450_8"),
    ("monthly", "height", "male", "ccfd8e455141c9a39dd728d99b7d7e080a925b06ea4a4d7592229665713dba54", WHO_CDN + "length-height-for-age/lhfa_boys_0-to-2-years_zscores.xlsx?sfvrsn=30e044c_9"),
    ("monthly", "height", "female", "6757f5eb96b51ab5cdb4828105929c78b1fb3d73b0fd8fa65682ad9f60f8c083", WHO_CDN + "length-height-for-age/lhfa_girls_0-to-2-years_zscores.xlsx?sfvrsn=e9e66a95_11"),
    ("monthly", "weight", "male", "f8f5a77b944ff7a8c1524e76f9d33f8a93cc423d23c2e7f2b10ba6b96a428e69", WHO_CDN + "weight-for-age/wfa_boys_0-to-5-years_zscores.xlsx?sfvrsn=97a05331_9"),
    ("monthly", "weight", "female", "01e9a6fda2f3723dbc74d3c86bfbfcb9f6d474367d1d7b4a804501a2debd2ef1", WHO_CDN + "weight-for-age/wfa_girls_0-to-5-years_zscores.xlsx?sfvrsn=4c03b8db_7"),
    ("monthly", "bmi", "male", "1d5e9e0062795ec5e7b06f1e36c23bea32d6f554840bef5a755cc0b47858e1b0", WHO_CDN + "body-mass-index-for-age/bmi_boys_0-to-2-years_zcores.xlsx?sfvrsn=df725cc9_7"),
    ("monthly", "bmi", "female", "daf06e553ef31c7100cbb7f27fa9ddc8a9e9326167865b07ee8c1268931e1eb6", WHO_CDN + "body-mass-index-for-age/bmi_girls_0-to-2-years_zscores.xlsx?sfvrsn=2be9859c_7"),
    ("monthly", "ofc", "male", "296038a15de807ee74940627bd1ddc638e68b223b410b4ca3ccf1ff4a8b5770a", WHO_CDN + "head-circumference-for-age/hcfa-boys-0-5-zscores.xlsx?sfvrsn=adf57aa4_8"),
    ("monthly", "ofc", "female", "134cd53ca39f0f55b0b3c2bc6c94278c83d9945842bc64088464f73effcd12e7", WHO_CDN + "head-circumference-for-age/hcfa-girls-0-5-zscores.xlsx?sfvrsn=8f959f88_6"),
]


def file_name(url):
    return url.split("?")[0].rsplit("/", 1)[1]


SOURCES = [Source(file_name(url), sha256, url) for _, _, _, sha256, url in FILES]

TITLE = "WHO tables against WHO's own publications"
SELF_TEST = "rcpchgrowth 4.6.5's day-1827 row is found, and nothing else"

# opengrowth's WHO tables, and which of WHO's publications each draws on.
TABLES = {
    "who/who_infants.json": "daily",
    "who/who_children.json": "daily",
    "who/pre_2025/who_infants.json": "weekly and monthly",
    "who/who_2007_children.json": "2007",
}
TABLE_NAMES = list(TABLES)
# The decimal places to which each kind of table gives its rows' ages.
AGE_PLACES = {"daily": 10, "weekly and monthly": 9, "2007": 10}
# The length of each of WHO's units of age, in years.
UNITS = {"day": 1 / 365.25, "week": 7 / 365.25, "month": 1 / 12}

ROUNDED_HEAD_CIRCUMFERENCE = (
    "S given to 4 places where WHO gives 5, at birth and 1 week; no calculation "
    "reads this table's head circumference rows, since the CDC reference, the "
    "only one that uses the table, takes head circumference to 3 years from "
    "its own infant table"
)
# Rows that differ from WHO's, by (table, measurement, sex, age in years).
KNOWN = {
    ("who/pre_2025/who_infants.json", "ofc", "male", 0.0): ROUNDED_HEAD_CIRCUMFERENCE,
    ("who/pre_2025/who_infants.json", "ofc", "male", 0.0192): ROUNDED_HEAD_CIRCUMFERENCE,
    ("who/pre_2025/who_infants.json", "ofc", "female", 0.0): ROUNDED_HEAD_CIRCUMFERENCE,
    ("who/pre_2025/who_infants.json", "ofc", "female", 0.0192): ROUNDED_HEAD_CIRCUMFERENCE,
}

DAY_1827_AGE = (
    "day 1827's age given to 4 places, as 5.0021 years, where the table's other rows give 10; a lookup at a "
    "whole day matches the row at 4 places, as rcpchgrowth's does, so no SDS changes, but chart lines at 5.0 "
    "years interpolate through the row, which moves them by up to 0.00011 cm (spec/standard.md section 6.2)"
)
# Rows whose age differs from WHO's, by (table, measurement, sex, the age
# exactly as the table gives it). Their values are still checked.
KNOWN_AGES = {("who/who_children.json", measurement, sex, 5.0021): DAY_1827_AGE for measurement in MEASUREMENTS for sex in SEXES}

AGE_HEADERS = {"expanded": "Day", "weekly": "Week", "monthly": "Month"}


def worksheet_lms(path, age_header):
    """{age: (L, M, S)} from a WHO z-score worksheet."""
    found = xlsx_rows(path)
    for n, row in enumerate(found):
        names = [v.strip() if isinstance(v, str) else "" for v in row]
        if age_header in names and all(c in names for c in COLUMNS):
            at = {name: names.index(name) for name in (age_header, *COLUMNS)}
            out = {}
            for data in found[n + 1:]:
                age = data[at[age_header]] if at[age_header] < len(data) else None
                if not isinstance(age, float):
                    continue
                if age != int(age) or int(age) in out:
                    raise ValueError(f"{path.name}: {age_header} {age} is not a new whole number")
                out[int(age)] = tuple(float(data[at[c]]) for c in COLUMNS)
            return out
    raise ValueError(f"{path.name}: no {age_header}, L, M, S header")


def software_lms(path):
    """{(sex, age): (L, M, S)} from an anthro or anthroplus growth standard file."""
    lines = text_lines(path)
    header = lines[0].split("\t")
    at = {name: header.index(name) for name in ("sex", "age", "l", "m", "s")}
    out = {}
    for line in lines[1:]:
        fields = line.split("\t")
        sex = {"1": "male", "2": "female"}[fields[at["sex"]]]
        out[(sex, int(fields[at["age"]]))] = tuple(float(fields[at[c]]) for c in ("l", "m", "s"))
    return out


def load_who(directory):
    """{(publication, measurement, sex): {age: (L, M, S)}}, ages in days, weeks, or months."""
    who = {}
    for publication, measurement, sex, _, url in FILES:
        path = directory / file_name(url)
        if sex is None:
            for (each, age), lms in software_lms(path).items():
                who.setdefault((publication, measurement, each), {})[age] = lms
        else:
            who[(publication, measurement, sex)] = worksheet_lms(path, AGE_HEADERS[publication])
    return who


def who_rows_for(kind, age):
    """[(publication, unit, n)]: WHO's rows for a row of ours at decimal age `age`, or None."""
    if kind == "daily":
        day = round(age * 365.25)
        # rcpchgrowth's ages are compared after rounding to 4 places.
        if round(day / 365.25, 4) != round(age, 4):
            return None
        return [("expanded", "day", day)] + ([("anthro", "day", day)] if day <= 1826 else [])
    if kind == "2007":
        month = round(age * 12)
        return [("anthroplus", "month", month)] if round(month / 12, 4) == round(age, 4) else None
    days, out = age * 365.25, []
    week, month = round(days / 7), round(age * 12)
    if abs(days - 7 * week) < 0.01 and week <= 13:
        out.append(("weekly", "week", week))
    if abs(age * 12 - month) < 1e-6:
        out.append(("monthly", "month", month))
    return out or None


def check_table(name, kind, doc, who):
    """Findings for one of opengrowth's tables, and how many rows were compared."""
    findings, compared = [], 0
    for measurement in MEASUREMENTS:
        for sex in SEXES:
            seen = {}
            for row in rows(doc, measurement, sex):
                age = row["decimal_age"]
                where = f"{name} {measurement} {sex}s"

                def finding(message):
                    findings.append(Finding(name, measurement, sex, row_key(age), message))

                matches = who_rows_for(kind, age)
                if matches is None:
                    finding(f"{where} at {age} years: not a whole {kind} age")
                    continue
                compared += 1
                _, unit, n = matches[0]
                moved = age_finding(name, measurement, sex, age, n * UNITS[unit], AGE_PLACES[kind], f"{where}, {unit} {n}", f"{unit} {n}")
                if moved:
                    findings.append(moved)
                for publication, unit, n in matches:
                    counts = seen.setdefault((publication, unit), {})
                    counts[n] = counts.get(n, 0) + 1
                    theirs = who.get((publication, measurement, sex), {}).get(n)
                    if theirs is None:
                        finding(f"{where}, {unit} {n}: WHO's {publication} table has no such row")
                        continue
                    for column, value in zip(COLUMNS, theirs):
                        if float(row[column]) != value:
                            finding(f"{where}, {unit} {n}: {column} {row[column]}, where WHO's {publication} table gives {value}")
            for (publication, unit), counts in seen.items():
                table = who.get((publication, measurement, sex), {})
                for n in sorted(n for n in table if min(counts) <= n <= max(counts) and n not in counts):
                    findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: no row for {unit} {n}, which WHO's {publication} table has"))
                for n in sorted(n for n, c in counts.items() if c > 1):
                    findings.append(Finding(name, measurement, sex, None, f"{name} {measurement} {sex}s: {counts[n]} rows for {unit} {n}"))
    return findings, compared


def check_sources(who):
    """Where WHO's publications overlap, they must agree: anthro and the
    expanded tables by day, and the weekly table with the expanded tables at
    each whole week."""
    findings, agreeing = [], 0
    for measurement in MEASUREMENTS:
        for sex in SEXES:
            expanded = who[("expanded", measurement, sex)]
            pairs = [("anthro", "day", day, day) for day in who[("anthro", measurement, sex)]]
            pairs += [("weekly", "week", week, 7 * week) for week in who[("weekly", measurement, sex)]]
            for publication, unit, n, day in pairs:
                theirs, expanded_row = who[(publication, measurement, sex)][n], expanded.get(day)
                if expanded_row is None:
                    findings.append(Finding("sources", measurement, sex, None, f"WHO's expanded {measurement} table for {sex}s has no day {day}, which its {publication} table has"))
                elif theirs != expanded_row:
                    findings.append(Finding("sources", measurement, sex, None, f"WHO's {publication} {measurement} table for {sex}s, {unit} {n}: {theirs}, where its expanded table gives {expanded_row}"))
                else:
                    agreeing += 1
    return findings, agreeing


def check(tables, directory):
    """Findings, and lines that summarise the check."""
    who = load_who(directory)
    findings, agreeing = check_sources(who)
    lines = [f"WHO's own tables agree in all {agreeing} rows where they overlap" if not findings else f"WHO's own tables disagree in {len(findings)} rows"]
    for name, kind in TABLES.items():
        found, compared = check_table(name, kind, tables[name], who)
        findings += found
        lines.append(f"{name}: {compared} rows against WHO's {'daily tables' if kind == 'daily' else 'weekly and monthly tables' if kind != '2007' else 'anthroplus tables'}")
    return findings, lines


def self_test(tables, directory):
    """Restoring rcpchgrowth 4.6.5's day-1827 row must give exactly its two findings."""
    mutated = copy.deepcopy(tables)
    girls = mutated["who/who_children.json"]["height"]["female"]
    row = next(r for r in girls if round(r["decimal_age"] * 365.25) == 1827)
    row["M"], row["S"] = 109.9773, 0.04214
    findings, _ = check(mutated, directory)
    messages = [f.message for f in findings if f.row not in (KNOWN_AGES if f.kind == "age" else KNOWN)]
    expected = [
        "who/who_children.json height females, day 1827: M 109.9773, where WHO's expanded table gives 109.4362",
        "who/who_children.json height females, day 1827: S 0.04214, where WHO's expanded table gives 0.04347",
    ]
    if messages != expected:
        return "restoring rcpchgrowth 4.6.5's day-1827 row should give exactly\n  " + "\n  ".join(expected) + "\nbut gave\n  " + "\n  ".join(messages or ["nothing"])
    return None
