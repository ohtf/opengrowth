# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Smoke-test a local Compose test stack or the authorised OHTF testbed."""

import argparse
import json
from pathlib import Path
import re
import stat
import urllib.error
import urllib.request
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="HTTPS OHTF testbed origin or loopback HTTP origin")
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if (origin.path not in ("/", "") or origin.query or origin.fragment or origin.username is not None
            or not ((origin.scheme == "https" and origin.netloc == "api.openhealthtechnology.org")
                    or (origin.scheme == "http" and origin.hostname in ("localhost", "127.0.0.1")))):
        parser.error("expected the OHTF testbed origin or an HTTP loopback origin")
    if (args.key_file.is_symlink() or not args.key_file.is_file()
            or stat.S_IMODE(args.key_file.stat().st_mode) != 0o600):
        parser.error("expected a private regular key file (mode 0600)")
    key = args.key_file.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[a-f0-9]{64}", key) or not re.fullmatch(r"[a-f0-9]{40}", args.revision):
        parser.error("expected a 64-hex key and a full revision SHA")

    def request(path, status, *, auth=False, data=None):
        headers = {"X-API-Key": key} if auth else {}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(args.origin.rstrip("/") + path, data=data, headers=headers)
        try:
            response = opener.open(req, timeout=10)
        except urllib.error.HTTPError as exc:
            response = exc
        with response:
            if response.code != status:
                raise SystemExit(f"{path}: expected HTTP {status}, got {response.code}")
            return response.headers, response.read()

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    headers, body = request("/growth/v1/", 200)
    assert headers.get("X-Git-Revision") and json.loads(body)["name"].startswith("opengrowth")
    for path in ("/clincalc/v1", "/clincalc/v1/", "/clincalc/v1/healthz", "/clincalc/v1/openapi.json"):
        request(path, 401)
    request("/clincalc/v1/healthz?apikey=not-a-key", 400)
    source = f"https://github.com/ohtf/clincalc/tree/{args.revision}"
    headers, body = request("/clincalc/v1/healthz", 200, auth=True)
    assert headers["X-Git-Revision"] == args.revision and headers["Cache-Control"] == "no-store"
    assert json.loads(body)["source"] == source
    _, body = request("/clincalc/v1/openapi.json", 200, auth=True)
    assert json.loads(body)["servers"][0]["url"] == "https://api.openhealthtechnology.org/clincalc/v1"
    assert json.loads(body)["externalDocs"]["url"] == source
    _, body = request("/clincalc/v1/calculators/bmi", 200, auth=True, data=b'{"weight_kg":70,"height_cm":175}')
    assert json.loads(body)["result"] == 22.9
    request("/clincalc/v1/calculators/bmi", 413, auth=True, data=b" " * (256 * 1024 + 1))
    request("/apisix/prometheus/metrics", 404)
    print("Growth health, Clincalc authentication, OpenAPI, synthetic BMI, input limit and private metrics passed")


if __name__ == "__main__":
    main()
