# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Render the standalone gateway config from the tracked routes and private tester list."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


def private_file(path):
    if path.is_symlink() or not path.is_file() or stat.S_IMODE(path.stat().st_mode) != 0o600:
        raise ValueError(f"{path.name}: expected a private regular file (mode 0600)")
    return path.read_text(encoding="utf-8")


def render(base, route, private):
    if not base.endswith("\n#END\n"):
        raise ValueError("base routes must end with the standalone #END marker")
    if private is None:
        return base
    if private.is_symlink() or not private.is_dir() or stat.S_IMODE(private.stat().st_mode) != 0o700:
        raise ValueError("tester directory must be private (mode 0700)")
    try:
        users = json.loads(private_file(private / "consumers.json"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid consumers.json at line {exc.lineno}, column {exc.colno}") from None
    if not isinstance(users, list) or any(
        not isinstance(user, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", user) for user in users
    ) or len(users) != len(set(users)):
        raise ValueError("consumers.json must be a JSON list of unique lowercase tester slugs")
    # With no authorised testers there is deliberately no route to Clincalc.
    if not users:
        return base
    consumers = []
    keys = set()
    for user in sorted(users):
        key = private_file(private / f"{user}.key").rstrip("\n")
        if not re.fullmatch(r"[a-f0-9]{64}", key) or key in keys:
            raise ValueError(f"{user}.key: expected a unique 32-byte hex key")
        keys.add(key)
        consumers.append({"username": f"clincalc-{user}", "plugins": {"key-auth": {"key": key}}})
    route["plugins"]["consumer-restriction"] = {"whitelist": [c["username"] for c in consumers]}
    return base.removesuffix("#END\n") + f"  - {json.dumps(route)}\nconsumers: {json.dumps(consumers)}\n#END\n"


def write_snapshot(directory, content):
    # Private parent on the host. APISIX is non-root, so the individual
    # bind-mounted file must be readable in its container.
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or stat.S_IMODE(directory.stat().st_mode) != 0o700:
        raise ValueError("render directory must have mode 0700")
    digest = hashlib.sha256(content.encode()).hexdigest()
    path = directory / f"apisix-{digest}.yaml"
    if path.is_symlink() or path.exists():
        if (path.is_symlink() or not path.is_file() or stat.S_IMODE(path.stat().st_mode) != 0o444
                or path.read_text(encoding="utf-8") != content):
            raise ValueError("rendered snapshot does not match its content hash")
    else:
        fd, temp = tempfile.mkstemp(dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(content)
            os.chmod(temp, 0o444)
            os.replace(temp, path)
        finally:
            Path(temp).unlink(missing_ok=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", type=Path, help="Directory with consumers.json and key files")
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    try:
        base = (here / "apisix-routes.yaml").read_text(encoding="utf-8")
        route = json.loads((here / "clincalc-route.json").read_text(encoding="utf-8"))
        print(write_snapshot(args.output_directory, render(base, route, args.private)))
    except (OSError, ValueError) as exc:
        sys.exit(f"APISIX configuration not rendered: {exc}")


if __name__ == "__main__":
    main()
