#!/usr/bin/env bash
# Rebuild both images from the current working tree and (re)start the stack.
# Always passes --build: plain `docker compose up` reuses stale images and will
# not pick up code changes.
set -euo pipefail

cd "$(dirname "$0")/.."

if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  echo "Error: neither 'docker compose' nor 'docker-compose' is available." >&2
  exit 1
fi

export GIT_COMMIT="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
if [ -n "$(git status --porcelain 2>/dev/null || true)" ]; then
  echo "Warning: working tree has uncommitted changes; they will be baked into the images."
fi

echo "Rebuilding advis images at commit ${GIT_COMMIT} and starting services..."
"${COMPOSE[@]}" up -d --build --remove-orphans
"${COMPOSE[@]}" ps

echo
echo "Backend health:"
sleep 1
curl -fsS http://localhost:8000/health || echo "(backend not ready yet, check: docker logs vis_backend)"
echo
echo "Frontend build:"
curl -fsS http://localhost/version.json || echo "(frontend not ready yet, check: docker logs vis_frontend)"
