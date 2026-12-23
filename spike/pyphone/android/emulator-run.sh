#!/usr/bin/env bash
# With an Android emulator attached (adb): installs the probe's app, starts it and waits until it has ended.
#   first   the whole probe, on a thread with a stack of 8 MB. Python's own files are unpacked on this first start.
#   second  the app once more from a stopped state, benchmarks only, on a thread with Java's own stack size:
#           what a later start of Python costs.
#   third   the same on a thread with a stack of 8 MB.
#   page    a page of the app asks Python through the app, with no socket in between.
#   plain   the same screen without Python (the other app), for its memory.
# An emulator that has just started is busy with itself, and the app then runs several times slower. So before
# each start this waits until the emulator is quiet, and says how busy it was.
# The system's log is written to files from before each start, because the log's own memory is small and loses
# lines. The logs hold only what the emulator and the made-up data of the probe say.
#   $1: the folder for the logs    $2: a name for the summaries
# Before: gradle :app:assembleDebug :plain:assembleDebug
set -uo pipefail
out=${1:?the folder for the logs}
name=${2:-android}
here=$(cd "$(dirname "$0")" && pwd)
scripts=$(cd "$here/.." && pwd)
apk="$here/app/build/outputs/apk/debug/app-debug.apk"
plain_apk="$here/plain/build/outputs/apk/debug/plain-debug.apk"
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

# How busy the emulator's processors were over five seconds, in percent of all of them; -1 if that cannot be read.
busy() {
    adb shell 'head -n 1 /proc/stat; sleep 5; head -n 1 /proc/stat' 2>/dev/null | tr -d '\r' | awk '
        $1 == "cpu" { total = 0; for (i = 2; i <= NF; i++) total += $i; idle = $5; lines++ }
        lines == 1 && !first { first = 1; total1 = total; idle1 = idle }
        END {
            if (lines == 2 && total > total1) printf "%d\n", 100 - 100 * (idle - idle1) / (total - total1)
            else print -1
        }'
}

# Waits until the emulator is quiet: under 15 % busy twice in a row, or $1 seconds at most.
settle() {
    local limit=$1 waited=0 quiet=0 now
    while [ $waited -lt "$limit" ]; do
        now=$(busy)
        now=${now:--1}
        waited=$((waited + 5))
        if [ "$now" -lt 0 ]; then
            echo "how busy the emulator is cannot be read; waiting 60 s instead"
            sleep 60
            return
        fi
        if [ "$now" -lt 15 ]; then quiet=$((quiet + 1)); else quiet=0; fi
        if [ $quiet -ge 2 ]; then
            echo "quiet after $waited s: $now % busy, load $(adb shell cat /proc/loadavg | tr -d '\r')"
            return
        fi
        if [ $((waited % 30)) -eq 0 ]; then
            echo "... waiting for the emulator to be quiet: $now % busy after $waited s"
        fi
    done
    echo "::warning::the emulator is still $now % busy after $limit s; going on"
}

# Starts the app with the given extras and waits for its last line.
# $1: the log's name, $2: seconds to wait at most for a quiet emulator, $3: seconds to wait at most for the app.
launch() {
    local label=$1 log="$out/$1.txt" limit=$3 since reader waited=0 gone=0
    echo "== start: $label"
    adb shell am force-stop $app
    settle "$2"
    shift 3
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

# The app's memory as the system counts it. $1: the file to keep it in, $2: the app.
meminfo() {
    adb shell dumpsys meminfo "$2" > "$out/$1"
    sed -n '/App Summary/,/TOTAL PSS/p' "$out/$1"
}

failed=0

launch first 300 2700
python3 "$scripts/read_log.py" "$out/first.txt" "$name, first start, whole probe" || failed=1
if ! grep -q ">>>>>>>>>> EXIT 0 <<<<<<<<<<" "$out/first.txt"; then
    echo "::error::the probe did not end with EXIT 0"
    failed=1
fi
echo "== memory of the app after the whole probe, as the system counts it (dumpsys meminfo, KB)"
meminfo meminfo.txt $app

echo "== what the app keeps on the emulator (KB): Python's unpacked files, then all files, then the cache"
adb shell run-as $app du -sk files/chaquopy files cache | tee "$out/on-device.txt"
adb shell run-as $app du -k -d 2 files/chaquopy | tee -a "$out/on-device.txt"
adb shell run-as $app ls -lR files/chaquopy >> "$out/on-device.txt"
echo "== the installed app's own file"
base=$(adb shell pm path $app | tr -d '\r' | sed -n 's/^package://p' | head -1)
adb shell ls -l "$base" | tee -a "$out/on-device.txt"
adb shell ls -lR "$(dirname "$base")" >> "$out/on-device.txt"

launch second 120 900 --es skip tests,abilities --ei stack_mb 0
python3 "$scripts/read_log.py" "$out/second.txt" "$name, second start, benchmarks only, Java's stack size" || failed=1

launch third 120 900 --es skip tests,abilities
python3 "$scripts/read_log.py" "$out/third.txt" "$name, third start, benchmarks only, a stack of 8 MB" || failed=1
echo "== memory of the app after the benchmarks, as the system counts it (dumpsys meminfo, KB)"
meminfo meminfo-benchmarks.txt $app

launch page 120 300 --es mode page
python3 "$here/page_lines.py" "$out/page.txt" "$name, a page of the app asks Python" || failed=1
echo "== memory of the app with its page, as the system counts it (dumpsys meminfo, KB)"
meminfo meminfo-page.txt $app
adb shell am force-stop $app

echo "== the same screen without Python"
if adb install -r "$plain_apk"; then
    adb logcat -c || true
    adb shell am start -W -n $app.plain/.MainActivity
    sleep 5
    adb logcat -d -v threadtime > "$out/plain.txt"
    grep -o 'PYPROBE {.*' "$out/plain.txt"
    meminfo meminfo-plain.txt $app.plain
    adb shell am force-stop $app.plain
else
    echo "::warning::the app without Python was not installed"
fi

exit $failed
