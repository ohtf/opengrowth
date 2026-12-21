# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check opengrowth's calculations against independent implementations (R63).

    s/check-calculations                  build opengrowth, download the results on first use, then check
    s/check-calculations --binary PATH    check this opengrowth binary, without building one
    s/check-calculations --only cdc       one comparison (repeatable): audit, cdc, cdcanthro, or charts
    s/check-calculations --data DIR       with the reference tables in DIR in place of the embedded ones

Runs opengrowth on other implementations' cases and compares its SDS with
theirs: so far, the external audit's 26,122 cases against WHO's own anthro
software (audit.py), 10,000 children against CDC's own SAS program
(cdc_sas.py), and rcpchgrowth's 910 CDC test children against cdcanthro
(cdcanthro.py). Also compares opengrowth's CDC and WHO chart lines with the
lines CDC and WHO publish (charts.py). opengrowth is asked through its HTTP
API, with its embedded tables, and through its CLI for what the API refuses
(client.py). Each comparison's tolerance comes from the two
implementations' precision and interpolation, and its module says why.

The results compared against are pinned by SHA-256 and downloaded on first
use into $OPENGROWTH_INDEPENDENT_SOURCES, or ~/.cache/opengrowth/independent.
Each comparison first runs a self-test: it changes one of opengrowth's
results and requires exactly that finding, so that it cannot pass by
comparing nothing. A difference fails the check unless its kind is listed,
with the reason, in that module's KNOWN, and the number of each kind must be
the number listed, so the lists cannot go stale. Standard library only.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(1, str(HERE.parent / "sources"))

import audit  # noqa: E402
import cdc_sas  # noqa: E402
import cdcanthro  # noqa: E402
import charts  # noqa: E402
from client import Opengrowth  # noqa: E402
from common import ROOT, fetch  # noqa: E402

CACHE = Path(os.environ.get("OPENGROWTH_INDEPENDENT_SOURCES") or Path.home() / ".cache" / "opengrowth" / "independent")
CHECKS = {"audit": audit, "cdc": cdc_sas, "cdcanthro": cdcanthro, "charts": charts}


def run(module, og):
    """Prints one comparison, and returns how many problems it found."""
    directory = fetch(module.NAME, module.SOURCES, cache=CACHE)
    count = len(module.SOURCES)
    print(f"{module.TITLE}: " + ("1 file, matching its" if count == 1 else f"{count} files, each matching its") + " pinned SHA-256")
    lines, problems = module.check(og, directory)
    for line in lines:
        print(f"  {line}")
    for problem in problems:
        print(f"  {problem}")
    if problems:
        print(f"  {len(problems)} " + ("problem" if len(problems) == 1 else "problems"))
    else:
        print("  OK: every difference is a known one")
    return len(problems)


def main():
    # So that a log shows how far the check got, in order with any errors.
    sys.stdout.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--binary", type=Path, help="the opengrowth binary to check (default: build target/release/opengrowth)")
    parser.add_argument("--only", choices=sorted(CHECKS), action="append", help="run only this comparison")
    parser.add_argument("--data", type=Path, help="reference tables to use in place of the embedded ones, as opengrowth --data-dir takes them")
    args = parser.parse_args()
    binary = args.binary
    if binary is None:
        subprocess.run(["cargo", "build", "--release", "--locked", "--quiet", "--bin", "opengrowth"], cwd=ROOT, check=True)
        binary = ROOT / "target" / "release" / "opengrowth"
    with Opengrowth(binary.resolve(), args.data.resolve() if args.data else None) as og:
        problems = sum(run(CHECKS[key], og) for key in (args.only or CHECKS))
    if problems:
        print(f"{problems} " + ("problem" if problems == 1 else "problems") + ": opengrowth's calculations differ from independent implementations'", file=sys.stderr)
        return 1
    print("Calculations OK: every difference from independent implementations is a known one")
    return 0


if __name__ == "__main__":
    sys.exit(main())
