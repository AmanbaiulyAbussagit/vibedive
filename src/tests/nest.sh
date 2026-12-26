#!/bin/bash
# An invisible test Hyprland for VibeDive: its own screen TEST 1920×1080 ×1.5,
# the user's windows, focus and cursor are not touched.
#   tests/nest.sh start | stop | env | room     (env prints lines for `eval`; room tells whether a test fits in memory)
set -u
# The laptop has little memory and others may be working on it: when it runs short, earlyoom closes their browsers.
room() {
    local free swap
    free=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo); swap=$(awk '/SwapFree/{print int($2/1024)}' /proc/meminfo)
    [ "$free" -ge 1900 ] && [ "$swap" -ge 500 ] && return 0
    echo "not enough memory: $free MB free and $swap MB of swap, the test is postponed"; return 1
}
DIR="${XDG_RUNTIME_DIR:?}/vibedive-nest"; STATE="$DIR/env"
stop() {
    [ -f "$STATE" ] || { echo "not running"; return 0; }
    # shellcheck disable=SC1090
    source "$STATE"
    [ -n "${NEST_PID:-}" ] && [ "$(cat "/proc/$NEST_PID/comm" 2>/dev/null)" = Hyprland ] && kill "$NEST_PID"
    rm -f "$STATE"; echo "the test Hyprland is stopped"
}
start() {
    [ -f "$STATE" ] && stop
    mkdir -p "$DIR"
    cat > "$DIR/hyprland.lua" <<'LUA'
hl.monitor({ output = "WAYLAND-1", disabled = true })
hl.monitor({ output = "TEST", mode = "1920x1080@60", position = "0x0", scale = 1.5 })
hl.config({
    ecosystem = { no_update_news = true, no_donation_nag = true },
    misc = { disable_hyprland_logo = true, disable_splash_rendering = true, focus_on_activate = true },
    animations = { enabled = false },
    input = { kb_layout = "us,ru", follow_mouse = 1 },
    general = { gaps_in = 0, gaps_out = 0, border_size = 0 },
})
LUA
    # The user starts kitty with --single-instance: such a window would open on their real screen
    rm -rf "$DIR/data"; mkdir -p "$DIR/data/applications"
    local f
    for f in "$HOME/.local/share/applications"/*.desktop; do [ -e "$f" ] && ln -s "$f" "$DIR/data/applications/"; done
    rm -f "$DIR/data/applications/kitty.desktop"
    sed 's/--single-instance//' "$HOME/.local/share/applications/kitty.desktop" /dev/null > "$DIR/data/applications/kitty.desktop"
    [ -s "$DIR/data/applications/kitty.desktop" ] || rm -f "$DIR/data/applications/kitty.desktop"
    # When Claude Code sees someone else's XDG_DATA_HOME, it moves ~/.local/bin/claude into this temporary folder (that is how
    # the user lost the claude command on 2026-12-24). So terminals here use the usual data folder and do not update.
    mkdir -p "$DIR/bin"
    printf '#!/bin/sh\nexec env -u XDG_DATA_HOME DISABLE_AUTOUPDATER=1 /usr/bin/kitty "$@"\n' > "$DIR/bin/kitty"; chmod +x "$DIR/bin/kitty"
    sed -i "s#^\(Exec\|TryExec\)=\(/usr/bin/\)\?kitty#\1=$DIR/bin/kitty#" "$DIR/data/applications/kitty.desktop" 2>/dev/null
    local before after pid sig wl
    before=$(hyprctl -j instances | python3 -I -c 'import json,sys; print(" ".join(i["instance"] for i in json.load(sys.stdin)))')
    env -u HYPRLAND_INSTANCE_SIGNATURE PATH="$DIR/bin:$PATH" DISABLE_AUTOUPDATER=1 XDG_DATA_HOME="$DIR/data" HYPRLAND_NO_SD_VARS=1 HYPRLAND_NO_SD_NOTIFY=1 HYPRLAND_NO_SD_TARGET=1 \
        HYPRLAND_NO_CRASHREPORTER=1 setsid Hyprland -c "$DIR/hyprland.lua" >"$DIR/out.log" 2>&1 </dev/null &
    pid=$!
    for _ in $(seq 60); do
        sleep 0.1
        after=$(BEFORE="$before" python3 -I -c '
import json,os,subprocess
old=set(os.environ["BEFORE"].split())
for i in json.loads(subprocess.run(["hyprctl","-j","instances"],capture_output=True,text=True).stdout or "[]"):
    if i["instance"] not in old: print(i["instance"], i["wl_socket"])')
        [ -n "$after" ] && break
    done
    [ -z "$after" ] && { echo "did not start, see $DIR/out.log"; kill "$pid" 2>/dev/null; return 1; }
    read -r sig wl <<<"$after"
    HYPRLAND_INSTANCE_SIGNATURE=$sig hyprctl output create headless TEST >/dev/null
    printf 'NEST_SIG=%s\nNEST_WL=%s\nNEST_PID=%s\n' "$sig" "$wl" "$pid" > "$STATE"
    sleep 0.3; cat "$STATE"
    HYPRLAND_INSTANCE_SIGNATURE=$sig hyprctl -j monitors | python3 -I -c 'import json,sys; [print("screen",m["name"],m["width"],m["height"],m["scale"]) for m in json.load(sys.stdin)]'
}
case "${1:-}" in
    start) start ;;
    stop) stop ;;
    room) room ;;
    env) source "$STATE"; echo "export HYPRLAND_INSTANCE_SIGNATURE=$NEST_SIG WAYLAND_DISPLAY=$NEST_WL; unset DISPLAY" ;;
    *) echo "usage: $0 start|stop|env|room"; exit 2 ;;
esac
