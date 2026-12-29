# Xcode runs this in every build of the app ("Put Python into the app" in the BoxScan target), after the app's
# resources are copied and before its frameworks are embedded and signed. It is sourced, not run: Xcode's build
# settings are its variables.
#
# Into the app go Python's standard library, the packages and the data to start with that ios/python.sh prepared, and
# this repository's own Python (boxscan/) as it is in the working folder now. The steps for the standard library
# and for binary modules are python.org's own (Python.xcframework/build/utils.sh; "Adding Python to an iOS
# project" in the Python documentation).

if [ ! -f "$PROJECT_DIR/Python.xcframework/build/utils.sh" ] || [ ! -d "$PROJECT_DIR/python-build/packages" ] \
    || [ ! -f "$PROJECT_DIR/python-build/seed/seed.json" ] || [ ! -f "$PROJECT_DIR/python-build/ready" ]; then
    echo "error: Python 준비가 안 됐습니다. 터미널에서 'sh ios/python.sh'를 한 번 실행한 뒤 다시 빌드하세요."
    exit 1
fi
# Prepared from an older commit (another Python, or other packages in uv.lock)?
if [ "$(cat "$PROJECT_DIR/python-build/ready")" != "$(sh "$PROJECT_DIR/python.sh" --key)" ]; then
    echo "error: 준비해 둔 Python이나 패키지가 지금 코드와 다릅니다. 터미널에서 전과 같은 명령('sh ios/python.sh', 내 박스를" \
        "넣었다면 '--data 폴더', 게임 데이터만 넣었다면 '--game 폴더'도 함께)을 다시 실행한 뒤 빌드하세요."
    exit 1
fi

# python.org's script takes the name of a folder from the architecture, so a build is of one architecture. A build
# for one iPhone or one simulator is (ONLY_ACTIVE_ARCH in the project); one for "any simulator" is of two.
case "$ARCHS" in
    *" "*)
        echo "error: 한 번에 한 아키텍처만 빌드합니다($ARCHS). Xcode 위쪽에서 아이폰이나 시뮬레이터 하나를 골라 다시 빌드하세요."
        exit 1
        ;;
esac

# python.org's script signs the framework of each binary module with the identity that Xcode hands over. A build
# without signing (GitHub's check that the app compiles for a phone) hands over none: those are signed ad hoc.
if [ -z "${EXPANDED_CODE_SIGN_IDENTITY:-}" ]; then
    EXPANDED_CODE_SIGN_IDENTITY="-"
fi

source "$PROJECT_DIR/Python.xcframework/build/utils.sh"

mkdir -p "$CODESIGNING_FOLDER_PATH/app"
rsync -a --delete --exclude "__pycache__" "$PROJECT_DIR/../boxscan" "$CODESIGNING_FOLDER_PATH/app/"
rsync -a --delete "$PROJECT_DIR/python-build/packages/" "$CODESIGNING_FOLDER_PATH/app_packages/"
rsync -a --delete "$PROJECT_DIR/python-build/seed/" "$CODESIGNING_FOLDER_PATH/seed/"

# The frameworks of an earlier build go first: one of a module that Python no longer has would stay for good.
for origin in "$CODESIGNING_FOLDER_PATH"/Frameworks/*.framework/*.origin; do
    if [ -f "$origin" ]; then rm -rf "$(dirname "$origin")"; fi
done
install_python Python.xcframework app
install_site_packages Python.xcframework app_packages

# Xcode signs the app anew only when it knows that something in it has changed, and it knows of nothing that is copied
# here. So this file is named to it as what the script makes (Output Files), and it is a new one in every build. An
# iPhone does not take an app that is not as it was signed.
touch "$CODESIGNING_FOLDER_PATH/seed/seed.json"
