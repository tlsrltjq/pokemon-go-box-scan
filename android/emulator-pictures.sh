#!/usr/bin/env bash
# With an Android emulator attached (adb) and the debug build installed: pictures of the app's screens, for looking at
# them after a change. What they show is made up (the debug build's "pretend" start, MainActivity.kt): Pokémon of a
# scan that never ran. By day, by night, and with large text. The pictures go to the folder $1.
set -uo pipefail
out=${1:?the folder for the pictures}
mkdir -p "$out"
app=app.boxscan.phone
read -r width height <<< "$(adb shell wm size | tr -d '\r' | sed -n 's/.*: \([0-9]*\)x\([0-9]*\)$/\1 \2/p' | tail -1)"

picture() {
    sleep 3
    adb exec-out screencap -p > "$out/$1.png"
}
# Starts the app anew, so that nothing of the screen before is left, and waits until its screen is there.
open() { adb shell am start -S -W -n $app/.MainActivity "$@" > /dev/null; }
lower() { adb shell input swipe $((width / 2)) $((height * 7 / 10)) $((width / 2)) $((height / 4)) 300; }

open; picture home
lower; picture home-lower
open --es pretend scanning; picture scanning
open --es pretend missed; picture missed
open --es pretend saved; picture saved
lower; picture saved-lower
adb shell cmd uimode night yes
open; picture night-home
open --es pretend missed; picture night-missed
open --es pretend saved; picture night-saved
adb shell cmd uimode night no
adb shell settings put system font_scale 1.5
open; picture large-home
open --es pretend missed; picture large-missed
adb shell settings put system font_scale 1.0
ls -l "$out"
