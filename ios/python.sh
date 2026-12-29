#!/bin/sh
# What the app needs to carry Python (docs/iphone-app.md 8). Run it once on the Mac before the first build, and again
# when uv.lock changed or to change the data that the trial starts with:
#
#   sh ios/python.sh                the official Python for iPhone, the packages of uv.lock, and a made-up box
#   sh ios/python.sh --data DATA    the same with the boxes and the game data of DATA (this computer's data folder)
#   sh ios/python.sh --game DATA    the same with the game data of DATA and nobody's box: an app for others
#   sh ios/python.sh --made-up      back to the made-up box after one of these (without it the script asks which)
#
# It downloads Python for iOS from python.org (86 MB, checked against the SHA-256 below) and the program's
# plain-Python packages from PyPI (checked against the hashes in uv.lock) into two folders that git ignores:
# ios/Python.xcframework and ios/python-build. Nothing else on the Mac changes, except that uv brings the
# repository's own environment (.venv) up to date as `uv sync --locked` does. Needs macOS, curl and uv.
#
#   sh ios/python.sh --key          only says what this script would prepare now; the build asks it (embed-python.sh)
set -eu

VERSION="3.15.3"
SHA256="0b397be1701f9a82169a0105fb726ec094b42cf0c8e8e53a0a23eb459481278e"  # as python.org lists it (2026-12-24)
ARCHIVE="python-$VERSION-iOS-XCframework.tar.gz"
URL="https://www.python.org/ftp/python/$VERSION/$ARCHIVE"
TRIMMED="3"  # raise it when what is removed from it or put into it below changes, so that Python is unpacked anew

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
BUILD="$HERE/python-build"
FRAMEWORK="$HERE/Python.xcframework"

sum_of() {
    shasum -a 256 "$1" | cut -d " " -f 1
}

# What was prepared, in one line: which Python, what was removed from it, which packages. The build compares it
# with what this script would prepare now, so an app is never built with a Python or packages of an older commit.
KEY="python $VERSION $SHA256 trimmed/$TRIMMED packages $(sum_of "$REPO/uv.lock")"
if [ "${1:-}" = "--key" ]; then
    echo "$KEY"
    exit 0
fi

KIND=""  # as harness/phone_seed.py names it; nothing: not said
DATA=""
while [ "$#" -gt 0 ]; do
    if [ -n "$KIND" ]; then
        echo "--data, --game, --made-up 가운데 하나만 적어 주세요." >&2
        exit 2
    fi
    case "$1" in
        --data | --game)
            if [ "$#" -lt 2 ] || [ ! -d "$2" ]; then
                echo "$1 뒤에 데이터 폴더를 적어 주세요." >&2
                exit 2
            fi
            [ "$1" = "--data" ] && KIND="copy" || KIND="game"
            DATA="$(cd "$2" && pwd)"
            shift 2
            ;;
        --made-up)
            KIND="made-up"
            shift
            ;;
        *)
            echo "쓰는 법: sh ios/python.sh [--data 데이터폴더 | --game 데이터폴더 | --made-up]" >&2
            exit 2
            ;;
    esac
done
# The build tells to run this script again when uv.lock changed. Typed without one of these then, it must not swap a
# box of the owner's, or an app for others, for the made-up box unnoticed.
if [ -z "$KIND" ] && [ -f "$BUILD/seed/seed.json" ] && ! grep -q '"made_up": true' "$BUILD/seed/seed.json"; then
    if [ -f "$BUILD/seed/profiles.json" ]; then
        NOW="내 박스의 사본입니다"
    else
        NOW="박스 없이 게임 데이터뿐입니다"
    fi
    echo "지금 준비된 데이터는 $NOW. 어느 쪽으로 다시 준비할지 적어 주세요." >&2
    echo "  내 박스로:                sh ios/python.sh --data 데이터폴더" >&2
    echo "  박스 없이 게임 데이터만:  sh ios/python.sh --game 데이터폴더" >&2
    echo "  지어낸 박스로:            sh ios/python.sh --made-up" >&2
    exit 2
fi

if ! command -v uv > /dev/null; then
    echo "uv가 없습니다. README의 안내대로 uv를 설치한 뒤 다시 실행하세요." >&2
    exit 1
fi
mkdir -p "$BUILD"
rm -f "$BUILD/ready"

# 1. Python itself, as python.org built it for iPhones and for the simulator.
if [ ! -f "$BUILD/$ARCHIVE" ] || [ "$(sum_of "$BUILD/$ARCHIVE")" != "$SHA256" ]; then
    echo "== 아이폰용 Python ${VERSION}을 python.org에서 받습니다 (86 MB)"
    curl --fail --location --retry 3 --silent --show-error --output "$BUILD/$ARCHIVE.partial" "$URL"
    if [ "$(sum_of "$BUILD/$ARCHIVE.partial")" != "$SHA256" ]; then
        echo "받은 파일이 python.org가 밝힌 것과 다릅니다. 쓰지 않고 멈춥니다: $BUILD/$ARCHIVE.partial" >&2
        exit 1
    fi
    mv "$BUILD/$ARCHIVE.partial" "$BUILD/$ARCHIVE"
fi

STAMP="$SHA256 trimmed/$TRIMMED"
if [ ! -d "$FRAMEWORK" ] || [ "$(cat "$BUILD/python.from" 2> /dev/null || true)" != "$STAMP" ]; then
    echo "== Python ${VERSION}을 풉니다"
    rm -rf "$BUILD/unpacked" "$FRAMEWORK" "$BUILD/python.from"
    mkdir -p "$BUILD/unpacked"
    tar -xzf "$BUILD/$ARCHIVE" -C "$BUILD/unpacked"
    if [ ! -f "$BUILD/unpacked/Python.xcframework/build/utils.sh" ]; then
        echo "묶음의 구성이 예상과 다릅니다: $BUILD/unpacked" >&2
        exit 1
    fi
    # What an app does not use of the standard library: its own tests, the tools for a desktop (one of them, the
    # profiler, comes with more software of others), and the binary modules that exist only for those.
    for part in test idlelib ensurepip tkinter turtledemo lib2to3 pydoc_data profiling; do
        rm -rf "$BUILD/unpacked/Python.xcframework/lib"/python3.*/"$part"
    done
    find "$BUILD/unpacked/Python.xcframework" -type f -path "*/lib-dynload/*" \
        \( -name "_test*" -o -name "xx*" -o -name "_xx*" -o -name "_remote_debugging*" \) -delete
    # Nor the modules that python.org compiled ahead (three files for each module): a signed app cannot be written
    # into, so the app keeps what it compiles in its cache folder and looks only there (pycache_prefix in
    # PythonHost.m). The sizes with and without them are in docs/phone-apps.md 8.7.
    find "$BUILD/unpacked/Python.xcframework" -type d -name "__pycache__" -prune -exec rm -rf {} +
    # Why it asks the phone for what Apple wants a reason for (docs/iphone-release.md 9.3).
    for framework in "$BUILD/unpacked/Python.xcframework"/ios-*/Python.framework; do
        cp "$HERE/Python.xcprivacy" "$framework/PrivacyInfo.xcprivacy"
    done
    mv "$BUILD/unpacked/Python.xcframework" "$FRAMEWORK"
    rm -rf "$BUILD/unpacked"
    echo "$STAMP" > "$BUILD/python.from"
fi

# 2. The data that the app starts with. The program's own Python on this Mac writes it. What an earlier run left
# goes first, also when that run was stopped half-way: the tool does not write into a folder it does not know.
cd "$REPO"
echo "== 앱에 넣을 데이터를 만듭니다"
rm -rf "$BUILD/seed"
uv run --quiet --locked python harness/phone_seed.py "${KIND:-made-up}" ${DATA:+"$DATA"} "$BUILD/seed"
if [ "$KIND" = "copy" ]; then
    echo "   이 폴더에는 내 박스가 들어 있습니다. 이 Mac에서 빌드한 앱에만 들어가고 git에는 올라가지 않습니다."
fi

# 3. The packages that the program needs, as uv.lock names them, without the socket server (uvicorn): the app
# opens no socket. They are plain Python, so one folder serves a phone and the simulator.
echo "== 프로그램이 쓰는 Python 패키지를 받습니다"
uv export --quiet --locked --no-dev --no-emit-project --prune uvicorn --output-file "$BUILD/requirements.txt"
rm -rf "$BUILD/packages"
uv pip install --quiet --python "$REPO/.venv/bin/python" --target "$BUILD/packages" \
    --python-platform arm64-apple-ios --python-version "${VERSION%.*}" \
    --no-deps --no-build --require-hashes -r "$BUILD/requirements.txt"
rm -rf "$BUILD/packages/bin"
BINARY="$(find "$BUILD/packages" -type f \( -name "*.so" -o -name "*.dylib" \) | head -3)"
if [ -n "$BINARY" ]; then
    echo "패키지에 컴파일된 모듈이 있습니다. 폴더 하나로는 아이폰과 시뮬레이터에 함께 넣을 수 없습니다: $BINARY" >&2
    exit 1
fi

echo "$KEY" > "$BUILD/ready"
echo "== 준비됐습니다"
echo "   Python $(du -sh "$FRAMEWORK" | cut -f 1), 패키지 $(du -sh "$BUILD/packages" | cut -f 1)," \
    "앱에 넣을 데이터 $(du -sh "$BUILD/seed" | cut -f 1)"
echo "   패키지: $(cd "$BUILD/packages" && ls -d ./*.dist-info | sed -e 's|^\./||' -e 's|\.dist-info$||' | tr '\n' ' ')"
echo "   이제 Xcode에서 ios/BoxScan.xcodeproj를 열어 실행하세요."
