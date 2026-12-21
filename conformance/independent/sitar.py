# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tim Cole's sitar's SDS for UK-WHO (R63). Run by check.py.

sitar is Tim Cole's R package for growth curves. Its LMS2z() converts a
measurement to an SDS with an LMS table, and its ukwhopt table is UK-WHO
with its preterm section: UK90 from 26 to 42 weeks' gestation, the WHO 2006
standard from 2 weeks after term to 4 years, as the weekly and monthly rows
of the UK-WHO charts, and UK90 from 4 to 20 years. s/independent-vectors
runs generators/sitar.R in a pinned container, which installs sitar 1.5.0
from a dated package snapshot and writes LMS2z()'s SDS, unrounded, to
sitar.json, beside this file. The file is pinned by SHA-256 here, so a
regenerated file is checked against only once its new digest has been
reviewed and committed.

The file's ages are corrected ages in whole days, 0 being 40 weeks'
gestation: two days before 23 weeks, every day from 23 weeks' gestation to
13 weeks after term, the day nearest each whole and each half month from 3
months to 20 years, and the days either side of 2 years, of 4 years, of the
last age for head circumference, and of 20 years, with measurements at SDS
-4, -2, 0, 2, and 4 for each sex and measurement. opengrowth is run on each
with UK-WHO, born on 2000-01-01 at a gestation that varies from row to row,
and measured on the day that gives the corrected age, which opengrowth must
report exactly; its corrected SDS is compared.

Both use the LMS formula at every SDS, with no restriction in the tails, so
they differ only where their L, M, and S do. The check calculates each SDS
by both methods. sitar's: from ukwhopt.rda, the copy the table checks
compare opengrowth's UK90 tables with (sources/uk90.py), splitting its rows
where an age repeats, at a join, and interpolating L, M, and S with R's
natural cubic spline within each part, the older part taking a repeated
age, as LMS2z() does. opengrowth's: choosing the table and the ages without
data as src/references/uk_who.rs does, from ukwhopt's UK90 rows, with
RCPCH's archive for 23 to 25 weeks as the table checks have it, and WHO's
expanded daily tables for 2 weeks to 4 years (sources/who.py), using a
row whose age matches to 4 decimal places of a year, or else the
four-point Lagrange cubic, or linear interpolation next to a table's first
or last row, as src/table.rs does. sitar's SDS must equal its method's, and
opengrowth's must differ from sitar's by the difference between the two
calculations, to within AGREE. Three kinds of difference are listed in
KNOWN:

- Between UK90's rows, before 2 weeks after term and from 4 years. The two
  interpolate differently between the same rows: opengrowth with the cubic
  through the two rows either side, sitar with the spline through every
  row of the section.
- From 2 weeks after term to 4 years. opengrowth, like rcpchgrowth, reads
  the WHO 2006 standard's daily rows, and sitar interpolates between the
  weekly and monthly rows of the UK-WHO charts, so their L, M, and S
  differ, except on the days the weekly and monthly rows fall on: each
  week to 13 weeks, and 16 and 32 months, where the rows are the same.
- Before 26 weeks. ukwhopt starts at 26 weeks' gestation; opengrowth, like
  rcpchgrowth, gives SDS from 23 weeks, or from 25 for length, from rows
  checked only against RCPCH's archive.
"""

import hashlib
import json
import math
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

import uk90
import who
from client import Request
from common import fetch
from rdata import read_rda

NAME = "sitar"
FILE = "sitar.json"
SHA256 = "10f3d68362c580c113529bbfe03f5206035b00fc20c69f8a608e39e030542385"
TITLE = "Tim Cole's sitar, over UK-WHO from 26 weeks' gestation to 20 years (sitar 1.5.0)"
# Nothing is downloaded: the file is generated and committed, and the tables
# are the table checks' own (sources/uk90.py, sources/who.py).
SOURCES = []

NAMES = {"height": "height", "weight": "weight", "bmi": "BMI", "ofc": "head circumference"}
SITAR = {"height": "ht", "weight": "wt", "bmi": "bmi", "ofc": "head"}
BIRTH = date(2000, 1, 1)
GESTATIONS = [(weeks, days) for weeks in range(22, 45) for days in range(7)]

# UK-WHO's ages, as src/references/uk_who.rs gives them.
WEEKS_23, WEEKS_25, WEEKS_42 = -119 / 365.25, -105 / 365.25, 14 / 365.25
LAST_OFC = {"male": 18.0, "female": 17.0}
PRETERM, INFANT, CHILD, UK90_CHILD = "UK90 preterm", "WHO 2006 infant", "WHO 2006 child", "UK90 child"
# The first and last day of the WHO 2006 standard's rows that UK-WHO reads.
FIRST_WHO_DAY, LAST_WHO_DAY = 14, 1460
FIRST_SITAR_DAY = -98

# Both calculate in double precision, and the spline is R's own algorithm,
# so where their methods and rows agree their SDS differ only in the last
# bits, here by at most 1e-14. Where the methods differ, the SDS differ by
# at least 1e-10.
AGREE = 1e-12

# Each kind of difference, with how many the pinned file gives, and why. A
# different number fails the check.
KNOWN = {
    "interpolation": (
        17320,
        "between UK90's rows, before 2 weeks after term and from 4 years, where opengrowth, like rcpchgrowth, "
        "interpolates L, M, and S with the four-point Lagrange cubic, or linearly next to a table's first or last row, "
        "and sitar with a natural cubic spline through every row of the section",
    ),
    "daily rows": (
        6320,
        "from 2 weeks after term to 4 years, where opengrowth, like rcpchgrowth, reads the WHO 2006 standard's daily "
        "rows, and sitar interpolates between the weekly and monthly rows of the UK-WHO charts",
    ),
    "before 26 weeks": (
        490,
        "before 26 weeks' gestation, where ukwhopt has no rows, and opengrowth, like rcpchgrowth, gives SDS from 23 "
        "weeks, or from 25 for length",
    ),
}


@dataclass(frozen=True)
class Case:
    row: int
    measurement: str
    sex: str
    days: int
    value: float
    sds: float | None

    def label(self):
        return f"row {self.row} ({'boy' if self.sex == 'male' else 'girl'}, corrected day {self.days:,}), {NAMES[self.measurement]} {self.value}"


def load(path):
    """The file's settings, and its cases."""
    body = path.read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    if digest != SHA256:
        return None, digest, []

    def strict(constant):
        raise ValueError(f"{path.name}: {constant} is not JSON")

    doc = json.loads(body, parse_constant=strict)
    if doc["columns"] != ["measurement", "sex", "days", "value", "sds"]:
        raise ValueError(f"{path.name}: unexpected columns {doc['columns']}")
    return doc, digest, [Case(n, *r) for n, r in enumerate(doc["rows"], start=1)]


def gestation_for(case):
    """A gestation from which the case's corrected age is reached on or after
    the day of birth, varying from row to row."""
    for step in range(len(GESTATIONS)):
        weeks, days = GESTATIONS[(case.row + step) % len(GESTATIONS)]
        if 7 * weeks + days - 280 <= case.days:
            return weeks, days
    raise ValueError(f"{case.label()}: no gestation reaches this corrected age")


def request_for(case):
    weeks, days = gestation_for(case)
    observed = BIRTH + timedelta(days=case.days - (7 * weeks + days - 280))
    return Request("uk-who", case.sex, BIRTH.isoformat(), observed.isoformat(), case.measurement, case.value, (weeks, days))


# sitar's method.


def natural_spline(xs, ys):
    """The coefficients (b, c, d) of R's natural cubic spline through the
    points, as natural_spline() in R's stats/src/splines.c computes them,
    with its 1-based arrays."""
    n = len(xs)
    x, y = [0.0, *xs], [0.0, *ys]
    b, c, d = [0.0] * (n + 1), [0.0] * (n + 1), [0.0] * (n + 1)
    if n < 3:
        b[1] = (y[2] - y[1]) / (x[2] - x[1])
        b[2] = b[1]
        return b[1:], c[1:], d[1:]
    nm1 = n - 1
    d[1] = x[2] - x[1]
    c[2] = (y[2] - y[1]) / d[1]
    for i in range(2, n):
        d[i] = x[i + 1] - x[i]
        b[i] = 2.0 * (d[i - 1] + d[i])
        c[i + 1] = (y[i + 1] - y[i]) / d[i]
        c[i] = c[i + 1] - c[i]
    for i in range(3, n):
        t = d[i - 1] / b[i - 1]
        b[i] = b[i] - t * d[i - 1]
        c[i] = c[i] - t * c[i - 1]
    c[nm1] = c[nm1] / b[nm1]
    for i in range(n - 2, 1, -1):
        c[i] = (c[i] - d[i] * c[i + 1]) / b[i]
    c[1] = c[n] = 0.0
    # R's loop leaves its index at 1.
    b[1] = (y[2] - y[1]) / d[1] - d[1] * c[2]
    c[1] = 0.0
    d[1] = c[2] / d[1]
    b[n] = (y[n] - y[nm1]) / d[nm1] + d[nm1] * c[nm1]
    for i in range(2, n):
        b[i] = (y[i + 1] - y[i]) / d[i] - d[i] * (c[i + 1] + 2.0 * c[i])
        d[i] = (c[i + 1] - c[i]) / d[i]
        c[i] = 3.0 * c[i]
    c[n] = 0.0
    d[n] = 0.0
    return b[1:], c[1:], d[1:]


@dataclass(frozen=True)
class Part:
    """One part of a sitar table, between joins: its ages, and for each of L,
    M, and S its values and spline coefficients."""

    ages: list
    values: list
    coefficients: list

    def at(self, age):
        """L, M, and S at an age within the part, as R's spline_eval()
        evaluates a natural spline."""
        i = bisect_right(self.ages, age) - 1
        dx = age - self.ages[i]
        return tuple(y[i] + dx * (b[i] + dx * (c[i] + dx * d[i])) for y, (b, c, d) in zip(self.values, self.coefficients))


def sitar_parts(frame, measurement, sex):
    """ukwhopt's rows for a measurement and sex, without missing or repeated
    rows, split where an age repeats, as LMS2z() takes them."""
    columns = [f"{k}.{SITAR[measurement]}" for k in "LMS"]
    rows = []
    for i, years in enumerate(frame["years"]):
        if ("male" if str(frame["sex"][i]) in ("1", "1.0") else "female") != sex:
            continue
        row = (years, *(frame[c][i] for c in columns))
        if None not in row and row not in rows:
            rows.append(row)
    ends = [i for i in range(len(rows) - 1) if rows[i + 1][0] == rows[i][0]] + [len(rows) - 1]
    parts, start = [], 0
    for end in ends:
        part = rows[start:end + 1]
        ages = [r[0] for r in part]
        values = [[r[k] for r in part] for k in (1, 2, 3)]
        parts.append(Part(ages, values, [natural_spline(ages, v) for v in values]))
        start = end + 1
    return parts


def sitar_sds(value, parts, low, high, years):
    """sitar's SDS by its method (R/LMS2z.R), or None where it gives none:
    outside the table's ages, or where the measurement has no rows."""
    if years < low or years > high:
        return None
    lms = None
    for part in parts:
        if part.ages[0] <= years <= part.ages[-1]:
            lms = part.at(years)
    if lms is None:
        return None
    l, m, s = lms
    if l == 0:
        l = 1e-7
    return ((value / m) ** l - 1) / l / s


# opengrowth's method.


def cubic_lagrange(age, ages, values):
    """src/interpolation.rs, in its order of operations."""
    a0, a1, a2, a3 = ages
    v0, v1, v2, v3 = values
    tt0, tt1, tt2, tt3 = age - a0, age - a1, age - a2, age - a3
    t01, t02, t03 = a0 - a1, a0 - a2, a0 - a3
    t12, t13, t23 = a1 - a2, a1 - a3, a2 - a3
    return (
        v0 * tt1 * tt2 * tt3 / t01 / t02 / t03
        - v1 * tt0 * tt2 * tt3 / t01 / t12 / t13
        + v2 * tt0 * tt1 * tt3 / t02 / t12 / t23
        - v3 * tt0 * tt1 * tt2 / t03 / t13 / t23
    )


def linear(x, x_lo, x_hi, y_lo, y_hi):
    """src/interpolation.rs: numpy.interp's formula."""
    if x >= x_hi:
        return y_hi
    return (y_hi - y_lo) / (x_hi - x_lo) * (x - x_lo) + y_lo


@dataclass(frozen=True)
class Table:
    """One of opengrowth's tables: its rows' ages, those ages to 4 decimal
    places, and their L, M, and S."""

    ages: list
    rounded: list
    values: list

    @classmethod
    def of(cls, rows):
        rows = sorted(rows)
        return cls([a for a, _ in rows], [round(a, 4) for a, _ in rows], [v for _, v in rows])

    def lookup(self, age):
        """L, M, and S at an age, as src/table.rs looks them up, or None
        outside the rows."""
        ages, values = self.ages, self.values
        index = bisect_left(self.rounded, round(age, 4))
        if index < len(ages) and self.rounded[index] == round(age, 4):
            return values[index]
        index = max(bisect_left(ages, age) - 1, 0)
        if index + 1 >= len(ages) or age < ages[index]:
            return None
        if index >= 1 and index + 2 < len(ages):
            around = ages[index - 1:index + 3]
            return tuple(cubic_lagrange(age, around, [v[k] for v in values[index - 1:index + 3]]) for k in range(3))
        return tuple(linear(age, ages[index], ages[index + 1], values[index][k], values[index + 1][k]) for k in range(3))


def opengrowth_table(years, measurement, sex):
    """The table UK-WHO reads at a corrected age, or None where it gives no
    SDS, as src/references/uk_who.rs chooses. A whole day is never exactly
    2 years, where opengrowth clamps the age into the table."""
    if years < WEEKS_23 or years > 20.0:
        return None
    if (measurement == "height" and years < WEEKS_25) or (measurement == "bmi" and years < WEEKS_42):
        return None
    if measurement == "ofc" and years > LAST_OFC[sex]:
        return None
    if years < WEEKS_42:
        return PRETERM
    if years < 2.0:
        return INFANT
    if years < 4.0:
        return CHILD
    return UK90_CHILD


def opengrowth_sds(value, years, measurement, sex, tables):
    """opengrowth's SDS by its method (src/sds.rs, src/lms.rs), or None."""
    table = opengrowth_table(years, measurement, sex)
    if table is None:
        return None
    lms = tables[(table, measurement, sex)].lookup(years)
    if lms is None:
        return None
    l, m, s = lms
    return ((value / m) ** l - 1) / (l * s) if l != 0 else math.log(value / m) / s


def opengrowth_tables(frame, archive, daily):
    """{(table, measurement, sex): [(age, (L, M, S))]}: UK-WHO's tables from
    their owners' copies, as the table checks read them."""
    tables = {}
    for i, years in enumerate(frame["years"]):
        sex = "male" if str(frame["sex"][i]) in ("1", "1.0") else "female"
        if frame["origin"][i] != "British1990":
            continue
        for measurement, column in SITAR.items():
            lms = tuple(frame[f"{k}.{column}"][i] for k in "LMS")
            if None not in lms:
                tables.setdefault((PRETERM if years < 1 else UK90_CHILD, measurement, sex), []).append((years, lms))
    for (sex, measurement, key), (_, lms) in archive.items():
        weeks = round(key * 365.25 / 7) + 40
        if weeks < 26:
            tables[(PRETERM, measurement, sex)].append(((7 * weeks - 280) / 365.25, lms))
    for (publication, measurement, sex), rows in daily.items():
        if publication == "expanded":
            tables[(INFANT, measurement, sex)] = [(day / 365.25, lms) for day, lms in sorted(rows.items()) if day <= 730]
            tables[(CHILD, measurement, sex)] = [(day / 365.25, lms) for day, lms in sorted(rows.items()) if day > 730]
    return {key: Table.of(rows) for key, rows in tables.items()}


def kind_of(case):
    if case.days < FIRST_SITAR_DAY:
        return "before 26 weeks"
    if FIRST_WHO_DAY <= case.days <= LAST_WHO_DAY:
        return "daily rows"
    return "interpolation"


@dataclass
class Tally:
    agree: int = 0
    largest_agreeing: float = 0.0
    neither: int = 0
    known: Counter = field(default_factory=Counter)
    largest: dict = field(default_factory=dict)
    by_table: dict = field(default_factory=dict)
    residual: float = 0.0
    unexplained: list = field(default_factory=list)


def compare(cases, ours, expected):
    """`expected` holds each row's (sitar, opengrowth) by their methods."""
    tally = Tally()
    for case in cases:
        o, (theirs, model), kind = ours[case.row], expected[case.row], kind_of(case)
        where = case.label()
        if model is None:
            if o is not None:
                tally.unexplained.append(f"{where}: opengrowth {o!r}, where it should give none")
            elif case.sds is None:
                tally.neither += 1
            else:
                tally.unexplained.append(f"{where}: opengrowth gave no SDS, sitar {case.sds!r}")
            continue
        if o is None:
            tally.unexplained.append(f"{where}: opengrowth gave no SDS, where it should give {model!r}")
            continue
        if case.sds is None:
            if kind == "before 26 weeks" and abs(o - model) <= AGREE:
                tally.known[kind, case.measurement] += 1
            else:
                tally.unexplained.append(f"{where}: opengrowth {o!r}, where sitar gives none")
            continue
        difference = o - case.sds
        residual = abs(difference - (model - theirs))
        tally.residual = max(tally.residual, residual)
        if residual > AGREE:
            tally.unexplained.append(f"{where}: opengrowth {o!r}, sitar {case.sds!r}, where the difference should be {model - theirs:.3g}")
        elif abs(difference) <= AGREE:
            tally.agree += 1
            tally.largest_agreeing = max(tally.largest_agreeing, abs(difference))
        else:
            tally.known[kind, case.measurement] += 1
            tally.largest[kind] = max(tally.largest.get(kind, 0.0), abs(difference))
            table = opengrowth_table(case.days / 365.25, case.measurement, case.sex)
            overall, near = tally.by_table.get(table, (0.0, 0.0))
            tally.by_table[table] = (max(overall, abs(difference)), max(near, abs(difference)) if abs(case.sds) <= 2 else near)
    return tally


def self_test(cases, ours, expected):
    """Changing one of opengrowth's SDS by 1e-6 must add exactly that finding."""
    case = next(c for c in cases if ours[c.row] is not None and c.sds is not None and abs(ours[c.row] - c.sds) <= AGREE)
    changed = dict(ours)
    changed[case.row] = ours[case.row] + 1e-6
    before, after = compare(cases, ours, expected), compare(cases, changed, expected)
    added = [m for m in after.unexplained if m not in set(before.unexplained)]
    if len(after.unexplained) != len(before.unexplained) + 1 or len(added) != 1 or not added[0].startswith(case.label() + ":"):
        return f"changing {case.label()}'s SDS by 1e-6 should add exactly that finding, but added: " + ("; ".join(added) or "nothing")
    return None


def check(og, directory):
    """The lines to print, and the problems found."""
    doc, digest, cases = load(directory / FILE)
    if doc is None:
        return [], [f"{FILE} has SHA-256 {digest}, not the pinned {SHA256}: review the regenerated file, then update the digest"]
    packages = ", ".join(f"{name} {version}" for name, version in doc["packages"].items())
    lines = [f"{FILE}, generated by s/independent-vectors with {packages} in {doc['r']}, matching its pinned SHA-256"]
    uk90_directory = fetch(uk90.OWNER, uk90.SOURCES)
    frame = read_rda(uk90_directory / "ukwhopt.rda")["ukwhopt"]
    low, high = min(frame["years"]), max(frame["years"])
    parts = {(m, sex): sitar_parts(frame, m, sex) for m in SITAR for sex in ("male", "female")}
    tables = opengrowth_tables(frame, uk90.rcpch_archive(uk90_directory), who.load_who(fetch(who.OWNER, who.SOURCES)))

    problems, expected, method = [], {}, 0.0
    for case in cases:
        years = case.days / 365.25
        theirs = sitar_sds(case.value, parts[(case.measurement, case.sex)], low, high, years)
        if (theirs is None) != (case.sds is None):
            problems.append(f"{case.label()}: sitar gives {case.sds!r}, where its method gives {theirs!r}")
        elif theirs is not None:
            method = max(method, abs(theirs - case.sds))
        expected[case.row] = (theirs, opengrowth_sds(case.value, years, case.measurement, case.sex, tables))
    lines.append(f"sitar's SDS each equal its method, from the ukwhopt table the table checks read, to within {method:.2g}")
    if method > AGREE:
        problems.append(f"sitar's SDS differ from its method by up to {method:.3g}, beyond {AGREE:g}")

    requests = [request_for(c) for c in cases]
    refused = og.refused
    results = og.results(requests)
    refused = og.refused - refused
    ages = [(c, r.corrected_age) for c, r in zip(cases, results) if r.corrected_age != c.days / 365.25]
    for case, age in ages[:10]:
        problems.append(f"{case.label()}: opengrowth's corrected age is {age!r}, not {case.days / 365.25!r}")
    if len(ages) > 10:
        problems.append(f"and {len(ages) - 10:,} more corrected ages that are not the case's")
    ours = {c.row: r.corrected_sds for c, r in zip(cases, results)}

    problem = self_test(cases, ours, expected)
    if problem:
        problems.append(f"self-test failed: {problem}")
    else:
        lines.append("self-test: one SDS changed by 1e-6 gives exactly that finding")
    counts = Counter(c.measurement for c in cases)
    days = [c.days for c in cases]
    gestations = sorted(r.gestation for r in requests)
    lines.append(
        f"{len(cases):,} SDS, " + ", ".join(f"{n:,} of {NAMES[m]}" for m, n in counts.items())
        + f", at {len(set(days)):,} corrected ages from {min(days) / 365.25:.2f} to {max(days) / 365.25:.2f} years"
        + ", born at gestations from {}+{} to {}+{}".format(*gestations[0], *gestations[-1])
        + (f"; the API refused {refused:,}, and the CLI answered them" if refused else "")
    )
    if not ages:
        lines.append("opengrowth's corrected age is each case's, exactly")
    tally = compare(cases, ours, expected)
    lines.append(f"{tally.agree:,} agree to within {AGREE:g}, differing by at most {tally.largest_agreeing:.2g}, and neither gives an SDS for {tally.neither:,}")
    lines.append(f"known differences, each what its cause makes it to within {AGREE:g}, and at most {tally.residual:.2g} from it:")
    for kind, (count, reason) in KNOWN.items():
        found_counts = {m: n for (k, m), n in tally.known.items() if k == kind}
        found = sum(found_counts.values())
        if found:
            each = ", ".join(f"{n:,} {NAMES[m]}" for m, n in found_counts.items())
            largest = f", differing by at most {tally.largest[kind]:.2g}" if kind in tally.largest else ""
            lines.append(f"  {reason}: {found:,} ({each}){largest}")
        if found != count:
            problems.append(f"{found:,} known differences of the kind {kind!r}, where KNOWN expects {count:,}")
    lines.append("the largest of them by opengrowth's table, and within 2 SD of the median:")
    for table in (PRETERM, INFANT, CHILD, UK90_CHILD):
        if table in tally.by_table:
            overall, near = tally.by_table[table]
            lines.append(f"  {table}: {overall:.2g}, and {near:.2g}")
    return lines, problems + tally.unexplained
