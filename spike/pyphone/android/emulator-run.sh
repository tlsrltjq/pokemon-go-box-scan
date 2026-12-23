#!/usr/bin/env bash
# With an Android emulator attached (adb): installs the probe's app, starts it and waits until the probe has ended.
#   1. The whole probe, on a thread with a stack of 8 MB. Python's own files are unpacked on this first start.
#   2. The app once more from a stopped state, benchmarks only, on a thread with Java's own stack size: what a
#      later start of Python costs.
# The system's log is written to files from before each start, because the log's own memory is small and loses
# lines. The logs hold only what the emulator and the made-up data of the probe say.
#   $1: the folder for the logs    $2: a name for the summaries
# Before: gradle :app:assembleDebug
set -uo pipefail
out=${1:?the folder for the logs}
name=${2:-android}
here=$(cd "$(dirname "$0")" && pwd)
scripts=$(cd "$here/.." && pwd)
apk="$here/app/build/outputs/apk/debug/app-debug.apk"
app=app.boxscan.pyprobe
ended='"what":"app end"'
mkdir -p "$out"

echo "== the emulator"
for key in ro.build.version.release ro.build.version.sdk ro.product.cpu.abi ro.product.model; do
    echo "$key: $(adb shell getprop $key | tr -d '\r')"
done
echo "page size: $(adb shell getconf PAGE_SIZE | tr -d '\r'), processors: $(adb shell nproc | tr -d '\r')"
adb shell cat /proc/meminfo | head -3

adb install -r "$apk" || exit 1
# A slow emulator's own apps sometimes do not answer in time; the system's question about that would cover the app.
adb shell settings put global hide_error_dialogs 1
adb shell svc power stayon true
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
adb logcat -G 16M || true

# Starts the app with the given extras and waits for its last line. $1: the log's name, $2: seconds to wait at most.
launch() {
    local label=$1 log="$out/$1.txt" limit=$2 since reader waited=0 gone=0
    shift 2
    adb shell am force-stop $app
    adb logcat -c || true
    since=$(adb shell date "+%m-%d\ %H:%M:%S.000" | tr -d '\r')
    adb logcat -v threadtime -T "$since" > "$log" &
    reader=$!
    sleep 2
    adb shell am start -W -n $app/.MainActivity "$@"
    until grep -q "$ended" "$log"; do
        sleep 5
        waited=$((waited + 5))
        if [ $((waited % 60)) -eq 0 ]; then
            echo "... $waited s: $(grep -c PYPROBE "$log") lines of the probe, the last:" \
                "$(grep PYPROBE "$log" | tail -1 | sed 's/.*PYPROBE //' | cut -c1-160)"
        fi
        if ! kill -0 $reader 2>/dev/null; then
            # The reader of the log has ended. The log's memory still holds this start: read all of it anew.
            echo "the reader of the log ended; reading the log anew"
            adb logcat -v threadtime > "$log" &
            reader=$!
            sleep 2
        fi
        if [ -z "$(adb shell pidof $app | tr -d '\r')" ]; then
            gone=$((gone + 1))
        else
            gone=0
        fi
        if [ $gone -ge 3 ]; then
            echo "::error::$label: the app's process is gone before its last line"
            break
        fi
        if [ $waited -ge "$limit" ]; then
            echo "::error::$label: no last line after $limit s"
            break
        fi
    done
    sleep 3
    kill $reader 2>/dev/null
    wait $reader 2>/dev/null
    # What ended the app, if anything did: a crash in Java or in native code, or the system taking its memory.
    grep -E "FATAL EXCEPTION|Fatal signal|native\.stderr|lowmemorykiller|Process $app .*has died" "$log" | tail -40
}

failed=0

launch first 2700
python3 "$scripts/read_log.py" "$out/first.txt" "$name, first start, whole probe" || failed=1
if ! grep -q ">>>>>>>>>> EXIT 0 <<<<<<<<<<" "$out/first.txt"; then
    echo "::error::the probe did not end with EXIT 0"
    failed=1
fi
echo "== memory of the app after the probe, as the system counts it (dumpsys meminfo)"
adb shell dumpsys meminfo $app | tee "$out/meminfo.txt" | sed -n 1,45p

echo "== what the app keeps on the emulator (KB): Python's unpacked files, then all files, then the cache"
adb shell run-as $app du -sk files/chaquopy files cache | tee "$out/on-device.txt"
adb shell run-as $app du -k -d 2 files/chaquopy | tee -a "$out/on-device.txt"
adb shell run-as $app ls -lR files/chaquopy >> "$out/on-device.txt"
echo "== the installed app's own file"
base=$(adb shell pm path $app | tr -d '\r' | sed -n 's/^package://p' | head -1)
adb shell ls -l "$base" | tee -a "$out/on-device.txt"
adb shell ls -lR "$(dirname "$base")" >> "$out/on-device.txt"

launch second 900 --es skip tests,abilities --ei stack_mb 0
python3 "$scripts/read_log.py" "$out/second.txt" "$name, second start, benchmarks only, Java's stack size" || failed=1

exit $failed
