#!/bin/bash
# The steps of .github/workflows/pyphone-ios.yml, one word each, so that a step can be read alone:
#   bash spike/pyphone/ios/ci.sh mac | pack | native 3.15 before | simulator | create 3.15 | app 3.15 | ...
# An experiment: this repository's Python inside an iPhone app (Briefcase), in the simulator, next to the same
# probe on the same Mac. Only made-up data goes in and comes out. Needs macOS with Xcode, and uv.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
WORK="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/pyprobe"
LOGS="$WORK/logs"
BRIEFCASE_VERSION="0.4.8"
BUNDLE_ID="org.example.pyprobe"
mkdir -p "$LOGS"

py() {  # a known Python for the helper scripts
    uv run --quiet --no-project --python 3.12 python "$@"
}

summary_of() {  # LOG NAME: what the probe said; fails when the probe did not reach its end
    py "$REPO/spike/pyphone/read_log.py" "$1" "$2"
}

briefcase_of() {  # VERSION: Briefcase runs on the same Python version as the one it puts into the app
    local venv="$WORK/briefcase-$1"
    if [ ! -x "$venv/bin/briefcase" ]; then
        uv venv --quiet --python "$1" "$venv" >&2 || return 1
        uv pip install --quiet --python "$venv/bin/python" "briefcase==$BRIEFCASE_VERSION" >&2 || return 1
    fi
    echo "$venv/bin/briefcase"
}

project_into() {  # FOLDER [REQUIREMENT...]: the Briefcase project with the probe's starter and the packed repository
    local folder="$1"
    shift
    rm -rf "$folder"
    mkdir -p "$folder"
    cp -R "$HERE/pyproject.toml" "$HERE/src" "$HERE/tests" "$folder/"
    cp "$REPO/spike/pyphone/boot.py" "$WORK/repo.zip" "$folder/src/pyprobe/"
    if [ "$#" -gt 0 ]; then
        py - "$folder/pyproject.toml" "$@" <<'EOF'
import sys
from pathlib import Path

path, added = Path(sys.argv[1]), sys.argv[2:]
text = path.read_text(encoding="utf-8")
line = '    "starlette",\n'
if text.count(line) != 1:
    sys.exit("pyproject.toml does not look as expected")
path.write_text(text.replace(line, line + "".join(f'    "{one}",\n' for one in added)), encoding="utf-8")
print("added to the app's requirements:", ", ".join(added))
EOF
    fi
}

made_project() {  # VERSION FOLDER LOG: briefcase create, then the stopwatch in the launcher
    local version="$1" folder="$2" log="$3" briefcase main
    briefcase="$(briefcase_of "$version")" || return 1
    cd "$folder" || return 1
    "$briefcase" create iOS --no-input 2>&1 | tee "$log" || return "$?"
    main="$folder/build/pyprobe/ios/xcode/Pyprobe/main.m"
    cp "$main" "$folder.main.m.orig" || return 1
    py "$HERE/patch_stub.py" "$main" \
        || echo "::warning::the launcher was not changed, so the app prints no 'python start' line"
    return 0
}

packages_of() {  # FOLDER: what pip put into the app for a phone
    local packages="$1/build/pyprobe/ios/xcode/Pyprobe/app_packages.iphoneos"
    (cd "$packages" && ls -d ./*.dist-info | sed -e 's|^\./||' -e 's|\.dist-info$||' | tr '\n' ' ') || true
    echo
    echo "binary modules in them: $(find "$packages" -name '*.so' | wc -l | tr -d ' ')"
    find "$packages" -name '*.so' | sed "s|^$packages/||" | sort | sed -n 1,20p
}

mac() {
    echo "processor: $(sysctl -n machdep.cpu.brand_string)"
    echo "cores: $(sysctl -n hw.ncpu)"
    echo "memory: $(sysctl -n hw.memsize) bytes"
    echo "model: $(sysctl -n hw.model)"
    sw_vers
    uname -m
    xcode-select -p
    xcodebuild -version
    uv --version
    df -h / | tail -1
    echo "== simulator runtimes"
    xcrun simctl list runtimes || true
    echo "== simulator devices"
    xcrun simctl list devices available || true
}

pack() {  # the repository as the app carries it: code and tests, never data/ (the owner's box) and no docs/
    cd "$REPO"
    rm -f "$WORK/repo.zip"
    git archive --format=zip -o "$WORK/repo.zip" HEAD boxscan tests harness phone android ios spike/pyphone/probe.py
    py - "$WORK/repo.zip" <<'EOF'
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as packed:
    names = packed.namelist()
    size = sum(item.file_size for item in packed.infolist())
    own = [item for item in packed.infolist() if item.filename.startswith("boxscan/") and not item.is_dir()]
folders = sorted({name.split("/")[0] for name in names})
print(f"repo.zip: {len(names)} entries, {size} bytes unpacked, folders {folders}")
print(f"the program's own code in it (boxscan/): {len(own)} files, {sum(item.file_size for item in own)} bytes, "
      f"{sum(item.compress_size for item in own)} bytes deflated")
if {"data", "docs"} & set(folders):
    sys.exit("repo.zip must not hold data/ or docs/")
EOF
    ls -l "$WORK/repo.zip"
}

simulator() {
    local code=0
    py "$HERE/simulator.py" "$WORK/simulator.env" || code=$?
    if [ "$code" -eq 2 ]; then
        echo "== no iOS simulator runtime on this Mac: asking Xcode to download the iOS platform"
        xcodebuild -downloadPlatform iOS
        xcrun simctl list runtimes
        py "$HERE/simulator.py" "$WORK/simulator.env"
    elif [ "$code" -ne 0 ]; then
        return "$code"
    fi
    . "$WORK/simulator.env"
    SECONDS=0
    xcrun simctl bootstatus "$SIM_UDID" -b
    echo "the simulator was ready after $SECONDS s"
    xcrun simctl list devices booted
    echo "simulator: $SIM_NAME, iOS $SIM_IOS ($SIM_BUILD)"
}

native() {  # VERSION before|after: the same probe with the Mac's own Python; after = benchmarks only
    local version="$1" when="$2" skip="" code=0
    if [ "$when" = "after" ]; then
        skip="tests,abilities"
    fi
    cd "$REPO"
    PYPROBE_SKIP="$skip" uv run --no-project --python "$version" --with "openpyxl>=3.1,<4" --with starlette \
        python spike/pyphone/boot.py "$WORK/repo.zip" 2>&1 | tee "$LOGS/native-$version-$when.txt" || code=$?
    summary_of "$LOGS/native-$version-$when.txt" "Mac's own Python $version, $when the simulator run" || code=$?
    return "$code"
}

create() {  # VERSION: the Xcode project of the app, with the support package and the requirements
    local version="$1" folder="$WORK/app-$1"
    briefcase_of "$version" > /dev/null
    "$WORK/briefcase-$version/bin/python" -c \
        'import platform, briefcase; print("briefcase", briefcase.__version__, "on Python", platform.python_version())'
    uv pip list --python "$WORK/briefcase-$version/bin/python" 2>/dev/null \
        | grep -iE "^(briefcase|xbuild|pip|build|cookiecutter|setuptools|wheel) " || true
    project_into "$folder"
    SECONDS=0
    made_project "$version" "$folder" "$LOGS/create-$version.txt"
    echo "briefcase create took $SECONDS s"
    local bundle="$folder/build/pyprobe/ios/xcode"
    echo "== the support package"
    ls "$bundle/Support"
    cat "$bundle/Support/VERSIONS" 2>/dev/null || true
    ls "$bundle/Support/Python.xcframework"
    du -sk "$bundle/Support/Python.xcframework"/* | sort -n | tail -8
    echo "== the packages for a phone"
    packages_of "$folder"
}

app() {  # VERSION [KIND]: builds the app for the simulator, starts it in test mode and keeps what it prints
    local version="$1" kind="${2:-}" code=0 briefcase
    local name="sim$kind-$version" folder="$WORK/app$kind-$version"
    local main="$folder/build/pyprobe/ios/xcode/Pyprobe/main.m"
    briefcase="$(briefcase_of "$version")"
    . "$WORK/simulator.env"
    cd "$folder"
    SECONDS=0
    if ! "$briefcase" build iOS --test -d "$SIM_UDID" --no-input 2>&1 | tee "$LOGS/build$kind-$version.txt"; then
        if [ -f "$folder.main.m.orig" ] && ! cmp -s "$folder.main.m.orig" "$main"; then
            echo "::warning::the build failed with the stopwatch in the launcher: building once more without it"
            cp "$folder.main.m.orig" "$main"
            "$briefcase" build iOS --test -d "$SIM_UDID" --no-input 2>&1 | tee -a "$LOGS/build$kind-$version.txt" \
                || return 1
        else
            return 1
        fi
    fi
    echo "building for the simulator took $SECONDS s"
    du -sk "$folder/build/pyprobe/ios/xcode/build/Debug-iphonesimulator/Pyprobe.app" || true
    SECONDS=0
    "$briefcase" run iOS --test --no-update -d "$SIM_UDID" --no-input 2>&1 | tee "$LOGS/$name.txt" || code=$?
    echo "installing and running the app took $SECONDS s (briefcase ended with $code)"
    summary_of "$LOGS/$name.txt" "app$kind with Python $version in the simulator ($SIM_NAME, iOS $SIM_IOS)" || code=$?
    return "$code"
}

relaunch() {  # VERSION: three short starts of the installed app (no tests, no benchmarks), for the start times
    local version="$1" round
    . "$WORK/simulator.env"
    for round in 1 2 3; do
        perl -e 'alarm shift; exec @ARGV' 240 env SIMCTL_CHILD_BRIEFCASE_CONSOLE_OUTPUT=1 \
            SIMCTL_CHILD_PYPROBE_SKIP=tests,bench,abilities \
            xcrun simctl launch --console-pty --terminate-running-process "$SIM_UDID" "$BUNDLE_ID" \
            > "$LOGS/start-$version-$round.txt" 2>&1 || echo "start $round: simctl ended with $?"
    done
    grep -h "PYPROBE" "$LOGS/start-$version-3.txt" | cut -c 1-400 | sed -n 1,40p || true
    py "$HERE/compare.py" starts "Python $version" "$LOGS/start-$version-1.txt" "$LOGS/start-$version-2.txt" \
        "$LOGS/start-$version-3.txt"
    grep -q '"kind":"done"' "$LOGS/start-$version-3.txt"
}

device() {  # VERSION: the same project built for a real iPhone (arm64, Release), unsigned; then its sizes
    local version="$1"
    local bundle="$WORK/app-$version/build/pyprobe/ios/xcode"
    local built="$bundle/build/Release-iphoneos/Pyprobe.app"
    local utils="$bundle/Support/Python.xcframework/build/utils.sh"
    # The support package's script signs the framework of each binary module with the identity that Xcode hands
    # over. An unsigned build hands over none, so here the script falls back to an ad-hoc signature ("-").
    if [ -f "$utils" ]; then
        sed -i '' -e 's/--sign "\$EXPANDED_CODE_SIGN_IDENTITY"/--sign "${EXPANDED_CODE_SIGN_IDENTITY:--}"/' \
            -e 's/--sign "\${EXPANDED_CODE_SIGN_IDENTITY}"/--sign "${EXPANDED_CODE_SIGN_IDENTITY:--}"/' "$utils"
        grep -n -- "--sign" "$utils" || true
    else
        echo "no $utils in this support package"
    fi
    SECONDS=0
    xcodebuild build -project "$bundle/Pyprobe.xcodeproj" -configuration Release -sdk iphoneos -arch arm64 \
        CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" \
        > "$LOGS/device-build-$version.txt" 2>&1 \
        || { grep -nE "error:|error |\*\* BUILD" "$LOGS/device-build-$version.txt" | cut -c 1-600 | tail -30 || true
             tail -40 "$LOGS/device-build-$version.txt" | cut -c 1-600 || true
             return 1; }
    echo "building for a phone took $SECONDS s"
    grep -E "\*\* BUILD" "$LOGS/device-build-$version.txt" || true
    echo "== what was built"
    file "$built/Pyprobe" "$built/Frameworks/Python.framework/Python"
    xcrun vtool -show-build "$built/Frameworks/Python.framework/Python" | grep -E "platform|minos|sdk" || true
    /usr/libexec/PlistBuddy -c "Print :MinimumOSVersion" "$built/Info.plist" || true
    /usr/libexec/PlistBuddy -c "Print :MainModule" "$built/Info.plist" || true
    ls "$built"
    py "$HERE/sizes.py" "$built" "Python $version, arm64 iPhone, Release, as built (the app itself unsigned)"
    # A real app is signed: its list of files (_CodeSignature/CodeResources) names every file of the standard
    # library. An ad-hoc signature needs no identity and shows that weight.
    codesign --force --deep --sign - "$built" || echo "::warning::ad-hoc signing did not work: sizes are unsigned"
    rm -rf "$WORK/ipa-$version"
    mkdir -p "$WORK/ipa-$version/Payload"
    py "$HERE/sizes.py" "$built" "Python $version, arm64 iPhone, Release, ad-hoc signed" \
        "$WORK/ipa-$version/Pyprobe-python.zip" | tee "$LOGS/sizes-$version.txt"
    cp -R "$built" "$WORK/ipa-$version/Payload/"
    (cd "$WORK/ipa-$version" && zip -qry Pyprobe-zip.ipa Payload)
    echo "   the same folder zipped by the zip tool: $(stat -f %z "$WORK/ipa-$version/Pyprobe-zip.ipa") bytes" \
        | tee -a "$LOGS/sizes-$version.txt"
    echo "   the folder on disk (du): $(du -sk "$built" | cut -f1) KB" | tee -a "$LOGS/sizes-$version.txt"
}

fastapi() {  # VERSION NAME REQUIREMENT [run]: the same app with FastAPI added to its requirements
    local version="$1" name="$2" requirement="$3" run="${4:-}" code=0
    local folder="$WORK/app-fastapi-$name-$version" log="$LOGS/create-fastapi-$name-$version.txt"
    project_into "$folder" "$requirement"
    made_project "$version" "$folder" "$log" || code=$?
    if [ "$code" -ne 0 ]; then
        echo "== $requirement does not install for iOS with Python $version (briefcase ended with $code). Why:"
        grep -nE "ERROR|error:|No matching distribution|Could not find a version|conflict" "$log" | cut -c 1-600 \
            | tail -40 || true
        return "$code"
    fi
    echo "== $requirement INSTALLED for iOS with Python $version. What came with it:"
    packages_of "$folder"
    if [ "$run" != "run" ]; then
        return 0
    fi
    # The program's own web packages next to it (its tests ask through httpx), as far as they install.
    local whole="$WORK/app-web-$name-$version"
    project_into "$whole" "$requirement" "uvicorn>=0.34,<1" "httpx>=0.28,<1"
    if made_project "$version" "$whole" "$LOGS/create-web-$name-$version.txt"; then
        packages_of "$whole"
        app "$version" "-web-$name"
    else
        echo "== with uvicorn and httpx next to it, the requirements do not install: running with $requirement alone"
        app "$version" "-fastapi-$name"
    fi
}

summary() {  # everything once more in one place, and the app next to the Mac
    local version log code=0
    for version in 3.15 3.12; do
        for log in "native-$version-before" "sim-$version" "native-$version-after"; do
            if [ -f "$LOGS/$log.txt" ]; then
                summary_of "$LOGS/$log.txt" "$log" || code=1
            else
                echo "== $log: no log"
                code=1
            fi
        done
        for log in "$LOGS"/sim-web-*-"$version".txt "$LOGS"/sim-fastapi-*-"$version".txt; do
            if [ -f "$log" ]; then
                summary_of "$log" "$(basename "$log" .txt)" || true
            fi
        done
        py "$HERE/compare.py" times "Python $version" "$LOGS/native-$version-before.txt" "$LOGS/sim-$version.txt" \
            "$LOGS/native-$version-after.txt"
        py "$HERE/compare.py" starts "Python $version" "$LOGS/start-$version-1.txt" "$LOGS/start-$version-2.txt" \
            "$LOGS/start-$version-3.txt"
        if [ -f "$LOGS/sizes-$version.txt" ]; then
            cat "$LOGS/sizes-$version.txt"
        else
            echo "== sizes for Python $version: none"
            code=1
        fi
    done
    return "$code"
}

"$@"
