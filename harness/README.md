# 검증

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
git diff --check
```

테스트는 임시 데이터 디렉터리와 합성 영상을 사용합니다. FFmpeg를 설치하면 실제 인코딩, 업로드, 프레임 생성, 조회까지 검사합니다. FFmpeg가 없으면 이 테스트만 건너뜁니다. CI는 FFmpeg를 설치해 전체 테스트를 실행합니다. Mac에서 Python 3.12로 돌리고, 같은 테스트를 Linux에서 Python 3.13·3.14·3.15로도 돌립니다. 휴대폰 앱에 넣는 Python이 컴퓨터의 것보다 새 버전일 수 있어서입니다([휴대폰 앱의 구조](../docs/phone-apps.md) 8장). Apple Vision 도구 테스트는 macOS의 `swiftc`가 있을 때만 실행하며, 합성 빈 이미지로 컴파일과 결과 형식만 확인합니다. 실제 게임 화면의 OCR·IV 정확도는 `analyze` 결과를 원본 프레임과 비교해 따로 기록합니다.

휴대폰 앱 둘(아이폰 `ios/`, 안드로이드 `android/`)은 판독 규칙의 사본을 하나씩 갖고 있고, 둘 다 합성 사례 `phone/cases.json`으로 Python과 맞춥니다([휴대폰 앱의 구조](../docs/phone-apps.md) 3장). `python harness/phone_cases.py`는 그 사례의 답을 Python 규칙으로 새로 씁니다. 규칙을 고친 뒤 `tests/test_phone.py`가 요구하면 실행하고, 두 앱의 사본도 함께 고칩니다.

아이폰 앱의 사본은 `ios/ScanCore`에서 `swift test`로 시험합니다(Mac 또는 Linux). Mac에서는 합성 화면을 그려 스캔 파일까지 만드는 시험도 함께 돕니다. 한 번은 그린 글자를 그대로 넘기는 가짜 판독기로, 한 번은 Apple Vision으로 합니다. GitHub의 가상 Mac에서는 Apple Vision이 글자를 읽지 못해 뒤의 것을 건너뜁니다. `BOXSCAN_PHONE_FILE`에 경로를 주면 가짜 판독기로 만든 파일을 남기고, 같은 값으로 `tests/test_phone.py`를 돌리면 컴퓨터가 받은 값까지 비교합니다. GitHub의 `iPhone app` 검사(`.github/workflows/iphone.yml`)가 이것과 앱 빌드를 함께 확인합니다.

아이폰 앱에는 컴퓨터의 Python 프로그램도 들어갑니다([아이폰 앱](../docs/iphone-app.md) 8·9장). 앱이 그 Python을 부르는 입구(`boxscan/server/phone.py`)는 `tests/test_phone_server.py`가 앱이 부르는 방식 그대로 시험합니다. 요청이 컴퓨터와 같은 경로와 검사를 거치는지, 앱 자신의 화면만 값을 바꿀 수 있는지, 앱이 준 스캔을 받아 한 마리씩 저장하게 하는지, 추천을 계산하는 동안에도 다른 요청에 답하는지, 추천 시간이 재지는지, 인터넷으로 나가지 않는지를 봅니다. 앱의 탭과 웹의 메뉴가 같은지도 견줍니다. 내려받는 코드는 모두 `urllib.request.urlopen`을 거치고 입구가 그 길을 막으므로, 다른 방법으로 내려받는 코드를 더하면 이 테스트가 알립니다. `python harness/phone_seed.py made-up 폴더`는 앱의 시험이 시작할 데이터(지어낸 기준 자료와 지어낸 박스)를 만들고, `copy 데이터폴더 폴더`는 데이터 폴더에서 휴대폰에 필요한 것만 옮깁니다. 앞의 것은 테스트와 GitHub가, 뒤의 것은 사용자가 자기 아이폰에 넣을 앱을 빌드할 때만 씁니다(`sh ios/python.sh --data data`). `iPhone app` 검사는 `sh ios/python.sh`로 아이폰용 Python과 패키지를 받고, `ios/simulator-test.sh`로 앱을 시뮬레이터용으로 빌드해 켠 다음 앱이 스스로 한 시험의 결과를 읽습니다. 빌드는 Xcode의 ▶와 같은 Release 구성이고, 시험 코드는 이 스크립트가 켜는 조건(`SELFTEST`)이 있을 때만 컴파일되어 Xcode로 빌드한 앱에는 없습니다. 앱은 Python을 켜고, 지어낸 박스 300마리로 추천을 세 번 계산하고, 배틀 화면을 열어 화면이 스스로 계산한 파티가 보이는지, 서버가 옮긴 주소를 따라가는지, 새 자료 받기가 거절되는지, 너무 큰 본문(64 MB 넘는 것)이 거절되는지, 내보낸 파일이 공유 창에 나오는지 확인합니다. 그다음 그린 스캔 하나를 끝난 스캔처럼 열어 한 마리를 저장하고(박스 301마리), 다른 탭에 다녀와도 적던 값이 남는지, 스캔을 지워도 저장한 것이 남는지, 프로필을 만들고 이름을 바꾸고 지울 수 있는지, 모든 화면이 스크립트 오류 없이 열리는지 봅니다. 마지막으로 박스 120마리로 데이터를 바꿔 다시 빌드해 앞의 앱 위에 설치하고, 저장한 것이 있는 박스(301마리)가 그대로 남는지 봅니다. 스크립트는 어떻게 끝나든 원래 시험 데이터(300마리)를 되돌려 둡니다. 화면 사진 열여섯 장과 앱이 한 말을 실행 결과에 붙여 둡니다. 이 Mac에서 직접 돌릴 때는 `bash ios/simulator-test.sh 결과폴더`입니다. 사진은 앱이 사진이 찍힌 것을 확인한 뒤에 다음으로 넘어가므로 Mac이 느려도 맞는 화면이 찍힙니다. 이 검사는 지어낸 데이터로만 돌고, `--data`로 준비한 폴더가 있으면 돌지 않습니다. 실제 아이폰에서 걸리는 시간은 이 검사로 알 수 없습니다.

안드로이드 앱의 사본은 `android`에서 `gradle :core:test`로 시험합니다. 안드로이드 기능을 쓰지 않는 Kotlin이라 Java와 Gradle이 있는 어느 컴퓨터에서나 돕니다. 저장소에 `gradlew`가 없으므로 Gradle을 따로 설치해 씁니다(버전은 `android/gradle/wrapper/gradle-wrapper.properties`). 이 시험도 합성 화면을 그려 스캔 파일까지 만들고, `BOXSCAN_PHONE_FILE`에 경로를 주면 그 파일을 남깁니다. GitHub의 `Android app` 검사(`.github/workflows/android.yml`)는 작업이 둘입니다. `rules`는 이 시험과 `tests/test_phone.py`를 돌립니다. `app`은 앱을 빌드하면서 Android Lint로 지원하는 가장 낮은 버전(Android 11)에 없는 기능을 부르는 곳을 찾고, 만들어진 앱에 인터넷 권한이 없는지 확인한 다음, 에뮬레이터 네 대(Android 11·14·16·17, 그중 하나는 작은 화면)에서 네 가지를 돌립니다(`android/emulator-test.sh`). 합성 사례를 안드로이드의 정규식 엔진으로 다시 푸는 시험(`RulesTest`), 파일 고르는 화면에 스캔 파일을 내어 주는 부분의 시험(`FilesTest`), 앱의 글자 엔진(ML Kit)이 합성 화면을 읽는 시험(`ReadingTest`), Android의 화면 공유 창을 거쳐 에뮬레이터 자신의 화면을 스캔하는 시험(`CaptureTest`)입니다. 나온 스캔 파일 둘은 `tests/test_phone.py`로 엽니다(`BOXSCAN_PHONE_FILE`, `BOXSCAN_CAPTURED_FILE`). 에뮬레이터마다 지어낸 내용으로 채운 앱 화면의 사진도 찍어 실행 결과에 붙여 둡니다(`android/emulator-pictures.sh`). 이 컴퓨터에 Android SDK가 없어도 앱 화면을 고친 결과를 그 사진으로 봅니다. 게임 화면을 읽는 것은 실제 휴대폰에서만 시험합니다([안드로이드 스캔 앱](../docs/android-app.md) 3장).

공통 에이전트 안내 두 파일은 바이트 단위로 같아야 합니다. 커밋에 사용자 영상, 로컬 상태 및 비밀값이 포함됐는지 확인합니다. 변경 주제별로 파일을 스테이징하고 `type(scope): 요약`으로 커밋합니다.

Safari 실기기와 Pokémon GO 영상의 인식 정확도는 실제 Mac과 iPhone에서 확인합니다. 합성 영상 테스트 결과는 기기나 게임 화면 검증 결과로 기록하지 않습니다.
