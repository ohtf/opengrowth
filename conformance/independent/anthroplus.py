# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""WHO's anthroplus's SDS for the WHO 2007 growth reference (R63). Run by check.py.

anthroplus is WHO's R package for its 2007 growth reference, for children
and adolescents from 5 to 19 years. It gives SDS to 2 decimal places, so
s/independent-vectors runs generators/anthroplus.R in a pinned container,
which installs anthroplus 1.1.0 and anthro 1.1.0 from a dated package
snapshot, calls the functions anthroplus_zscores() calls before it rounds,
and writes their SDS unrounded to anthroplus.json, beside this file. The
file is pinned by SHA-256 here, so a regenerated file is checked against
only once its new digest has been reviewed and committed.

The file covers every month of the reference: for each sex and measurement,
the day nearest each whole and each half month, from 61 months to the last,
with measurements at SDS from -5 to 5, as WHO's SD tables place them; every
day from 1,827 to 1,856; and three days in the month after each
measurement's last. opengrowth is run on each, born on 2000-01-01 at term,
with the WHO reference.

Where both use the 2007 reference, both interpolate L, M, and S linearly
between its monthly rows, and both use WHO's restricted method beyond 3 SD
for weight and BMI, so they must agree to within AGREE, which allows for
opengrowth's table giving its ages in years to 10 decimal places. The check
calculates each SDS by both methods from WHO's own tables, the anthroplus
files the table checks compare opengrowth's with: anthroplus's SDS must
equal its method's, and opengrowth's must differ from anthroplus's by the
difference between the two calculations, to within AGREE. Two kinds of
difference are listed in KNOWN:

- Days 1,827 to 1,856. anthroplus uses the 2007 reference from 60 months,
  1,826.25 days, though the reference's published tables begin at 61, where
  opengrowth, like rcpchgrowth, uses the daily rows of the 2006 standard,
  which WHO publishes to 1,856 days (docs/background/who.md). opengrowth's
  SDS is calculated from WHO's expanded tables of the standard. The two
  differ at 5 years, so the SDS do, by up to 0.15 within 2 SD of the median.
- After the reference's last month. anthroplus gives SDS until 229 months
  for height and BMI, and 121 for weight, from a copy of the last month's
  row, which the check confirms; opengrowth, like rcpchgrowth, gives none
  after 19 years, or for weight after 10.
"""

import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

import who
from client import Request
from common import fetch

NAME = "anthroplus"
FILE = "anthroplus.json"
SHA256 = "15a1a499054284b51b54cb597785486241819cbf65d41e0fb37b132ee209fa8f"
TITLE = "WHO's anthroplus, over the WHO 2007 reference (anthroplus 1.1.0)"
# Nothing is downloaded: the file is generated and committed, and WHO's
# tables are the table checks' own (sources/who.py).
SOURCES = []

NAMES = {"height": "height", "weight": "weight", "bmi": "BMI"}
BIRTH = date(2000, 1, 1)
DAYS_IN_MONTH = 30.4375
# The last day of the 2006 standard's daily rows, which opengrowth uses.
LAST_DAILY_ROW = 1856
# opengrowth's last age for each measurement, in years.
LAST_AGE = {"height": 19.0, "weight": 10.0, "bmi": 19.0}
RESTRICTED = {"weight", "bmi"}
# opengrowth's 2007 table gives its ages in years to 10 decimal places, which
# moves an interpolated SDS by up to 6e-11 here.
AGREE = 1e-9

# Each kind of difference, with how many the pinned file gives, and why. A
# different number fails the check.
KNOWN = {
    "2006 standard": (
        1980,
        "days 1,827 to 1,856, where anthroplus uses the 2007 reference from 60 months, though its published tables begin "
        "at 61, and opengrowth, like rcpchgrowth, the daily rows of the 2006 standard, which WHO publishes to 1,856 days",
    ),
    "after the end": (
        198,
        "after the reference's last month, where anthroplus gives an SDS from a copy of the last month's row until 229 "
        "months, or 121 for weight, and opengrowth, like rcpchgrowth, gives none after 19 years, or for weight after 10",
    ),
}


@dataclass(frozen=True)
class Case:
    row: int
    measurement: str
    sex: str
    days: int
    value: float
    sds: float

    def label(self):
        return f"row {self.row} ({'boy' if self.sex == 'male' else 'girl'}, day {self.days:,}), {NAMES[self.measurement]} {self.value}"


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


def lms_sds(x, l, m, s):
    return ((x / m) ** l - 1) / (l * s)


def restricted_sds(x, l, m, s):
    """WHO's restricted method: beyond 3 SD, each further SD is the distance from 2 to 3 SD."""
    z = lms_sds(x, l, m, s)

    def at(k):
        return m * (1 + l * s * k) ** (1 / l)

    if z > 3:
        return 3 + (x - at(3)) / (at(3) - at(2))
    if z < -3:
        return -3 + (x - at(-3)) / (at(-2) - at(-3))
    return z


def sds(measurement, x, lms):
    return (restricted_sds if measurement in RESTRICTED else lms_sds)(x, *lms)


def between(lo, hi, t):
    return tuple(a + t * (b - a) for a, b in zip(lo, hi))


def anthroplus_sds(case, months_table):
    """anthroplus's SDS by its method (R/zscores.R): L, M, and S interpolated
    linearly between the whole months either side of the age in months."""
    months = case.days / DAYS_IN_MONTH
    low = math.trunc(months)
    lms = months_table[low] if months == low else between(months_table[low], months_table[low + 1], months - low)
    return sds(case.measurement, case.value, lms)


def opengrowth_sds(case, months_table, daily_table):
    """opengrowth's SDS by its method (src/sds.rs, src/table.rs), from WHO's
    tables, or None where it gives none: the 2006 standard's daily row to
    1,856 days, and then the 2007 reference's monthly rows, interpolated
    linearly between the months either side, unless the age is a month's to
    4 decimal places of a year."""
    age = case.days / 365.25
    if age > LAST_AGE[case.measurement]:
        return None
    if case.days <= LAST_DAILY_ROW:
        return sds(case.measurement, case.value, daily_table[case.days])
    month = round(age * 12)
    if round(month / 12, 4) == round(age, 4):
        return sds(case.measurement, case.value, months_table[month])
    low = math.floor(age * 12)
    t = (age - low / 12) / ((low + 1) / 12 - low / 12)
    return sds(case.measurement, case.value, between(months_table[low], months_table[low + 1], t))


def kind_of(case):
    if case.days / 365.25 > LAST_AGE[case.measurement]:
        return "after the end"
    if case.days <= LAST_DAILY_ROW:
        return "2006 standard"
    return None


@dataclass
class Tally:
    agree: int = 0
    largest_agreeing: float = 0.0
    known: Counter = field(default_factory=Counter)
    largest: dict = field(default_factory=dict)
    residual: float = 0.0
    unexplained: list = field(default_factory=list)


def compare(cases, ours, expected):
    """`expected` holds each row's (anthroplus, opengrowth) by their methods."""
    tally = Tally()
    for case in cases:
        o, (theirs, model), kind = ours[case.row], expected[case.row], kind_of(case)
        where = case.label()
        if model is None:
            if o is None:
                tally.known[kind, case.measurement] += 1
            else:
                tally.unexplained.append(f"{where}: opengrowth {o!r}, where it should give none")
            continue
        if o is None:
            tally.unexplained.append(f"{where}: opengrowth gave no SDS, anthroplus {case.sds!r}")
            continue
        difference = o - case.sds
        residual = abs(difference - (model - theirs))
        tally.residual = max(tally.residual, residual)
        if residual > AGREE:
            tally.unexplained.append(f"{where}: opengrowth {o!r}, anthroplus {case.sds!r}, where the difference should be {model - theirs:.3g}")
        elif abs(difference) <= AGREE:
            tally.agree += 1
            tally.largest_agreeing = max(tally.largest_agreeing, abs(difference))
        elif kind is None:
            tally.unexplained.append(f"{where}: opengrowth {o!r}, anthroplus {case.sds!r}")
        else:
            tally.known[kind, case.measurement] += 1
            tally.largest[kind] = max(tally.largest.get(kind, 0.0), abs(difference))
    return tally


def self_test(cases, ours, expected):
    """Changing one of opengrowth's SDS by 1e-6 must add exactly that finding."""
    case = next(c for c in cases if kind_of(c) is None and ours[c.row] is not None)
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
    tables = who.load_who(fetch(who.OWNER, who.SOURCES))
    months_tables = {(m, sex): tables[("anthroplus", m, sex)] for m in NAMES for sex in ("male", "female")}
    daily_tables = {(m, sex): tables[("expanded", m, sex)] for m in NAMES for sex in ("male", "female")}
    problems = []
    for (m, sex), table in months_tables.items():
        last = round(LAST_AGE[m] * 12)
        if max(table) != last + 1 or table[last + 1] != table[last]:
            problems.append(f"anthroplus's {NAMES[m]} table for {sex}s does not end with a copy of its {last}-month row, as KNOWN says")

    expected, method = {}, 0.0
    for case in cases:
        key = (case.measurement, case.sex)
        theirs = anthroplus_sds(case, months_tables[key])
        method = max(method, abs(theirs - case.sds))
        expected[case.row] = (theirs, opengrowth_sds(case, months_tables[key], daily_tables[key]))
    lines.append(f"anthroplus's SDS each equal its method, from the anthroplus tables the table checks read, to within {method:.2g}")
    if method > AGREE:
        problems.append(f"anthroplus's SDS differ from its method by up to {method:.3g}, beyond {AGREE:g}")

    requests = [Request("who", c.sex, BIRTH.isoformat(), (BIRTH + timedelta(days=c.days)).isoformat(), c.measurement, c.value) for c in cases]
    refused = og.refused
    ours = dict(zip((c.row for c in cases), og.sds(requests)))
    refused = og.refused - refused

    problem = self_test(cases, ours, expected)
    if problem:
        problems.append(f"self-test failed: {problem}")
    else:
        lines.append("self-test: one SDS changed by 1e-6 gives exactly that finding")
    counts = Counter(c.measurement for c in cases)
    days = [c.days for c in cases]
    lines.append(
        f"{len(cases):,} SDS, " + ", ".join(f"{n:,} of {NAMES[m]}" for m, n in counts.items())
        + f", at {len(set(days)):,} ages from {min(days) / 365.25:.2f} to {max(days) / 365.25:.2f} years"
        + (f"; the API refused {refused:,}, and the CLI answered them" if refused else "")
    )
    tally = compare(cases, ours, expected)
    lines.append(f"{tally.agree:,} agree to within {AGREE:g}, differing by at most {tally.largest_agreeing:.2g}")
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
    near = [abs(ours[c.row] - c.sds) for c in cases if kind_of(c) == "2006 standard" and ours[c.row] is not None and abs(c.sds) <= 2]
    if near:
        lines.append(f"  of the first kind, the {len(near):,} within 2 SD of the median differ by at most {max(near):.2g}")
    return lines, problems + tally.unexplained
