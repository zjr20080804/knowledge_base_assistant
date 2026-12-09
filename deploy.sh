#!/usr/bin/env bash
# Deploy this project: pull pinned image -> recreate -> wait for health -> verify /ready.
#
# Why a version parameter:
#   without it, rolling back means editing docker-compose.yml and pushing a commit.
#   with it, rollback is just: IMAGE_TAG=<previous-sha> ./deploy.sh
#
# Usage:
#   ./deploy.sh                        # uses IMAGE_TAG from env, else the compose default
#   IMAGE_TAG=a1b2c3d ./deploy.sh      # deploy a specific build (sha or semver tag)
#
# Environment:
#   IMAGE_TAG      image tag to deploy (default: whatever compose has, i.e. 0.1.0)
#   WAIT_TIMEOUT   seconds to wait for healthchecks (default: 180)
#   READY_URL      readiness endpoint (default: http://127.0.0.1:8000/ready)
#   HISTORY_FILE   deploy log path (default: ./deploy-history.log)
set -euo pipefail

cd "$(dirname "$0")"

IMAGE_TAG="${IMAGE_TAG:-0.1.0}"
export IMAGE_TAG

READY_URL="${READY_URL:-http://127.0.0.1:8000/ready}"
WAIT_TIMEOUT="${WAIT_TIMEOUT:-180}"
HISTORY_FILE="${HISTORY_FILE:-deploy-history.log}"
IMAGE_REPO="ghcr.io/zjr20080804/knowledge_base_assistant"

log() { printf '[deploy %s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

# Append one line to the history file. This file is what you read at 3am.
record() {
    local result="$1"
    local digest
    digest="$(docker image inspect "${IMAGE_REPO}:${IMAGE_TAG}" \
        --format '{{if .RepoDigests}}{{index .RepoDigests 0}}{{else}}{{.Id}}{{end}}' 2>/dev/null || echo unknown)"
    printf '%s\ttag=%s\t%s\tresult=%s\n' \
        "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$IMAGE_TAG" "$digest" "$result" >> "$HISTORY_FILE"
}

fail() {
    log "FAILED: $*"
    record "failed"
    echo "--- docker compose ps -a ---"
    docker compose ps -a || true
    echo "--- docker compose logs (tail 100) ---"
    docker compose logs --tail 100 || true
    exit 1
}

log "target image: ${IMAGE_REPO}:${IMAGE_TAG}"

log "[1/4] pull image"
docker compose pull || fail "pull failed"

log "[2/4] recreate containers and wait for healthchecks (timeout ${WAIT_TIMEOUT}s)"
docker compose up -d --wait --wait-timeout "$WAIT_TIMEOUT" || fail "startup or healthcheck failed"

log "[3/4] verify readiness: ${READY_URL}"
if command -v curl >/dev/null 2>&1; then
    body="$(curl -fsS --max-time 5 "$READY_URL" 2>/dev/null || true)"
    case "$body" in
        *'"status":"ready"'*) log "readiness OK" ;;
        *) fail "readiness check failed, response: ${body:-<empty>}" ;;
    esac
else
    log "WARN: curl not found, skipped readiness check"
fi

log "[4/4] deployed"
docker compose ps
record "ok"

log "rollback with: IMAGE_TAG=<previous-sha> ./deploy.sh"
log "history: $(pwd)/${HISTORY_FILE}"
