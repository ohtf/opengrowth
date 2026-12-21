# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The external audit's 26,122 cases against WHO's anthro (R63). Run by check.py.

James Byrne's Growth Z-Score Audit (growth-zscore-audit) ran open-source
implementations of the WHO Child Growth Standards over 26,122 test cases,
weighted to where they tend to go wrong: near SD cut-offs, at the switch
from length to height, at the ends of the tables, at half days, and at
extreme values. Its cases and results are CC BY 4.0, and its results include
those of WHO's own R package, anthro 1.1.0, and of rcpchgrowth 4.6.6.

opengrowth is run on every case as the audit ran rcpchgrowth: born on
2000-01-01 at term, measured the case's age in days later, rounded half up as
anthro rounds it, with the WHO reference; weight, length or height, BMI from
them, and head circumference. Its SDS must agree with anthro's, which anthro
gives to 2 decimal places, to within 0.005. They are also compared with
rcpchgrowth's, which are not independent, but show that the audit's findings
for rcpchgrowth hold for opengrowth too; there they must agree to within
1e-9, the tolerance in spec/standard.md section 5.2.
"""

import csv
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from client import Request
from common import Source

NAME = "growth-zscore-audit"
COMMIT = "31ce2cd7957a42b6767cf7ff51514bb09d34058b"
BASE = f"https://raw.githubusercontent.com/Frostbyrne/growth-zscore-audit/{COMMIT}/"
TITLE = f"The external audit's cases (growth-zscore-audit at {COMMIT[:7]})"
SOURCES = [
    Source("cases.csv", "66bc5c1d39205332b3961e9481f54188b1cc1468b865871978bc47853db70b80", BASE + "cases/cases.csv"),
    Source("r-anthro.csv", "e32f11dda0474d7da31bb7326007208d2eaacb8d13139a2c8dd6847e8ce2431f", BASE + "results/r-anthro.csv"),
    Source("py-rcpchgrowth.csv", "29c3a332b59021c83f6ad2c1d102da3893c86adce87f0b830c764f45ecfd2e6a", BASE + "results/py-rcpchgrowth.csv"),
]

# The audit's columns, with the measurement each is an SDS of, and its name.
INDICATORS = {"waz": "weight", "haz": "height", "baz": "bmi", "hcz": "ofc"}
NAMES = {"waz": "weight", "haz": "length or height", "baz": "BMI", "hcz": "head circumference"}
BIRTH = date(2000, 1, 1)
# anthro's days in a month, and WHO's difference between length and height.
DAYS_IN_MONTH = 30.4375
CONVERSION = 0.7
# Half a unit in anthro's second decimal place, and the rounding of a double.
ANTHRO_TOLERANCE = 0.005 + 1e-9
RCPCHGROWTH_TOLERANCE = 1e-9

# Each kind of difference, with how many the pinned cases give, and why. A
# different number fails the check.
KNOWN = {
    "position": (
        1702,
        "measured lying from 2 years, or standing before 2 years from 9 months, which anthro converts by 0.7 cm and "
        "opengrowth cannot, as it takes no measuring position (R60); each agrees with anthro once converted",
    ),
    "anthro-age": (2052, "from 60.0 months, 1,826.25 days, where anthro gives none, though WHO's tables go to 1,856 days"),
    "oedema": (234, "weight and BMI with oedema, where anthro gives none; opengrowth, like rcpchgrowth, takes no oedema"),
    "not-positive": (7, "a measurement of zero or less, where rcpchgrowth gives an SDS and opengrowth none (spec/standard.md section 6.3)"),
}
# Requests that the API refuses, and the CLI answers (client.py).
REFUSED = 1184


@dataclass(frozen=True)
class Case:
    id: str
    tag: str
    sex: str
    age: str
    day: int
    weight: float
    lenhei: float
    measure: str
    oedema: str
    headc: float

    def label(self):
        return f"case {self.id} ({self.tag})"

    def months(self):
        return float(self.age) / DAYS_IN_MONTH


def number(text):
    text = (text or "").strip()
    return float(text) if text and text != "NA" else None


def load_cases(path):
    cases = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            age = r["age_days"].strip()
            day = int(Decimal(age).quantize(Decimal(1), rounding=ROUND_HALF_UP)) if age else None
            sex = {"1": "male", "2": "female"}.get(r["sex"].strip())
            cases.append(Case(r["id"], r["tag"], sex, age, day, number(r["weight_kg"]), number(r["lenhei_cm"]), r["measure"].strip(), r["oedema"].strip(), number(r["headc_cm"])))
    return cases


def load_results(path):
    """An implementation's SDS by (case, indicator)."""
    with open(path, newline="") as f:
        return {(r["id"], c): number(r[c]) for r in csv.DictReader(f) for c in INDICATORS}


def measurements(case, lenhei):
    """A case's measurements by indicator, with length or height `lenhei`."""
    found = {"waz": case.weight, "haz": lenhei, "hcz": case.headc}
    # BMI as the audit calculated it for rcpchgrowth.
    if case.weight is not None and lenhei:
        found["baz"] = case.weight / (lenhei / 100.0) ** 2
    return {k: v for k, v in found.items() if v is not None}


def converted(case):
    """A case's length or height converted where anthro converts it: lying
    from day 731, and standing before it from 9 months. Otherwise None."""
    if case.lenhei is None or case.day is None:
        return None
    if case.measure == "l" and case.day >= 731:
        return case.lenhei - CONVERSION
    if case.measure == "h" and case.day < 731 and case.months() >= 9:
        return case.lenhei + CONVERSION
    return None


def run(og, cases):
    """opengrowth's SDS for every case as given, and for every case whose
    length or height anthro converts, once converted."""
    keys, requests = [], []

    def ask(kind, case, indicator, value):
        observed = BIRTH + timedelta(days=case.day)
        keys.append((kind, case.id, indicator))
        requests.append(Request("who", case.sex, BIRTH.isoformat(), observed.isoformat(), INDICATORS[indicator], value))

    for case in cases:
        if case.sex is None or case.day is None:
            continue
        for indicator, value in measurements(case, case.lenhei).items():
            ask("as given", case, indicator, value)
        lenhei = converted(case)
        if lenhei is not None:
            for indicator, value in measurements(case, lenhei).items():
                if indicator in ("haz", "baz"):
                    ask("converted", case, indicator, value)
    found = {"as given": {}, "converted": {}}
    for (kind, id, indicator), sds in zip(keys, og.sds(requests)):
        found[kind][(id, indicator)] = sds
    return found["as given"], found["converted"]


@dataclass
class Tally:
    """How opengrowth's SDS compare with one implementation's."""

    agree: int = 0
    identical: int = 0
    largest: float = 0.0
    known: Counter = field(default_factory=Counter)
    unexplained: list = field(default_factory=list)


def against_anthro(cases, ours, conv, anthro):
    tally = Tally()
    for case in cases:
        for indicator in INDICATORS:
            key = (case.id, indicator)
            o, a, c = ours.get(key), anthro[key], conv.get(key)
            if o is None and a is None:
                continue
            if o is not None and a is not None:
                if abs(o - a) <= ANTHRO_TOLERANCE:
                    tally.agree += 1
                    tally.largest = max(tally.largest, abs(o - a))
                    continue
                if c is not None and abs(c - a) <= ANTHRO_TOLERANCE:
                    tally.known["position", indicator] += 1
                    continue
            elif o is not None and case.months() >= 60:
                tally.known["anthro-age", indicator] += 1
                continue
            elif o is not None and indicator in ("waz", "baz") and case.oedema == "y":
                tally.known["oedema", indicator] += 1
                continue
            also = f", or {c!r} converted" if c is not None else ""
            tally.unexplained.append(f"{case.label()}, {indicator}: opengrowth {o!r}{also}, anthro {a!r}")
    return tally


def against_rcpchgrowth(cases, ours, rcpch):
    tally = Tally()
    for case in cases:
        given = measurements(case, case.lenhei)
        for indicator in INDICATORS:
            key = (case.id, indicator)
            o, p = ours.get(key), rcpch[key]
            if o is None and p is None:
                continue
            if o is not None and p is not None and abs(o - p) <= RCPCHGROWTH_TOLERANCE:
                tally.agree += 1
                tally.identical += o == p
                tally.largest = max(tally.largest, abs(o - p))
                continue
            if o is None and given.get(indicator, 1) <= 0:
                tally.known["not-positive", indicator] += 1
                continue
            tally.unexplained.append(f"{case.label()}, {indicator}: opengrowth {o!r}, rcpchgrowth {p!r}")
    return tally


def compare(cases, ours, conv, anthro, rcpch):
    return against_anthro(cases, ours, conv, anthro), against_rcpchgrowth(cases, ours, rcpch)


def self_test(cases, ours, conv, anthro, rcpch):
    """Changing one of opengrowth's SDS by 0.01 must add exactly that finding against each."""
    key = next(
        k for k, o in ours.items()
        if o is not None and anthro[k] is not None and rcpch[k] is not None and abs(o - anthro[k]) <= 0.004 and abs(o - rcpch[k]) <= RCPCHGROWTH_TOLERANCE
    )
    changed = dict(ours)
    changed[key] = ours[key] + 0.01
    label = next(c.label() for c in cases if c.id == key[0])
    for before, after in zip(compare(cases, ours, conv, anthro, rcpch), compare(cases, changed, conv, anthro, rcpch)):
        added = [m for m in after.unexplained if m not in set(before.unexplained)]
        if len(after.unexplained) != len(before.unexplained) + 1 or len(added) != 1 or not added[0].startswith(f"{label}, {key[1]}: "):
            return f"changing {label}'s {key[1]} by 0.01 should add exactly that finding, but added: " + ("; ".join(added) or "nothing")
    return None


def known_lines(tally):
    lines = []
    for kind, (_, reason) in KNOWN.items():
        counts = {i: n for (k, i), n in tally.known.items() if k == kind}
        if counts:
            each = ", ".join(f"{n:,} {NAMES[i]}" for i, n in counts.items())
            lines.append(f"  known differences, {reason}: {sum(counts.values()):,} ({each})")
    return lines


def check(og, directory):
    """The lines to print, and the problems found."""
    cases = load_cases(directory / "cases.csv")
    anthro = load_results(directory / "r-anthro.csv")
    rcpch = load_results(directory / "py-rcpchgrowth.csv")
    refused = og.refused
    ours, conv = run(og, cases)
    refused = og.refused - refused
    problems = []
    problem = self_test(cases, ours, conv, anthro, rcpch)
    if problem:
        problems.append(f"self-test failed: {problem}")
    lines = ["self-test: one SDS changed by 0.01 gives exactly that finding against each implementation"] if not problem else []
    lines.append(
        f"{len(cases):,} cases: {len(ours):,} measurements, and {len(conv):,} with the length or height converted as anthro "
        f"would; opengrowth gave {sum(o is not None for o in ours.values()):,} SDS. The API refused {refused:,}, as "
        "more than 8 SD from the mean (15 for BMI), zero or less, or beyond the tables, and the CLI answered them"
    )
    if refused != REFUSED:
        problems.append(f"the API refused {refused:,} requests, where REFUSED expects {REFUSED:,}")
    by_anthro, by_rcpch = compare(cases, ours, conv, anthro, rcpch)
    lines.append(f"against WHO's anthro 1.1.0, as the audit ran it, to its 2 decimal places: {by_anthro.agree:,} agree, differing by at most {by_anthro.largest:.8f}")
    lines += known_lines(by_anthro)
    lines.append(
        f"against rcpchgrowth 4.6.6, as the audit ran it, which is not independent: {by_rcpch.agree:,} agree to within 1e-9, "
        f"{by_rcpch.identical:,} of them exactly, differing by at most {by_rcpch.largest:.2g}"
    )
    lines += known_lines(by_rcpch)
    found = by_anthro.known + by_rcpch.known
    for kind, (expected, _) in KNOWN.items():
        count = sum(n for (k, _), n in found.items() if k == kind)
        if count != expected:
            problems.append(f"{count:,} known differences of the kind {kind!r}, where KNOWN expects {expected:,}")
    return lines, problems + by_anthro.unexplained + by_rcpch.unexplained
