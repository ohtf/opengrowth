# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""CDC's own SAS program's SDS for 10,000 children (R63). Run by check.py.

CDC publishes a SAS program that calculates SDS on its 2000 growth charts,
with its extended method of 2022 for BMI above the 95th centile. cdcanthro,
CDC's R package for the same charts, tests itself against that program's
results for the measurements of 10,000 children aged 3.6 to 20 years, which
it keeps as tests/testthat/fixtures/sas_cdc.csv. opengrowth is run on every
child with the CDC reference: born on 2000-01-01 at term, and measured the
child's age later, which is a whole number of days in months of 30.4375 days.

The two calculate differently in four ways, so the check calculates each SDS
both ways from CDC's own tables, and opengrowth's SDS must differ from the
program's by the difference between the two calculations, to within 1e-8.
That allows for opengrowth's CDC tables giving their ages in years to 8
decimal places, which moves an interpolated SDS by up to 4e-9 here. The four:

- Interpolation. CDC's program interpolates L, M, and S linearly between the
  tables' half-month ages. opengrowth, like rcpchgrowth, interpolates weight
  and height cubically, through the two ages either side.
- The log form. Where |L| < 0.01, CDC's program uses log(X / M) / S, which
  approximates the LMS formula there; opengrowth uses it only where L is 0.
- 240 months. CDC's program's 240-month weight rows, as cdcanthro copies
  them, differ from those in CDC's weight file, which opengrowth's equal, so
  weights from 239.5 to 240 months differ. The check requires its other rows
  to equal CDC's files.
- The 95th centile. For BMI above it, CDC's program takes the 95th centile at
  SDS 1.6449, the inverse normal of 0.95, as the 95th centiles in CDC's 2022
  extended BMI file do, and calculates sigma at the child's age from the
  quadratic in age that cdcanthro uses (R/cdc_z.R). opengrowth, like
  rcpchgrowth, takes it at SDS 1.645 (spec/standard.md section 6.2), and
  interpolates sigma linearly between that file's half-month values.
"""

import bisect
import csv
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import NormalDist

import cdc
from client import Request
from common import SEXES, Source, fetch
from rdata import read_rda

NAME = "cdcanthro"
COMMIT = "eb1ec5e2c571cba1e7e577f17a7f8a74263dc097"
BASE = f"https://raw.githubusercontent.com/CDC-DNPAO/cdcanthro/{COMMIT}/"
TITLE = f"CDC's SAS program, on cdcanthro's 10,000 test children (cdcanthro at {COMMIT[:7]})"
SOURCES = [
    Source("sas_cdc.csv", "2822a87f29f35149176b845394a1de3efbe5d9d74c72fc2cd5acb02767f59928", BASE + "tests/testthat/fixtures/sas_cdc.csv"),
    Source("cdc_ref_data.rda", "d9346af08c6debd467cfc3f8dba4c8e2f093580942d052e6fd89d2c672c09996", BASE + "data/cdc_ref_data.rda"),
]

# Each measurement: the test file's columns for it and for CDC's program's
# SDS, CDC's file of its LMS values, and cdcanthro's prefix for them.
MEASUREMENTS = {
    "weight": ("wt", "sas_waz", "wtage.csv", "w"),
    "height": ("ht", "sas_haz", "statage.csv", "h"),
    "bmi": ("bmi", "sas_bmiz", "bmiagerev.csv", "b"),
}
NAMES = {"weight": "weight", "height": "height", "bmi": "BMI"}
BIRTH = date(2000, 1, 1)
DAYS_IN_MONTH = 30.4375
AGREE = 1e-8
NORMAL = NormalDist()
# Where CDC's program's tables, as cdcanthro copies them, differ from CDC's
# files: (measurement, sex, months).
PROGRAM_ROWS = {("weight", "male", 240.0), ("weight", "female", 240.0)}

# Each kind of difference, with how many the pinned test file gives, and why.
# A different number fails the check.
KNOWN = {
    "interpolation": (
        19853,
        "weight and height between the tables' half-month ages, interpolated linearly by CDC's program and cubically by "
        "opengrowth, like rcpchgrowth",
    ),
    "log form": (23, "height where |L| < 0.01, at which CDC's program approximates the LMS formula by log(X / M) / S"),
    "240 months": (60, "weight from 239.5 to 240 months, where CDC's program's 240-month row differs from CDC's weight file's, which opengrowth's equals"),
    "95th centile": (
        2346,
        "BMI above the 95th centile, which opengrowth, like rcpchgrowth, takes at SDS 1.645 rather than CDC's 1.6449 "
        "(spec/standard.md section 6.2), and for which it interpolates sigma, where CDC's program calculates it at each age",
    ),
}


@dataclass(frozen=True)
class Child:
    row: int
    sex: str
    months: float
    days: int
    values: dict
    sas: dict

    def label(self):
        return f"child {self.row} ({'boy' if self.sex == 'male' else 'girl'}, {self.months:.3f} months)"


def load_children(path):
    children = []
    with open(path, newline="") as f:
        for row, r in enumerate(csv.DictReader(f), start=1):
            months = float(r["agemos"])
            days = round(months * DAYS_IN_MONTH)
            if abs(months * DAYS_IN_MONTH - days) > 1e-6:
                raise ValueError(f"{path.name}, child {row}: {months} months is not a whole number of days")
            values = {m: float(r[column]) for m, (column, _, _, _) in MEASUREMENTS.items()}
            sas = {m: float(r[column]) for m, (_, column, _, _) in MEASUREMENTS.items()}
            children.append(Child(row, {"1": "male", "2": "female"}[r["sex"]], months, days, values, sas))
    return children


def file_tables(directory):
    """CDC's own LMS files: {(measurement, sex): [(months, L, M, S)]}, and
    each sex's sigma from its 2022 extended BMI file: {sex: [(months, sigma)]}."""
    tables = {}
    for measurement, (_, _, name, _) in MEASUREMENTS.items():
        rows = cdc.cdc_file(directory / name)
        for sex in SEXES:
            tables[measurement, sex] = sorted((months, v["l"], v["m"], v["s"]) for (s, months), v in rows.items() if s == sex)
    extended = cdc.cdc_file(directory / "bmi-age-2022.csv")
    sigma = {sex: sorted((months, v["sigma"]) for (s, months), v in extended.items() if s == sex) for sex in SEXES}
    return tables, sigma


def program_tables(path):
    """CDC's program's LMS values, as cdcanthro copies them, in the same form."""
    frame = read_rda(path)["cdc_ref_data"]
    tables = {}
    for i, months in enumerate(frame["age"]):
        sex = "male" if frame["sexn"][i] == 1 else "female"
        for measurement, (_, _, _, p) in MEASUREMENTS.items():
            tables.setdefault((measurement, sex), []).append((months, frame[p + "l"][i], frame[p + "m"][i], frame[p + "s"][i]))
    return {key: sorted(rows) for key, rows in tables.items()}


def table_differences(program, files):
    """The rows, (measurement, sex, months), at which both give values and
    they differ, and how many rows both give."""
    differ, shared = set(), 0
    for key, rows in program.items():
        theirs = {r[0]: r[1:] for r in files[key]}
        for months, *values in rows:
            if months in theirs:
                shared += 1
                if any(abs(a - b) > 1e-12 * max(1.0, abs(b)) for a, b in zip(values, theirs[months])):
                    differ.add((*key, months))
    return differ, shared


def interpolate(nodes, months, cubic):
    """The values at `months` from rows [(months, value, ...)]: the row's own at
    one of its ages, and otherwise interpolated linearly between the rows
    either side, or, where `cubic` and there are two either side, by the cubic
    through those four."""
    i = bisect.bisect_right([n[0] for n in nodes], months) - 1
    if i < 0 or i + 1 >= len(nodes):
        raise ValueError(f"{months} months is outside the table")
    if nodes[i][0] == months:
        return nodes[i][1:]
    if cubic and i >= 1 and i + 2 < len(nodes):
        points = nodes[i - 1:i + 3]
        weights = [math.prod((months - q[0]) / (p[0] - q[0]) for q in points if q is not p) for p in points]
        return tuple(sum(w * p[k] for w, p in zip(weights, points)) for k in range(1, len(points[0])))
    (a, *lo), (b, *hi) = nodes[i], nodes[i + 1]
    t = (months - a) / (b - a)
    return tuple(p + t * (q - p) for p, q in zip(lo, hi))


def lms_sds(x, L, M, S, log_below=0.0):
    if L == 0 or abs(L) < log_below:
        return math.log(x / M) / S
    return ((x / M) ** L - 1) / (L * S)


def sigma_at(sex, years):
    """CDC's sigma for its extended BMI method at an age in years, from the
    quadratic in age that cdcanthro uses (R/cdc_z.R), rounded as it rounds it."""
    if sex == "male":
        return round(0.3728 + 0.5196 * years - 0.0091 * years**2, 8)
    return round(0.8334 + 0.3712 * years - 0.0011 * years**2, 8)


def program_sds(measurement, child, tables, log_below=0.01):
    """CDC's program's SDS, as cdcanthro reproduces it, and why it differs
    from opengrowth's method, if it does. The program uses log(X / M) / S
    where |L| < 0.01; cdcanthro 0.1.2 uses the LMS formula at every L, as
    log_below=0 does (cdcanthro.py)."""
    L, M, S = interpolate(tables[measurement, child.sex], child.months, cubic=False)
    z = lms_sds(child.values[measurement], L, M, S, log_below=log_below)
    if measurement == "bmi" and NORMAL.cdf(z) >= 0.95:
        p95 = M * (1 + L * S * NORMAL.inv_cdf(0.95)) ** (1 / L)
        sigma = sigma_at(child.sex, child.months / 12)
        centile = 90 + 10 * NORMAL.cdf((child.values[measurement] - p95) / sigma)
        return (NORMAL.inv_cdf(centile / 100) if centile < 100 else 8.21), "95th centile"
    if measurement == "height" and abs(L) < log_below:
        return z, "log form"
    if measurement == "weight" and child.months > 239.5:
        return z, "240 months"
    return z, (None if measurement == "bmi" else "interpolation")


def opengrowth_sds(measurement, child, tables, sigmas):
    """opengrowth's SDS by its own method (src/sds.rs, src/table.rs), from CDC's files."""
    months = child.days / 365.25 * 12
    x = child.values[measurement]
    L, M, S = interpolate(tables[measurement, child.sex], months, cubic=measurement != "bmi")
    if measurement == "bmi":
        p95 = M * (1 + L * S * 1.645) ** (1 / L)
        if x > p95:
            (sigma,) = interpolate(sigmas[child.sex], months, cubic=False)
            return NORMAL.inv_cdf((NORMAL.cdf((x - p95) / sigma) * 10 + 90) / 100), "95th centile"
    return lms_sds(x, L, M, S), None


@dataclass
class Tally:
    agree: int = 0
    largest_agreeing: float = 0.0
    known: Counter = field(default_factory=Counter)
    largest: dict = field(default_factory=dict)
    residual: float = 0.0
    unexplained: list = field(default_factory=list)


def compare(children, ours, expected):
    """`expected` holds each SDS's (program, opengrowth, kind) by the models."""
    tally = Tally()
    for child in children:
        for measurement in MEASUREMENTS:
            o, sas = ours[child.row, measurement], child.sas[measurement]
            program, model, kind = expected[child.row, measurement]
            where = f"{child.label()}, {NAMES[measurement]}"
            if o is None:
                tally.unexplained.append(f"{where}: opengrowth gave no SDS, CDC's program {sas!r}")
                continue
            difference = o - sas
            residual = abs(difference - (model - program))
            tally.residual = max(tally.residual, residual)
            if residual > AGREE:
                tally.unexplained.append(f"{where}: opengrowth {o!r}, CDC's program {sas!r}, where the difference should be {model - program:.3g}")
            elif abs(difference) <= AGREE:
                tally.agree += 1
                tally.largest_agreeing = max(tally.largest_agreeing, abs(difference))
            elif kind is None:
                tally.unexplained.append(f"{where}: opengrowth {o!r}, CDC's program {sas!r}")
            else:
                tally.known[kind, measurement] += 1
                tally.largest[kind] = max(tally.largest.get(kind, 0.0), abs(difference))
    return tally


def self_test(children, ours, expected):
    """Changing one of opengrowth's SDS by 1e-6 must add exactly that finding."""
    key = next(k for k, (_, _, kind) in expected.items() if kind == "interpolation")
    changed = dict(ours)
    changed[key] = ours[key] + 1e-6
    label = next(f"{c.label()}, {NAMES[key[1]]}: " for c in children if c.row == key[0])
    before, after = compare(children, ours, expected), compare(children, changed, expected)
    added = [m for m in after.unexplained if m not in set(before.unexplained)]
    if len(after.unexplained) != len(before.unexplained) + 1 or len(added) != 1 or not added[0].startswith(label):
        return f"changing {label.rstrip(': ')}'s SDS by 1e-6 should add exactly that finding, but added: " + ("; ".join(added) or "nothing")
    return None


def check(og, directory):
    """The lines to print, and the problems found."""
    children = load_children(directory / "sas_cdc.csv")
    files, sigmas = file_tables(fetch(cdc.OWNER, cdc.SOURCES))
    program = program_tables(directory / "cdc_ref_data.rda")
    problems = []
    differ, shared = table_differences(program, files)
    line = f"CDC's program's L, M, and S, as cdcanthro copies them, equal CDC's files in {shared - len(differ):,} of the {shared:,} rows both give"
    lines = [line + (", all but the 2 rows of weight at 240 months" if differ == PROGRAM_ROWS else "")]
    if differ != PROGRAM_ROWS:
        problems.append(f"CDC's program's rows differ from CDC's files at {sorted(differ)}, where PROGRAM_ROWS lists {sorted(PROGRAM_ROWS)}")

    requests, keys, expected = [], [], {}
    for child in children:
        observed = BIRTH + timedelta(days=child.days)
        for measurement in MEASUREMENTS:
            keys.append((child.row, measurement))
            requests.append(Request("cdc", child.sex, BIRTH.isoformat(), observed.isoformat(), measurement, child.values[measurement]))
            z_program, why = program_sds(measurement, child, program)
            z_model, why_model = opengrowth_sds(measurement, child, files, sigmas)
            expected[child.row, measurement] = (z_program, z_model, why or why_model)
    refused = og.refused
    ours = dict(zip(keys, og.sds(requests)))
    refused = og.refused - refused

    problem = self_test(children, ours, expected)
    if problem:
        problems.append(f"self-test failed: {problem}")
    else:
        lines.append("self-test: one SDS changed by 1e-6 gives exactly that finding")
    ages = [c.months / 12 for c in children]
    lines.append(
        f"{len(children):,} children aged {min(ages):.1f} to {max(ages):.1f} years: {len(requests):,} SDS of weight, height, and BMI"
        + (f"; the API refused {refused:,}, and the CLI answered them" if refused else "")
    )
    tally = compare(children, ours, expected)
    lines.append(f"{tally.agree:,} agree to within 1e-8, differing by at most {tally.largest_agreeing:.2g}")
    lines.append(f"known differences, each what its cause makes it to within 1e-8, and at most {tally.residual:.2g} from it:")
    for kind, (count, reason) in KNOWN.items():
        counts = {m: n for (k, m), n in tally.known.items() if k == kind}
        found = sum(counts.values())
        if found:
            each = ", ".join(f"{n:,} {NAMES[m]}" for m, n in counts.items())
            lines.append(f"  {reason}: {found:,} ({each}), differing by at most {tally.largest[kind]:.2g}")
        if found != count:
            problems.append(f"{found:,} known differences of the kind {kind!r}, where KNOWN expects {count:,}")
    return lines, problems + tally.unexplained
