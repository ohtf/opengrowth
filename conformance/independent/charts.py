# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""opengrowth's chart lines against CDC's and WHO's own (R63). Run by check.py.

A chart line is the measurement at one centile, or one SDS, at each age of a
chart's age grid, which upstream fixes. The owners publish such lines beside
their L, M, and S:

- CDC, in its 2000 files, each half month's measurement at nine or ten
  centiles, and, in its 2022 extended BMI file, BMI at 13 centiles and at
  SDS -2 to 5 in steps of 0.5, to 4 decimal places.
- WHO, for its 2006 standard, each day's measurement at SDS -4 to 4 and at
  15 centiles, from the 0.1st to the 99.9th, in its expanded tables, to 3
  places, and each week's to 13 weeks and month's to 2 or 5 years at SDS -3
  to 3, to 1, in its weekly and monthly tables; for its 2007 reference,
  each month's from 61 months, at the same SDS and centiles as the expanded
  tables, and for height at -5 SD too, to 3 places.

opengrowth's lines are asked for at those centiles and SDS: CDC's at its
2000 files' centiles, and CDC's BMI at its 2022 file's SDS too; WHO's at its
expanded tables' SDS and centiles. Each point is then calculated twice from
the owner's own tables, which the table checks show opengrowth's equal:

- By opengrowth's method: the owner's L, M, and S at the age, interpolated
  between the owner's ages as upstream interpolates them (src/table.rs);
  the line's SDS rounded to 4 places, as upstream rounds it
  (src/chart/mod.rs); and, for CDC's BMI above SDS 1.645, its extended
  method, with the 95th centile at SDS 1.645 and sigma interpolated between
  the half-month values of CDC's 2022 file (spec/standard.md section 6.2).
  opengrowth gives its points to 4 places, so they must equal this to
  within 5e-5.
- By the owner's method: the same L, M, and S, at the line's exact SDS. For
  CDC's BMI above its 95th centile, its extended method, with the 95th
  centile at the inverse normal of 0.95 and sigma from CDC's quadratic in
  age, as cdc_sas.py takes them; for WHO's weight and BMI SD lines beyond 3
  SD, WHO's restricted method, as its SD tables use; and otherwise the LMS
  formula, as WHO's centile tables use even beyond 3 SD. Where opengrowth's
  point differs from this by more than 5e-5, the difference must be of a
  kind listed in KNOWN, and the number of each kind is pinned.

The owners' methods are first checked against every line above that the
owners publish.

opengrowth's tables give every row the owner's age, apart from day 1827 of
WHO's 2006 standard, which its child table gives as 5.0021 years, where
WHO's is 1827 / 365.25 (conformance/sources/who.py lists it). opengrowth's
method takes that row at opengrowth's age, and a point that differs from the
owner's own only because of it is of the kind "day 1827's age".

Each point's age is given to 4 places only, so the exact age is taken from
the chart grids in src/chart/ages.rs, which are generated from upstream's
constants; no two grid ages round to the same 4 places.
"""

import bisect
import http.client
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from statistics import NormalDist

import cdc
import who
from cdc_sas import sigma_at
from common import ROOT, SEXES, Source, fetch, xlsx_rows

NAME = "charts"
TITLE = "Chart lines against CDC's and WHO's own"
WHO_CDN = "https://cdn.who.int/media/docs/default-source/child-growth/"
STANDARD = WHO_CDN + "child-growth-standards/indicators/"
REFERENCE = WHO_CDN + "growth-reference-5-19-years/"
# WHO's tables of lines that the table checks do not read, as (publication,
# measurement, sex, SHA-256, URL): the expanded centile tables, and the 2007
# reference's SD and centile tables. WHO names its 2007 weight files hfa.
TABLES = [
    ("expanded", "height", "male", "8e163405223fcdf749f6689a8b8233d15182117c8a8b87f46c957fcfc498c7f2", STANDARD + "length-height-for-age/expandable-tables/lhfa-boys-percentiles-expanded-tables.xlsx?sfvrsn=bc36d818_9"),
    ("expanded", "height", "female", "92b5b0306d87f32eeb1d0c68f32aceda55121ff9a2600af517ba2a5b8dc84851", STANDARD + "length-height-for-age/expandable-tables/lhfa-girls-percentiles-expanded-tables.xlsx?sfvrsn=478569a5_9"),
    ("expanded", "weight", "male", "c4e251201c6cd352fbdd7797a7a298aff8c78b7525bd242fedec4494f3ccb095", STANDARD + "weight-for-age/expanded-tables/wfa-boys-percentiles-expanded-tables.xlsx?sfvrsn=c2f79259_11"),
    ("expanded", "weight", "female", "5bdfd79de222d0f660c1662adc02995e879374f5b3260571a357a2ec771da629", STANDARD + "weight-for-age/expanded-tables/wfa-girls-percentiles-expanded-tables.xlsx?sfvrsn=54cfa5e8_9"),
    ("expanded", "bmi", "male", "b4b0fdf7d8613e6035a91910e5f554a28276d415ab066c8d49da1521a5cb38a3", STANDARD + "body-mass-index-for-age/expanded-tables/bfa-boys-percentiles-expanded-tables.xlsx?sfvrsn=aec7ec8d_9"),
    ("expanded", "bmi", "female", "b89cfc51dd733f48e63d56d9f66016ccfed7156774b23c745f0f25e909c75e47", STANDARD + "body-mass-index-for-age/expanded-tables/bfa-girls-percentiles-expanded-tables.xlsx?sfvrsn=e9395fe_9"),
    ("expanded", "ofc", "male", "3e4d401a557841a93d56d552889d2778e4ad4e42585c8d768f5514aaf65979ff", STANDARD + "head-circumference-for-age/expanded-tables/hcfa-boys-percentiles-expanded-tables.xlsx?sfvrsn=c266c88f_7"),
    ("expanded", "ofc", "female", "3e097ab1c73c9b376faea2bde2f10de761efbde486c9d6092a8ef63d21f2a5ff", STANDARD + "head-circumference-for-age/expanded-tables/hcfa-girls-percentiles-expanded-tables.xlsx?sfvrsn=71b282d1_13"),
    ("2007", "height", "male", "d78fa8cafcab77dcb5f03d71506d92bdcb28f89c642816b6bb0eef466b007466", REFERENCE + "height-for-age-(5-19-years)/hfa-boys-z-who-2007-exp.xlsx?sfvrsn=7fa263d_2"),
    ("2007", "height", "female", "df07ee16d3d2916569f1d869b7c874d7b880a41321d871215ed0254cb16679b3", REFERENCE + "height-for-age-(5-19-years)/hfa-girls-z-who-2007-exp.xlsx?sfvrsn=79d310ee_2"),
    ("2007", "height", "male", "9aaf9f08039f84c64d1a1c95b94286cbe0e87e43409fcd009e5fe0cc67ac66ea", REFERENCE + "height-for-age-(5-19-years)/hfa-boys-perc-who2007-exp.xlsx?sfvrsn=27f20eb1_2"),
    ("2007", "height", "female", "0f04c643731981f92f0069475bbcc39451fc5ce937b5de2c8da6fa20bf5dff3c", REFERENCE + "height-for-age-(5-19-years)/hfa-girls-perc-who2007-exp.xlsx?sfvrsn=7a910e5d_2"),
    ("2007", "weight", "male", "a6ed0d9f3cfa209747afe49f7503b7cc24a1be6b6a8e7222e85a36b7850cb99f", REFERENCE + "weight-for-age-(5-10-years)/hfa-boys-z-who-2007-exp_0ff9c43c-8cc0-4c23-9fc6-81290675e08b.xlsx?sfvrsn=b3ca0d6f_4"),
    ("2007", "weight", "female", "d747e068fcef4238cbaf1c201dd7788f266d9903685f4495360614eed0153562", REFERENCE + "weight-for-age-(5-10-years)/hfa-girls-z-who-2007-exp_7ea58763-36a2-436d-bef0-7fcfbadd2820.xlsx?sfvrsn=6ede55a4_4"),
    ("2007", "weight", "male", "33ebb6e89e64599d093fc78091941047881793a0baed79ce3528749588ad397b", REFERENCE + "weight-for-age-(5-10-years)/hfa-boys-perc-who2007-exp_07eb5053-9a09-4910-aa6b-c7fb28012ce6.xlsx?sfvrsn=97ab852c_4"),
    ("2007", "weight", "female", "3a2c217d6220f53d55c366f7661ab07f6f241e0653849f04165ba45f342bea0b", REFERENCE + "weight-for-age-(5-10-years)/hfa-girls-perc-who2007-exp_6040a43e-81da-48fa-a2d4-5c856fe4fe71.xlsx?sfvrsn=5c5825c4_4"),
    ("2007", "bmi", "male", "0a60849673f34a06b8e2fe4defe5d00348de687b6c9fce0278f1525fff89eb6d", REFERENCE + "bmi-for-age-(5-19-years)/bmi-boys-z-who-2007-exp.xlsx?sfvrsn=a84bca93_2"),
    ("2007", "bmi", "female", "66f5c6284b44579ad6135fc639f22c09e36fe5a695b04390377113f6a00deb72", REFERENCE + "bmi-for-age-(5-19-years)/bmi-girls-z-who-2007-exp.xlsx?sfvrsn=79222875_2"),
    ("2007", "bmi", "male", "e5dc43f1e6b245f83dfa5e19d1a2023e15bee757004269e9d0bc17fbc512d533", REFERENCE + "bmi-for-age-(5-19-years)/bmi-boys-perc-who2007-exp.xlsx?sfvrsn=28412fcf_2"),
    ("2007", "bmi", "female", "b45ad98d39f2a2723152ad3d80bf7c4735264513574dea6340209b07172e0b27", REFERENCE + "bmi-for-age-(5-19-years)/bmi-girls-perc-who2007-exp.xlsx?sfvrsn=e866c0a0_2"),
]
SOURCES = [Source(who.file_name(url), sha256, url) for *_, sha256, url in TABLES]

NORMAL = NormalDist()
ROUNDING = 5e-5
AGREE = ROUNDING + 1e-9
P95 = NORMAL.inv_cdf(0.95)
LAST_WHO_2006_DAY = 1856
# The lines asked for: CDC's centiles, as its 2000 files give them, CDC's BMI
# SDS, as its 2022 file gives them, and WHO's SDS and centiles, as its
# expanded tables give them.
CDC_CENTILES = {"height": [3, 5, 10, 25, 50, 75, 90, 95, 97], "weight": [3, 5, 10, 25, 50, 75, 90, 95, 97],
                "bmi": [3, 5, 10, 25, 50, 75, 85, 90, 95, 97], "ofc": [3, 5, 10, 25, 50, 75, 90, 95, 97]}
CDC_BMI_SDS = [k / 2 for k in range(-4, 11)]
WHO_SDS = list(range(-4, 5))
WHO_CENTILES = [0.1, 1, 3, 5, 10, 15, 25, 50, 75, 85, 90, 95, 97, 99, 99.9]
CDC_FILES = {"height": "statage.csv", "weight": "wtage.csv", "bmi": "bmiagerev.csv", "ofc": "hcageinf.csv"}
# The decimal places to which each of WHO's publications gives its lines.
WHO_PLACES = {"expanded": 3, "weekly": 1, "monthly": 1, "2007": 3}
NAMES = {"height": "height", "weight": "weight", "bmi": "BMI", "ofc": "head circumference"}
# The tables the check reads, by the names of opengrowth's copies of them.
TABLE_NAMES = {"who/who_infants.json": "who-infant", "who/who_children.json": "who-child",
               "who/pre_2025/who_infants.json": "who-pre-2025", "who/who_2007_children.json": "who-2007"}

# Each kind of difference between opengrowth's points and the owner's own,
# with how many there are, and why. A different number fails the check.
KNOWN = {
    "rounded SDS": (
        20862,
        "centile lines, whose SDS opengrowth, like rcpchgrowth, rounds to 4 places before calculating the line "
        "(src/chart/mod.rs)",
    ),
    "95th centile": (
        3488,
        "CDC's BMI above its 95th centile, which opengrowth, like rcpchgrowth, calculates from a 95th centile at SDS "
        "1.645, where CDC's is at 1.6449 (spec/standard.md section 6.2), and with sigma interpolated between the "
        "half-month values of CDC's 2022 file, where CDC calculates it at each age",
    ),
    "beyond 3 SD": (
        1504,
        "WHO's weight and BMI SD lines at -4 and 4, which WHO's SD tables space by the distance from 2 to 3 SD, and "
        "opengrowth, like rcpchgrowth, calculates by the LMS formula, as WHO's centile tables do beyond 3 SD "
        "(spec/standard.md section 6.2)",
    ),
    "day 1827's age": (
        70,
        "WHO's lines at 5.0 years, which interpolate through day 1827, whose age opengrowth's WHO child table, like "
        "rcpchgrowth's, gives as 5.0021 years, where WHO's is 5.0020534 (spec/standard.md section 6.2)",
    ),
}


@dataclass(frozen=True)
class Row:
    age: float
    l: float
    m: float
    s: float
    sigma: float | None = None


class Table:
    """An owner's rows for one measurement and sex, read as upstream reads its own (src/table.rs)."""

    def __init__(self, rows):
        self.rows = sorted(rows, key=lambda r: r.age)
        self.ages = [r.age for r in self.rows]
        self.by_key = {}
        for row in self.rows:
            self.by_key.setdefault(round(row.age, 4), row)

    def at(self, age, clamp):
        """The L, M, S, and sigma at `age`: the row whose age has the same 4
        places, or else interpolated between the rows either side, by the
        cubic through the two either side where the table has two either side
        and no sigma, and linearly otherwise. With `clamp`, as WHO's lookups
        do, an age of exactly 2 years is clamped into the table (src/sds.rs)."""
        if clamp and age == 2.0:
            age = min(max(age, self.ages[0]), self.ages[-1])
        row = self.by_key.get(round(age, 4))
        if row is not None:
            return row.l, row.m, row.s, row.sigma
        i = bisect.bisect_left(self.ages, age) - 1
        rows = self.rows
        if i < 0 or i + 1 >= len(rows):
            raise ValueError(f"{age} years is outside the table")
        if i >= 1 and i + 2 < len(rows) and rows[0].sigma is None:
            points = rows[i - 1:i + 3]
            weights = [math.prod((age - q.age) / (p.age - q.age) for q in points if q is not p) for p in points]
            return (*(sum(w * getattr(p, k) for w, p in zip(weights, points)) for k in ("l", "m", "s")), None)
        a, b = rows[i], rows[i + 1]
        t = (age - a.age) / (b.age - a.age)
        sigma = None if a.sigma is None else a.sigma + t * (b.sigma - a.sigma)
        return a.l + t * (b.l - a.l), a.m + t * (b.m - a.m), a.s + t * (b.s - a.s), sigma


@dataclass
class Point:
    reference: str
    segment: str
    method: str
    sex: str
    line: float
    is_sds: bool
    age: float
    y: float | None

    @property
    def sds(self):
        """The line's exact SDS."""
        return self.line if self.is_sds else NORMAL.inv_cdf(self.line / 100)

    def label(self):
        line = f"SDS {self.line:g}" if self.is_sds else f"centile {self.line:g}"
        return f"{self.reference} {self.segment}, {self.sex} {NAMES[self.method]}, {line}, at {self.age:.4f} years"


def measurement(l, m, s, z):
    if l == 0:
        return m * math.exp(s * z)
    base = 1 + l * s * z
    return m * base ** (1 / l) if base > 0 else None


def restricted(l, m, s, z):
    """WHO's measurement at an SDS, spacing SDS beyond 3 by the distance from 2 to 3."""
    if abs(z) <= 3:
        return measurement(l, m, s, z)
    three, two = measurement(l, m, s, math.copysign(3, z)), measurement(l, m, s, math.copysign(2, z))
    return three + (abs(z) - 3) * (three - two)


def who_method(method, is_sds, l, m, s, z):
    """WHO's measurement on a line: its restricted method for weight and BMI
    SD lines, as its SD tables are calculated, and otherwise the LMS formula,
    as its centile tables are, even beyond 3 SD."""
    if is_sds and method in ("weight", "bmi"):
        return restricted(l, m, s, z)
    return measurement(l, m, s, z)


def cdc_bmi(l, m, s, sigma, z, p95=P95):
    """CDC's BMI at an SDS: the LMS formula to the 95th centile, at SDS `p95`,
    and its extended method above it."""
    if z <= p95:
        return measurement(l, m, s, z)
    return measurement(l, m, s, p95) + sigma * NORMAL.inv_cdf((NORMAL.cdf(z) * 100 - 90) / 10)


def chart_grids():
    """Every age of every chart grid, by its value rounded to 4 places."""
    text = (ROOT / "src" / "chart" / "ages.rs").read_text()
    by_x = {}
    for body in re.findall(r"pub const \w+: \[f64; \d+\] = \[(.*?)\];", text, re.S):
        for value in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", body):
            age = float(value)
            by_x.setdefault(round(age, 4), set()).add(age)
    if any(len(ages) > 1 for ages in by_x.values()):
        raise ValueError("two chart grid ages round to the same 4 places")
    return {x: ages.pop() for x, ages in by_x.items()}


def heading_line(name):
    """(is_sds, the SDS or centile) for a WHO column heading such as SD2neg or P999, or None."""
    if found := re.fullmatch(r"SD(\d)(neg)?", name):
        return True, -int(found[1]) if found[2] else int(found[1])
    if found := re.fullmatch(r"P(\d+)", name):
        return False, {"01": 0.1, "999": 99.9}.get(found[1]) or float(found[1])
    return None


def who_worksheet(path):
    """{age: ((L, M, S), {(is_sds, line): value})} from a WHO worksheet, ages
    in its own unit of days, weeks, or months."""
    found = xlsx_rows(path)
    for n, row in enumerate(found):
        names = [v.strip() if isinstance(v, str) else "" for v in row]
        if not all(c in names for c in "LMS"):
            continue
        at = next(names.index(h) for h in ("Day", "Age", "Week", "Month") if h in names)
        columns = {i: heading_line(name) for i, name in enumerate(names) if heading_line(name)}
        out = {}
        for data in found[n + 1:]:
            age = data[at] if at < len(data) else None
            if not isinstance(age, float):
                continue
            if age != int(age) or int(age) in out:
                raise ValueError(f"{path.name}: {names[at]} {age} is not a new whole number")
            lms = tuple(float(data[names.index(c)]) for c in "LMS")
            out[int(age)] = (lms, {line: float(data[i]) for i, line in columns.items()})
        return out
    raise ValueError(f"{path.name}: no L, M, S header")


def cdc_column(name):
    """(is_sds, the SDS or centile) for a column of CDC's 2022 file, such as p99_9 or z1_5neg, or None."""
    if found := re.fullmatch(r"([pz])(\d+(?:_\d+)?)(neg)?", name):
        value = float(found[2].replace("_", "."))
        return found[1] == "z", -value if found[3] else value
    return None


@dataclass
class Owners:
    """The owners' tables, divided as opengrowth's tables divide them."""

    tables: dict = field(default_factory=dict)
    who: dict = field(default_factory=dict)
    cdc_dir: object = None
    who_dir: object = None


def load_owners():
    owners = Owners(cdc_dir=fetch(cdc.OWNER, cdc.SOURCES), who_dir=fetch(who.OWNER, who.SOURCES))
    extended = cdc.cdc_file(owners.cdc_dir / "bmi-age-2022.csv")
    rows = {}
    for method, name in CDC_FILES.items():
        table = "cdc-infant" if method == "ofc" else "cdc-child"
        for (sex, months), v in cdc.cdc_file(owners.cdc_dir / name).items():
            sigma = extended[sex, months]["sigma"] if method == "bmi" else None
            rows.setdefault((table, method, sex), []).append(Row(months / 12, v["l"], v["m"], v["s"], sigma))

    owners.who = lms = who.load_who(owners.who_dir)
    for method in ("height", "weight", "bmi", "ofc"):
        for sex in SEXES:
            daily = lms["expanded", method, sex]
            rows["who-infant", method, sex] = [Row(day / 365.25, *daily[day]) for day in range(0, 731)]
            rows["who-child", method, sex] = [Row(day / 365.25, *daily[day]) for day in range(731, LAST_WHO_2006_DAY + 1)]
            weekly, monthly = lms["weekly", method, sex], lms["monthly", method, sex]
            rows["who-pre-2025", method, sex] = [Row(week * 7 / 365.25, *weekly[week]) for week in range(14)] + [
                Row(month / 12, *monthly[month]) for month in range(1, 25)
            ]
            if method != "ofc":
                last = 120 if method == "weight" else 228
                rows["who-2007", method, sex] = [Row(month / 12, *lms["anthroplus", method, sex][month]) for month in range(60, last + 1)]
    owners.tables = {key: Table(found) for key, found in rows.items()}
    return owners


def as_opengrowth(tables):
    """The owners' tables with each row at the age opengrowth's copy gives
    it, where the table check lists that age as known (who.KNOWN_AGES)."""
    out = dict(tables)
    for name, method, sex, age in who.KNOWN_AGES:
        key = (TABLE_NAMES[name], method, sex)
        moved = [replace(r, age=age) if round(r.age, 4) == round(age, 4) else r for r in out[key].rows]
        if moved == out[key].rows:
            raise ValueError(f"{name}: the owner has no row at {age} years")
        out[key] = Table(moved)
    return out


def check_published(owners, directory):
    """The owners' methods against every line they publish: lines, problems."""
    problems, counts, largest = [], Counter(), Counter()

    def compare(group, ours, theirs, tolerance, where, relative=False):
        difference = abs(ours - theirs) / (abs(theirs) if relative else 1.0)
        counts[group] += 1
        largest[group] = max(largest[group], difference)
        if difference > tolerance:
            problems.append(f"{where}: {theirs!r}, where the owner's method gives {ours!r}")

    for method, name in CDC_FILES.items():
        for (sex, months), v in cdc.cdc_file(owners.cdc_dir / name).items():
            for c in CDC_CENTILES[method]:
                if f"p{c}" in v:
                    ours = measurement(v["l"], v["m"], v["s"], NORMAL.inv_cdf(c / 100))
                    compare("cdc 2000", ours, v[f"p{c}"], 1e-8, f"CDC's {name}, {sex}, {months:g} months, P{c}", relative=True)
    for (sex, months), v in cdc.cdc_file(owners.cdc_dir / "bmi-age-2022.csv").items():
        sigma = sigma_at(sex, months / 12)
        for column, value in v.items():
            if (line := cdc_column(column)) is None:
                continue
            is_sds, at = line
            z = at if is_sds else NORMAL.inv_cdf(at / 100)
            group = "cdc extended" if z > P95 else "cdc 2022"
            # Half a unit in the 4th place, and the relative 1e-8 that the 2000 files' centiles need.
            tolerance = ROUNDING + 1e-8 * abs(value)
            compare(group, cdc_bmi(v["l"], v["m"], v["s"], sigma, z), value, tolerance, f"CDC's bmi-age-2022.csv, {sex}, {months:g} months, {column}")

    worksheets = [(owners.who_dir, publication, method, sex, url) for publication, method, sex, _, url in who.FILES if sex]
    worksheets += [(directory, publication, method, sex, url) for publication, method, sex, _, url in TABLES]
    for folder, publication, method, sex, url in worksheets:
        name = who.file_name(url)
        tolerance = 0.5 * 10.0 ** -WHO_PLACES[publication] + 1e-9
        own = owners.who["anthroplus" if publication == "2007" else publication, method, sex]
        for age, (lms, lines) in who_worksheet(folder / name).items():
            if own.get(age) != lms:
                problems.append(f"WHO's {name}, at {age}: L, M, and S {lms}, where the table checks' copy gives {own.get(age)}")
            for (is_sds, at), value in lines.items():
                z = at if is_sds else NORMAL.inv_cdf(at / 100)
                group = (publication, "SD" if is_sds else "centile", abs(z) > 3 and method in ("weight", "bmi"))
                compare(group, who_method(method, is_sds, *lms, z), value, tolerance, f"WHO's {name}, at {age}, {'SD' if is_sds else 'P'}{at:g}")

    def who_count(publications, kind, beyond=None):
        return sum(n for g, n in counts.items() if isinstance(g, tuple) and g[0] in publications and g[1] == kind and beyond in (None, g[2]))

    every = ("expanded", "weekly", "monthly", "2007")
    lines = [
        "the owners' methods give every line they publish:",
        f"  CDC's 2000 files: {counts['cdc 2000']:,} centiles, by the LMS formula, each within a relative "
        f"{largest['cdc 2000']:.1g} (1e-8 allowed)",
        f"  CDC's 2022 extended BMI file: {counts['cdc 2022'] + counts['cdc extended']:,} centiles and SD lines, "
        f"{counts['cdc extended']:,} of them above the 95th centile, by its extended method with sigma from its quadratic in "
        "age, each to the 4 places it gives, within a relative 1e-8 more",
        f"  WHO's expanded tables: {who_count(('expanded',), 'SD'):,} SD lines and {who_count(('expanded',), 'centile'):,} "
        "centiles, to their 3 places",
        f"  WHO's weekly and monthly tables: {who_count(('weekly', 'monthly'), 'SD'):,} SD lines, to their 1",
        f"  WHO's 2007 tables: {who_count(('2007',), 'SD'):,} SD lines and {who_count(('2007',), 'centile'):,} centiles, to "
        "their 3 places, from L, M, and S equal to anthroplus's",
        f"  WHO's weight and BMI beyond 3 SD: {who_count(every, 'SD', True):,} SD lines by its restricted method, and "
        f"{who_count(every, 'centile', True):,} centiles by the LMS formula",
    ]
    return lines, problems


def table_for(point):
    """The owner's table opengrowth reads for this point, as upstream chooses it."""
    age, method = point.age, point.method
    if point.reference == "cdc":
        if method == "ofc":
            return "cdc-infant" if age <= 3 else None
        if method == "bmi" and age < 2:
            return None
        return "who-pre-2025" if age < 2 or (age == 2 and point.segment == "cdc_infant") else "cdc-child"
    if age <= LAST_WHO_2006_DAY / 365.25:
        return "who-infant" if age < 2 or (age == 2 and point.segment == "who_2006_infant") else "who-child"
    return "who-2007"


def lms_at(point, tables):
    table = table_for(point)
    if table is None:
        raise ValueError("the owner has no data here")
    return tables[table, point.method, point.sex].at(point.age, clamp=point.reference == "who")


def opengrowth_method(point, tables):
    """The point by opengrowth's method (src/chart/mod.rs, src/sds.rs)."""
    l, m, s, sigma = lms_at(point, tables)
    z = round(point.sds, 4)
    if point.reference == "cdc" and point.method == "bmi":
        return cdc_bmi(l, m, s, sigma, z, p95=1.645)
    return measurement(l, m, s, z)


def owner_method(point, tables):
    """The point by the owner's method, and the kind of difference from
    opengrowth's method, if any."""
    l, m, s, _ = lms_at(point, tables)
    z = point.sds
    if point.reference == "cdc" and point.method == "bmi" and z > P95:
        return cdc_bmi(l, m, s, sigma_at(point.sex, point.age), z), "95th centile"
    if point.reference == "who" and point.is_sds and abs(z) > 3 and point.method in ("weight", "bmi"):
        return who_method(point.method, True, l, m, s, z), "beyond 3 SD"
    return measurement(l, m, s, z), ("rounded SDS" if round(z, 4) != z else None)


def chart_points(og, grids):
    """Every point of opengrowth's CDC and WHO lines, at its exact age."""
    connection = http.client.HTTPConnection("127.0.0.1", og.port, timeout=120)
    points = []
    for reference, is_sds in (("cdc", False), ("cdc", True), ("who", False), ("who", True)):
        for sex in SEXES:
            for method in ("height", "weight", "bmi", "ofc"):
                if reference == "cdc":
                    lines = (CDC_BMI_SDS if method == "bmi" else []) if is_sds else CDC_CENTILES[method]
                else:
                    lines = WHO_SDS if is_sds else WHO_CENTILES
                if not lines:
                    continue
                body = {"sex": sex, "measurement_method": method, "centile_format": lines, "is_sds": is_sds}
                connection.request("POST", f"/{reference}/chart-coordinates", body=json.dumps(body), headers={"Content-Type": "application/json"})
                response = connection.getresponse()
                payload = response.read()
                if response.status != 200:
                    raise ValueError(f"POST /{reference}/chart-coordinates {body}: {response.status} {payload[:300]!r}")
                for segment in json.loads(payload)["centile_data"]:
                    (name, by_sex), = segment.items()
                    for line in by_sex[sex][method]:
                        value = line["sds"] if is_sds else line["centile"]
                        for p in line["data"]:
                            points.append(Point(reference, name, method, sex, value, is_sds, grids[p["x"]], p["y"]))
    connection.close()
    return points


@dataclass
class Tally:
    points: Counter = field(default_factory=Counter)
    at_rows: int = 0
    largest: float = 0.0
    agree: int = 0
    known: Counter = field(default_factory=Counter)
    largest_known: dict = field(default_factory=dict)
    unexplained: list = field(default_factory=list)


def calculate(points, owners):
    """Each point's (opengrowth's method, the owner's own, the owner's method
    at opengrowth's ages, the kind of method difference), or the problem."""
    ours_tables = as_opengrowth(owners.tables)
    out = []
    for point in points:
        try:
            ours = opengrowth_method(point, ours_tables)
            theirs, why = owner_method(point, owners.tables)
            moved, _ = owner_method(point, ours_tables)
        except ValueError as problem:
            out.append(str(problem))
            continue
        out.append((ours, theirs, moved, why))
    return out


def classify(points, owners, values, ys=None):
    tally = Tally()
    for n, (point, value) in enumerate(zip(points, values)):
        y = point.y if ys is None else ys[n]
        tally.points[point.reference] += 1
        if isinstance(value, str):
            tally.unexplained.append(f"{point.label()}: opengrowth gives {y!r}, but {value}")
            continue
        ours, theirs, moved, why = value
        if y is None or ours is None:
            tally.unexplained.append(f"{point.label()}: opengrowth gives {y!r}, where its method gives {ours!r}")
            continue
        table = owners.tables[table_for(point), point.method, point.sex]
        tally.at_rows += round(point.age, 4) in table.by_key or (point.reference == "who" and point.age == 2.0)
        tally.largest = max(tally.largest, abs(y - ours))
        if abs(y - ours) > AGREE:
            tally.unexplained.append(f"{point.label()}: opengrowth gives {y!r}, where its method, from the owner's tables, gives {ours!r}")
            continue
        if abs(y - theirs) <= AGREE:
            tally.agree += 1
            continue
        kind = "day 1827's age" if abs(y - moved) <= AGREE else why
        if kind is None:
            tally.unexplained.append(f"{point.label()}: opengrowth gives {y!r}, where the owner's own method gives {theirs!r}")
            continue
        tally.known[kind] += 1
        tally.largest_known[kind] = max(tally.largest_known.get(kind, 0.0), abs(y - theirs))
    return tally


def self_test(points, owners, values):
    """Changing one of opengrowth's points by 1e-4 must add exactly that finding."""
    n = next(i for i, p in enumerate(points) if p.reference == "who" and p.y is not None)
    ys = [p.y for p in points]
    ys[n] += 1e-4
    before, after = classify(points, owners, values), classify(points, owners, values, ys)
    added = [m for m in after.unexplained if m not in set(before.unexplained)]
    if len(after.unexplained) != len(before.unexplained) + 1 or len(added) != 1 or not added[0].startswith(points[n].label() + ":"):
        return f"changing {points[n].label()} by 1e-4 should add exactly that finding, but added: " + ("; ".join(added) or "nothing")
    return None


def check(og, directory):
    """The lines to print, and the problems found."""
    owners = load_owners()
    lines, problems = check_published(owners, directory)
    points = chart_points(og, chart_grids())
    values = calculate(points, owners)
    problem = self_test(points, owners, values)
    if problem:
        problems.append(f"self-test failed: {problem}")
    else:
        lines.append("self-test: one point changed by 1e-4 gives exactly that finding")
    tally = classify(points, owners, values)
    lines.append(
        f"{sum(tally.points.values()):,} points, {tally.points['cdc']:,} on CDC's lines and {tally.points['who']:,} on WHO's, "
        f"{tally.at_rows:,} of them at the owners' own ages: each equals opengrowth's method, from the owners' tables, to within "
        f"5e-5, differing by at most {tally.largest:.2g}"
    )
    lines.append(f"{tally.agree:,} equal the owner's own to within 5e-5; known differences:")
    for kind, (count, reason) in KNOWN.items():
        found = tally.known[kind]
        if found:
            lines.append(f"  {reason}: {found:,}, differing by at most {tally.largest_known[kind]:.2g}")
        if found != count:
            problems.append(f"{found:,} known differences of the kind {kind!r}, where KNOWN expects {count:,}")
    return lines, problems + tally.unexplained
