<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Scripts

| Script | What it does |
| --- | --- |
| `s/test` | `cargo test` for the default build, including every conformance suite, then for the engine alone (`--no-default-features`). |
| `s/lint` | `cargo fmt --check`, and `cargo clippy -D warnings` for the default build and the engine alone, as CI runs them. |
| `s/soup` | Regenerates `qms/soup.md`, the IEC 62304 SOUP register, from `Cargo.lock`. `--check` verifies it is current, as CI does. |
| `s/deny` | `cargo deny check`: dependency licences, advisories, bans, and sources (`deny.toml`). |
| `s/conformance` | The conformance suites with their agreement reports: R vectors, Python goldens, SciPy, NumPy, CPython, the engine conformance cases, and the FastAPI HTTP replays (every operation of every reference). |
| `s/mutants` | Mutation testing (`R67`): cargo-mutants over a pinned revision, default `HEAD`, in batches, clinical code first, keeping each mutant's diff, log, and outcome in `.private/mutants/`. It takes hours, so queue it with `overnight add -- s/mutants REV`; run again, it resumes, skipping the batches that have finished. The pinned copy and the builds go in `~/.cache/opengrowth/mutants` or `$OPENGROWTH_MUTANTS_WORK`. Needs `cargo install --locked cargo-mutants`. |
| `s/reference-python` | Creates the pinned Python reference environment (`rcpchgrowth==4.6.6` from PyPI) with `uv`, in `~/.cache/opengrowth/reference-python` or `$OPENGROWTH_REFERENCE_VENV`. |
| `s/check-table-sources` | Checks every row of the reference tables in `data/` against their sources, downloading the pinned sources on first use (`conformance/sources/check.py`). `--only who` checks one owner's tables; `--data DIR` checks another copy. CI runs it. |
| `s/check-calculations` | Runs opengrowth on independent implementations' test cases and compares its SDS with theirs (`R63`), downloading their pinned results on first use (`conformance/independent/check.py`): so far, an external audit's 26,122 WHO cases against WHO's `anthro`, every day to 5 years against `anthro`'s unrounded SDS, `rcpchgrowth`'s two WHO validation sets, made with WHO's software, 10,000 children against CDC's own SAS program, `rcpchgrowth`'s 910 CDC test children against `cdcanthro`, every month of the WHO 2007 reference against WHO's `anthroplus`, and UK-WHO from 26 weeks' gestation to 20 years against Tim Cole's `sitar`. Also compares opengrowth's CDC and WHO chart lines with the lines CDC and WHO publish. Builds `target/release/opengrowth` unless given `--binary PATH`; `--data DIR` uses those reference tables in place of the embedded ones. CI runs it. |
| `s/independent-vectors` | Regenerates an independent implementation's results that are not published, or only rounded: `s/independent-vectors NAME` runs `conformance/independent/generators/NAME.R` in a pinned R container, which installs the implementation from a dated package snapshot and writes `conformance/independent/NAME.json`: so far `anthro`, `anthroplus`, and `sitar`. Needs Docker. Commit a regenerated file only with its new SHA-256 in its check module, and the reason it changed. |
| `s/reference-tables` | Prints a directory of `rcpchgrowth` 4.6.6's own reference tables, downloading the wheel from PyPI on first use. CI checks every file in `data/` against them. |
| `s/goldens` | Regenerates `conformance/expected/` from the reference environments. Pass generator names to run only some. |
| `s/reference-server` | Checks out the upstream FastAPI server at a pinned commit and installs its dependencies, in `~/.cache/opengrowth/reference-server` or `$OPENGROWTH_REFERENCE_SERVER`. Used by `s/goldens http_uk_who` and `s/bench`. |
| `s/bench-round0` | Benchmark round 0: the two engines in-process, pinned to the same CPU on the fastest core. `--json` for JSON. |
| `s/bench` | Benchmark rounds 0 to 4: the two engines, then the two HTTP servers under `oha`, each server on the same whole cores. About 15 minutes; `--quick` for a smoke run. Writes to `.private/bench/`. |
| `s/bench-page` | Renders `docs/benchmarks.md` from `docs/benchmarks.json`. Given a `results.json` from `s/bench`, publishes that run first; `--check` fails if the page is out of date, as CI does. |
| `s/openapi` | Regenerates `docs/api/openapi.json`, the OpenAPI document the documentation publishes, from `opengrowth openapi`. `tests/openapi.rs` fails while it is out of date. |
| `s/cli-docs` | Regenerates `docs/cli/`, the command-line reference, from the program's own help. `tests/cli_docs.rs` fails while it is out of date. |
| `s/container` | Builds the container image from the `Dockerfile`, tagged `opengrowth`, recording the commit when the code is committed. Extra arguments go to `docker build`. |
| `s/check-container` | Smoke-tests a container image: it starts, answers, refuses a request without its key, calculates as documented, and stops cleanly on `docker stop`. CI runs it. |
| `s/version++` | Releases opengrowth: `s/version++ [patch\|minor\|major]` checks the tree, bumps the version, regenerates `CHANGELOG.md` and `docs/api/openapi.json`, and lands `chore(release): vX.Y.Z` on main, where `auto-tag.yml` tags it and runs the release workflow. |
| `s/deploy` | Deploys the current commit, once pushed, to the demo server: builds and checks the image, copies it over SSH, restarts the stack in `deploy/`, and checks the public address. See `deploy/README.md`. |
| `s/setup-server` | Prepares any Ubuntu server for `s/deploy`, or changes who can deploy to it: Docker if it has none, the `deploy` user and its keys, `/srv/opengrowth`, and the host key line for the deploy workflow. |
| `s/docs` | Serves the documentation site locally with hot reload, on the first free port from 8000. Needs `.venv` set up from `requirements.txt` once. |
| `s/build-docs` | Builds the documentation site into `site/`. `--strict` fails on any warning, as CI does. |
| `s/check-wording` | Fails on a word `qms/intended-purpose.md` reserves, in the documentation site or the README, unless it says what opengrowth does not do. |
| `s/check-differences` | Fails if `docs/differences.md` does not name every difference from the upstream server that a conformance test allows. `--list` prints them. |
| `s/check-docs-links` | Fails if the built site links to a page, file, or anchor of its own that does not exist. Run `s/build-docs` first. |
| `s/check-docs-nav` | Fails if a page in `docs/` is missing from the nav in `mkdocs.yml`, or the nav names a page that does not exist. |

