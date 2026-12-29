#!/usr/bin/env bash
# Disposable GitHub runner only, no user data or router connection.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
export XDG_DATA_HOME="$RUNNER_TEMP/demo-test-data"
export XDG_CONFIG_HOME="$RUNNER_TEMP/demo-test-config"
export QT_QPA_PLATFORM=xcb
pkg=hotspot-manager-v2
db=$XDG_DATA_HOME/HotSpotManagerV2/hotspot.sqlite3
test ! -e "$db"
xvfb-run -a release/*.AppImage --appimage-extract-and-run --smoke
sudo dpkg -i release/*.deb
xvfb-run -a "$pkg" --smoke
# An isolated, ordinary launch, using the existing XDG location and window close.
cat > "$RUNNER_TEMP/launch.sh" <<'LAUNCH'
set -eu
openbox > /dev/null 2>&1 &
sleep 1
hotspot-manager-v2 &
pid=$!
window=$(timeout 30 xdotool search --sync --onlyvisible --name '2\.0\.0-rc\.2' |head -1)
test -n "$window"
xdotool windowactivate --sync "$window"
xdotool key alt+F4
wait "$pid"
LAUNCH
timeout 55 xvfb-run -a bash "$RUNNER_TEMP/launch.sh"
test -s "$db"
sqlite3 "$db" "INSERT INTO routers VALUES('preserve','example.invalid',443,'fixture','https');"
sudo dpkg -i release/*.deb
timeout 55 xvfb-run -a bash "$RUNNER_TEMP/launch.sh"
sudo dpkg -r "$pkg"
test "$(sqlite3 "$db" 'PRAGMA user_version; SELECT id FROM routers; PRAGMA integrity_check;')" = $'4\npreserve\nok'
