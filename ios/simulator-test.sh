#!/bin/bash
# GitHub's check of the app with the computer's program inside it (.github/workflows/iphone.yml). It runs on any Mac
# with Xcode, after ios/python.sh:
#
#   bash ios/simulator-test.sh OUT
#
# Builds the app for an iPhone simulator as Xcode's Run button builds it (Release), with one addition: the SELFTEST
# condition, which compiles the app's own test in (ios/BoxScan/SelfTest.swift). It puts a scan file with two drawn
# Pokémon into the app's folder and starts the app with BOXSCAN_SELFTEST set. The app then starts Python, times a
# recommendation, lets the battle screen calculate one by itself, follows an address that the server moved, stops a
# long calculation and the one of today's bosses and goes on with that, has a download and a body that is too large
# refused, hands a file to the iPhone's share sheet, saves a Pokémon of the scan to the box, deletes the scan, reads a
# recording of the same two Pokémon with the iPhone's own functions, gives a second profile a box of its own and takes
# it away, and opens every page. Then the app is built again with another made-up box, which must not take the place of
# the one that something was saved into, and last without a box, as one for others is: it begins with an empty one, and
# gets the backup that the first app made. OUT gets what the app said, the builds' logs and a picture of each screen
# that the app asked a picture of. GitHub keeps those, so this runs with the made-up data only. An app that is on that
# simulator already goes first, with its data.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
OUT="${1:?where the logs and the pictures go}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

if ! grep -q '"made_up": true' "$HERE/python-build/seed/seed.json"; then
    echo "The trial's data is not the made-up one: run 'sh ios/python.sh --made-up' first." >&2
    exit 1
fi

# The scan and the recording: the files that ScanCore's own tests leave behind (GitHub ran them just before), or new
# ones.
SCAN="${BOXSCAN_PHONE_FILE:-$OUT/made-up.boxscan}"
MOVIE="${BOXSCAN_RECORDING_FILE:-$OUT/made-up.mov}"
if [ ! -s "$SCAN" ] || [ ! -s "$MOVIE" ]; then
    (cd "$HERE/ScanCore" && BOXSCAN_PHONE_FILE="$SCAN" BOXSCAN_RECORDING_FILE="$MOVIE" swift test \
        --filter 'testAScanOfTwoPokemonBecomesAFile|testARecordingGivesTheSameScanAsTheScreen') \
        > "$OUT/scan-file.txt" 2>&1 || { tail -20 "$OUT/scan-file.txt"; exit 1; }
fi

cd "$REPO"
# The usual made-up box, with raids for today: so many that their calculation can be stopped half-way. Whatever happens
# next, the usual one is put back at the end, so that a build after this script carries the same data as one before it.
made_up() { uv run --quiet --locked python harness/phone_seed.py made-up "$HERE/python-build/seed" "$@"; }
trap 'cd "$REPO" && made_up || true' EXIT
made_up --bosses 45
uv run --quiet --locked python "$HERE/simulator.py" "$OUT/simulator.env"
. "$OUT/simulator.env"
SECONDS=0
xcrun simctl bootstatus "$SIM_UDID" -b > /dev/null
echo "simulator: $SIM_NAME, iOS $SIM_IOS ($SIM_BUILD), ready after $SECONDS s"

APP="$OUT/derived/Build/Products/Release-iphonesimulator/BoxScan.app"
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
    # A simulator does not mind an app that was changed after it was signed; an iPhone does not take it.
    codesign --verify --deep --strict "$APP"
}

build "$OUT/build.txt"
grep -E "$HERE/.*warning: " "$OUT/build.txt" | grep -v "was deprecated in" | cut -c 1-300 | sort -u | head -20 || true

# Once a team is chosen in Xcode, its number is a part of the app's name.
BUNDLE="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$APP/Info.plist")"
PACKAGES="$(ls -d "$APP"/python/lib/python3.*/site-packages)"
echo "== the app as built (KB): whole, Python's library and packages, the program's code, the data it begins with"
du -sk "$APP" "$APP/python" "$APP/app" "$APP/seed" "$APP/Frameworks" | sed "s|$APP|BoxScan.app|"
echo "frameworks: $(ls "$APP/Frameworks" | wc -l | tr -d ' ') (Python itself and one for each binary module)"
echo "== the largest parts of Python's library (KB)"
du -sk "$APP"/python/lib/python3.*/* | sort -rn | head -12 | sed "s|$APP/||"
echo "packages: $(cd "$PACKAGES" && ls -d ./*.dist-info | sed -e 's|^\./||' -e 's|\.dist-info$||' | tr '\n' ' ')"
if [ -e "$PACKAGES/uvicorn" ]; then
    echo "The app must not carry a socket server (uvicorn)." >&2
    exit 1
fi
# From nothing, as on a phone that has not had the app: with it goes what an earlier run left in it.
xcrun simctl uninstall "$SIM_UDID" "$BUNDLE" > /dev/null 2>&1 || true
xcrun simctl install "$SIM_UDID" "$APP"

launch() {  # KIND LOG: one start of the app, until it says that it is done or twelve minutes have passed. The app
    # waits after "SELFTEST SHOT name" until the file shot-name appears in its temporary folder.
    local kind="$1" log="$2" run taken=" " name
    : > "$log"
    SIMCTL_CHILD_BOXSCAN_SELFTEST="$kind" xcrun simctl launch --console-pty --terminate-running-process \
        "$SIM_UDID" "$BUNDLE" > "$log" 2>&1 &
    run=$!
    for _ in $(seq 1 1440); do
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
    grep -a "^SELFTEST" "$log" | grep -a -v "^SELFTEST request" | tr -d '\r' | cut -c 1-1500 || true
    echo "requests of its pages, by answer: $(grep -a "^SELFTEST request" "$log" | tr -d '\r' \
        | sed 's/.* -> \([0-9]*\) .*/\1/' | sort | uniq -c | awk '{printf "%s x %s  ", $2, $1}')"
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

DATA="$(xcrun simctl get_app_container "$SIM_UDID" "$BUNDLE" data)"
cp "$SCAN" "$DATA/Documents/박스 스캔 2026-12-28 211305.boxscan"
cp "$MOVIE" "$DATA/tmp/made-up.mov"
echo "== the first start after installing: Python, recommendations, a scan, a recording, every page"
launch all "$OUT/selftest.txt"
# Python keeps the modules it compiled at the first start, so later starts tell how long a start usually takes.
for round in 2 3; do
    echo "== start $round: only until Python is ready"
    launch start "$OUT/start-$round.txt"
done

# A later build must not take away what was saved on the phone (ScanCore/DataFolder.swift; its tests have the rest).
# The first start saved a Pokémon, so the smaller made-up box of the next build stays out.
echo "== the app built again with another box (120), installed over the first"
cp "$HERE/python-build/seed/seed.json" "$OUT/first-seed.json"
made_up --box 120
build "$OUT/build-again.txt"
xcrun simctl install "$SIM_UDID" "$APP"
# The first build's data must still be on the simulator here, or the start below would not show that the app keeps it.
LEFT="$(xcrun simctl get_app_container "$SIM_UDID" "$BUNDLE" data)/Library/Application Support/data/seed.json"
if ! cmp -s "$OUT/first-seed.json" "$LEFT"; then
    echo "The first build's data is gone from the simulator: nothing would show that the app keeps it." >&2
    exit 1
fi
echo "the first build's data is still on the simulator"
launch start "$OUT/start-other.txt"
KEPT="$(grep -a -o "made-up true seed [0-9]* box [0-9]*" "$OUT/start-3.txt")"
if ! grep -a -q "$KEPT" "$OUT/start-other.txt"; then
    echo "The box of the first build ($KEPT) is not there any more." >&2
    exit 1
fi

echo "== the app built again without a box, on a simulator that has not had it"
BACKUP="$(find "$(xcrun simctl get_app_container "$SIM_UDID" "$BUNDLE" data)/Library/Application Support/data" \
    -name 'boxscan-backup-*.zip' | head -1)"
cp "$BACKUP" "$OUT/backup.zip"
made_up --box 0 --bosses 12
build "$OUT/build-empty.txt"
xcrun simctl uninstall "$SIM_UDID" "$BUNDLE"
xcrun simctl install "$SIM_UDID" "$APP"
cp "$OUT/backup.zip" "$(xcrun simctl get_app_container "$SIM_UDID" "$BUNDLE" data)/tmp/backup.zip"
launch empty "$OUT/empty.txt"
ls -l "$OUT"/*.png || true
