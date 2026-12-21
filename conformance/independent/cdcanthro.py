# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""cdcanthro's SDS for rcpchgrowth's CDC test children (R63). Run by check.py.

rcpchgrowth tests its CDC results against a file of 910 children aged 2 to
20 years, each measured on one day, with the SDS that cdcanthro, CDC's R
package for its 2000 growth charts, gives their weight, height, and BMI:
rcpchgrowth/tests/cdc/bmi_height_weight_validation.json. The file has
cdcanthro's columns (waz, haz, bmiz, and the rest), and every SDS in it is
the one cdcanthro 0.1.2, the version in cdcanthro's repository when the file
was made in September 2024, calculates, to within the file's rounding. So
it checks opengrowth's CDC results from 2 years, where CDC's SAS program's
test children (cdc_sas.py) start at 3.6. Each row is asked for as the file
gives it, at term, and compared with cdcanthro's column, not with the file's
z_score column, rcpchgrowth's copy of it, in which one height was edited so
that rcpchgrowth's own test passes (rcpchgrowth 357af51).

cdcanthro 0.1.2 calculates as CDC's program does, from its copy of the
program's tables, apart from one thing: it uses the LMS formula at every L,
where the program uses log(X / M) / S where |L| < 0.01. So the check
calculates each SDS both ways from CDC's own tables, as cdc_sas.py does, and
opengrowth's SDS must differ from the file's by the difference between the
two calculations. The file gives its SDS and BMIs to 4 decimal places, so
that may be out by half a unit in the SDS's 4th place, and for BMI by what
half a unit in the BMI's 4th place moves the SDS, besides the 1e-8 that
cdc_sas.py allows for opengrowth's tables' ages. Three of cdc_sas.py's
kinds of difference arise: interpolation, 240 months, and the 95th centile.
"""

import json
import tarfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import cdc
import cdc_sas
from client import Request
from common import Source, fetch
from rdata import read_rda

NAME = "cdcanthro-0.1.2"
RCPCHGROWTH = "357af517fb6d3211540d7e528d56a67ef391e798"
CDCANTHRO = "b39034c7493917d534b35d8d7f9a517f32049281"
TITLE = f"cdcanthro 0.1.2, on rcpchgrowth's CDC test children (rcpchgrowth at {RCPCHGROWTH[:7]})"
FILE = "bmi_height_weight_validation.json"
PACKAGE = "cdcanthro_0.1.2.tar.gz"
SOURCES = [
    Source(
        FILE,
        "16db71b96ed694499c508f665f0dc5d6f00455d516f09a524d5e86411d8cf735",
        f"https://raw.githubusercontent.com/rcpch/rcpchgrowth-python/{RCPCHGROWTH}/rcpchgrowth/tests/cdc/{FILE}",
    ),
    Source(
        PACKAGE,
        "869136551e038dcdaf15a7b06e0879eafe017a2bf900d08284a986a275987c78",
        f"https://raw.githubusercontent.com/CDC-DNPAO/cdcanthro/{CDCANTHRO}/{PACKAGE}",
    ),
]

# Each measurement's column of cdcanthro's SDS, and its columns' infix in
# cdcanthro's copy of CDC's program's tables.
COLUMNS = {"weight": ("waz", "WT"), "height": ("haz", "HT"), "bmi": ("bmiz", "BMI")}
NAMES = cdc_sas.NAMES
# Half a unit in the 4th decimal place, to which the file gives SDS and BMI.
ROUNDING = 5e-5
# The age in months of CDC's SAS program's youngest test child (cdc_sas.py).
SAS_YOUNGEST = 42.8418891170431

# Each kind of difference, with how many the pinned file gives, and why. A
# different number fails the check.
KNOWN = {
    "interpolation": (
        825,
        "weight and height between the tables' half-month ages, interpolated linearly by cdcanthro and cubically by "
        "opengrowth, like rcpchgrowth",
    ),
    "240 months": (1, "weight from 239.5 to 240 months, where cdcanthro's 240-month row, CDC's program's, differs from CDC's weight file's, which opengrowth's equals"),
    "95th centile": (
        1,
        "BMI above the 95th centile, which opengrowth, like rcpchgrowth, takes at SDS 1.645 rather than CDC's 1.6449 "
        "(spec/standard.md section 6.2), and for which it interpolates sigma, where cdcanthro calculates it at each age",
    ),
}


@dataclass(frozen=True)
class Case:
    row: int
    sex: str
    birth: str
    observed: str
    months: float
    days: int
    measurement: str
    value: float
    sds: float
    z_score: float

    def child(self, value=None):
        """The case as cdc_sas.py's calculations take it."""
        return cdc_sas.Child(self.row, self.sex, self.months, self.days, {self.measurement: self.value if value is None else value}, {})

    def label(self):
        return f"row {self.row} ({'boy' if self.sex == 'male' else 'girl'}, {self.months:.3f} months), {NAMES[self.measurement]}"


def load_cases(path):
    cases = []
    for row, r in enumerate(json.loads(path.read_text()), start=1):
        days = (date.fromisoformat(r["observation_date"]) - date.fromisoformat(r["birth_date"])).days
        months = days / cdc_sas.DAYS_IN_MONTH
        if abs(months - r["age"]) > ROUNDING + 1e-12:
            raise ValueError(f"{path.name}, row {row}: its age, {r['age']} months, is not its dates', {months}")
        measurement = r["measurement_method"]
        cases.append(
            Case(row, r["sex"], r["birth_date"], r["observation_date"], months, days, measurement, r["observation_value"], r[COLUMNS[measurement][0]], r["z_score"])
        )
    return cases


def program_tables(package):
    """cdcanthro 0.1.2's tables, as it builds them from its copy of CDC's
    program's, data/cdc__ref__data.rda: the rows from 23.5 months, and the
    values at 240 months, in cdc_sas.program_tables' form."""
    with tarfile.open(package) as tar:
        frame = read_rda(tar.extractfile("cdcanthro/data/cdc__ref__data.rda").read())["cdc__ref__data"]
    tables = {}
    for i, sexn in enumerate(frame["SEX"]):
        if frame["denom"][i] != "age" or not frame["_AGEMOS1"][i] > 23:
            continue
        sex = "male" if sexn == 1 else "female"
        ages = [(1, frame["_AGEMOS1"][i])] + ([(2, frame["_AGEMOS2"][i])] if frame["_AGEMOS2"][i] == 240 else [])
        for end, months in ages:
            for measurement, (_, infix) in COLUMNS.items():
                tables.setdefault((measurement, sex), []).append((months, *(frame[f"_{c}{infix}{end}"][i] for c in "LMS")))
    return {key: sorted(rows) for key, rows in tables.items()}


def calculate(case, program, files, sigmas):
    """cdcanthro's SDS and opengrowth's, each by its own method from CDC's
    tables; the kind of difference between them; and how far the file's SDS
    may be from cdcanthro's from the values the file gives."""
    theirs, why = cdc_sas.program_sds(case.measurement, case.child(), program, log_below=0.0)
    ours, why_ours = cdc_sas.opengrowth_sds(case.measurement, case.child(), files, sigmas)
    allowance = ROUNDING + cdc_sas.AGREE
    if case.measurement == "bmi":
        moved = (cdc_sas.program_sds("bmi", case.child(case.value + d), program, log_below=0.0)[0] for d in (-ROUNDING, ROUNDING))
        allowance += max(abs(z - theirs) for z in moved)
    return theirs, ours, why or why_ours, allowance


@dataclass
class Tally:
    agree: int = 0
    largest_agreeing: float = 0.0
    known: Counter = field(default_factory=Counter)
    largest: dict = field(default_factory=dict)
    residual: float = 0.0
    unexplained: list = field(default_factory=list)


def compare(cases, ours, expected):
    """`expected` holds each row's (cdcanthro, opengrowth, kind, allowance) by the models."""
    tally = Tally()
    for case in cases:
        o, (theirs, model, kind, allowance) = ours[case.row], expected[case.row]
        where = case.label()
        if o is None:
            tally.unexplained.append(f"{where}: opengrowth gave no SDS, cdcanthro {case.sds!r}")
            continue
        difference = o - case.sds
        residual = abs(difference - (model - theirs))
        tally.residual = max(tally.residual, residual)
        if residual > allowance:
            tally.unexplained.append(f"{where}: opengrowth {o!r}, cdcanthro {case.sds!r}, where the difference should be {model - theirs:.3g} to within {allowance:.2g}")
        elif abs(difference) <= allowance:
            tally.agree += 1
            tally.largest_agreeing = max(tally.largest_agreeing, abs(difference))
        elif kind is None:
            tally.unexplained.append(f"{where}: opengrowth {o!r}, cdcanthro {case.sds!r}")
        else:
            tally.known[kind, case.measurement] += 1
            tally.largest[kind] = max(tally.largest.get(kind, 0.0), abs(difference))
    return tally


def self_test(cases, ours, expected):
    """Moving one of opengrowth's SDS 1e-4 further from the file's must add exactly that finding."""
    case = next(c for c in cases if expected[c.row][2] == "interpolation")
    theirs, model, _, _ = expected[case.row]
    away = 1e-4 if (ours[case.row] - case.sds) - (model - theirs) >= 0 else -1e-4
    changed = dict(ours)
    changed[case.row] = ours[case.row] + away
    before, after = compare(cases, ours, expected), compare(cases, changed, expected)
    added = [m for m in after.unexplained if m not in set(before.unexplained)]
    if len(after.unexplained) != len(before.unexplained) + 1 or len(added) != 1 or not added[0].startswith(case.label() + ":"):
        return f"changing {case.label()}'s SDS by 1e-4 should add exactly that finding, but added: " + ("; ".join(added) or "nothing")
    return None


def check(og, directory):
    """The lines to print, and the problems found."""
    cases = load_cases(directory / FILE)
    files, sigmas = cdc_sas.file_tables(fetch(cdc.OWNER, cdc.SOURCES))
    program = program_tables(directory / PACKAGE)
    problems = []
    differ, shared = cdc_sas.table_differences(program, files)
    line = f"cdcanthro 0.1.2's L, M, and S, CDC's program's, equal CDC's files in {shared - len(differ):,} of the {shared:,} rows both give"
    lines = [line + (", all but the 2 rows of weight at 240 months" if differ == cdc_sas.PROGRAM_ROWS else "")]
    if differ != cdc_sas.PROGRAM_ROWS:
        problems.append(f"cdcanthro 0.1.2's rows differ from CDC's files at {sorted(differ)}, where PROGRAM_ROWS lists {sorted(cdc_sas.PROGRAM_ROWS)}")

    requests = [Request("cdc", c.sex, c.birth, c.observed, c.measurement, c.value) for c in cases]
    expected = {c.row: calculate(c, program, files, sigmas) for c in cases}
    refused = og.refused
    ours = dict(zip((c.row for c in cases), og.sds(requests)))
    refused = og.refused - refused

    problem = self_test(cases, ours, expected)
    if problem:
        problems.append(f"self-test failed: {problem}")
    else:
        lines.append("self-test: one SDS changed by 1e-4 gives exactly that finding")
    children = {(c.birth, c.observed, c.sex): c.months for c in cases}
    young = sum(months < SAS_YOUNGEST for months in children.values())
    lines.append(
        f"{len(children):,} children aged {min(children.values()) / 12:.1f} to {max(children.values()) / 12:.1f} years, {young:,} of them younger than CDC's "
        f"program's test children: {len(cases):,} SDS of weight, height, and BMI"
        + (f"; the API refused {refused:,}, and the CLI answered them" if refused else "")
    )
    edited = [c for c in cases if c.z_score != c.sds]
    lines.append(f"rcpchgrowth's own test reads the file's z_score column, which equals cdcanthro's in all but {len(edited)}: " + "; ".join(f"{c.label()}, {c.z_score} for {c.sds}" for c in edited))
    tally = compare(cases, ours, expected)
    lines.append(f"{tally.agree:,} agree to within the file's rounding, differing by at most {tally.largest_agreeing:.2g}")
    lines.append(f"known differences, each what its cause makes it to within the file's rounding, and at most {tally.residual:.2g} from it:")
    for kind, (count, reason) in KNOWN.items():
        counts = {m: n for (k, m), n in tally.known.items() if k == kind}
        found = sum(counts.values())
        if found:
            each = ", ".join(f"{n:,} {NAMES[m]}" for m, n in counts.items())
            lines.append(f"  {reason}: {found:,} ({each}), differing by at most {tally.largest[kind]:.2g}")
        if found != count:
            problems.append(f"{found:,} known differences of the kind {kind!r}, where KNOWN expects {count:,}")
    return lines, problems + tally.unexplained
