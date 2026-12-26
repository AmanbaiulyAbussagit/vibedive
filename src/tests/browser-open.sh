#!/bin/bash
# Open an address in the test browser (VIBEDIVE_BROWSER for the tests)
D="$HOME/.cache/vibedive-test/profile"
exec /usr/bin/brave-origin --user-data-dir="$D" --no-first-run --no-default-browser-check --mute-audio --ozone-platform=wayland \
    --force-renderer-accessibility=basic --force-device-scale-factor=0.8 --disable-gpu-compositing "$@" >/dev/null 2>&1
