#!/bin/bash
# Job Search Manager — deploy dispatcher
#
# CADDY_STYLE=STANDALONE  → bundled Caddy in docker-compose.standalone.yml (default)
# CADDY_STYLE=EXTERNAL    → shared infrastructure Caddy + media-network
#                           (requires docker-files/infrastructure running and a
#                           :3020 route added to its Caddyfile)
#
# Any extra args are passed through to `docker compose`, e.g.:
#   ./deploy.sh ps
#   ./deploy.sh logs -f jobsearch
#   ./deploy.sh down

set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

style="$(printf '%s' "${CADDY_STYLE:-STANDALONE}" | tr '[:lower:]' '[:upper:]')"
case "$style" in
  EXTERNAL)
    compose_args=(-f docker-compose.yml)
    echo "Caddy: shared infrastructure (not this repo)"
    ;;
  STANDALONE)
    compose_args=(-f docker-compose.yml -f docker-compose.standalone.yml)
    echo "Caddy: bundled (caddy/Caddyfile)"
    ;;
  *)
    echo "ERROR: Unknown CADDY_STYLE=$style (use STANDALONE or EXTERNAL in .env)"
    exit 1
    ;;
esac

# No args → build and start detached. Any args pass through to compose.
if [[ $# -eq 0 ]]; then
  set -- up -d --build
fi

echo "Compose: ${compose_args[*]} $*"
docker compose "${compose_args[@]}" "$@"
