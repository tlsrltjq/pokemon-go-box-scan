#!/bin/bash
# GitHub's check that Python works inside the app (.github/workflows/iphone.yml). It runs on any Mac with Xcode,
# after ios/python.sh:
#
#   bash ios/simulator-test.sh OUT
#
# Builds the app for an iPhone simulator as Xcode's Run button builds it (Release), with one addition: the
# SELFTEST condition, which compiles the app's own test in (ios/BoxScan/TrialView.swift). Then it starts the app
# with BOXSCAN_SELFTEST set: the app starts Python, times a recommendation, lets the battle screen calculate one by
# itself, follows an address that the server moved, and has a download and a body that is too large refused. Last
# it builds the app again with another made-up box and checks that the app shows that one. OUT gets what the app
# said, the builds' logs and a picture of each screen that the app asked a picture of. GitHub keeps those, so this
# runs with the made-up data only.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
OUT="${1:?where the logs and the pictures go}"
BUNDLE="app.boxscan.phone"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

if ! grep -q '"made_up": true' "$HERE/python-build/seed/seed.json"; then
    echo "The trial's data is not the made-up one: run 'sh ios/python.sh --made-up' first." >&2
    exit 1
fi

cd "$REPO"
uv run --quiet --locked python "$HERE/simulator.py" "$OUT/simulator.env"
. "$OUT/simulator.env"
SECONDS=0
xcrun simctl bootstatus "$SIM_UDID" -b > /dev/null
echo "simulator: $SIM_NAME, iOS $SIM_IOS ($SIM_BUILD), ready after $SECONDS s"

build() {  # LOG: the app for that simulator; a second build only puts Python and the data in again
    SECONDS=0
    if ! xcodebuild -project "$HERE/BoxScan.xcodeproj" -scheme BoxScan -configuration Release \
        -destination "platform=iOS Simulator,id=$SIM_UDID" -derivedDataPath "$OUT/derived" \
        'SWIFT_ACTIVE_COMPILATION_CONDITIONS=$(inherited) SELFTEST' build > "$1" 2>&1; then
        grep -n -E "error:|error |\*\* BUILD" "$1" | cut -c 1-600 | tail -40 || true
        tail -30 "$1" | cut -c 1-400
        exit 1
    fi
    echo "building for the simulator took $SECONDS s"
}

build "$OUT/build.txt"
grep -E "warning: " "$OUT/build.txt" | grep -E "Engine|WebScreen|TrialView|PythonHost" | cut -c 1-300 | sort -u \
    | head -20 || true

APP="$OUT/derived/Build/Products/Release-iphonesimulator/BoxScan.app"
PACKAGES="$(ls -d "$APP"/python/lib/python3.*/site-packages)"
echo "== the app as built (KB): whole, Python's library and packages, the program's code, the trial's data"
du -sk "$APP" "$APP/python" "$APP/app" "$APP/seed" "$APP/Frameworks" | sed "s|$APP|BoxScan.app|"
echo "frameworks: $(ls "$APP/Frameworks" | wc -l | tr -d ' ') (Python itself and one for each binary module)"
echo "== the largest parts of Python's library (KB)"
du -sk "$APP"/python/lib/python3.*/* | sort -rn | head -12 | sed "s|$APP/||"
echo "packages: $(cd "$PACKAGES" && ls -d ./*.dist-info | sed -e 's|^\./||' -e 's|\.dist-info$||' | tr '\n' ' ')"
if [ -e "$PACKAGES/uvicorn" ]; then
    echo "The app must not carry a socket server (uvicorn)." >&2
    exit 1
fi
xcrun simctl install "$SIM_UDID" "$APP"

launch() {  # KIND LOG: one start of the app, until it says that it is done or six minutes have passed. The app
    # waits after "SELFTEST SHOT name" until the file shot-name appears in its temporary folder.
    local kind="$1" log="$2" run taken=" " name
    : > "$log"
    SIMCTL_CHILD_BOXSCAN_SELFTEST="$kind" xcrun simctl launch --console-pty --terminate-running-process \
        "$SIM_UDID" "$BUNDLE" > "$log" 2>&1 &
    run=$!
    for _ in $(seq 1 720); do
        for name in $(grep -a "^SELFTEST SHOT " "$log" | tr -d '\r' | awk '{print $3}'); do
            case "$taken" in
                *" $name "*) ;;
                *)
                    xcrun simctl io "$SIM_UDID" screenshot "$OUT/$name.png" > /dev/null 2>&1 \
                        || echo "no picture of $name"
                    touch "$(xcrun simctl get_app_container "$SIM_UDID" "$BUNDLE" data)/tmp/shot-$name" \
                        || echo "the app was not told that the picture of $name is taken"
                    taken="$taken$name "
                    ;;
            esac
        done
        if grep -a -q -E "^SELFTEST (DONE|FAILED)" "$log" || ! kill -0 "$run" 2> /dev/null; then
            break
        fi
        sleep 0.5
    done
    kill "$run" 2> /dev/null || true
    xcrun simctl terminate "$SIM_UDID" "$BUNDLE" > /dev/null 2>&1 || true
    grep -a "SELFTEST" "$log" | tr -d '\r' | cut -c 1-1500 || true
    if ! grep -a -q "^SELFTEST DONE" "$log"; then
        echo "== the app did not reach the end. What else it printed:"
        grep -a -v "^SELFTEST" "$log" | tr -d '\r' | cut -c 1-400 | tail -60 || true
        echo "== the system's log about the app"
        xcrun simctl spawn "$SIM_UDID" log show --last 5m --style compact --predicate 'process == "BoxScan"' \
            2> /dev/null | cut -c 1-400 | tail -60 || true
        echo "== reports of a crash"
        ls -t "$HOME/Library/Logs/DiagnosticReports" 2> /dev/null | grep -i boxscan | head -3 || true
        return 1
    fi
}

echo "== the first start after installing: Python, three recommendations, the battle screen"
launch all "$OUT/selftest.txt"
# Python keeps the modules it compiled at the first start, so later starts tell how long a start usually takes.
for round in 2 3; do
    echo "== start $round: only until Python is ready"
    launch start "$OUT/start-$round.txt"
done

# An app built with other data (sh ios/python.sh --data ...) must show that data, not what an earlier build left on
# the phone. Here the other data is a smaller made-up box. Whatever happens next, the usual made-up box is put back
# at the end, so that a build after this script carries the same data as one before it.
trap 'cd "$REPO" && uv run --quiet --locked python harness/phone_seed.py made-up "$HERE/python-build/seed" || true' EXIT
echo "== the app built again with another box (120), installed over the first"
cp "$HERE/python-build/seed/seed.json" "$OUT/first-seed.json"
uv run --quiet --locked python harness/phone_seed.py made-up "$HERE/python-build/seed" --box 120
build "$OUT/build-again.txt"
xcrun simctl install "$SIM_UDID" "$APP"
# The first build's data must still be on the simulator here, or the start below would not show that the app
# replaces it.
LEFT="$(xcrun simctl get_app_container "$SIM_UDID" "$BUNDLE" data)/Library/Application Support/data/seed.json"
if ! cmp -s "$OUT/first-seed.json" "$LEFT"; then
    echo "The first build's data is gone from the simulator: nothing would show that the app replaces it." >&2
    exit 1
fi
echo "the first build's data is still on the simulator"
launch start "$OUT/start-other.txt"
if ! grep -a -q "^SELFTEST python .* box 120 made-up true" "$OUT/start-other.txt"; then
    echo "The app kept the data of the build before." >&2
    exit 1
fi
ls -l "$OUT"/*.png || true
