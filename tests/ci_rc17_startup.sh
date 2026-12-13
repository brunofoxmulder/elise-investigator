#!/usr/bin/env bash
set -euo pipefail

image=investigator-rc17-ci
network=investigator-rc17-isolated
fixture=investigator-rc17-fixture
candidate=investigator-rc17-boot
broken=investigator-rc16-regression
token='synthetic-ci-token-not-a-credential'
image_rc16="ghcr.io/brunofoxmulder/elise-investigator-rc15-test@sha256:c593dd486917d83764ffd5390345d25bcf168f6e07f9cff32ecb6248769e1fab"
tmp=$(mktemp -d)
cleanup() {
  result=$?
  if [ "$result" -ne 0 ]; then
    docker logs "$candidate" 2>&1 || true
    docker logs "$fixture" 2>&1 || true
    docker logs "$broken" 2>&1 || true
  fi
  docker rm -f "$candidate" "$fixture" "$broken" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  rm -rf "$tmp"
}
trap cleanup EXIT
printf '{}\n' >"$tmp/options.json"

# Start the published RC16 through the same actual default CMD as HAOS.
docker run -d --name "$broken" --network none \
  -e "SUPERVISOR_TOKEN=$token" -e S6_KEEP_ENV=0 "$image_rc16" >/dev/null
# Bounded wait: an infinite startup must fail the publishing gate.
broken_exit=$(timeout 25s docker wait "$broken")
test "$broken_exit" != "0"
docker logs "$broken" 2>&1 | grep -q 'SUPERVISOR_TOKEN absent'

docker network create --internal "$network" >/dev/null
docker run -d --name "$fixture" --network "$network" --network-alias supervisor \
  -e "RC17_FIXTURE_TOKEN=$token" --entrypoint python3 \
  -v "$PWD/tests/rc17_supervisor_fixture.py:/fixture.py:ro" "$image" /fixture.py >/dev/null
docker run -d --name "$candidate" --network "$network" \
  -e "SUPERVISOR_TOKEN=$token" -e S6_KEEP_ENV=0 \
  --mount "type=bind,src=$tmp/options.json,dst=/data/options.json,readonly" \
  "$image" >/dev/null

docker exec -i "$candidate" python3 - <<'PY'
import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

def get(url):
    with urlopen(url, timeout=1) as response:
        return json.load(response)

deadline = time.monotonic() + 30
while True:
    try:
        health = get("http://127.0.0.1:8099/health")
        evidence = get("http://supervisor/evidence")
    except (OSError, URLError):
        if time.monotonic() >= deadline:
            raise
    else:
        if evidence["config"] and evidence["auth"] and "state_changed" in evidence["events"]:
            break
        if time.monotonic() >= deadline:
            raise AssertionError(evidence)
    time.sleep(0.3)
assert health == {"ok": True, "version": "0.3.0-rc.17", "home_assistant": "2026.12.2-ci", "read_only": True}, health
for path, code in [("/", 403), ("/api/v1/proofs/status", 401)]:
    try:
        get("http://127.0.0.1:8099" + path)
    except HTTPError as exc:
        assert exc.code == code, (path, exc.code)
    else:
        raise AssertionError("Unexpected unauthenticated access: " + path)
print("Actual s6 startup: health OK, read-only Supervisor auth and events OK")
PY

test "$(docker inspect --format '{{.State.Running}}' "$candidate")" = true
docker stop -t 10 "$candidate" >/dev/null
test "$(docker inspect --format '{{.State.ExitCode}}' "$candidate")" = 0
docker logs "$candidate" >"$tmp/log.txt" 2>&1
! grep -qE 'SUPERVISOR_TOKEN absent|Unclosed client session' "$tmp/log.txt"
printf '%s\n' 'RC16 startup failure reproduced; RC17 stopped cleanly.'
