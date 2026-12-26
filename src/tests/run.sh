#!/bin/sh
# One process at a time, with a fresh language selection for each suite.
set -eu
cd "$(dirname "$0")/.."
run() {
    VIBEDIVE_LANG="$1" .venv/bin/python -m pytest -q -p no:cacheprovider "$2"
}
case "${1:-all}" in
    en) run en tests/en ;;
    ru) run ru tests ;;
    all) run en tests/en; run ru tests ;;
    *) echo 'Usage: tests/run.sh [en|ru|all]' >&2; exit 2 ;;
esac
