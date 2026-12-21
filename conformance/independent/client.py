# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs opengrowth for the checks against independent implementations (R63).

opengrowth is asked for each SDS through its HTTP API, as most users will
call it, with its embedded tables, or with the tables in a directory given
in their place. The API refuses a measurement more than 8 SD from the mean
(15 for BMI), of zero or less, or at an age the tables do not cover, and
the CLI answers such a request with the SDS, or with none and the reason.
Standard library only.
"""

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

# Settings that would change what opengrowth does, or which tables it reads.
UNSET = ("AUTHORIZATION_KEY", "OPENGROWTH_BIND", "OPENGROWTH_CORS_ALLOW_ORIGINS", "OPENGROWTH_REFERENCE_DATA_DIR")
THREADS = 8


@dataclass(frozen=True)
class Request:
    """One measurement, as the API and the CLI take it, at term unless a
    gestation is given, as (weeks, days)."""

    reference: str
    sex: str
    birth_date: str
    observation_date: str
    measurement: str
    value: float
    gestation: tuple = (40, 0)


@dataclass(frozen=True)
class Result:
    """opengrowth's answer to a request: each SDS, or None where it gives
    none, and the corrected age it calculated, in years."""

    chronological_sds: float | None
    corrected_sds: float | None
    corrected_age: float | None


class Opengrowth:
    """An opengrowth binary, serving its embedded tables, with any in `data`
    in their place, on a free local port until closed. Counts the requests
    the API refused."""

    def __init__(self, binary, data=None):
        self.binary = str(binary)
        # An empty directory, so that tables a user has imported are not read.
        self.empty = tempfile.TemporaryDirectory(prefix="opengrowth-check-")
        self.data = str(data) if data else self.empty.name
        self.env = {k: v for k, v in os.environ.items() if k not in UNSET}
        self.local = threading.local()
        self.lock = threading.Lock()
        self.refused = 0
        self.server = None
        self._serve()

    def _serve(self):
        problem = None
        # A port found free can be taken before the server binds it.
        for _ in range(3):
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                self.port = probe.getsockname()[1]
            with tempfile.TemporaryFile() as log:
                self.server = subprocess.Popen(
                    [self.binary, "--data-dir", self.data, "serve", "--bind", f"127.0.0.1:{self.port}", "--no-cors"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=log,
                    env=self.env,
                )
                deadline = time.monotonic() + 30
                while self.server.poll() is None and time.monotonic() < deadline:
                    try:
                        socket.create_connection(("127.0.0.1", self.port), timeout=1).close()
                        return
                    except OSError:
                        time.sleep(0.05)
                self.close()
                log.seek(0)
                problem = log.read().decode(errors="replace").strip() or "it did not start within 30 seconds"
        sys.exit(f"{self.binary} serve: {problem}")

    def close(self):
        if self.server and self.server.poll() is None:
            self.server.terminate()
            try:
                self.server.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
        self.empty.cleanup()

    def sds(self, requests):
        """Each request's chronological SDS, or None where opengrowth gives none."""
        return [result.chronological_sds for result in self.results(requests)]

    def results(self, requests):
        """Each request's Result."""
        with ThreadPoolExecutor(THREADS) as pool:
            return list(pool.map(self._one, requests, chunksize=64))

    def _one(self, request):
        connection = getattr(self.local, "connection", None)
        if connection is None:
            connection = self.local.connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        body = {
            "birth_date": request.birth_date,
            "observation_date": request.observation_date,
            "observation_value": request.value,
            "sex": request.sex,
            "gestation_weeks": request.gestation[0],
            "gestation_days": request.gestation[1],
            "measurement_method": request.measurement,
        }
        connection.request("POST", f"/{request.reference}/calculation", body=json.dumps(body), headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        payload = response.read()
        if response.status == 200:
            doc = json.loads(payload)
            values = doc["measurement_calculated_values"]
            return Result(values["chronological_sds"], values["corrected_sds"], doc["measurement_dates"]["corrected_decimal_age"])
        if response.status != 422:
            sys.exit(f"POST /{request.reference}/calculation {body}: {response.status} {payload[:300]!r}")
        with self.lock:
            self.refused += 1
        return self._cli(request)

    def _cli(self, request):
        argv = [
            self.binary, "--data-dir", self.data, "calculate",
            "--reference", request.reference, "--sex", request.sex,
            "--birth-date", request.birth_date, "--observation-date", request.observation_date,
            "--gestation", "{}+{}".format(*request.gestation), "--measurement", request.measurement,
            # With "=", a negative value is not read as an option.
            f"--value={request.value!r}", "--format", "json",
        ]
        done = subprocess.run(argv, capture_output=True, text=True, env=self.env)
        try:
            doc = json.loads(done.stdout)
            return Result(doc["chronological"]["sds"], doc["corrected"]["sds"], doc["corrected"]["decimal_age"])
        except ValueError:
            sys.exit(f"{' '.join(argv)}: exit {done.returncode}: {done.stderr.strip()}")
