#!/bin/bash
# A separate browser for the tests (its own profile, the usual Brave is not touched): browser.sh start [address] | stop
D="$HOME/.cache/vibedive-test/profile"; H="$(cd "$(dirname "$0")" && pwd)"
pids() { ps -eo pid,args | awk -v d="$D" 'index($0,d) && !/--type=/ && !/awk/ {print $1}'; }
case "${1:-}" in
stop) none=0      # the assistant may have just opened one more window: wait until there are no new ones for half a second
    for _ in $(seq 40); do
        if [ -z "$(pids)" ]; then none=$((none + 1)); [ $none -ge 3 ] && break
        else none=0; for p in $(pids); do kill -TERM "$p" 2>/dev/null; done; fi
        sleep 0.2
    done ;;
start) rm -rf "$D"; mkdir -p "$D"; : > "$D/First Run"      # a clean profile: no old tabs and no welcome window
    echo '{"brave":{"origin":{"free_tier_accepted":true}}}' > "$D/Local State"
    if [ -n "${VIBEDIVE_TEST_DOWNLOADS:-}" ]; then        # where to download without asking
        mkdir -p "$D/Default"; printf '{"translate":{"enabled":false},"download":{"default_directory":"%s","prompt_for_download":false}}' "$VIBEDIVE_TEST_DOWNLOADS" > "$D/Default/Preferences"
    fi
    setsid /usr/bin/brave-origin --user-data-dir="$D" --no-first-run --no-default-browser-check --mute-audio --ozone-platform=wayland \
        --force-renderer-accessibility=basic --force-device-scale-factor=0.8 --disable-gpu-compositing "${2:-file://$H/mail.html}" >"$D/../brave.log" 2>&1 </dev/null &
    for _ in $(seq 75); do sleep 0.2; hyprctl -j clients | grep -qE '"title": ".+ – Brave' && break; done; sleep 0.5 ;;
*) echo "browser.sh start [address] | stop"; exit 2 ;;
esac
