#!/bin/bash
# Opens the app in an iPhone simulator on this Mac, to look at its screens without an iPhone (docs/iphone-app.md 2.4):
#
#   bash ios/simulator-run.sh              builds the app, puts it on the simulator and starts it
#   bash ios/simulator-run.sh --examples   the same, with a made-up scan to check and save, and a made-up screen
#                                          recording in the simulator's Photos to read
#
# The app has the box that ios/python.sh prepared last: a made-up one, with `--data data` a copy of the user's, or with
# `--game data` an empty one. What was saved in the app stays there from one start to the next. The screen of a game
# cannot be read in a simulator; everything after that is the same as on an iPhone, but for the speed. The build goes
# to Xcode's own folder for such things (DerivedData), nothing into the repository.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
export DEVELOPER_DIR="${DEVELOPER_DIR:-/Applications/Xcode.app/Contents/Developer}"
WORK="$HOME/Library/Developer/Xcode/DerivedData/BoxScan-simulator"
EXAMPLES="no"
case "${1:-}" in
    "") ;;
    --examples) EXAMPLES="yes" ;;
    *)
        echo "쓰는 법: bash ios/simulator-run.sh [--examples]" >&2
        exit 2
        ;;
esac

if [ ! -f "$HERE/python-build/seed/seed.json" ]; then
    echo "앱에 넣을 Python이 아직 없습니다. 먼저 'sh ios/python.sh --data data'를 실행하세요." >&2
    exit 1
fi
if grep -q '"made_up": true' "$HERE/python-build/seed/seed.json"; then
    echo "지어낸 박스로 엽니다. 내 박스로 보려면 'sh ios/python.sh --data data'를 실행한 뒤 다시 여세요."
elif [ -f "$HERE/python-build/seed/profiles.json" ]; then
    echo "이 Mac에 있는 박스의 사본으로 엽니다."
else
    echo "게임 데이터만 넣어 엽니다. 처음에는 박스가 비어 있습니다."
fi

mkdir -p "$WORK"
python3 "$HERE/simulator.py" "$WORK/simulator.env"
. "$WORK/simulator.env"
echo "시뮬레이터 $SIM_NAME(iOS $SIM_IOS)을 켭니다."
xcrun simctl bootstatus "$SIM_UDID" -b > /dev/null
if [ -z "${BOXSCAN_NO_WINDOW:-}" ]; then
    # Xcode 27 shows its simulators in Device Hub, an older one in Simulator.
    open -b com.apple.dt.Devices 2> /dev/null || open -a Simulator --args -CurrentDeviceUDID "$SIM_UDID" 2> /dev/null \
        || echo "시뮬레이터 창을 열지 못했습니다. Xcode 메뉴의 Open Developer Tool에서 여세요."
fi

echo "앱을 빌드합니다. 처음에는 몇 분 걸립니다."
if ! xcodebuild -project "$HERE/BoxScan.xcodeproj" -scheme BoxScan -configuration Release \
    -destination "platform=iOS Simulator,id=$SIM_UDID" -derivedDataPath "$WORK" build > "$WORK/build.txt" 2>&1; then
    grep -E "error:|\*\* BUILD" "$WORK/build.txt" | sort -u | cut -c 1-400 >&2
    echo "빌드하지 못했습니다. 전체 기록: $WORK/build.txt" >&2
    exit 1
fi
APP="$WORK/Build/Products/Release-iphonesimulator/BoxScan.app"
BUNDLE="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$APP/Info.plist")"
xcrun simctl install "$SIM_UDID" "$APP"

if [ "$EXAMPLES" = "yes" ]; then
    echo "지어낸 스캔과 영상을 만들어 넣습니다."
    MADE="$(mktemp -d)"
    trap 'rm -rf "$MADE"' EXIT
    if ! (cd "$HERE/ScanCore" && BOXSCAN_PHONE_FILE="$MADE/made-up.boxscan" BOXSCAN_RECORDING_FILE="$MADE/made-up.mov" \
        swift test --filter 'testAScanOfTwoPokemonBecomesAFile|testARecordingGivesTheSameScanAsTheScreen') \
        > "$WORK/examples.txt" 2>&1; then
        echo "만들지 못했습니다. 기록: $WORK/examples.txt" >&2
        exit 1
    fi
    DATA="$(xcrun simctl get_app_container "$SIM_UDID" "$BUNDLE" data)"
    mkdir -p "$DATA/Documents"
    cp "$MADE/made-up.boxscan" "$DATA/Documents/박스 스캔 $(date '+%Y-%m-%d %H%M%S').boxscan"
    xcrun simctl addmedia "$SIM_UDID" "$MADE/made-up.mov"
fi

xcrun simctl launch --terminate-running-process "$SIM_UDID" "$BUNDLE" > /dev/null
echo "앱을 열었습니다. 시뮬레이터 창에 기기가 여럿이면 $SIM_NAME(iOS $SIM_IOS)을 고르세요."
echo "다 봤으면 'xcrun simctl shutdown $SIM_UDID'로 끕니다."
