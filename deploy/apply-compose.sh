# SPDX-FileCopyrightText: 2026 Open Health Technology Foundation contributors
# SPDX-License-Identifier: AGPL-3.0-or-later

# Run on the shared testbed host, from its deployment directory. The private
# directory is persistent operator state and is never copied by s/deploy.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
exec 9>.apply-compose.lock
flock 9

growth_commit=""
if [[ "${1:-}" == --growth-commit ]]; then
  growth_commit=${2:-}
  [[ "$growth_commit" =~ ^[0-9a-f]{40}$ ]] || { echo 'Expected a Growth commit SHA' >&2; exit 1; }
  export OPENGROWTH_COMMIT="$growth_commit"
  shift 2
fi

profile=()
render_private=()
export CLINCALC_COMMIT=disabled
if [[ -e private/clincalc.commit || -L private/clincalc.commit ]]; then
  [[ -d private && ! -L private && $(stat -c %a private) == 700 &&
     -f private/clincalc.commit && ! -L private/clincalc.commit && $(stat -c %a private/clincalc.commit) == 600 ]] \
    || { echo 'Expected a 0600 private/clincalc.commit file in a 0700 private directory (no symlinks)' >&2; exit 1; }
  CLINCALC_COMMIT=$(<private/clincalc.commit)
  [[ "$CLINCALC_COMMIT" =~ ^[0-9a-f]{40}$ ]] || { echo 'Expected a commit SHA in private/clincalc.commit' >&2; exit 1; }
  docker image inspect "clincalc:$CLINCALC_COMMIT" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' \
    | grep -Fxq "$CLINCALC_COMMIT" || { echo 'No local Clincalc image with the matching revision' >&2; exit 1; }
  export CLINCALC_COMMIT
  profile=(--profile clincalc)
  render_private=(--private private)
fi

APISIX_ROUTES_FILE=$(python3 render-apisix.py --output-directory .rendered "${render_private[@]}")
CADDYFILE_SHA256=$(sha256sum Caddyfile | cut -d' ' -f1)
APISIX_CONFIG_SHA256=$(sha256sum apisix-config.yaml | cut -d' ' -f1)
export APISIX_ROUTES_FILE CADDYFILE_SHA256 APISIX_CONFIG_SHA256

compose=(docker compose "${profile[@]}")
"${compose[@]}" config --quiet
# Bring up the private backend before enabling its route. Host checks of both
# namespaces are still required after applying the proxy changes.
if ((${#profile[@]})); then
  "${compose[@]}" up -d --no-deps --wait --wait-timeout 60 clincalc
fi
"${compose[@]}" up -d --quiet-pull "$@" opengrowth apisix caddy
if ((${#profile[@]} == 0)); then
  docker compose --profile clincalc stop clincalc
fi

if [[ -n "$growth_commit" ]]; then
  next_env=$(mktemp .env.XXXXXX)
  printf 'OPENGROWTH_COMMIT=%s\n' "$growth_commit" > "$next_env"
  mv -fT "$next_env" .env
fi

# Leave just the current snapshot. Rollbacks use the current tester list,
# never a historical config that could reactivate a revoked credential.
find .rendered -maxdepth 1 -type f -name 'apisix-*.yaml' ! -samefile "$APISIX_ROUTES_FILE" -delete
