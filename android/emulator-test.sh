#!/usr/bin/env bash
# With an Android emulator attached (adb): installs the debug build and its tests and runs them.
#   RulesTest: the reading rules answer the made-up cases with the phone's own pattern engine.
#   FilesTest: what the phone's file picker is told about the saved scans.
#   ReadingTest: the app's text engine reads the made-up screens; the scan file goes to $1.
#   CaptureTest: whole scans of the emulator's own screen through the system's window for sharing, of the whole
#     screen and of one app; the file of the first goes to $2.
# Before: gradle :app:assembleDebug :app:assembleDebugAndroidTest
set -euo pipefail
read_file=${1:?where the scan file of the made-up screens goes}
captured_file=${2:?where the scan file of the emulator\'s screen goes}
here=$(cd "$(dirname "$0")" && pwd)
apk="$here/app/build/outputs/apk"
app=app.boxscan.phone

adb install -r "$apk/debug/app-debug.apk"
adb install -r "$apk/androidTest/debug/app-debug-androidTest.apk"
# What a person would allow on a phone: the notice with the stop button and the window over other apps.
adb shell pm grant $app android.permission.POST_NOTIFICATIONS || true
adb shell appops set $app SYSTEM_ALERT_WINDOW allow
# A slow emulator's own apps sometimes do not answer in time; the system's question about that would cover the screen.
adb shell settings put global hide_error_dialogs 1

failed=0
run() {
    adb logcat -c
    adb shell am instrument -w -e class "$app.$1" $app.test/androidx.test.runner.AndroidJUnitRunner \
        | tee /tmp/instrument.txt
    # What was found and what went wrong, if anything. Nothing of a person's phone is on these screens.
    adb logcat -d -s BoxScan:I TestRunner:E AndroidRuntime:E | tail -80
    grep -q "OK (" /tmp/instrument.txt || failed=1
}

run RulesTest
run FilesTest
run ReadingTest
adb exec-out run-as $app cat files/test/made-up.boxscan > "$read_file"
run CaptureTest
adb exec-out run-as $app cat files/test/captured.boxscan > "$captured_file"
ls -l "$read_file" "$captured_file"
exit $failed
