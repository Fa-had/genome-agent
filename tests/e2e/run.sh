#!/bin/sh
# Build the app, run all end-to-end tests, and always remove the E2E stack. Used by: make e2e
cd "$(dirname "$0")/../.." || exit 1
# -p: COMPOSE_PROJECT_NAME would win over the name in the file, and could point this at the real app
stack="docker compose -p genome-e2e -f docker-compose.e2e.yml"

clean_up() {
    code=$? # keep the result of the tests
    [ "$code" -eq 0 ] || $stack logs --tail 40 api worker # they are gone after the next line
    $stack --profile test down -v ||
        echo "WARNING: the E2E stack was not removed. Try: $stack --profile test down -v" >&2
    exit "$code"
}
trap clean_up EXIT
trap 'exit 130' INT TERM # Ctrl+C removes the stack too

$stack up -d --build --wait || exit 1
# The offline demo job, for offline-demo.spec.ts (same password there)
$stack exec -T -e DEMO_PASSWORD=offline-demo-e2e api python scripts/seed_demo.py || exit 1
$stack run --build --rm playwright
