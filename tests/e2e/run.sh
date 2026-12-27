#!/bin/sh
# Build the app, run all end-to-end tests, and always remove the E2E stack. Used by: make e2e
cd "$(dirname "$0")/../.." || exit 1
stack="docker compose -f docker-compose.e2e.yml"

clean_up() {
    code=$? # keep the result of the tests
    [ "$code" -eq 0 ] || $stack logs --tail 40 api worker # they are gone after the next line
    $stack --profile test down -v
    exit "$code"
}
trap clean_up EXIT
trap 'exit 130' INT TERM # Ctrl+C removes the stack too

$stack up -d --build --wait || exit 1
$stack run --build --rm playwright
