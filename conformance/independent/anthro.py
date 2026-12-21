# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""WHO's anthro's SDS for the WHO 2006 growth standard, unrounded (R63). Run by check.py.

anthro is WHO's R package for its 2006 growth standard, from birth to 5
years. The external audit's cases (audit.py) compare opengrowth with it only
to the 2 decimal places it gives, and miss 2 to 9 days for each sex and
measurement. So s/independent-vectors runs generators/anthro.R in a pinned
container, which installs anthro 1.1.0 from a dated package snapshot, keeps
each SDS anthro calculates before it rounds, and requires the rounded result
to be what anthro's own function for each measurement returns. It writes
them to anthro.json, beside this file. The file is pinned by SHA-256 here,
so a regenerated file is checked against only once its new digest has been
reviewed and committed.

The file covers every day anthro gives SDS for, from birth to 1,826 days,
the last before 60 months, for each sex and measurement: one measurement a
day, at an SDS that steps through nine values from -4.5 to 4.5, placed as
WHO's SD tables place it. Length is taken as measured lying before 731 days
and standing from then, as WHO expects, so anthro converts none. opengrowth
is run on each, born on 2000-01-01 at term, with the WHO reference.

Both read the same row for each day: anthro its own daily tables, and
opengrowth who/who_infants.json to 730 days and who/who_children.json from
731, which the table checks show equal them. Both use WHO's restricted
method beyond 3 SD for weight and BMI. opengrowth, like rcpchgrowth, also
uses it under 5 years for length or height and head circumference, where
anthro uses the LMS formula, but WHO's L is 1 for both at every age, which
makes the two formulas the same. So no difference is expected, and none is
listed: every SDS must agree to within AGREE. The check also calculates each
SDS by anthro's method from the anthro tables the table checks read, and
requires anthro's to equal it.
"""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

import who
from anthroplus import RESTRICTED, sds
from client import Request
from common import fetch

NAME = "anthro"
FILE = "anthro.json"
SHA256 = "3d37e67c0484215d0da5f6f93e0fb1c7ca1b226b77ad3376263c059f805b4a4e"
TITLE = "WHO's anthro, unrounded, over the WHO 2006 standard (anthro 1.1.0)"
# Nothing is downloaded: the file is generated and committed, and WHO's
# tables are the table checks' own (sources/who.py).
SOURCES = []

NAMES = {"height": "length or height", "weight": "weight", "bmi": "BMI", "ofc": "head circumference"}
SEXES = ("male", "female")
BIRTH = date(2000, 1, 1)
# The last day before 60 months, after which anthro gives no SDS.
LAST_DAY = 1826
# Both calculate in double precision from the same rows. Their SDS are
# identical, except for length or height and head circumference beyond 3 SD,
# where the two formulas, equal when L is 1, round differently: by up to
# 2.4e-14 here.
AGREE = 1e-12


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


def compare(cases, ours):
    """The largest difference among the SDS that agree, and a finding for
    each SDS that does not."""
    largest, findings = 0.0, []
    for case in cases:
        o = ours[case.row]
        if o is None:
            findings.append(f"{case.label()}: opengrowth gave no SDS, anthro {case.sds!r}")
        elif abs(o - case.sds) > AGREE:
            findings.append(f"{case.label()}: opengrowth {o!r}, anthro {case.sds!r}")
        else:
            largest = max(largest, abs(o - case.sds))
    return largest, findings


def self_test(cases, ours):
    """Changing one of opengrowth's SDS by 1e-6 must add exactly that finding."""
    case = next(c for c in cases if ours[c.row] is not None)
    changed = dict(ours)
    changed[case.row] = ours[case.row] + 1e-6
    (_, before), (_, after) = compare(cases, ours), compare(cases, changed)
    added = [m for m in after if m not in set(before)]
    if len(after) != len(before) + 1 or len(added) != 1 or not added[0].startswith(case.label() + ":"):
        return f"changing {case.label()}'s SDS by 1e-6 should add exactly that finding, but added: " + ("; ".join(added) or "nothing")
    return None


def check(og, directory):
    """The lines to print, and the problems found."""
    doc, digest, cases = load(directory / FILE)
    if doc is None:
        return [], [f"{FILE} has SHA-256 {digest}, not the pinned {SHA256}: review the regenerated file, then update the digest"]
    packages = ", ".join(f"{name} {version}" for name, version in doc["packages"].items())
    lines = [f"{FILE}, generated by s/independent-vectors with {packages} in {doc['r']}, matching its pinned SHA-256"]
    problems = []
    days = Counter((c.measurement, c.sex, c.days) for c in cases)
    every_day = {(m, sex, day) for m in NAMES for sex in SEXES for day in range(LAST_DAY + 1)}
    if set(days) != every_day or max(days.values()) != 1:
        problems.append(f"{FILE} should give each day from 0 to {LAST_DAY:,} once for each sex and measurement")

    tables = who.load_who(fetch(who.OWNER, who.SOURCES))
    method = max(abs(sds(c.measurement, c.value, tables[("anthro", c.measurement, c.sex)][c.days]) - c.sds) for c in cases)
    lines.append(f"anthro's SDS each equal its method, from the anthro tables the table checks read, to within {method:.2g}")
    if method > AGREE:
        problems.append(f"anthro's SDS differ from its method by up to {method:.3g}, beyond {AGREE:g}")

    requests = [Request("who", c.sex, BIRTH.isoformat(), (BIRTH + timedelta(days=c.days)).isoformat(), c.measurement, c.value) for c in cases]
    refused = og.refused
    ours = dict(zip((c.row for c in cases), og.sds(requests)))
    refused = og.refused - refused

    problem = self_test(cases, ours)
    if problem:
        problems.append(f"self-test failed: {problem}")
    else:
        lines.append("self-test: one SDS changed by 1e-6 gives exactly that finding")
    counts = Counter(c.measurement for c in cases)
    beyond = sum(1 for c in cases if c.measurement in RESTRICTED and abs(c.sds) > 3)
    lines.append(
        f"{len(cases):,} SDS, " + ", ".join(f"{n:,} of {NAMES[m]}" for m, n in counts.items())
        + f", every day from 0 to {LAST_DAY:,} for each sex, {beyond:,} of weight and BMI beyond 3 SD, where both use WHO's restricted method"
        + (f"; the API refused {refused:,}, and the CLI answered them" if refused else "")
    )
    largest, findings = compare(cases, ours)
    lines.append(f"{len(cases) - len(findings):,} agree to within {AGREE:g}, differing by at most {largest:.2g}")
    return lines, problems + findings
