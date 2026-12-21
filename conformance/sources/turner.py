# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""opengrowth's Turner syndrome table against the paper it comes from (R62). Run by check.py.

turner.json gives height for girls with Turner syndrome from 1 to 20 years,
from Lyon AJ, Preece MA, Grant DB. Growth curve for girls with Turner
syndrome. Arch Dis Child 1985;60:932-935. Its Table 1 gives the mean height
at each year of age, pooled from four published series of untreated girls,
and takes the SD at every age as 4.7% of the mean. RCPCH's notes on its
workbook of the table (turner/README.md in its growth-references repository)
say how the LMS values follow: L is 1 and S 0.047, and M is the paper's mean
heights smoothed with a natural cubic spline with six degrees of freedom,
with a residual SD of 1.1 cm.

So every row must have the paper's L and S, and an M that equals, to the 2
places given, the same spline fitted afresh to the paper's means, which are
transcribed below with their smoothed SDs. Every row must also equal RCPCH's
workbook. Each smoothed SD must be 4.7% of its mean, to the place the paper
gives.

The means were read by hand from a scan of the paper, whose text layer is
unusable, and the fit checks that reading too: a mean misread by 0.1 cm
either way, the smallest error possible at the paper's precision, moves the
fit at its age outside the workbook's rounding, as the self-test shows for
every age. A misreading would pass only if whoever first fitted the spline
had made the same one. The pinned copy of the paper is downloaded with the
workbook, for anyone checking the reading, though nothing here reads it.
"""

import copy
import math

from common import COLUMNS, MEASUREMENTS, SEXES, Finding, Source, age_finding, compare, row_key, rows, xlsx_rows

OWNER = "turner"
TITLE = "Turner table against the paper it comes from"
SELF_TEST = "a changed median is found, and nothing else; so is a mean mistyped by 0.1 cm either way, at each of the 20 ages"
GROWTH_REFERENCES = "https://raw.githubusercontent.com/rcpch/growth-references/2653ea89924fd07784f87e04beaf5a34db8e86bf/"
SOURCES = [
    Source("Turner_syndrome_LMS_Lyon.xlsx", "ed0c5ccd1c8cc23f199807e414dc38233585a00f935cec09f70b2ab553b3bc20", GROWTH_REFERENCES + "turner/Turner_syndrome_LMS_Lyon.xlsx"),
    # The paper, from which LYON_1985 is transcribed.
    Source("lyon-1985.pdf", "a7c0388d227ca1e96d63d662bda4e53e938d579e11a5598647313199be74d530", "https://web.archive.org/web/20171007185908id_/http://adc.bmj.com/content/archdischild/60/10/932.full.pdf"),
]
TABLE = "turner.json"
TABLE_NAMES = [TABLE]

# Table 1 of the paper, page 932, "Data from published reports": age in
# years, where the paper's last row is "20+", the mean height in cm, and the
# smoothed SD in parentheses, taken as 4.7% of the mean.
LYON_1985 = {
    1: (63.8, 3.0), 2: (77.5, 3.6), 3: (84.2, 4.0), 4: (91.1, 4.3), 5: (96.5, 4.5),
    6: (103.1, 4.8), 7: (106.0, 5.0), 8: (111.4, 5.2), 9: (115.0, 5.4), 10: (119.5, 5.6),
    11: (122.8, 5.8), 12: (126.5, 5.9), 13: (130.7, 6.1), 14: (132.6, 6.2), 15: (135.8, 6.4),
    16: (138.6, 6.5), 17: (140.6, 6.6), 18: (143.4, 6.7), 19: (143.2, 6.7), 20: (142.9, 6.7),
}
L, S = 1, 0.047
DEGREES_OF_FREEDOM, RESIDUAL_SD = 6, 1.1
M_PLACES = 2

# Rows that differ from their sources, by (table, measurement, sex, age in years).
KNOWN = {}


def spline_fit(points, df):
    """R's lm(y ~ splines::ns(x, df)) for `points`, [(x, y)]: the fitted value
    at each x, and the residual SD. ns() puts df - 1 knots at the quantiles of
    x and two at its ends, and lm() adds an intercept. The truncated power
    basis here spans the same natural cubic splines (Hastie, Tibshirani, and
    Friedman, The Elements of Statistical Learning, 2nd edition, section
    5.2.1), so the fitted values are the same."""
    xs = sorted(x for x, _ in points)
    n = len(xs)

    def quantile(p):
        """R's default quantile, type 7."""
        h = (n - 1) * p
        low = math.floor(h)
        return xs[low] + (h - low) * (xs[min(low + 1, n - 1)] - xs[low])

    knots = [xs[0]] + [quantile(k / df) for k in range(1, df)] + [xs[-1]]

    def d(k, x):
        return (max(x - knots[k], 0.0) ** 3 - max(x - knots[-1], 0.0) ** 3) / (knots[-1] - knots[k])

    columns = [[1.0] * n, [float(x) for x, _ in points]]
    columns += [[d(k, x) - d(len(knots) - 2, x) for x, _ in points] for k in range(len(knots) - 2)]
    # An orthonormal basis for the columns' span, by modified Gram-Schmidt;
    # the fit is the projection of y onto it.
    basis = []
    for column in columns:
        for q in basis:
            dot = sum(a * b for a, b in zip(q, column))
            column = [a - dot * b for a, b in zip(column, q)]
        norm = math.sqrt(sum(a * a for a in column))
        basis.append([a / norm for a in column])
    ys = [y for _, y in points]
    fitted = [0.0] * n
    for q in basis:
        dot = sum(a * b for a, b in zip(q, ys))
        fitted = [f + dot * a for f, a in zip(fitted, q)]
    residual = sum((y - f) ** 2 for y, f in zip(ys, fitted))
    return {x: f for (x, _), f in zip(points, fitted)}, math.sqrt(residual / (n - len(columns)))


def workbook(directory):
    """{age: (L, M, S)} from RCPCH's workbook, whose first L, M, and S
    columns are empty and whose second hold the girls' values."""
    found = xlsx_rows(directory / "Turner_syndrome_LMS_Lyon.xlsx")
    header = next(n for n, row in enumerate(found) if row and row[0] == "age")
    if found[header] != ["age", *COLUMNS, *COLUMNS]:
        raise ValueError(f"Turner_syndrome_LMS_Lyon.xlsx: unexpected header {found[header]}")
    out = {}
    for row in found[header + 1:]:
        row = row + [None] * (7 - len(row))
        if not isinstance(row[0], float):
            continue
        if any(v is not None for v in row[1:4]) or not all(isinstance(v, float) for v in row[4:7]):
            raise ValueError(f"Turner_syndrome_LMS_Lyon.xlsx: unexpected row {row}")
        out[row_key(row[0])] = tuple(row[4:7])
    return out


def check(tables, directory, means=LYON_1985):
    book = workbook(directory)
    fitted, residual_sd = spline_fit([(age, mean) for age, (mean, _) in sorted(means.items())], DEGREES_OF_FREEDOM)
    findings = []

    def source_finding(message):
        findings.append(Finding("sources", "height", "female", None, message))

    for age, (mean, sd) in sorted(means.items()):
        if abs(S * mean - sd) > 0.05 + 1e-9:
            source_finding(f"Lyon 1985, {age} years: a smoothed SD of {sd}, which is not 4.7% of the mean, {mean}, to 1 place")
    if round(residual_sd, 1) != RESIDUAL_SD:
        source_finding(f"the spline through Lyon 1985's means has a residual SD of {residual_sd:.2f} cm, where RCPCH's notes give {RESIDUAL_SD}")

    doc = tables[TABLE]
    for measurement in MEASUREMENTS:
        for sex in SEXES:
            if (measurement, sex) != ("height", "female") and rows(doc, measurement, sex):
                findings.append(Finding(TABLE, measurement, sex, None, f"{TABLE} {measurement} {sex}s: the paper gives only girls' height"))
    seen = {}
    for row in rows(doc, "height", "female"):
        age = row_key(row["decimal_age"])
        where = f"{TABLE} height females at {row['decimal_age']} years"

        def finding(message):
            findings.append(Finding(TABLE, "height", "female", age, message))

        seen[age] = seen.get(age, 0) + 1
        if age not in fitted:
            finding(f"{where}: the paper has no mean at this age")
            continue
        moved = age_finding(TABLE, "height", "female", row["decimal_age"], float(age), None, where, "the paper's age")
        if moved:
            findings.append(moved)
        if (float(row["L"]), float(row["S"])) != (L, S):
            finding(f"{where}: L {row['L']} and S {row['S']}, where the paper gives {L} and {S}")
        if compare(row["M"], fitted[age], M_PLACES) == "different":
            finding(f"{where}: M {row['M']}, where the spline through the paper's means gives {fitted[age]:.4f}")
        theirs = book.get(age)
        if theirs is None:
            finding(f"{where}: RCPCH's workbook has no such row")
            continue
        for column, value in zip(COLUMNS, theirs):
            if compare(row[column], value) != "equal":
                finding(f"{where}: {column} {row[column]}, where RCPCH's workbook gives {value}")
    for age in sorted((set(fitted) | set(book)) - set(seen)):
        findings.append(Finding(TABLE, "height", "female", None, f"{TABLE} height females: no row at {age} years, which the paper and RCPCH's workbook have"))
    for age in sorted(a for a, n in seen.items() if n > 1):
        findings.append(Finding(TABLE, "height", "female", None, f"{TABLE} height females: {seen[age]} rows at {age} years"))
    lines = [
        f"the paper's {len(means)} smoothed SDs against 4.7% of their means, and the spline through its means, whose residual SD is {residual_sd:.2f} cm, against RCPCH's notes, which give {RESIDUAL_SD}",
        f"{TABLE}: {sum(seen.values())} rows against the paper's L and S, the spline through its means, and RCPCH's workbook",
    ]
    return findings, lines


def self_test(tables, directory):
    """Changing one median must give exactly that row's findings, and a mean
    mistyped by 0.1 cm must be found at its age, whichever age it is."""
    mutated = copy.deepcopy(tables)
    row = next(r for r in mutated[TABLE]["height"]["female"] if r["decimal_age"] == 10)
    row["M"] = round(row["M"] + 0.1, 2)
    found = {f.row for f in check(mutated, directory)[0] if f.row not in KNOWN}
    if found != {(TABLE, "height", "female", 10.0)}:
        return f"changing the median at 10 years should give findings for that row alone, but gave them for {sorted(found, key=str)}"
    for age, (mean, _) in LYON_1985.items():
        for error in (0.1, -0.1):
            mistyped = {a: ((round(m + error, 1), s) if a == age else (m, s)) for a, (m, s) in LYON_1985.items()}
            found = {f.row for f in check(tables, directory, means=mistyped)[0]}
            if (TABLE, "height", "female", float(age)) not in found:
                return f"a mean of {mean + error:.1f} cm instead of {mean} at {age} years should be found at that age, but was not"
    return None
