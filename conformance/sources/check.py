# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check every row of opengrowth's reference tables against their sources (R62, CAPA #3).

    s/check-table-sources                 download the sources on first use, then check
    s/check-table-sources --only who      one owner's tables (repeatable): who, cdc, uk90,
                                          trisomy-21, trisomy-21-aap, or turner
    s/check-table-sources --data DIR      check another copy, such as rcpchgrowth's data_tables

Checks opengrowth's WHO tables against WHO's own publications (who.py), its
CDC tables against CDC's own files (cdc.py), its UK90 tables against Tim
Cole's own copy (uk90.py), its UK Trisomy 21 table against RCPCH's workbook
of it (trisomy21.py), its AAP Trisomy 21 tables against the paper's
supplement and a copy of its erratum (trisomy21_aap.py), and its Turner
table against the paper's means, refitted (turner.py); each module says
exactly how. Every source is pinned by SHA-256 and downloaded on first use
into $OPENGROWTH_TABLE_SOURCES, or ~/.cache/opengrowth/table-sources. A
source that has changed fails its checksum, and needs reviewing before its
digest is updated.

Each owner's check first runs a self-test: it changes a row in a copy of
the tables and requires exactly that finding, so that it cannot pass by
comparing nothing. A difference from a source fails the check unless its
row is listed, with the reason, in that module's KNOWN; a listed row that
no longer differs fails it too, so the lists cannot go stale. Standard
library only.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cdc  # noqa: E402
import trisomy21  # noqa: E402
import trisomy21_aap  # noqa: E402
import turner  # noqa: E402
import uk90  # noqa: E402
import who  # noqa: E402
from common import ROOT, fetch, load_tables  # noqa: E402

OWNERS = {"who": who, "cdc": cdc, "uk90": uk90, "trisomy-21": trisomy21, "trisomy-21-aap": trisomy21_aap, "turner": turner}


def run(owner, data):
    """Prints one owner's check, and returns how many problems it found."""
    directory = fetch(owner.OWNER, owner.SOURCES)
    count = len(owner.SOURCES)
    print(f"{owner.TITLE}: " + ("1 source, matching its" if count == 1 else f"{count} sources, each matching its") + " pinned SHA-256")
    problem = owner.self_test(load_tables(ROOT / "data", owner.TABLE_NAMES), directory)
    if problem:
        print(f"  self-test failed: {problem}")
        return 1
    print(f"  self-test: {owner.SELF_TEST}")
    findings, lines = owner.check(load_tables(data, owner.TABLE_NAMES), directory)
    for line in lines:
        print(f"  {line}")
    known = [f for f in findings if f.row in owner.KNOWN]
    unknown = [f for f in findings if f.row not in owner.KNOWN]
    stale = [row for row in owner.KNOWN if row not in {f.row for f in known}]
    for reason in dict.fromkeys(owner.KNOWN[f.row] for f in known):
        print(f"  known differences, {reason}:")
        for finding in known:
            if owner.KNOWN[finding.row] == reason:
                print(f"    {finding.message}")
    for finding in unknown:
        print(f"  {finding.message}")
    for row in stale:
        print(f"  listed as a known difference, but no longer found: {row}")
    problems = len(unknown) + len(stale)
    if problems:
        print(f"  {problems} problems")
    else:
        print("  OK: every row matches its sources" + (f", apart from {len(owner.KNOWN)} known rows" if owner.KNOWN else ""))
    return problems


def main():
    # So that a log shows how far the check got, in order with any errors.
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--data", type=Path, default=ROOT / "data", help="directory to check, in rcpchgrowth's data_tables layout (default: data/)")
    parser.add_argument("--only", choices=sorted(OWNERS), action="append", help="check only this owner's tables")
    args = parser.parse_args()
    problems = sum(run(OWNERS[key], args.data) for key in (args.only or OWNERS))
    if problems:
        print(f"{problems} problems: these tables do not match their sources", file=sys.stderr)
        return 1
    print("Reference tables OK: every row matches its sources, apart from the known differences")
    return 0


if __name__ == "__main__":
    sys.exit(main())
