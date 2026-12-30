# 아이폰 앱 출시 준비

- 문서 ID: `pokemon-go-box-scan-iphone-release`
- 작성일: 2026-12-29 (Asia/Seoul)
- 상태: **시뮬레이터에서 할 수 있는 일은 2026-12-29와 30일에 모두 했다(1~6장, 8장, 9장).** 실제 아이폰에는 아직 넣어 본 적이 없다(11장). 서명과 제출(7장), 사용자가 정할 것 아홉 가지(12.6)가 남았다.
- 결정: 2026-12-29 사용자가 안드로이드에서 한 출시 준비를 Mac에서 아이폰에도 똑같이 하기로 하고, 그 과정을 문서로 남기게 했다.
- 관련: 앱을 처음 넣는 법과 구조는 [iphone-app.md](iphone-app.md), 안드로이드에서 한 일은 [android-release.md](android-release.md)와 [android-app.md](android-app.md), 두 앱이 함께 쓰는 것은 [phone-apps.md](phone-apps.md), 자료의 출처는 [data-sources.md](data-sources.md)

안드로이드 앱에서 한 출시 준비를 아이폰 앱에도 하는 순서입니다. 이 작업을 처음 보는 Mac의 Claude 세션과 사용자가 읽습니다. 이 문서와 저장소만 있으면 처음부터 끝까지 할 수 있게 적었습니다. 법률 자문이 아닙니다.

## 읽는 법

- 단계마다 붙여 넣을 명령, **나와야 하는 것**, **통과**, **안 되면**이 있습니다. 명령은 모두 저장소 폴더에서 실행합니다.
- **2026-12-29**나 **2026-12-30**으로 시작하는 줄은 Mac에서 해 보고 나온 것입니다. 값은 모두 지어낸 박스에서 나왔습니다. 쓴 것은 iOS 27.3의 시뮬레이터 셋(iPhone 17, iPhone SE 3세대, iPhone 18 Pro Max)입니다.
- ***Mac에서 확인 전***: 이 문서는 처음에 Windows PC에서 저장소의 스크립트와 공식 문서만 읽고 썼습니다. 이 표시가 남은 단계는 아직 해 보지 않은 것입니다. 해 본 뒤에는 표시를 지우고 날짜와 나온 값을 적어 주세요.
- `WebScreen.swift:114` 같은 줄 번호는 고치기 전(커밋 `a291c53`)의 자리입니다. Swift 파일은 `ios/BoxScan/`이나 `ios/ScanCore/Sources/ScanCore/`에 있습니다.
- 만든 것과 기록은 저장소 밖의 `~/boxscan-check`(시험)와 `~/boxscan-release`(출시용)에 둡니다.
- 비밀번호, 키, 팀 번호, 계정은 이 저장소에 적지 않습니다. 공개 저장소입니다.
- 두 앱에 공통인 것(Apple 계정과 비용, 나눠 주는 방법 고르기, TestFlight와 앱스토어의 공통 요건, 화면 사진 규격)은 사용자가 따로 정리합니다. 여기에는 이 앱에서 달라지는 것만 있습니다.

## 한눈에

| 무엇 | 지금 (2026-12-30) |
| --- | --- |
| 앱이 하는 일 | 스캔 파일의 확인과 저장, 박스, 추천, 일정, 육성, 녹화 영상 읽기, 목록 저절로 받기, 추천 미리 계산이 시뮬레이터에서 된다. 게임 화면을 바로 읽는 것은 실제 아이폰에서만 볼 수 있고 아직 못 봤다 |
| 함께 쓰는 Python과 웹 화면 | 2026-12-29의 것이 든 앱이 자체 시험을 통과했다(6.2) |
| 새로 만들거나 고칠 것 | 4장의 것을 모두 만들었다. 목록을 Swift로 받기(4.15)만 필요할 때로 미뤘다 |
| 내 아이폰에 넣기 | **다음에 할 일이다.** 무료 Apple 계정으로 될 것으로 본다(7.1) |
| 남에게 주기 | 아무의 박스도 없는 앱은 만들 수 있다(4.10). 그래도 **아직 주면 안 된다.** 재배포 허락이 없는 게임 데이터가 들어가고, 개인정보처리방침의 문의처가 비어 있다(12장) |
| 앱스토어 | 게임 데이터, 이름, 약관의 문제를 사용자가 정한 뒤에 한다. 유료 계정도 그때 필요하다(12장) |

## 순서

| 차례 | 할 일 | 장 | 사용자가 할 일 | 지금 (2026-12-30) |
| --- | --- | --- | --- | --- |
| 1 | 저장소와 도구 준비 | 1장 | 남아 있는 변경을 어떻게 할지 정하기 | 끝 |
| 2 | 아직 고치지 않은 앱을 시뮬레이터에서 시험 | 6장 | 없음 | 끝 |
| 3 | 앱이 화면에 있는지 Python에 알리기, 인터넷 문구 고치기 | 4.1, 4.2 | 없음 | 끝 |
| 4 | 다시 시뮬레이터에서 시험, 목록 받기와 미리 계산 보기 | 6장, 5장 | 없음 | 끝 |
| 5 | 내 박스로 만들어 내 아이폰에 넣고 시험 | 7.1, 11장 | 아이폰과 게임 | **다음에 할 일** |
| 6 | 안드로이드에서 찾은 결함 고치기 | 3장, 4.3~4.7 | 없음 | 끝 |
| 7 | 남에게 줄 앱에 필요한 것 만들기 | 4.8~4.14, 9장 | 문의처 정하기 | 문의처만 남음 |
| 8 | 속도와 발열 적기 | 10장 | 아이폰으로 재기 | 시뮬레이터의 시간만 적음 |
| 9 | **멈춤.** 어디까지 나눠 줄지 정하기 | 12장 | 정하기 | 남음 |
| 10 | 서명된 출시용 앱을 만들고 점검 | 7.2, 8장 | 유료 계정, 제출 | 서명 없이 만들어 점검하는 것까지 |

6번과 7번은 실제 아이폰이 없어도 되는 일이라 먼저 했습니다. 실제 아이폰의 첫 결과는 5번에서 나옵니다. 글자가 읽히지 않거나 너무 느리면 그 뒤는 뜻이 없으니, 그때는 사용자에게 알리고 다시 정합니다.

## 1. 시작 전

### 1.1 남아 있는 변경부터 보기

```sh
git status --short
git diff --stat
```

- **나와야 하는 것:** `.idea/`(사용자의 편집기 설정) 말고는 아무것도 없습니다.
- **2026-12-29:** 남아 있던 것은 앱 아이콘과 시작 화면의 바탕색, 큰 글자, 시뮬레이터에서 앱을 여는 스크립트였습니다. 합치기 전에 커밋했습니다(2.3).
- **통과:** 비어 있거나, 남은 파일마다 무엇인지 알고 어떻게 할지 사용자와 정했습니다.
- **안 되면:** 지우거나 되돌리지 말고 사용자에게 보여 줍니다. 남길 것이면 브랜치를 따로 만들어 커밋합니다. `ios/BoxScan.xcodeproj/project.pbxproj`에 적힌 팀 번호(`DEVELOPMENT_TEAM`)는 커밋하지 않습니다.

### 1.2 이 작업이 든 판 받기

```sh
git fetch origin
git switch main
git pull --ff-only
ls docs/iphone-release.md boxscan/battle/refresher.py boxscan/battle/prewarm.py boxscan/server/presence.py
git merge-base --is-ancestor a6d08f8 HEAD && echo 있음 || echo 없음
```

- **나와야 하는 것:** 파일 이름 넷과 `있음`.
- **통과:** 파일 넷이 모두 있습니다. 여러 커밋을 하나로 묶어 합쳤으면 `없음`이 나올 수 있습니다. 그때는 파일로 봅니다.
- **안 되면:** 파일이 없으면 이 작업이 아직 올라오지 않은 것입니다. 올리고 합칠지 사용자에게 묻습니다. PC와 Mac의 커밋이 갈라져 `git pull --ff-only`가 멈추면 `git merge origin/main`으로 합칩니다. rebase는 하지 않습니다.
- **2026-12-29:** 갈라져 있어 merge로 합쳤습니다(`7dcc93b`, `918a061`). 파일 넷과 `있음`이 나옵니다.
- **육성 목록 뽑기(6.6)** 는 2026-12-30에 `claude/growth-list` 브랜치에서 합쳤습니다. 받은 판에 들어 있으면 `ls boxscan/server/growth_runs.py`가 파일 이름을 냅니다.

### 1.3 도구 버전 보기

```sh
sw_vers -productVersion
uname -m
xcodebuild -version
xcode-select -p
xcrun simctl list runtimes
uv --version
```

- **나와야 하는 것:** `27.…`, `arm64`, `Xcode 27.…`, `/Applications/Xcode.app/Contents/Developer`, `iOS 27.…`가 있는 줄, `uv 0.…`.
- **2026-12-29:** `27.3.1`, `arm64`, `Xcode 27.3`(27C47), `/Applications/Xcode.app/Contents/Developer`, `iOS 27.3`(24C64)과 `iOS 26.5`, `uv 0.13.8`.
- **통과:** Apple 칩, Xcode 27 이상, iOS 27 이상의 시뮬레이터, `uv`가 모두 있습니다.
- **안 되면:**
  - `xcode-select -p`가 `/Library/Developer/CommandLineTools`이면, `xcodebuild`, `xcrun`, `swift`, `ios/simulator-test.sh`가 든 묶음마다 첫 줄에 `export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer`를 넣습니다. Claude 세션의 명령은 앞 묶음에서 정한 변수를 기억하지 않습니다.
  - iOS 시뮬레이터가 없으면 Xcode의 `Settings › Components`에서 받습니다. 몇 GB라서 사용자에게 먼저 묻습니다.
  - `uv`가 없으면 [README](../README.md)의 설치 안내를 따릅니다.

### 1.4 앱에 넣을 Python과 데이터 준비하기

앱에 무엇이 들어갈지는 이 명령이 정합니다. 다음 빌드부터는 준비해 둔 것이 그대로 들어갑니다. ▶로 만들든 출시용으로 만들든 같습니다.

| 명령 | 앱에 들어가는 것 | 언제 |
| --- | --- | --- |
| `sh ios/python.sh --made-up` | 지어낸 박스 300마리와 지어낸 게임 데이터 | 시뮬레이터 시험(6장). 이 앱은 목록을 받지 않고, 보스 목록이 없어 미리 계산할 것도 없다 |
| `sh ios/python.sh --data data` | 이 Mac의 박스, 기준 데이터, 목록, 이미지의 사본 | **내 아이폰과 내 시뮬레이터에만.** 추천 시간, 목록 받기, 실제 시험(5장, 10장, 11장) |
| `sh ios/python.sh --game data` | 게임 데이터만. 누구의 박스도, 포켓몬 이미지도 없다 | 남에게 줄 앱(4.10). 내 박스 없이 목록 받기를 볼 때(5장) |

2026-12-29에 `uv.lock`(인증서 꾸러미 certifi)과 앱에 넣는 Python(개인정보 파일)이 바뀌었으므로 전에 했더라도 다시 해야 합니다. 하지 않으면 Xcode의 빌드가 `준비해 둔 Python이나 패키지가 지금 코드와 다릅니다`라며 멈춥니다.

```sh
sh ios/python.sh --made-up
```

- **나와야 하는 것:** 처음에는 Python 86 MB를 받고, 끝에 이렇게 나옵니다.

  ```text
  == 준비됐습니다
     Python 83M, 패키지 3.0M, 앱에 넣을 데이터 …
     패키지: anyio-4.16.0 certifi-2026.10.23 et_xmlfile-2.0.0 idna-3.20 openpyxl-3.1.5 starlette-1.10.0
     이제 Xcode에서 ios/BoxScan.xcodeproj를 열어 실행하세요.
  ```

- **통과:** 오류 없이 끝나고 패키지에 `certifi`가 있습니다. **2026-12-29:** `--made-up`과 `--game data`가 그랬습니다. `--data data`는 이번에 하지 않았습니다.
- **안 되면:**
  - `지금 준비된 데이터는 …. 어느 쪽으로 다시 준비할지 적어 주세요.`: 지어낸 박스가 아닌 것이 준비돼 있어, 몰래 바꾸지 않고 물은 것입니다. `--data data`, `--game data`, `--made-up` 가운데 하나를 붙입니다.
  - `받은 파일이 python.org가 밝힌 것과 다릅니다. …`: 다시 받습니다. 되풀이되면 멈추고 알립니다. 검사하는 숫자를 고쳐 넘어가지 않습니다.
  - `기준 데이터가 없습니다`: `uv run --locked python -m boxscan reference update`를 먼저 합니다(약 20 MB).

### 1.5 남에게 줄 앱에 내 박스가 없는지 보기

준비해 둔 것을 보는 방법입니다. 다 만든 앱은 8장에서 같은 것을 한 번 더 봅니다.

```sh
cat ios/python-build/seed/seed.json
find ios/python-build/seed \( -name '*.sqlite3' -o -name profiles.json -o -name sprites \)
```

| 준비한 것 | `made_up` | `box` | `find`가 내는 것 |
| --- | --- | --- | --- |
| `--made-up` | `true` | 300 | 지어낸 박스와 프로필 목록 |
| `--data data` | `false` | 내 박스의 마릿수 | **내 박스**, 프로필 목록, 이미지 폴더 |
| `--game data` | `false` | 0 | 아무것도 없음 |

- **통과:** 남에게 줄 앱이면 `"made_up": false`, `"box": 0`이고 `find`가 아무것도 내지 않습니다. **2026-12-29:** `--made-up`과 `--game data`가 표와 같았습니다.
- **안 되면:** 그 상태로 만든 앱은 남에게 주지 않습니다. 다시 준비하고 다시 빌드합니다.

### 1.6 GitHub의 검사부터 보기

`main`에 올리면 GitHub의 가상 Mac이 아이폰 앱을 만들어 시뮬레이터에서 스스로 시험합니다(`.github/workflows/iphone.yml`). 바뀐 Python이 아이폰 앱에서 되는지 여기서 먼저 알 수 있습니다.

```sh
gh run list --workflow=iphone.yml --limit 3
```

- **나와야 하는 것:** `completed success … main push` 꼴의 줄. 맨 위가 지금 커밋의 것입니다.
- **통과:** 지금 커밋의 줄이 `success`입니다. **2026-12-29:** PC의 작업과 합친 `7dcc93b`가 `success`였습니다(`52523650145`, 26분). 그 뒤 `8cafb07`까지 여덟 번은 모두 `failure`입니다. 일곱 번은 GitHub에 남는 Mac이 없어 15분 만에 시작도 못 하고 끝났습니다. 한 번(`c8d6f74`, `52548007463`)은 Mac을 받아 돌았고 앱의 자체 시험이 실패했습니다. 앱이 아니라 시험의 문제였고 고쳤습니다(6.2). 서명 없는 앱의 빌드와 점검(8장)은 그때 통과했습니다.
- **안 되면:** `gh run view 번호`로 까닭을 봅니다. `The job was not acquired by Runner of type hosted even after multiple attempts`이거나 `cancelled`이면 GitHub에 남는 Mac이 없었던 것이니 `gh run rerun 번호 --failed`로 다시 부탁합니다. 목록에는 둘 다 `failure`로만 나오므로 번호마다 봅니다. 그 밖의 `failure`는 `gh run view 번호 --log-failed`로 봅니다. 화면 사진과 앱이 한 말은 `gh run download 번호 -n python-in-app`으로 받습니다. `gh`가 없으면 GitHub 웹의 Actions에서 같은 것을 봅니다.

## 2. 안드로이드에서 한 일과 아이폰에서 한 일

### 2.1 기능으로 본 차이

스캔, 확인과 저장, 박스, 배틀, 일정, 육성, 찾기, 프로필, 백업과 복원, 녹화 영상 읽기, 업데이트해도 박스가 남는 것은 전부터 두 앱이 같았습니다. 이 작업을 시작할 때 안드로이드에만 있던 것은 아래와 같고, 2026-12-29에 아이폰에도 모두 만들었습니다.

| 무엇 | 안드로이드 | 아이폰 | 어디 |
| --- | --- | --- | --- |
| 개인정보처리방침 | 설정에서 연다 | 설정에서 연다. 문의처는 비어 있다 | 4.8 |
| 비공식 앱 안내 | 설정에 있다 | 설정에 있다 | 4.8 |
| 게임 데이터의 출처, 오픈소스 사용권 | 설정에서 연다 | 설정에서 연다 | 4.8 |
| 오래 걸리는 계산의 진행 표시 | `추천을 계산하는 중입니다 · 3/8` | 같다. 탭 막대 바로 위에 나온다 | 4.3 |
| 계산 취소 | 바로 멈춘다 | 같다. 파일 만들기도 계산까지 멈춘다 | 4.3 |
| 목록 저절로 받기 | 된다 | 시뮬레이터에서 된다 | 5장 |
| 추천 미리 계산 | 된다 | 시뮬레이터에서 된다. 스캔하는 동안에는 쉰다 | 4.1, 5.5 |
| 새 휴대폰으로 옮기기 | 휴대폰끼리 바로 옮긴다. 가상 휴대폰에서 흉내 내 봤다 | 아이폰의 백업(iCloud, 컴퓨터)에 박스, 스캔, 직접 정한 맥스배틀 등급이 들어간다. **되살려 본 적은 없다** | 4.6 |
| 큰 글씨 | 앱과 웹 화면이 모두 따라간다 | 같다 | 4.9 |
| 저장 공간이 꽉 찼을 때 | 스캔을 끝내고 까닭을 말한다 | 같다 | 4.4 |
| 끝까지 읽지 못한 영상 | 읽은 데까지 저장한다 | 같다 | 4.5 |
| 백업에 스캔 사진 넣기 | 칸을 감췄다 | 감췄다 | 4.7 |
| 박스 없이 게임 데이터만 든 앱 | `-PgameData` | `sh ios/python.sh --game data` | 4.10 |
| 만든 앱의 점검 | `android/check_app.py` | `ios/check_app.py` | 8.2 |

### 2.2 커밋마다

`a291c53` 뒤에 안드로이드 쪽에서 들어간 커밋을 순서대로 모두 적었습니다(2026-12-29). 아이폰 쪽은 이렇게 나눴습니다. **이미 있음**은 아이폰 앱이 먼저 갖고 있던 것, **봤음**은 함께 쓰는 Python이나 웹 화면이 바뀐 것을 시뮬레이터에서 본 것, **만듦**은 Swift로 새로 만든 것입니다.

| 커밋 | 한 일 | 아이폰 |
| --- | --- | --- |
| `c60772e` | 레이드 추천을 같은 답으로 더 빨리 계산 | **봤음.** 시간은 10장 |
| `25a522e` | 안드로이드 앱 안에서 Python 프로그램을 켜는 바탕 | **이미 있음.** `ios/python.sh`, `Engine.swift`, `DataFolder.swift`, `Place.swift` |
| `e3f7629` | 녹화한 화면 영상을 읽는 바탕 | **이미 있음.** `Recording.swift`(`a291c53`) |
| `25c1170` | 확인·저장, 박스, 배틀, 일정, 육성을 앱 안에서 | **이미 있음.** `AppTabs.swift`, `Program.swift`, `WebScreen.swift`, `ReviewView.swift`, `SearchView.swift`, `SettingsView.swift`, `TrialView.swift` |
| `6f44d62` | 큰 파일의 메모리, 사라진 화면, 자판에 가린 곳 | 사라진 화면은 **이미 있음**(`WebScreen.swift:181`, `274`). 메모리는 줄였고(3.2) 자판은 **봤음**(3.3) |
| `6d9b81c` | 서명된 출시용 빌드와 만들어진 앱의 점검 | 점검은 **만듦**(4.10, 4.13). 서명된 빌드는 아직(7.2) |
| `7a09d20` | 웹 화면의 데이터 안내를 남이 받은 앱에도 맞게 | **봤음.** 레이드, 맥스배틀, 이벤트, 리서치 화면 아래의 안내(6.3) |
| `768bfb0` | 사용권 화면이 꺼지던 것, 새 휴대폰으로 옮기기, 글씨 크기 | 사용권 화면과 웹 화면의 글씨 크기는 **만듦**(4.8, 4.9). 옮기기는 **이미 있음**(`DataFolder.swift:62`), 해 본 적은 없다(11장) |
| `b5a9a17` | 휴대폰 시험과 GitHub 검사를 앱 안의 Python에 맞춤 | **이미 있음.** `ios/simulator-test.sh`, `.github/workflows/iphone.yml` |
| `a541912` | 앱 안의 개인정보처리방침 | **만듦**(4.8) |
| `16d53cd` | 출시용 빌드에서만 스캔이 시작되지 않던 것 | 같은 까닭은 없다. 실제 아이폰에서 한 번 본다(3.1) |
| `0350ac5` | 오래 걸리는 계산의 진행 표시와 취소 | Python 쪽은 **이미 있음**(`boxscan/server/phone.py`의 `progress`, `give_up`). Swift 쪽은 **만듦**(4.3) |
| `31a6e60` | 비공식 앱 안내와 게임 데이터 출처 | **만듦**(4.8) |
| `83f5206` | 읽은 스캔이 `읽은 포켓몬 없음`으로 보이던 것 | **봤음.** 함께 쓰는 Python에서 고쳤다(3.4) |
| `d8e7b24` | 웹 창 기능을 이미 확인했다고 Lint에 알림 | 해당 없음. 안드로이드의 검사 도구 이야기다 |
| `9887d86` | 게임 위 창의 권한은 꺼 두었을 때만 안내 | 해당 없음. 아이폰의 작은 창(PiP)은 권한을 묻지 않는다 |
| `b2a5f0b` | 기억해 둔 계산 결과를 더 빨리 꺼내기 | **봤음**(10장) |
| `09c9941` | 저장 공간이 꽉 찼을 때 그렇다고 알리기(Python) | **봤음**(4.4) |
| `afcca90` | AI에게 줄 파일은 멈추면 만들지 않기 | **봤음**(3.5) |
| `a34ae17` | 저장 공간이 꽉 차거나 영상을 끝까지 못 읽어도 읽은 것은 남기기 | **만듦**(4.4, 4.5) |
| `6692656` | 두 번의 검토에서 나온 작은 문제들 | 맥스배틀 등급의 백업과 스캔 사진 칸은 **만듦**(4.6, 4.7). 켜지는 동안 고른 화면이 열리는 것은 **이미 있음**(3.5) |
| `f6935e9` | 남에게 줄 앱에 주인의 것이 섞여 들지 않게 | **만듦**(4.10, 4.13) |
| `0b33da7` | 도는 표시가 계산을 늦추던 것 | **봤음.** 아이폰에는 그런 일이 없다(3.5) |
| `8e8aef2` | 계산 중 표시가 멎은 것처럼 보이지 않게 | **봤음.** iOS가 그리는 표시라 계산하는 동안에도 돈다 |
| `389a556` | 시스템의 "응답하지 않음" 창이 앱을 가려도 시험이 이어지게 | 해당 없음. 안드로이드의 창이다 |
| `7cb2323` | 안드로이드 앱 출시 준비와 데이터의 조건(문서) | 이 문서가 그 짝이다 |
| `0433ecd` | 안드로이드 앱이 추천까지 하게 된 것에 맞춤(문서) | [iphone-app.md](iphone-app.md)도 함께 고쳤다 |
| `ea8e5f9` | 바뀐 목록만 받고, 내용이 같으면 새 판을 만들지 않음 | **봤음**(5장) |
| `0a4c3c6` | 화면에 자리를 내주며 추천을 미리 계산하는 방식 | 계산은 **봤음**(5.5), 앱이 화면에 있는지 알리기는 **만듦**(4.1) |
| `2b2b94a` | 오래된 목록을 저절로 새로 받고, 열린 화면이 스스로 바뀜 | **봤음**(5장). 앱의 문구는 **만듦**(4.2) |
| `0b7ced5` | 아이폰 앱의 Python에 인증서 꾸러미를 넣음 | **봤음.** 그 인증서로 네 곳에 접속된다(5.2) |
| `ad46bd0` | 물어보지 않고도 "방금 확인"이라고 하던 것 | **봤음**(3.5) |
| `4386e04` | 파티를 고르는 도중에도 비켜 주고, 가망 없는 파티를 더 일찍 버리기 | **봤음.** 미리 계산하는 동안 연 보스(5.5)와 추천 시간(10장) |
| `aea05f2` | 그림이 없는 앱에서 깨진 그림 표시가 잠깐 비치던 것 | **봤음.** 5장의 앱에는 포켓몬 이미지가 없고, 깨진 그림 표시는 보지 못했다 |
| `a6d08f8` | 안드로이드 앱이 목록을 스스로 받고 추천을 미리 계산하게 잇기 | **만듦**: 앱이 화면에 있는지 알리기(4.1), 문구(4.2), 백업에서 뺄 것(4.6), 개인정보처리방침에 적을 사이트(4.8). 인터넷 권한과 Google의 부품을 막는 설정은 해당 없음. 아이폰에는 그런 권한이 없고 그런 부품을 쓰지 않는다 |
| `0077fed` | 목록과 미리 계산을 적고 시간을 다시 잰 문서 | 10장의 안드로이드 값이 거기서 왔다 |
| `27a56ea` | 이 문서 | Mac에서 해 보고 결과를 적었다 |
| `e51b2eb` | 육성 목록: 파티를 어림하는 셈을 더 빨리 | **다시 볼 것.** 추천의 답은 그대로다 |
| `bd13e4c` | 육성 목록: 진화에 드는 사탕과 아이템을 기준 데이터에 더함 | **다시 볼 것.** Mac의 옛 기준 데이터는 읽을 때 저절로 다시 만들어진다. 앱에는 `sh ios/python.sh`를 다시 실행해야 들어간다(1.4) |
| `c97b25d` | 육성 목록: 다음에 키울 포켓몬을 고르는 계산 | **다시 볼 것**(6.6) |
| `5f5f809` | 육성 목록: 화면, 취소와 이어서 하기 | **다시 볼 것**(6.6). 앱이 화면에 있는지 알리게 됐으니(4.1) 앱을 떠나거나 스캔하면 바로 쉬어야 한다 |
| `2f79397` | 육성 목록: 효율이 비슷한 후보의 순서 | **다시 볼 것**(6.6) |
| `92b5e9e`, `1fe1b48` | 육성 목록: `찾기`의 설명, 글의 줄바꿈 | `찾기`의 설명은 **새로 만들 것**(6.6 끝). 줄바꿈은 함께 쓰는 화면이라 할 것이 없다 |
| `9ff3779` | 사탕 수만 고칠 때 XL과 에너지 기록은 그대로 두기 | **다시 볼 것.** 6.6의 `숫자 칸`에서 함께 본다 |
| `759163d` | 육성 목록: 따로 받은 검토에서 나온 문제들 | **다시 볼 것**(6.6) |
| `a335242`와 그 뒤의 문서 커밋 | 육성 목록의 속도, 설계, 확인 | [growth-list.md](growth-list.md) |

### 2.3 Mac에서 한 커밋

아이폰 앱의 것입니다(2026-12-29~30). *함께*는 안드로이드 앱과 컴퓨터의 화면도 쓰는 파일을 고친 것입니다. 거기서 무엇이 달라지는지 적었습니다.

| 커밋 | 한 일 | 장 |
| --- | --- | --- |
| `4ecd67b` | 어두운 화면용·색조용 아이콘과 시작 화면의 바탕색 | [iphone-app.md](iphone-app.md) 9장 |
| `be170a6` | *함께:* 순위 화면의 안내에서 조사 하나("다이맥스과" → "다이맥스와") | |
| `c11d6f2` | 웹 화면도 아이폰의 글자 크기를 따름 | 4.9 |
| `de0dc43` | 시뮬레이터에서 앱을 열어 보는 스크립트(`ios/simulator-run.sh`) | [iphone-app.md](iphone-app.md) 2장 |
| `747370c` | 오래 걸리는 계산의 진행 표시와 취소, 앱이 화면에 있는지 Python에 알리기. *함께:* `harness/phone_seed.py`에 `--bosses`(안 붙이면 전과 같다) | 4.1, 4.3 |
| `4780bce` | 저장 공간이 꽉 차거나 영상을 끝까지 못 읽어도 읽은 것은 남기기 | 4.4, 4.5 |
| `48ad8f4` | 화면이 보낸 큰 파일을 덜 복사하기. *함께:* `phone.request`가 본문을 둘째 값으로도 받는다(안드로이드는 그대로) | 3.2 |
| `bc9acc9` | 아이폰의 백업에 맥스배틀 등급을 넣고, 되돌리지 못할 백업은 권하지 않기. *함께:* `box.js`의 그 칸은 이제 휴대폰 앱 둘 다에서 감춘다(안드로이드는 전부터 감췄다) | 4.6, 4.7 |
| `be8f86d` | 앱이 인터넷을 언제 쓰는지 바르게 적기 | 4.2 |
| `74cb442` | 앱의 이름표(번들 ID)를 한 곳에서 정하기 | 4.11 |
| `d819521` | Python이나 데이터만 바뀐 앱도 새로 서명하기 | 8.1 |
| `ed2fd7a` | 개인정보처리방침, 사용권과 데이터 출처, 비공식 앱 안내, 개인정보 파일 | 4.8, 9장 |
| `841cb81` | 박스 없이 게임 데이터만 든 앱. *함께:* `harness/phone_seed.py`에 `--box 0` | 4.10 |
| `34fab44` | 만든 앱을 살피는 스크립트 | 8.2 |
| `e70baa1` | `파일` 앱에서 넣거나 지운 스캔을 앱으로 돌아오면 목록에 보이기 | 3.5 |
| `fa8d79e` | 보스 이름을 적고 자판의 확인 글쇠로 계산하기. *함께:* `common.js`, `raid.js`, `max.js`. 아이폰의 웹 창에서만 움직인다 | 3.3 |
| `c8d6f74` | 앱이 켜지는 동안에도 스캔 목록을 바르게 보이기 | 3.5 |
| `1f24554` | 글자 크기를 바꾼 뒤 위 막대에 제목이 겹치지 않게 하기 | 3.5 |
| `8dc5f34` | *함께:* 휴대폰 폭에서 낱말 가운데 줄이 바뀌지 않게 하기(`style.css`). 폭 1280에서 본 박스와 레이드 화면은 전과 같다 | 4.9 |
| `d497737` | 빈 박스 시험의 사진이 앞의 사진을 덮지 않게 하기 | 6.2 |
| `6e896cb` | 남에게 줄 앱에 만든 사람의 폴더 이름이 남았는지 살피기 | 8.2 |
| `6e03fc7` | 다시 읽은 화면이 비거나 맨 위로 가지 않고 보던 자리에 있기 | 3.5 |
| `362919d` | 확인 화면의 제목에서 시각이 잘리지 않게 하기 | 3.5 |
| `ff69e48` | 멈춘 보스 목록을 이어서 계산해도 고른 날씨와 인원 지키기 | 3.5, 4.3 |
| `ae9dc0c` | 드물게 실패하던 백업 표시의 시험 고치기 | 6.1 |
| `0463982` | 느린 Mac에서도 계산 멈추기를 시험하게 하고, GitHub 검사의 시간 한도를 60분으로 늘리기 | 1.6, 6.2 |

## 3. 안드로이드에서 찾은 결함이 아이폰에도 있나

2026-12-29~30에 시뮬레이터와 시험으로 모두 봤습니다. 아이폰에도 있던 것은 고쳤고, 어떻게 고쳤는지는 4장에 있습니다. 실제 아이폰에서 다시 볼 것은 11장에 있습니다.

### 3.1 출시용 빌드에서만 스캔이 시작되지 않던 것 (`16d53cd`)

안드로이드에서는 출시용 빌드가 쓰지 않는 코드를 빼면서 글자 읽기 부품까지 뺐습니다. 아이폰 앱에는 그 과정이 없고, Xcode의 ▶도 시뮬레이터 시험도 출시용과 같은 Release로 만듭니다.

```sh
grep -n buildConfiguration ios/BoxScan.xcodeproj/xcshareddata/xcschemes/BoxScan.xcscheme | cut -c 1-60
```

- **나와야 하는 것:** `LaunchAction`(▶), `ProfileAction`, `ArchiveAction`이 `Release`이고 `TestAction`과 `AnalyzeAction`이 `Debug`입니다.
- **통과:** 위와 같고, **내보낸 앱(7.2)을 실제 아이폰에 넣어 스캔 한 번과 추천 하나가 됩니다.** 화면 받기는 시뮬레이터에서 되지 않아 다른 방법으로는 알 수 없습니다. 내보낸 앱은 서명이 다르고, 쓰지 않는 이름표를 지우는 과정이 하나 더 있습니다.
- **2026-12-29:** 구성은 위와 같습니다. 자체 시험 코드가 빠진 Release 앱으로 시뮬레이터에서 스캔 파일을 확인해 저장하고, 추천과 백업, 복원까지 손으로 해 봤습니다. 내보낸 앱과 실제 아이폰은 아직입니다.
- **안 되면:** ▶로 넣은 앱에서도 같은지 봅니다. ▶에서는 되고 내보낸 앱에서만 안 되면 8장의 점검부터 합니다.

### 3.2 큰 파일의 메모리 (`6f44d62`)

아이폰 앱도 화면이 보낸 파일을 여러 번 복사했습니다. 60 MB를 보내면 메모리가 300 MB 늘었습니다. 머리말과 본문을 따로 Python에 넘기게 고쳐(`48ad8f4`) 지금은 180 MB쯤 늡니다. 화면은 64 MB까지만 받습니다.

- **보는 법:** 6.2 안에 있습니다. `SelfTest.swift`의 `limits()`가 60 MB를 `api/backups/preview`로 보내고, 그동안 가장 많이 쓴 메모리를 적습니다.

  ```sh
  grep -a 'SELFTEST file of' ~/boxscan-check/first/selftest.txt
  ```

- **나와야 하는 것:** 백업이 아니라는 답(400번대)과 메모리: `SELFTEST file of 60 MB: 422 … memory 271 -> 451 MB`(2026-12-30).
- **통과:** 보내기 전보다 200 MB 넘게 늘지 않습니다. 넘으면 자체 시험이 멈춥니다. 시뮬레이터는 메모리가 모자라도 앱을 끄지 않으므로 숫자로 봅니다. 실제 아이폰에서는 큰 백업을 골라 봅니다(11장).
- **안 되면:** 남은 복사는 웹 창이 준 조각을 모을 때 한 번(`WebScreen.swift`), Python의 것으로 옮길 때 한 번(`PythonHost.m`)입니다. 거기서 줄입니다.

### 3.3 자판에 가린 곳 (`6f44d62`)

아이폰의 웹 화면은 탭 막대 아래까지 이어집니다. 2026-12-29~30에 iPhone 17과 iPhone SE의 시뮬레이터에서 화면 자판으로 글자를 넣어 봤습니다.

- **본 곳:** `박스 › + 직접 추가`의 맨 위 칸과 맨 아래 칸, 확인 화면의 `별명`, `다른 보스 계산`, `찾기`.
- **나온 것:** 누른 칸은 늘 자판 위에 있습니다. SE에서도 맨 아래 칸(`메모`)과 `박스에 추가`가 함께 보입니다. 이름 추천이 창을 가리지 않습니다.
- **고친 것:** 보스 이름을 적고 자판의 확인 글쇠를 눌러도 계산이 시작되지 않았습니다. 아이폰의 웹 창은 이름 추천이 붙은 칸에서 누른 확인 글쇠를 화면에 알려 주지 않습니다. 아이폰에서는 그 글쇠로도 계산하게 했습니다(`fa8d79e`, `common.js`의 `sendOnReturn`). 안드로이드와 컴퓨터에서는 전과 같습니다.
- **알아 둘 것:** 창의 아래쪽 칸을 적는 동안에는 창의 제목과 ✕가 위 막대 뒤로 올라갑니다. 자판의 ✓를 누르면 돌아옵니다. 적은 것이 있는 창을 닫으면 버릴지 묻습니다. `찾기`에서 글자를 적는 동안에는 ✕를 두 번 눌러야 닫힙니다(처음에는 적기를 끝낸다. iOS의 찾기가 그렇습니다).
- **안 되면:** 웹 화면의 공통 부분(`boxscan/server/web/style.css`의 `html.in-app`)에서 고칩니다. 안드로이드에도 걸리므로 두 앱에서 봅니다.

### 3.4 `읽은 포켓몬 없음` (`83f5206`)

두 마리를 읽은 스캔이 `읽은 포켓몬 없음`으로 남을 때가 있었습니다. 화면을 푼 뒤 판독을 시작하기 전의 짧은 틈에 `끝났다`고 답했기 때문입니다. 아이폰 앱도 한가하다는 답을 받으면 더 묻지 않아 같은 문구가 나올 수 있었습니다. 함께 쓰는 Python에서 고쳤습니다.

```sh
grep -a 'SELFTEST scan of' ~/boxscan-check/first/selftest.txt
```

- **나와야 하는 것:** 6.2를 돌린 뒤 `SELFTEST scan of 2: box 300 -> 301, 2마리 중 1마리 저장`.
- **통과:** 6.2를 세 번 돌려도 그렇게 나오고, 사진 `waiting.png`와 `recorded.png`의 목록에 `읽은 포켓몬 없음`이 없습니다. **2026-12-30:** 일곱 번 돌려 모두 그렇게 나왔고, 마지막 세 번의 사진에서 목록이 맞았습니다.
- **안 되면:** 1.2의 판이 맞는지부터 봅니다. 맞으면 `boxscan/scan/`의 `JobStore.finish`와 `Program.swift`의 `look()`을 함께 봅니다.

### 3.5 나머지

| 결함 (안드로이드에서 고친 커밋) | 아이폰에도 있었나 | 지금 |
| --- | --- | --- |
| 추천을 계산하기 시작하면 멈출 수 없고, 화면을 떠나도 끝까지 돌아 다음 계산이 늦어짐 (`0350ac5`) | 같았다 | 고쳤다(4.3). 멈추면 0.02초 뒤에 다음 계산을 시작할 수 있었다(6.2) |
| 저장 공간이 꽉 차면 읽은 화면이 말없이 빠짐 (`a34ae17`) | 같았다 | 고쳤다(4.4) |
| 영상을 끝까지 읽지 못하면 읽은 포켓몬까지 버림 (`a34ae17`) | 같았다 | 고쳤다(4.5) |
| 영상을 가져오지 못한 까닭 | 아이폰에만 있었다. 까닭이 무엇이든 iCloud 탓으로 말했다 | 저장 공간이 모자란 것이면 그렇게 말한다(4.4) |
| 앱을 켜지 못했을 때의 안내에 저장 공간 이야기가 없음 (`a34ae17`) | 같았다 | 넣었다(4.4) |
| 스캔 사진까지 넣은 백업은 앱에서 되돌릴 수 없음 (`6692656`) | 같았다 | 그 칸을 감췄다(4.7) |
| 새 휴대폰으로 옮길 때 사용자가 정한 맥스배틀 등급이 빠짐 (`6692656`) | 같았다 | 아이폰의 백업에 넣었다(4.6) |
| 글씨 크기를 바꿔도 웹 화면은 그대로 (`768bfb0`) | 더했다. 처음부터 따르지 않았다 | 고쳤다(4.9) |
| 도는 표시가 계산만큼의 CPU를 씀 (`0b33da7`) | 없다 | `AI용 md 내보내기`가 도는 28초 동안 앱의 화면 쪽은 0.14초(0.5%), 시뮬레이터가 화면을 그리는 데는 0.41초(1.5%)를 썼다. 지어낸 박스 6000마리로 쟀다 |
| 사용권 화면을 열면 앱이 꺼짐 (`768bfb0`) | 화면이 없었다 | 이름이 같은 사용권이 여럿 있어도 끝까지 열린다(4.8, 6.2) |
| iOS가 웹 창의 메모리를 거둬 가면 빈 화면 (`6f44d62`) | 고쳐져 있었다 | 6.2가 웹 창의 프로세스를 끝낸 뒤 화면이 보던 자리로 돌아오는지 본다. 실제 아이폰에서 한 번 더 본다(11장) |
| 켜지는 동안 고른 화면을 잊음 (`6692656`) | 없다 | 6.2가 켜지는 동안 `일정`을 고르고, 준비된 뒤 그 화면이 열리는지 본다 |
| 앱에서 할 수 없는 일이 적힌 안내 (`7a09d20`, `2b2b94a`) | Swift의 문구 셋이 남아 있었다 | 고쳤다(4.2) |
| 취소한 `AI용 md`가 다 된 것처럼 나옴 (`afcca90`) | 없다 | 취소하면 막대가 사라지고 파일이 생기지 않는다. 그 뒤 3초 동안 앱이 쓴 프로세서는 0.02초였다. 다시 누르면 계산해 둔 것부터 이어진다 |
| 몇 분 안에 `갱신`을 다시 누르면 받지 않고도 "방금 확인"이라고 함 (`ad46bd0`) | 함께 쓰는 부분에서 고쳤다 | 처음에는 `확인했습니다. 바뀐 것이 없습니다.`, 1분 뒤에는 `1분 전에 확인했습니다. 바뀐 것이 없습니다.` |
| 미리 계산하는 동안 연 보스가 몇 배 늦게 나옴 (`4386e04`) | 함께 쓰는 부분에서 고쳤다 | 5.5 |
| 웹 화면 부품이 스스로 Google에 접속함 | 없다 | 아이폰의 웹 창(WebKit)은 아무 데도 접속하지 않았다(5.4). 웹 화면이 다른 사이트를 부르는 것도 막힌다(6.2의 `SELFTEST outside TypeError: Load failed`) |

**아이폰에서 새로 찾아 고친 것**

| 무엇 | 커밋 | 안드로이드는 |
| --- | --- | --- |
| 앱이 화면에 있는지 Python에 알리지 않아, 스캔을 막 시작했을 때 추천 미리 계산이 나란히 돌 수 있었다 | `747370c` (4.1) | 처음부터 알린다 |
| 보스 이름 뒤의 확인 글쇠로 계산되지 않았다 | `fa8d79e` (3.3) | 해당 없다 |
| 앱이 켜지는 1초쯤 동안 이미 저장한 스캔도 `아직 박스에 넣지 않음`으로 보였다. 프로필이 여럿이면 다른 프로필의 스캔까지 보였다 | `c8d6f74` | 있었다. 고쳤다(`0b47f74`) |
| `파일` 앱에서 넣거나 지운 스캔이 앱으로 돌아와도 목록에 그대로였다 | `e70baa1` | 해당 없다 |
| 박스나 데이터만 바꿔 다시 만든 앱은 서명이 맞지 않았다 | `d819521` (8.1) | 해당 없다 |
| 확인 화면의 제목에서 시각이 잘렸다(`12월 30일 (수) 오전 1…`) | `362919d` | 보통 글씨에서는 없고 1.5배에서 있었다. 고쳤다(`e48613f`) |
| 날씨나 인원을 바꾼 보스 목록을 멈췄다가 `이어서 계산`을 누르면, 화면을 처음부터 다시 읽어 조건이 `날씨 없음`과 `혼자`로 돌아갔다. 이제 열려 있던 화면이 남은 보스만 묻는다(`WebScreen.swift`의 `freshen`). 레이드로 봤다. 맥스배틀은 같은 코드지만 지어낸 데이터에 맥스 보스가 없어 보지 못했다 | `ff69e48` | 있었다. 고쳤다(`daf104d`). 맥스배틀에서도 봤다 |
| 앱을 켜 둔 채 글자 크기를 바꾸면, 위 막대의 작은 제목이 화면의 제목과 함께 보였다 | `1f24554` | 해당 없다 |
| 휴대폰 폭에서 줄이 낱말 가운데서 바뀌었다(`다음 레이/드`). 큰 글자에서는 기술 이름과 단추의 글도 잘렸다 | `8dc5f34` | 보통 글씨에서는 없다. 큰 글씨의 좁은 칸을 고쳤다(`e065694`) |
| 박스나 배틀을 아래로 내려 보다가 스캔을 저장하고 돌아오면, 화면이 비거나 맨 위로 가 있었다. 다시 읽는 화면이 처음에 짧으면 WebKit이 보던 자리로 돌아가지 못하고, 전에 보던 곳만 그린다. 이제 앱이 보던 자리를 지킨다(`WebScreen.swift`의 `settle`) | `6e03fc7` | 빈 화면은 없고 맨 위로 가 있었다. 고쳤다(`5d3913a`, `5be3539`) |
| Xcode의 `build`로 만든 앱의 실행 파일에 만든 사람의 폴더 이름(`/Users/…`)이 남는다. 보관(archive)으로 만든 앱에는 없다. `ios/check_app.py --store`가 잡는다 | `6e896cb` (8.2) | 없다. 2026-12-30에 만든 출시용 APK와 AAB에 사용자, 컴퓨터, 작업 폴더의 이름이 없었다 |

## 4. Mac에서 만든 것

2026-12-29~30에 만들고 시뮬레이터에서 봤습니다. 4.15만 필요할 때로 미뤘습니다. 다음에 고칠 때를 위해 무엇이 어디에 있고 무엇으로 확인했는지 적습니다. 고칠 때는 하나를 마칠 때마다 6.1과 6.2를 돌리고, 주제별로 커밋합니다. `ios/BoxScan/`에 새로 둔 파일은 저절로 앱에 들어갑니다(Xcode의 동기화되는 폴더).

### 4.1 앱이 화면에 있는지 Python에 알리기

앱 안의 Python은 사용자가 앱을 보고 있을 때만 목록을 받고 추천을 미리 계산합니다. 알려 주는 앱이 없으면 화면이 마지막으로 무언가를 물은 뒤 90초 동안을 보고 있는 것으로 여깁니다(`boxscan/server/presence.py`). 그러면 웹 화면이 없는 `스캔` 탭에서는 미리 계산도, 뽑고 있던 `육성 목록`(6.6)도 90초 뒤에 멈추고, 배틀을 보다가 바로 스캔을 시작하면 스캔 옆에서 계산이 돕니다. iOS는 다른 앱 뒤에서 CPU를 오래 많이 쓰는 앱을 끕니다([iphone-app.md](iphone-app.md) 4장).

| | |
| --- | --- |
| 어디 | `Program.swift`의 `attend()`가 정하고 `Engine.swift`의 `attend(shown:scanning:)`가 Python에 말한다. Python이 켜진 바로 뒤, 앱이 앞뒤로 바뀔 때, 스캔이 시작되고 끝날 때마다 알린다 |
| 조심할 것 | 켜기 전에 알린 것은 잊힌다. 화면 스레드에서 부르지 않고(계산하는 동안에는 답이 늦다), 한 줄로 세워 차례대로 부른다. 순서가 뒤바뀌면 거꾸로 남는다 |
| 본 것 | `스캔` 탭을 3분 보고 있는 동안 미리 계산이 이어졌다. 앱을 떠나면 2초 안에 멈추고, 돌아오면 20초 뒤에 이어서 한다. 녹화를 읽는 동안에는 `false`를 받는다(6.2의 `SELFTEST attention …`) |
| 못 본 것 | 실제 화면을 읽는 스캔. 같은 곳에서 알리지만 시뮬레이터에서는 스캔을 시작할 수 없다(11장) |

그래서 스캔하기 전에 `스캔` 탭에서 2분 기다릴 필요는 없습니다.

### 4.2 인터넷에 대한 문구

목록을 받게 된 뒤로 맞지 않던 문구 셋을 안드로이드의 문구(`SettingsScreen.kt`, `TrialScreen.kt`)와 같게 고쳤습니다: 설정의 안내와 `데이터` 설명(`SettingsView.swift`), 추천 계산 시험의 설명(`TrialView.swift`). `데이터`에는 안드로이드의 "앱을 다시 설치하면" 대신 "앱을 업데이트하면"이라고 적고, 앱을 지우면 박스도 지워진다고 덧붙였습니다. 접속하지 않는다고 적은 곳이 남았는지는 이렇게 봅니다.

```sh
grep -rn '인터넷' ios --include='*.swift'
```

- **통과:** 접속하지 않는다는 문장이 없습니다. **2026-12-29:** 없습니다. 추천 계산 시험의 "계산에는 인터넷도 컴퓨터도 쓰지 않습니다"는 맞는 말입니다.

### 4.3 오래 걸리는 계산의 진행 표시와 취소

1.5초가 넘는 계산에는 탭 막대 위에 `추천을 계산하는 중입니다 · 3/8`과 `취소`가 나옵니다. 파일을 만드는 동안에는 `파일을 만드는 중입니다 · 5/16`입니다. 숫자를 모를 때는 숫자 없이 나옵니다.

| | |
| --- | --- |
| 어디 | `Calculations.swift`: 지금 도는 계산을 알고, 0.4초마다 어디까지 했는지 묻고, 멈춘다. `Engine.swift`의 `progress`와 `giveUp`, `Program.swift`의 `share`, `stopWork`, `goOn`, 막대는 `AppTabs.swift`, 어느 요청이 추천인지는 `Place.swift`의 `calculates` |
| 멈추면 | 같은 탭에서 다른 화면을 열거나 `취소`를 누르면 Python의 계산까지 멈춘다. 다른 탭에 다녀오는 동안에는 이어진다. 끝난 보스의 결과는 남는다. 그날의 보스들을 계산하다 멈추면 `추천 계산을 멈췄습니다 · 이어서 계산`이 8초 동안 나오고, `배틀`을 다시 눌러도 남은 보스부터 이어진다. 고른 날씨와 인원은 그대로다 |
| 시험 | `PlaceTests.testWhatCanTakeLong`. 6.2가 모든 날씨 비교와 그날의 보스를 시작하고 멈춘 뒤 다음 계산이 걸린 시간을 적는다(사진 `calculating.png`, `stopped.png`) |

### 4.4 저장 공간이 꽉 찼을 때

| | |
| --- | --- |
| 어디 | `ScanWriter.swift`: 사진 세 장을 이어서 쓰지 못하면 스캔을 끝낸다. `ScanFile.swift`: 묶다가 만 파일은 지운다. `Errors.swift`: 저장 공간이 모자란 오류를 알아보고 쉬운 말로 바꾼다. `ScanModel.swift`와 `AppTabs.swift`: 문구 |
| 화면의 글 | `화면을 저장하지 못해 스캔을 끝냈습니다. 아이폰의 저장 공간을 확인해 주세요.` 저장하지 못한 스캔은 지우지 않고, 앱을 다시 열면 이어서 저장한다 |
| 시험 | `ScanTests`의 `testAFullPhoneIsSaidAndSpoilsNothing`과 `testAScanThatCouldNotBePackedIsKept`, `RecordingTests`의 `testAFullPhoneEndsTheReading`. 2026-12-29에 작은 디스크를 만들어 정말로 채우고도 봤다(Mac에서 스캔 코드만) |

### 4.5 끝까지 읽지 못한 영상

| | |
| --- | --- |
| 어디 | `Recording.swift`의 `keep`: 읽기 시작한 뒤에 난 오류면 읽은 데까지 묶는다. 하나도 읽지 못했으면 버리고 까닭만 말한다. 사용자가 버리기를 고른 것은 전처럼 버린다 |
| 화면의 글 | `영상을 끝까지 읽지 못해 11초까지 읽은 것만 저장했습니다. 사진 앱에서 영상이 끝까지 나오는지 확인해 주세요.` |
| 시험 | `RecordingTests`의 `testWhatWasReadOfARecordingThatIsSpoiltIsKept`와 `testWhatComesBeforeTheBrokenPartIsKept`. 6.2는 뒤가 잘린 영상을 앱에서 읽는다(사진 `broken.png`) |

### 4.6 아이폰의 백업에 넣을 것과 뺄 것

다시 받거나 다시 계산할 수 있는 것은 백업에서 뺍니다. 전에는 `raid-bosses` 폴더를 통째로 빼서, 그 안에 있는 사용자가 정한 맥스배틀 등급(`max-tiers.json`)도 빠졌습니다. 거꾸로 받은 원본(`downloads`)과 확인한 때(`lists.json`)는 들어갔습니다.

| | |
| --- | --- |
| 어디 | `DataFolder.swift`의 `notBackedUp`. 새 빌드가 무엇을 바꿀지 정하는 `gameData`와는 따로 둔다. `lists.json`은 쓸 때마다 새 파일이 되어 표시가 사라지지만, 앱을 켤 때마다 다시 붙인다 |
| 백업에 들어가는 것 | 박스, 바뀐 기록, 프로필, 맥스배틀 등급, 스캔 파일, 앱의 설정 |
| 시험 | `DataFolderTests`의 `testOnlyWhatComesAgainIsLeftOutOfABackup`과 `testAPhoneThatWasSetUpFromABackup`(백업에서 되살린 폴더로 시작하면 게임 데이터를 다시 채운다). **실제 아이폰의 백업에서 되살려 본 적은 없다** |

### 4.7 백업의 스캔 사진 칸

`백업과 복원`의 `판독 프레임·분석 결과 포함`은 두 휴대폰 앱에서 보이지 않습니다(`box.js`의 `IN_APP`). 그렇게 만든 백업은 휴대폰에서 되돌리기에 너무 클 수 있습니다. 컴퓨터의 화면에는 그대로 있습니다. 스캔은 하나씩 `컴퓨터로 보내기`로 보냅니다. 6.2가 칸이 없는지 봅니다.

### 4.8 개인정보처리방침, 사용권과 데이터 출처, 비공식 앱 안내

내 아이폰에만 넣을 때는 없어도 됩니다. 남에게 주기 전에는 있어야 합니다.

| | |
| --- | --- |
| 어디 | 글은 `ios/BoxScan/privacy.md`와 `licences.txt`, 화면은 `TextsView.swift`. `설정` 맨 아래에 비공식 앱 안내와 `개인정보처리방침`, `오픈소스와 데이터 출처`가 있다 |
| 남은 것 | **방침의 `[문의처]`.** 사용자가 공개할 주소를 정하면 그 자리에 적는다(12.6의 7번). 비어 있으면 `ios/check_app.py --store`가 통과시키지 않는다 |
| 시험 | `tests/test_iphone_app.py`: `uv.lock`에서 아이폰에 들어가는 꾸러미와 버전을 사용권 글과 견준다. 6.2가 두 글을 끝까지 넘긴다(사진 `privacy.png`, `licences.png`) |

안내 문장은 안드로이드와 같습니다: "박스 스캔은 개인이 만든 비공식 앱입니다. 포켓몬 GO를 운영하는 Scopely, 포켓몬컴퍼니, 닌텐도와 관계가 없고 이들이 승인한 앱이 아닙니다. 포켓몬과 포켓몬 GO는 각 권리자의 상표입니다."

**개인정보처리방침에서 아이폰만 다른 것** (고칠 때 안드로이드의 글을 그대로 옮기면 틀리는 곳)

- 화면은 늘 전체를 받습니다. 스캔하는 동안 연 다른 앱과 알림도 사진으로 남습니다.
- 고른 영상은 앱 안에 사본을 만들어 읽고, 다 읽으면 지웁니다.
- 스캔 파일은 `파일` 앱의 `나의 iPhone › 박스 스캔`과, 케이블로 연결해 신뢰한 컴퓨터에서 보입니다.
- 아이폰의 백업(iCloud, 컴퓨터)에 박스와 스캔이 들어갑니다. 안드로이드는 클라우드에 넣지 않습니다.
- 글자는 Apple의 Vision이 이 아이폰 안에서 읽습니다. 웹 화면은 iOS의 WebKit이 그리고, 인터넷에 접속하지 못하게 막아 두었습니다.
- 권한은 화면 공유(스캔할 때마다 iOS의 창)뿐입니다. 인터넷에서 받는 사이트는 안드로이드와 같습니다.
- 출처나 이벤트 글의 링크를 누르면 브라우저가 그 사이트를 엽니다. 안드로이드의 글에도 2026-12-30에 같은 말을 넣었습니다.

**사용권 글에서 아이폰만 다른 것**

- certifi가 더 있습니다. MPL 2.0이라 소스를 어디서 받을 수 있는지도 적었습니다(MPL 3.2). 다른 꾸러미는 안드로이드의 글에 있는 것과 같습니다.
- Python은 3.15.3이고, 앱에 실제로 든 모듈에 맞춰 골랐습니다: OpenSSL 3.5, libffi, expat, mpdecimal, XZ(liblzma), Zstandard, HACL*. zlib, bzip2, SQLite는 iOS에 있는 것을 쓰므로 들어 있지 않습니다. Python의 버전을 올리면 [Python 문서의 목록](https://docs.python.org/3.15/license.html)과 다시 견줍니다.
- Chaquopy, AndroidX, ML Kit, Kotlin은 없습니다.

### 4.9 웹 화면의 글씨 크기

| | |
| --- | --- |
| 어디 | `WebScreen.swift`의 `WebTab.fit`. 앱을 켜 둔 채 크기를 바꿔도 열린 화면이 따라간다 |
| 방법 | 웹 화면을 더 좁은 폭으로 짜게 하고, 웹 창이 그것을 화면 폭에 맞춰 키운다. 폭은 300보다 좁아지지 않으므로 iPhone SE에서는 1.25배, iPhone 17에서는 1.34배, 가장 큰 iPhone에서는 1.47배까지만 커진다. `WKWebView.pageZoom`은 폭을 그대로 두고 키워 줄 끝이 화면 밖으로 나갔고, 글자만 키우는 `-webkit-text-size-adjust: 125%`는 안쪽 요소마다 배율이 되풀이돼 제목이 두 배 가까이(21.6 → 42.2px) 커졌다 |
| 앱이 그린 화면 | iOS의 글자 크기를 그대로 따른다. 가장 큰 크기에서도 넘겨서 끝까지 볼 수 있다 |
| 본 것 | 6.4 |
| 시험 | 6.2가 앱을 켜 둔 채 가장 큰 크기로 바꾸고, 네 탭의 화면이 커지는지, 화면보다 넓지 않은지, 위 막대에 제목이 겹치지 않는지 본다(사진 `letters-*.png`) |

### 4.10 박스 없이 게임 데이터만 든 앱

```sh
sh ios/python.sh --game data
```

| | |
| --- | --- |
| 어디 | `ios/python.sh`의 `--game`이 `harness/phone_seed.py game`을 부른다. 프로필이 하나도 없으면 앱이 `내 박스`를 만든다(`Program.swift`) |
| 본 것 | 빈 박스로 열리고, 직접 추가, 백업 되돌리기, 추천, 목록 받기가 된다. 박스가 있던 앱 위에 깔아도 그 박스는 그대로다(`DataFolderTests.testAnAppWithoutABoxBeginsEmptyAndTakesNoneAway`) |
| 시험 | 6.2의 마지막 부분이 빈 박스로 시작해 한 바퀴 돈다(사진 `empty-*.png`) |

포켓몬 이미지는 넣지 않습니다. 이름의 첫 글자가 대신 보입니다.

### 4.11 번들 ID를 한 곳에서 정하기

`project.pbxproj`의 `BOXSCAN_ID` 하나가 앱과 다이내믹 아일랜드 쪽의 이름을 정합니다(`74cb442`). 앱스토어용은 명령에 `BOXSCAN_ID=정한이름`만 붙이면 됩니다(7.3).

```sh
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -showBuildSettings BOXSCAN_ID=app.example.test | grep PRODUCT_BUNDLE_IDENTIFIER
```

- **통과:** `app.example.test`가 나오고, `BOXSCAN_ID`를 빼면 `app.boxscan.phone`(팀을 골랐으면 뒤에 팀 번호)이 나옵니다. **2026-12-29:** 그렇게 나왔습니다. 다이내믹 아일랜드 쪽은 뒤에 `.live`가 붙습니다.

### 4.12 개인정보 파일

9장에 있습니다.

### 4.13 만든 앱을 검사하는 스크립트

`ios/check_app.py`입니다. 무엇을 보는지는 8.2에 있습니다.

### 4.14 자체 시험에 더한 것

- `SelfTest.swift`: 화면에 있는지 알리기(4.1), 멈추기(4.3), 60 MB 파일(3.2), 뒤가 잘린 영상(4.5), 새 글 두 개(4.8), 큰 글자(4.9), 빈 박스로 시작하기(4.10), 켜지는 동안의 목록과 고른 탭, 다시 읽은 화면이 보던 자리에 있는지와 웹 창의 메모리를 뺏긴 뒤(3.5).
- `simulator-test.sh`: 앱의 이름을 만든 앱에서 읽습니다. 그래서 Xcode에서 팀을 고른 뒤에도 돕니다. 팀을 고른 채로 돌려 보지는 않았습니다.

### 4.15 목록을 Swift로 받기 (필요할 때만)

5.1의 (나)입니다. 실제 아이폰의 모바일 데이터에서 목록을 받지 못하거나, 앱스토어에 올리기로 했을 때 만듭니다.

## 5. 목록 저절로 받기와 추천 미리 계산

무엇을 언제 받는지는 [data-sources.md](data-sources.md#목록을-저절로-새로-받기)에, 화면에서 어떻게 보이는지는 [android-app.md](android-app.md) 9.1에 있습니다. 두 가지 모두 함께 쓰는 Python과 웹 화면에 있어서 아이폰 앱에도 들어갑니다. **2026-12-29에 시뮬레이터에서 처음 돌려 봤고 둘 다 됩니다.** 실제 아이폰에서는 아직입니다(11장).

이 장은 `--game data`로 만든 앱에 지어낸 박스 301마리를 넣어서 봤습니다. 지어낸 데이터로 만든 앱은 목록을 받지 않습니다. 내 박스로 보려면 명령의 `--game data`를 `--data data`로 바꿉니다. 내 박스가 든 앱은 이 Mac의 시뮬레이터에만 둡니다.

### 5.1 앱 안의 Python이 인터넷에 접속하는 길

지금은 (가)입니다. 아이폰용 Python은 기기에 있는 인증서를 스스로 찾지 못하므로, 앱에 넣은 certifi의 목록으로 상대 사이트를 확인합니다(`boxscan/gamedata/download.py`의 `certificates`). 목록이 있는 주소가 아니면 연결하기 전에 막습니다(`boxscan/server/phone.py`의 `_Gate`).

| | (가) Python이 직접 받는다 (지금) | (나) Swift의 `URLSession`이 받아 Python에 넘긴다 |
| --- | --- | --- |
| 인증서 | 앱에 넣은 certifi. 앱을 새로 만들 때만 새것이 된다 | iOS의 것. 늘 새것이다 |
| 모바일 데이터와 VPN | 봐야 한다. Apple의 옛 문서는 소켓을 바로 쓰는 앱에서는 모바일 데이터 연결과 요청형 VPN이 저절로 켜지지 않는다고 한다 | iOS가 알아서 한다 |
| 앱스토어 | OpenSSL이 든 모듈 둘(`_ssl`, `_hashlib`)에 개인정보 파일이 필요하고(9장), 암호화 신고를 다시 봐야 한다(12.4) | 그 모듈을 빼면 둘 다 필요 없을 수 있다. 그러려면 함께 쓰는 `download.py:17`의 `import ssl`도 고쳐야 한다 |
| 만들 것 | 없다 | Swift는 지금 Python을 부르기만 한다. `phone.py`에 받을 주소를 묻는 함수와 받은 것을 넘기는 함수를 더하고, `inprocess.start`의 `raid_fetch`에 잇는다 |

**추천:** (가)를 내 아이폰에서 그대로 시험합니다. 모바일 데이터에서 안 되거나 앱스토어에 올리기로 하면 (나)로 바꿉니다.

### 5.2 시뮬레이터에서 목록 받기 보기

보스 목록은 3시간이 지나면 저절로 받습니다. 그래서 목록을 일부러 옛것으로 바꾸고 보스 하나를 빼는 작은 도구를 먼저 만듭니다. Mac의 `data` 폴더는 건드리지 않습니다.

```sh
mkdir -p ~/boxscan-check
cat > ~/boxscan-check/older.py <<'EOF'
import json
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1])
now = (root / "current").read_text().strip()
old = "20261201T000000Z-" + now.split("-", 1)[1]
if now != old:
    shutil.rmtree(root / old, ignore_errors=True)
    (root / now).rename(root / old)
file, about = root / old / "raidboss.json", root / old / "manifest.json"
lists = json.loads(file.read_text(encoding="utf-8"))
tier = next(name for name in ("lvl3", "lvl1", "lvl5", "mega") if lists["currentList"].get(name))
gone = lists["currentList"][tier].pop()
file.write_text(json.dumps(lists, ensure_ascii=False), encoding="utf-8")
manifest = json.loads(about.read_text(encoding="utf-8"))
manifest.update(version=old, fetched_at="2026-12-01T00:00:00+00:00")
about.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
(root / "current").write_text(old)
print("목록 이름:", old, "· 뺀 보스:", tier, gone["id"])
EOF
sh ios/python.sh --game data
uv run --locked python ~/boxscan-check/older.py ios/python-build/seed/raid-bosses
```

마지막 줄에 `목록 이름: 20261201T000000Z-pokemon-go-api · 뺀 보스: …`가 나옵니다. 그다음 앱을 만들어 시뮬레이터에 넣고 켭니다. `ios/simulator-test.sh`가 하는 것과 같은 명령입니다.

```sh
mkdir -p ~/boxscan-check
uv run --locked python ios/simulator.py ~/boxscan-check/simulator.env
. ~/boxscan-check/simulator.env
xcrun simctl bootstatus "$SIM_UDID" -b
open -a Simulator
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -configuration Release \
  -destination "platform=iOS Simulator,id=$SIM_UDID" -derivedDataPath ~/boxscan-check/mine -quiet build
xcrun simctl install "$SIM_UDID" ~/boxscan-check/mine/Build/Products/Release-iphonesimulator/BoxScan.app
xcrun simctl launch "$SIM_UDID" app.boxscan.phone
```

빌드는 경고만 내고 끝나고, 마지막 줄에 `app.boxscan.phone: 12345`처럼 켜진 앱의 번호가 나옵니다. Xcode에서 팀을 고른 뒤라면 앱 이름 뒤에 팀 번호가 붙으니 이 장의 `app.boxscan.phone`을 모두 그 이름으로 바꿉니다. 이제 앱에서 `배틀`을 열고 1분 뒤에 봅니다. 추천까지 보려면 `박스 › + 직접 추가`로 몇 마리를 넣거나 `도구 › 백업과 복원`에서 백업을 되돌립니다.

```sh
. ~/boxscan-check/simulator.env
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
cat "$D/lists.json"
cat "$D/raid-bosses/current"
ls "$D/downloads"
```

- **나와야 하는 것:** `lists.json`의 `bosses`에 새 `version`과 방금의 `checked_at`(세계 표준시라 한국보다 9시간 이르다). `current`가 `20261201…`이 아닌 새 이름. `downloads`에 파일 몇 개. 배틀 화면에 `보스 목록 방금 확인`이나 `1분 전 확인`과, 뺐던 보스.
- **통과:** 위의 네 가지가 모두 맞고 `lists.json`에 `error`가 없습니다. 이벤트도 3시간이 지났으면 같습니다. 리서치(12시간), 출시 목록(24·72시간)은 오래되지 않았으면 줄이 없을 수 있습니다.
- **2026-12-29:** 켜고 8초 안에 목록 다섯이 모두 새것이 됐습니다. 받은 파일은 13개, 240 KB쯤입니다. `error`는 없었고 `보스 목록 방금 확인`과 뺐던 보스가 나왔습니다.
- **안 되면:**

| `lists.json`의 `error`나 화면의 글 | 뜻과 할 일 |
| --- | --- |
| 받는 곳의 인증서를 확인하지 못했습니다. … | certifi를 찾지 못했다. `find ~/boxscan-check/mine/Build/Products/Release-iphonesimulator/BoxScan.app -name cacert.pem`에 하나가 나와야 한다. 없으면 `sh ios/python.sh`부터 다시 한다. 시계가 틀려도 이렇게 나온다 |
| 받는 곳에 연결하지 못했습니다. | Mac의 인터넷과 방화벽을 본다. 2분, 5분, 15분 뒤에 스스로 다시 한다 |
| 휴대폰 앱은 인터넷에서 이 자료를 받지 않습니다. | 받는 곳이 목록에 없는 주소로 돌려보냈다. `boxscan/battle/sources.py`의 `ADDRESSES`와 견준다 |
| 시험하려고 지어낸 자료가 든 앱이라 목록을 받지 않습니다. | 지어낸 박스로 만든 앱이다. 처음부터 다시 한다 |
| `lists.json`이 없다 | Python이 켜지지 않았거나(앱의 첫 화면에 까닭이 나온다) 목록이 오래되지 않았다 |

**열어 둔 화면이 스스로 바뀌는지.** `배틀`을 열고 아무 카드나 하나 펼쳐 둡니다. 그대로 두고, 앱이 가진 목록을 같은 도구로 옛것으로 되돌립니다.

```sh
. ~/boxscan-check/simulator.env
uv run --locked python ~/boxscan-check/older.py "$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data/raid-bosses"
```

- **나와야 하는 것:** 화면을 만지지 않아도 1분 안에, 뺀 보스의 카드가 사라졌다가 몇 초 뒤에 돌아옵니다.
- **통과:** 그동안 펼쳐 둔 카드와 보던 자리가 그대로입니다. **2026-12-29:** 1분 안에 보스가 14, 13, 14마리로 바뀌었고 카드와 자리는 그대로였습니다.
- **안 되면:** 다른 탭에 갔다 오면 바뀌는지 봅니다. 그때만 바뀌면 웹 창이 화면을 숨은 것으로 여기는 것입니다. 1분마다 묻는 코드는 `boxscan/server/web/lists.js`에 있습니다.

**시뮬레이터에서 받아진 것이 아이폰에서도 받아진다는 증거는 아닙니다.** 시뮬레이터의 앱은 Mac의 파일을 볼 수 있어 Mac의 인증서를 찾았을 수도 있습니다. 실제 아이폰에서 한 번 더 봅니다(11장).

### 5.3 새로 받은 목록이 다음 빌드의 옛 목록으로 덮이지 않는지

새로 만든 앱을 넣으면 게임 데이터와 목록이 그 앱에 든 것으로 바뀝니다(`DataFolder.swift:110`). 그다음 Python이 켜지면서, 아이폰이 스스로 받은 목록이 더 새것이면 받아 둔 원본(`downloads`)에서 되살립니다(`sources.restore`). Python 쪽은 시험(`tests/test_sources.py`)이 봅니다.

5.2를 마친 상태에서, 옛 목록이 든 앱을 새로 만들어 위에 넣습니다. 켤 때는 인터넷이 없는 것처럼 합니다(5.4). 그러지 않으면 되살리지 못해도 곧바로 새로 받아서 알 수 없습니다.

```sh
. ~/boxscan-check/simulator.env
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
echo "넣기 전: $(cat "$D/raid-bosses/current")"
sh ios/python.sh --game data
uv run --locked python ~/boxscan-check/older.py ios/python-build/seed/raid-bosses
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -configuration Release \
  -destination "platform=iOS Simulator,id=$SIM_UDID" -derivedDataPath ~/boxscan-check/mine -quiet build
xcrun simctl terminate "$SIM_UDID" app.boxscan.phone
xcrun simctl install "$SIM_UDID" ~/boxscan-check/mine/Build/Products/Release-iphonesimulator/BoxScan.app
SIMCTL_CHILD_https_proxy=http://127.0.0.1:9 xcrun simctl launch "$SIM_UDID" app.boxscan.phone
sleep 20
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
echo "넣은 뒤: $(cat "$D/raid-bosses/current")"
grep '"made"' "$D/seed.json"
```

- **나와야 하는 것:** `넣기 전`과 `넣은 뒤`의 이름이 같고, `made`는 방금 만든 시각(세계 표준시)입니다.
- **통과:** 두 이름이 같습니다. `made`가 방금이 아니면 새 데이터가 들어가지 않은 것이라 이 시험으로 알 수 없습니다. **2026-12-29:** 같았습니다. 박스 301마리와 스캔의 상태도 그대로였습니다.
- **안 되면:** 두 이름이 다르면 되살리지 못한 것입니다. `$D/downloads`와 `$D/lists.json`이 남아 있는지 보고, 사라졌으면 `DataFolder.swift`가, 남아 있으면 `sources.restore`가 원인입니다.

### 5.4 어디에 접속하는지, 인터넷이 없을 때

**어디에 접속하는지.** `배틀`에서 `갱신`을 누르고 바로 여러 번 실행합니다. 웹 창은 이름이 다른 프로세스로 돌므로 함께 봅니다. 첫 줄은 이 시뮬레이터에서 도는 앱과 웹 창의 번호를 찾습니다.

```sh
. ~/boxscan-check/simulator.env
SIM="$(pgrep -f "launchd_sim.*$SIM_UDID" | head -1)"
lsof -nP -i -a -p "$(ps -axo pid=,ppid=,comm= | awk -v sim="$SIM" '$2 == sim && /BoxScan|WebKit/ {print $1}' | paste -sd, -)"
```

- **나와야 하는 것:** 잠깐 HTTPS(443) 연결이 보이고 곧 사라집니다. `LISTEN`은 없습니다.
- **통과:** 연결한 주소가 목록이 있는 네 곳(`pokemon-go-api.github.io`, `raw.githubusercontent.com`, `leekduck.com`, `bulbapedia.bulbagarden.net`)의 것이고, 웹 창(`com.apple.WebKit.…`)은 아무 데도 접속하지 않습니다. **2026-12-29:** 그랬습니다. 0.2초마다 보고, 네 곳으로만 내보내는 작은 중계 프로그램으로도 이름을 확인했습니다.
- **안 되면:** 다른 주소가 있으면 무엇이 접속했는지 알 때까지 남에게 주지 않습니다.

**인터넷이 없을 때.** 시뮬레이터에는 비행기 모드가 없고, Mac의 Wi-Fi를 끄면 Claude 세션도 끊깁니다. 대신 앱의 Python에게만 아무도 받지 않는 곳을 거쳐 나가라고 하면 연결이 모두 실패합니다.

```sh
. ~/boxscan-check/simulator.env
SIMCTL_CHILD_https_proxy=http://127.0.0.1:9 xcrun simctl launch --terminate-running-process "$SIM_UDID" app.boxscan.phone
```

- **나와야 하는 것:** 목록이 오래됐으면 `받는 곳에 연결하지 못했습니다`와 다시 확인할 시각. `갱신`을 누르면 `새 목록을 받지 못해 있던 것을 그대로 보여 줍니다.`
- **통과:** 전에 받은 목록으로 추천, 박스, 이벤트, 스캔 저장, 백업이 모두 됩니다. **2026-12-29:** 그랬습니다. 앱을 떠났다가 돌아오면 1초 안에 다시 받아 보고, 인터넷이 돌아온 뒤에는 3초쯤에 목록이 모두 새것이 됐습니다.
- **안 되면:** 화면의 글을 그대로 적고 `boxscan/battle/sources.py`의 `refresh`를 봅니다.

실제 비행기 모드와 모바일 데이터는 실제 아이폰에서 봅니다(11장).

### 5.5 미리 계산 보기

5.2의 앱을 켜고 `스캔` 탭에서 가만히 둡니다. 박스나 보스 목록이 바뀐 뒤 앱을 켜 둔 채 20초쯤 지나면 지금 열린 보스를 하나씩 계산해 저장합니다. 계산할 때마다 저장한 파일이 늘어납니다.

```sh
. ~/boxscan-check/simulator.env
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
ls "$D/raid-bosses/cache" | wc -l
```

- **나와야 하는 것:** 1분 간격으로 실행하면 숫자가 늘다가 멈춥니다.
- **통과:** 멈춘 뒤 `배틀`을 열면 카드가 계산을 기다리지 않고 나옵니다. 숫자가 느는 동안에도 박스 화면은 1초 안에 열리고, `다른 보스 계산`으로 연 보스가 평소보다 눈에 띄게 늦지 않습니다. 스캔을 시작하면 멈추는 것은 시뮬레이터에서 볼 수 없어 6.2의 시험으로 봅니다.
- **2026-12-29:** 계산이 오래 걸리도록 지어낸 박스 20000마리로 봤습니다. `스캔` 탭에 3분 두는 동안 숫자가 71에서 80으로 늘었고, 앱을 떠나면 2초 안에 멈추고, 돌아오면 20초 뒤에 이어서 했습니다. 끝난 뒤에는 카드가 모두 바로 나왔고, 계산하는 동안에도 박스 화면은 0.4초 안에 열렸습니다. 보통 크기의 박스로 잰 시간은 10장에 있습니다.
- **안 되면:** 숫자가 그대로면 지어낸 데이터로 만든 앱인지, `Program.swift`의 `attend()`가 불리는지 봅니다.

## 6. 시뮬레이터 시험

### 6.1 판독 규칙과 파일

```sh
(cd ios/ScanCore && DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer swift test)
```

- **나와야 하는 것:** 끝에 `Executed 57 tests, with 0 failures`. **2026-12-30:** 그렇게 나왔고 건너뛴 것도 없습니다.
- **통과:** 실패가 없고, 이 Mac에서는 건너뛴 것도 없습니다. GitHub에서는 Apple Vision을 쓰는 둘(`testAppleVisionReadsTheSame`, `testAppleVisionReadsItToo`)을 건너뜁니다.
- **안 되면:** `testTextThatTakesMuchOfTheProcessorIsSpreadOut` 하나만 실패했으면 Mac이 한가할 때 다시 돌립니다. 시간을 재는 시험이라 다른 빌드와 겹치면 실패합니다. 2026-12-30에 한 번 그랬고, 다시 돌리니 모두 통과했습니다. 드물게 실패하던 `testOnlyWhatComesAgainIsLeftOutOfABackup`은 고쳤습니다. macOS는 백업에서 빼는 표시를 켜 달라고 하면 잠시 뒤 한 번 더 켭니다. 시험이 켜자마자 끄니 꺼진 표시가 되살아났습니다. 이 Mac을 바쁘게 해 두고 돌리니 전의 시험은 360번 가운데 10번 실패했고, 고친 시험은 600번 모두 통과했습니다. 앱에는 켜자마자 끄는 일이 없습니다. `skipped`의 까닭은 바로 앞줄에 있습니다. 규칙이 다르다고 나오면 [iphone-app.md](iphone-app.md) 4장의 "규칙이 두 벌인 이유와 맞추는 방법"을 봅니다.

### 6.2 앱의 자체 시험

지어낸 박스로 앱을 만들어 사람이 쓰듯 한 바퀴 돕니다. 켜기, 추천, 계산 멈추기, 설정의 글 두 개, 스캔 확인과 저장, 백업, 녹화 읽기, 프로필, 모든 화면, 큰 글자를 보고, 다른 박스로 만든 앱을 위에 깔아도 박스가 남는지, 박스 없이 만든 앱이 빈 박스로 시작해 그 백업을 되돌리는지까지 봅니다. **그 시뮬레이터에 있던 박스 스캔 앱은 데이터와 함께 지워집니다.** Claude 세션은 오래 걸리는 명령이니 뒤에서 돌립니다.

```sh
sh ios/python.sh --made-up
bash ios/simulator-test.sh ~/boxscan-check/first
```

- **나와야 하는 것:** 2026-12-30에 사용자의 Mac에서 나온 것에서 추렸습니다. 시간과 메모리는 돌릴 때마다 조금씩 다릅니다.

  ```text
  simulator: iPhone 17, iOS 27.3 (24C64), ready after 0 s
  frameworks: 54 (Python itself and one for each binary module)
  packages: anyio-4.16.0 certifi-2026.10.23 et_xmlfile-2.0.0 idna-3.20 openpyxl-3.1.5 starlette-1.10.0
  SELFTEST python 3.15.3 loading 0.57 preparing 0.36 compiled false home /p/… made-up true seed 300 box 300
  SELFTEST runs 200:0.24 200:0.23 200:0.24 party 6 memory 74MB
  SELFTEST stopped: 45 of 45 bosses have no party; after 0.01 s the next calculation could begin
  SELFTEST text privacy: 10 parts, 26 paragraphs, read to the end in 3 steps, …
  SELFTEST text licences: 15 parts, 329 paragraphs, read to the end in 57 steps, …
  SELFTEST outside TypeError: Load failed
  SELFTEST refresh 502 …
  SELFTEST large 413 휴대폰 앱은 이렇게 큰 파일을 받지 않습니다.
  SELFTEST file of 60 MB: 422 백업 파일(zip)을 열 수 없습니다. memory 271 -> 451 MB
  SELFTEST read again: raid left at 5014, now at 5014 of 10786, at most 11 without a letter
  SELFTEST scan of 2: box 300 -> 301, 2마리 중 1마리 저장
  SELFTEST recording 720×1560 of 18.00 s read in 2.55 s: 6 pictures, 0 not read, 2 Pokémon, 영상이 끝남
  SELFTEST broken recording: 영상을 끝까지 읽지 못해 11초까지 읽은 것만 저장했습니다. …
  SELFTEST page box letters … shown at 1.00 beyond the screen 0 problems []
  SELFTEST letters: box shown at 1.34, beyond the screen 0, title in the bar false
  SELFTEST DONE
  the first build's data is still on the simulator
  SELFTEST the first Pokémon was typed into the empty box
  SELFTEST a backup brought back: box 301 in ['내 박스']
  ```

- **통과:** 명령이 0으로 끝나고, `SELFTEST DONE`이 다섯 번 나오고, `packages`에 `certifi`가 있습니다. `~/boxscan-check/first`에 화면 사진이 46장 있습니다.
- **안 되면:**

| 나온 글 | 할 일 |
| --- | --- |
| The trial's data is not the made-up one | `sh ios/python.sh --made-up`을 먼저 한다 |
| this Mac has no iOS simulator | 1.3을 본다 |
| `error: Python 준비가 안 됐습니다` 또는 `준비해 둔 Python이나 패키지가 지금 코드와 다릅니다` | `sh ios/python.sh --made-up`을 다시 한다 |
| SELFTEST FAILED … | 뒤에 까닭이 있다. `selftest.txt`와 마지막 사진을 함께 본다 |

**느린 Mac.** 2026-12-30에 `c8d6f74`의 GitHub 검사가 `the list does not say that it is being calculated: nothing`으로 실패했습니다. 이 Mac에서도 사진마다 9초씩 늦추니 같은 말로 멈췄습니다. 앞의 사진 네 장을 찍는 동안 그날의 보스 45마리가 모두 계산돼, 계산하는 중인지 볼 것이 남지 않은 것입니다. 28마리는 열려 있던 화면이, 17마리는 미리 계산(5.5)이 했습니다. GitHub의 기록에는 요청의 합계만 있어 그쪽에서 누가 몇 마리를 계산했는지는 모릅니다. 그 단계까지 GitHub의 Mac은 1분쯤, 이 Mac은 10초쯤 걸립니다. 이제 그 단계는 아직 아무도 묻지 않은 날씨로 목록을 묻고, 계산을 시작해서 멈출 때까지 사진을 찍지 않습니다. 고친 뒤에는 사진마다 9초씩 늦춰도 끝까지 통과했습니다. 앱만 느린 코어로 돌린 첫 실행도 통과했습니다(추천 하나에 0.8~0.9초, GitHub의 Mac은 0.6~0.9초). GitHub에서는 아직 돌지 않았습니다.

녹화의 줄이 `Apple Vision cannot read here`이면 앱이 아니라 그 Mac의 문제입니다. 사용자의 Mac에서는 나오지 않아야 합니다.

### 6.3 화면마다 볼 것

자체 시험은 스크립트 오류와 저장된 값, 화면보다 넓지 않은지를 보고, 보기 좋은지는 보지 않습니다. 사진을 하나씩 열어 봅니다. 지어낸 앱에는 맥스배틀 보스와 일정이 없으므로 `max`, `events`, `research`는 5.2의 앱에서도 봅니다. **2026-12-29~30:** 표의 화면을 모두 봤고, 이상한 곳은 고쳤습니다(3.5의 끝).

| 화면 | 사진 | 볼 것 |
| --- | --- | --- |
| 첫 화면 | `home.png` | `스캔 시작`이 늘 아래에 있다. `녹화한 영상에서 읽기`가 있다 |
| 설정 | `settings.png`, `privacy.png`, `licences.png`와 `…-end.png` | 문구(4.2). 새로 만든 줄 둘과 비공식 안내, 두 글의 처음과 끝(4.8) |
| 계산 멈추기 | `calculating.png`, `stopped.png`, `bosses.png` | 탭 막대 위의 숫자와 `취소`, 멈춘 뒤의 `이어서 계산`(4.3) |
| 추천 계산 시험 | `trial.png` | 세 번의 시간. 문구(4.2) |
| 추천 | `battle.png`, `party.png` | 파티 6마리. 잘린 글자가 없다 |
| 레이드 | `raid.png`, 5.2의 앱 | `보스 목록 방금 확인`, `갱신`(2026-12-29에 새로 보인다). 받는 동안 펼친 카드가 닫히지 않는다 |
| 맥스배틀 | `max.png`, 5.2의 앱 | 위와 같다 |
| 이벤트, 리서치 | `events.png`, `research.png`, 5.2의 앱 | 화면 아래 출처 안내에 앱에서 못 하는 일이 없다 |
| 박스 | `box.png` | 이름과 숫자가 잘리지 않는다 |
| 목표, 순위 | `growth.png`, `rankings.png` | 열린다. `목표` 위쪽에 `육성 목록 뽑기`가 있다. 지어낸 앱에는 강화 비용과 보스가 없어, 누르면 까닭을 말한다. 뽑아지는 것은 5.2의 앱에서 본다(6.6) |
| 스캔 확인 | `waiting.png`, `review.png`, `saved.png` | 두 마리, 근거 사진, `2마리 중 1마리 저장` |
| 녹화 읽기 | `recorded.png`, `broken.png` | 다른 탭에 있으면 끌려가지 않고 `스캔` 탭에 숫자가 붙는다. 깨진 영상은 까닭이 보인다(4.5) |
| 프로필, 공유, 백업 | `profiles.png`, `share.png`, `backup.png` | 이름이 보인다. iOS의 공유 창이 뜬다. 백업에 스캔 사진을 넣는 칸이 없다(4.7) |
| 다시 읽은 화면 | `again.png` | 전에 보던 자리의 카드가 보인다. 비어 있지 않다(3.5) |
| 큰 글자 | `letters.png`, `letters-*.png` | 글자가 커지고, 위 막대에 제목이 겹치지 않는다(4.9) |
| 빈 박스 | `empty-*.png` | 빈 화면마다 무엇을 하면 되는지 적혀 있다. 처음 넣은 포켓몬과 되돌린 백업이 보인다(4.10) |

### 6.4 어두운 화면, 큰 글씨, 작은 화면

5.2의 앱을 켜고 볼 탭을 연 뒤에 합니다. 글자 크기의 이름은 `extra-small`부터 `accessibility-extra-extra-extra-large`까지이고, 보통이 `large`입니다.

```sh
. ~/boxscan-check/simulator.env
xcrun simctl ui "$SIM_UDID" appearance dark
xcrun simctl ui "$SIM_UDID" content_size accessibility-extra-large
sleep 2
xcrun simctl io "$SIM_UDID" screenshot ~/boxscan-check/large-dark.png
xcrun simctl ui "$SIM_UDID" appearance light
xcrun simctl ui "$SIM_UDID" content_size large
```

- **나와야 하는 것:** 어두운 바탕에 큰 글씨인 사진.
- **통과:** 읽지 못하게 잘리거나 겹친 곳이 없습니다. 같은 것을 화면이 작은 iPhone SE에서도 봅니다.
- **안 되면:** 웹 화면이면 `boxscan/server/web/style.css`에서, 앱이 그린 화면이면 그 Swift 파일에서 고칩니다.

**2026-12-29~30에 본 것.** 목록은 실제 것, 박스와 스캔은 지어낸 것입니다.

| 시뮬레이터 | 밝은 화면 | 어두운 화면 |
| --- | --- | --- |
| iPhone 17 | 보통 글자 | 보통 글자, `accessibility-extra-large` |
| iPhone SE 3세대 | 보통 글자, `accessibility-large` | 보지 않음 |
| iPhone 18 Pro Max | 보지 않음 | 가장 큰 글자(지어낸 목록) |

- 고친 것: 휴대폰 폭에서 낱말 가운데서 바뀌던 줄, 큰 글자에서 잘리던 기술 이름과 두 줄이 되던 단추, 글자 크기를 바꾼 뒤 위 막대에 겹치던 제목(3.5의 끝).
- 남겨 둔 것: SE에서 글자를 크게 하면 스캔 확인 화면의 위 막대 제목이 `…`로 줄 수 있고, `보스 직접 계산`의 결과 표가 빽빽합니다. 읽는 데는 문제가 없습니다.
- 보지 않은 것: 화면 읽어 주기(VoiceOver), 가로 화면(이 앱은 세로로만 쓴다), 어두운 화면에서 앱을 켤 때의 첫 바탕색과 아이콘.

### 6.5 업데이트로 깔아도 박스가 남는지

6.2의 뒷부분이 스스로 봅니다: 박스가 120마리인 앱을 위에 깔아도 301마리가 남습니다. 5.3을 하면서도 설정의 `박스 n마리`가 앞뒤로 같은지 봅니다. **2026-12-30:** 둘 다 그랬습니다. 줄었으면 바로 멈추고 `DataFolder.swift`를 봅니다. 박스가 사라지는 결함은 다른 무엇보다 먼저 고칩니다.

### 6.6 육성 목록 뽑기

2026-12-29에 만든 기능입니다([growth-list.md](growth-list.md)). 함께 쓰는 Python과 웹 화면에만 있어 `ios/`는 고치지 않았습니다. **아이폰에서는 돌려 보지 않았습니다.** 실제 게임 데이터와 박스가 든 앱(5.2)으로 봅니다.

| 볼 것 | 어떻게 | 통과 |
| --- | --- | --- |
| 뽑아진다 | `육성`에서 `육성 목록 뽑기` | 항목이 하나씩 나오고 `다 뽑았습니다`. 같은 박스면 컴퓨터에서 뽑은 것과 같다 |
| 취소 | 도는 동안 `취소` | 1초 안에 멈추고, 나온 항목은 남는다. 탭 막대 위의 `취소`(4.3)와는 다른 단추다. 목록은 웹 화면이 직접 멈춘다 |
| 이어서 | 항목이 둘쯤 나왔을 때 앱을 완전히 끄고 다시 연다 | `이어서 뽑기`가 보이고, 끝까지 하면 한 번에 뽑은 것과 같다 |
| 앱을 떠났다 돌아오기 | 도는 동안 홈으로 갔다가 1분 뒤에 연다 | iOS가 앱을 멈췄다가 돌아오면 이어진다. 앱이 꺼졌으면 `이어서 뽑기` |
| 화면이 꺼지지 않는다 | 아이폰의 자동 잠금을 30초로 두고 뽑는다 | 끝날 때까지 켜져 있다. 웹 화면의 `navigator.wakeLock`을 쓴다. 안드로이드의 웹 창에서는 된다. 사파리는 iOS 16.4부터 되지만, 앱 안의 WKWebView에서 된다는 공식 문서를 찾지 못했고 홈 화면 앱에서 거절된 기록이 있다([WebKit 버그 254545](https://bugs.webkit.org/show_bug.cgi?id=254545)). 안 되면 화면이 꺼질 때 쉬었다가 켜면 이어질 뿐이다. 켜 두고 싶으면 목록을 뽑는 동안 Swift에서 `isIdleTimerDisabled`를 켠다 |
| 숫자 칸 | `자세한 설정`의 마지막 사탕 칸을 누른다 | 숫자 자판이 나오고 칸이 가리지 않는다. 고친 수가 `박스`의 `사탕·에너지`에도 보이고, 거기 적혀 있던 XL과 에너지는 그대로다 |
| 숫자를 치고 바로 뽑기 | 별의모래를 고치고, 자판을 닫지 않은 채 뽑기 버튼을 누른다 | 한 번에 둘 다 된다. 목록 위의 한 줄에 고친 수가 보인다 |
| 빼기와 되돌리기 | 두 번째 항목의 `빼기`, 다 뽑힌 뒤 아래의 `되돌리기` | 빼면 그 자리부터 다시 채우고, 되돌리면 전의 목록이 바로 돌아온다 |
| 다른 화면 | 도는 동안 `박스`와 `배틀`을 연다 | 평소처럼 열린다. 보스를 열면 목록이 기다렸다가 이어진다 |

걸린 시간은 10장의 표에 적습니다. `찾기`의 `육성 목표` 설명(`키울 순서와 달성 여부`)은 안드로이드에서 `키울 순서 뽑기, 저장한 목표`로 바꿨습니다. 아이폰의 `SearchView.swift`도 같게 합니다.

## 7. 출시용 앱 만들기

### 7.1 내 아이폰에 넣기 (무료 계정)

방법은 [iphone-app.md](iphone-app.md) 2장 그대로입니다. ▶도 Release로 만들므로 따로 출시용을 만들 필요가 없습니다. 여기서는 먼저 할 것과 조심할 것만 적습니다. *Mac에서 확인 전*(실제 아이폰과 사용자의 Apple 계정이 있어야 한다)

```sh
uv run --locked python -m boxscan reference update
sh ios/python.sh --data data
open ios/BoxScan.xcodeproj
```

- **나와야 하는 것:** Xcode에서 팀을 고르고 ▶를 누르면 아이폰에 `박스 스캔`이 생기고, 설정의 `박스`가 내 박스의 마릿수입니다.
- **통과:** 앱이 열리고 `추천 계산 시험`에 Python 버전이 나옵니다. 이어서 11장을 합니다.
- **안 되면:** 13.3을 봅니다. 서명 오류는 문장을 그대로 적어 둡니다. 무료 계정이 화면 읽기(`screen-capture`)를 허락하는지는 Apple의 문서에서 찾지 못했습니다.

무료 계정의 한도입니다([Apple](https://developer.apple.com/help/account/basics/about-your-developer-account), 2026-12-29 원문): 앱은 7일 뒤에 열리지 않고, 기기 3대, 기기마다 앱 3개, App ID 10개까지입니다. 이 앱은 App ID를 둘 씁니다(앱과 다이내믹 아일랜드). 7일이 지나면 ▶를 다시 누릅니다. 박스는 남습니다.

**팀 번호를 커밋하지 않습니다.** 커밋하기 전에 봅니다.

```sh
git diff ios/BoxScan.xcodeproj | grep DEVELOPMENT_TEAM
```

- **통과:** 커밋할 것에는 이 줄이 없습니다. 줄이 나오면 그 변경만 빼고 커밋합니다.

### 7.2 서명된 출시용 앱 (유료 계정)

먼저 끝나 있어야 하는 것: 실제 아이폰 시험(11장), 12.6에서 사용자가 정한 것. 3장, 4장, 9장은 끝났습니다. 계정 가입, 결제, 제출은 사용자가 합니다. `-allowProvisioningUpdates`는 사용자의 계정에 인증서와 App ID를 만들 수 있으니 **실행하기 전에 사용자에게 묻습니다.** *Mac에서 확인 전*

```sh
sh ios/python.sh --game data
mkdir -p ~/boxscan-release
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -destination generic/platform=iOS \
  -archivePath ~/boxscan-release/BoxScan.xcarchive \
  DEVELOPMENT_TEAM=팀번호 BOXSCAN_ID=정한이름 -allowProvisioningUpdates archive
```

- **나와야 하는 것:** 끝에 `** ARCHIVE SUCCEEDED **`. 중간에 나오는 `error: the following command failed with exit code 0 but produced no further output`은 실패가 아닙니다. 사용자의 Mac과 GitHub에서 그 말을 하고도 성공했습니다. 마지막 줄로 판단합니다.
- **통과:** `~/boxscan-release/BoxScan.xcarchive/Products/Applications/BoxScan.app`이 있고 8장을 통과합니다.
- **안 되면:** 계정이 없다는 오류는 Xcode의 `Settings › Accounts`에서 사용자가 로그인합니다. App ID를 만들 수 없다는 오류는 7.3을 봅니다. `한 번에 한 아키텍처만 빌드합니다`가 나오면 `-destination`이 위와 같은지 봅니다.

그다음 Xcode의 `Window › Organizer`에서 그 묶음을 고르고 `Validate App`을 합니다. 통과하면 `Distribute App`에서 받는 곳을 고릅니다. 처음 한 번은 이렇게 손으로 내보내는 것이 쉽습니다. 내보낸 폴더에 `ExportOptions.plist`가 함께 생깁니다. 그것을 `~/boxscan-release/`에 복사해 두면 다음부터는 명령으로 할 수 있습니다.

```sh
xcodebuild -exportArchive -archivePath ~/boxscan-release/BoxScan.xcarchive \
  -exportPath ~/boxscan-release/exported -exportOptionsPlist ~/boxscan-release/ExportOptions.plist
```

- **나와야 하는 것:** `** EXPORT SUCCEEDED **`와 `~/boxscan-release/exported/BoxScan.ipa`.
- **통과:** 8장을 `.ipa`를 푼 것으로 한 번 더 통과하고, 실제 아이폰에서 스캔 한 번과 추천 하나가 됩니다(3.1).
- **안 되면:** 같은 폴더의 `Packaging.log`를 봅니다. `ExportOptions.plist`에는 팀 번호가 들어 있으니 저장소에 넣지 않습니다.

### 7.3 번들 ID와 박스

번들 ID는 아이폰이 앱을 알아보는 이름입니다. 지금은 `app.boxscan.phone` 뒤에 팀 번호가 붙습니다. **팀이 바뀌면 아이폰은 다른 앱으로 봅니다.** 새 앱이 옛 앱 옆에 따로 깔리고, 박스와 스캔, 설정은 옛 앱에 남습니다.

팀은 유료로 등록할 때 바뀔 수 있습니다. Apple의 문서에는 개인으로 등록하면 무료 팀이 개인 팀으로 바뀐다고만 있고 번호가 그대로인지는 없습니다. 개발자 포럼에는 바뀌었다는 글이 있습니다(발췌). 바뀐다고 보고 먼저 백업합니다.

1. `확인할 스캔`을 모두 저장하거나 `컴퓨터로 보내기`로 보냅니다. 백업에 들어가지 않습니다.
2. 프로필마다 `설정 › 백업과 복원`에서 백업을 받아 `파일`과 컴퓨터 두 곳에 둡니다.
3. 맥스배틀 화면에서 직접 고친 등급을 적어 둡니다. 백업 파일에 들어가지 않습니다.
4. 새 앱을 넣습니다. **옛 앱은 지우지 않습니다.** 이름과 아이콘이 같으니 옛 앱을 다른 화면으로 옮겨 둡니다.
5. 새 앱에 프로필을 만들고 하나씩 복원합니다.
6. 프로필마다 `박스 n마리`가 옛 앱과 같은지 봅니다. 맥스배틀 등급과 설정을 다시 고릅니다.
7. 모두 맞으면 사용자가 옛 앱을 지웁니다.

- **통과:** 프로필마다 마릿수가 같고, 아무 포켓몬이나 셋을 골라 CP와 IV가 같습니다.
- **안 되면:** 옛 앱이 그대로 있으니 백업을 다시 받습니다. 하나라도 다르면 옛 앱을 지우지 않습니다.

**앱스토어용 번들 ID**는 App Store Connect에 앱을 만들기 전에 정합니다. 첫 빌드를 올린 뒤에는 바꿀 수 없습니다([Apple](https://developer.apple.com/documentation/xcode/preparing-your-app-for-distribution), 원문). **무료 팀으로는 그 ID로 한 번도 빌드하지 않습니다.** 무료 팀이 등록한 ID는 스스로 풀 수 없고, Apple 엔지니어의 답은 기다리거나 다른 ID를 쓰라는 것이었습니다([포럼](https://developer.apple.com/forums/thread/843925), 원문). 이름은 사용자가 정하고, 게임 이름은 넣지 않습니다. 명령에 `BOXSCAN_ID=정한이름`으로 줍니다(4.11).

앱스토어용 앱도 옛 앱과는 다른 앱이므로, 내 아이폰에서 옮겨 갈 때 위의 순서를 한 번 더 합니다.

### 7.4 버전 올리기

`project.pbxproj`의 `MARKETING_VERSION`(315, 344행)이 사용자에게 보이는 이름이고 지금 0.1.0입니다. `CURRENT_PROJECT_VERSION`(306, 336행)은 올릴 때마다 키우는 숫자이고 지금 1입니다. 두 곳(Debug, Release)을 같게 고칩니다. 앱과 다이내믹 아일랜드 쪽이 함께 바뀝니다.

## 8. 만든 앱 확인

### 8.1 서명 없이 만들어 보기

Apple 계정이 없어도 아이폰용 앱을 만들어 안을 볼 수 있습니다. 아이폰에 넣을 수는 없습니다. GitHub의 검사(1.6)도 같은 명령을 씁니다.

```sh
sh ios/python.sh --game data
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -quiet -destination generic/platform=iOS \
  -derivedDataPath ~/boxscan-check/phone CODE_SIGNING_ALLOWED=NO build
uv run --locked python ios/check_app.py ~/boxscan-check/phone/Build/Products/Release-iphoneos/BoxScan.app
```

- **나와야 하는 것(2026-12-30):**

  ```text
  BoxScan.app: 43.7 MB, 묶으면 약 12.5 MB, 파일 1338개
    처음 데이터: 게임 데이터만 (기준 자료 a44f0b27555d, 2026-12-29에 만듦)
    목록을 받은 날: 보스 2026-12-14, 이벤트 2026-12-14, 리서치 없음, 다이맥스·메가 2026-12-14, 포켓몬·폼 2026-12-14
    이름: 박스 스캔 0.1.0 (1), app.boxscan.phone
    용도: 아이폰, 컴파일된 파일 56개, 개인정보 파일이 모자란 곳 0개
    서명: 없음
    괜찮습니다.
  ```

- **통과:** 끝에 `괜찮습니다`가 나오고 0으로 끝납니다. 뒤에 `--store`를 붙이면 남에게 줄 앱의 기준으로 봅니다. 이 앱에서는 넷이 걸리는 것이 맞습니다: 시험용 번들 ID, 비어 있는 문의처, 서명, 실행 파일에 남은 만든 사람의 폴더. 마지막 것은 보관(archive)으로 만들면 없습니다.
- **안 되면:** 까닭이 `문제: …`로 나옵니다. 데이터의 문제면 1.4, 개인정보 파일이면 9장, 이름이면 7.3을 봅니다.

내보내기(7.2) 앞의 보관까지도 서명 없이 해 볼 수 있습니다.

```sh
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -configuration Release -quiet -destination generic/platform=iOS \
  -archivePath ~/boxscan-check/BoxScan.xcarchive CODE_SIGNING_ALLOWED=NO archive
uv run --locked python ios/check_app.py --store ~/boxscan-check/BoxScan.xcarchive
```

- **나와야 하는 것:** 문제 셋(시험용 번들 ID, 문의처, 서명). **2026-12-30:** 그렇게 나왔습니다. 보관한 앱은 41.5 MB, 묶으면 약 12.1 MB이고, 실행 파일은 `build`로 만든 것(3.7 MB)보다 작은 1.6 MB입니다. 만드는 데 18초 걸렸습니다.

**고친 것 하나.** 박스나 데이터만 바꿔 다시 만들면 Xcode가 앱을 새로 서명하지 않아 서명이 깨진 앱이 나왔습니다. 시뮬레이터는 그런 앱도 열지만 아이폰은 받지 않습니다. 다시 만들 때마다 서명하게 했고(`d819521`), 6.2가 만들 때마다 서명을 확인합니다.

### 8.2 만든 앱을 살피는 스크립트 (`ios/check_app.py`)

`.app`, `.xcarchive`, `.ipa`를 받습니다. 앱을 고치지 않고, 문제가 있으면 1로 끝납니다. 팀 번호는 화면에 적지 않습니다.

```sh
uv run --locked python ios/check_app.py 만든앱
uv run --locked python ios/check_app.py --store 남에게줄앱
```

| 보는 것 | 문제로 보는 때 |
| --- | --- |
| 누구의 데이터인가 | 처음 데이터가 없다. `--store`인데 지어낸 것이거나 누군가의 박스, 프로필, 포켓몬 이미지가 있다 |
| 목록이 얼마나 오래됐나 | 받은 날을 적기만 한다. 앱이 스스로 새로 받는다 |
| `Info.plist` | 화면을 읽는 까닭이 없다. 뒤에서 하는 일이 `audio`와 `screen-capture` 둘이 아니다. 다이내믹 아일랜드 쪽의 이름이나 버전이 앱과 다르다. `--store`인데 번들 ID가 시험용이다 |
| 서명 | 서명한 뒤에 바뀌었다. `--store`인데 서명이 없거나, 개발용이거나, 정해 둔 기기에만 깔린다 |
| 개인정보 파일 | 앱의 것이 없다. 까닭이 필요한 기능을 쓰는 파일 옆에 없거나 까닭이 빠졌다. OpenSSL이 든 모듈에 없다 |
| 시험 코드 | 자체 시험이 든 빌드다 |
| 만든 사람 | `--store`인데 앱의 실행 파일에 만든 사람의 폴더(`/Users/…`)가 적혀 있다 |
| 안에 든 것 | 소켓 서버(`uvicorn`)가 있다. Python의 모듈이 빠졌거나 남았다. arm64가 아니거나 다른 기기용이 섞였다 |
| 글 | 개인정보처리방침이 없다. `--store`인데 `[문의처]`가 남아 있다. 앱에 든 꾸러미가 사용권 글에 없다 |
| 크기 | 적기만 한다 |

- **시험:** `tests/test_iphone_app.py`가 지어낸 폴더로 봅니다. 서명은 Mac에서만 볼 수 있습니다. **2026-12-29:** `--game data`로 만든 앱은 통과했고, `--made-up`으로 만든 앱은 `--store`에서 까닭을 대고 1로 끝났습니다. 내 박스로 만든 앱(`--data data`)은 만들어 보지 않았습니다. 그 경우는 지어낸 폴더의 시험이 봅니다.

### 8.3 손으로 한 번 더 보기

내보낸 앱(7.2)은 스크립트가 처음 보는 것이므로 한 번은 손으로도 봅니다. `APP`에 볼 앱을 적습니다. `.ipa`는 `unzip -q BoxScan.ipa -d ~/boxscan-release/opened`로 풀면 `opened/Payload/BoxScan.app`에 있습니다. 서명은 내보낼 때 새로 하므로 마지막에는 `.ipa`를 봅니다.

```sh
APP=~/boxscan-release/BoxScan.xcarchive/Products/Applications/BoxScan.app
echo "① 데이터"; cat "$APP/seed/seed.json"; find "$APP" \( -name '*.sqlite3' -o -name profiles.json -o -name sprites \)
echo "② 서명"; codesign --verify --deep --strict --verbose=2 "$APP"
echo "③ 권한"; codesign -d --entitlements - "$APP"
echo "④ 프로필"; security cms -D -i "$APP/embedded.mobileprovision" | grep -A 1 -E 'ProvisionedDevices|get-task-allow|ExpirationDate|<key>Name</key>'
echo "⑤ 정보"; plutil -p "$APP/Info.plist" | grep -E 'CFBundleIdentifier|ShortVersion|CFBundleVersion|DisplayName|UsageDescription|Encryption|screen-capture|audio'
echo "⑥ 개인정보 파일"; find "$APP" -name PrivacyInfo.xcprivacy
echo "⑦ 프로세서"; lipo -archs "$APP/BoxScan"
echo "⑧ 시험 코드"; grep -a -c 'SELFTEST request' "$APP/BoxScan"
echo "⑨ 비밀이 될 것"; find "$APP" \( -name '.env*' -o -name '*.p8' -o -name '*.p12' -o -name '*.pem' -o -name '*.key' -o -name uvicorn \)
echo "⑩ 짝 없는 모듈"; find "$APP" -name '*.fwork' | while read -r f; do [ -e "$APP/$(cat "$f")" ] || echo "$f"; done
echo "⑪ 크기(MB)"; du -sm "$APP"
```

| | 남에게 줄 앱의 통과 | 서명 없이 만든 앱(2026-12-30) |
| --- | --- | --- |
| ① 데이터 | `"made_up": false`, `"box": 0`, `find`가 아무것도 내지 않는다 | 그렇다 |
| ② 서명 | `valid on disk`와 `satisfies its Designated Requirement` | `code object is not signed at all`. 서명하지 않아 이것이 맞다 |
| ③ 권한 | 앱 이름과 팀뿐이다. `get-task-allow`가 없거나 `false`다 | 서명이 없어 나오지 않는다 |
| ④ 프로필 | 앱스토어용이면 `ProvisionedDevices`가 없다 | 프로필이 없다 |
| ⑤ 정보 | 정한 번들 ID, 올린 버전, `박스 스캔`, 화면 문구, 백그라운드는 `audio`와 `screen-capture` 둘뿐 | 그렇다. 번들 ID는 시험용(`app.boxscan.phone`), 버전 0.1.0 (1), 다이내믹 아일랜드 쪽도 같은 버전 |
| ⑥ 개인정보 파일 | 앱의 바로 아래에 하나, `Python`, `_ssl`, `_hashlib`에 하나씩 | 네 곳 그대로 |
| ⑦ 프로세서 | `arm64` | `arm64`. 컴파일된 파일 56개 모두 |
| ⑧ 시험 코드 | `0`. 견줄 것: 6.2가 만든 앱에서는 1 이상이다 | 0. 6.2가 만든 앱은 1 |
| ⑨ 비밀이 될 것 | `cacert.pem` 하나. 인터넷 사이트를 확인하는 공개된 인증서 목록이다 | `cacert.pem` 하나 |
| ⑩ 짝 없는 모듈 | 아무것도 없다 | 없다. 모듈은 53개 |
| ⑪ 크기 | 45~50 MB. 크게 다르면 `du -sm "$APP"/*`로 무엇이 큰지 본다 | 45 MB (`Frameworks` 24, `python` 15, `BoxScan` 4, `seed` 2, `app` 2) |

내 아이폰에 ▶로 넣은 앱은 ①이 내 박스이고 ③이 `true`인 것이 맞습니다.

## 9. 개인정보 파일 (`PrivacyInfo.xcprivacy`)

정해진 몇 가지 기능(파일 시각, 켜진 뒤의 시간, 남은 저장 공간, 앱 설정)을 쓰는 앱은 까닭을 적은 파일이 있어야 합니다. 없으면 App Store Connect가 받지 않습니다([Apple](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api), 원문). **그 기능을 쓰는 실행 파일이나 라이브러리마다 자기 폴더에 하나씩** 있어야 합니다. Python의 모듈은 하나하나가 따로 프레임워크이므로 거기에도 해당합니다. 내 아이폰에만 넣을 때는 필요 없습니다.

2026-12-29에 필요한 곳에 모두 넣었습니다. 빠진 곳이 생기면 `ios/check_app.py`가 알려 줍니다(8.2). Apple이 그대로 받아 주는지는 `Validate App`(7.2)을 해야 압니다.

### 9.1 어디에 있나

| 어디 | 무엇을 적었나 | 어디서 왔나 |
| --- | --- | --- |
| 앱 | 앱 설정 `CA92.1`(자기 앱의 설정만 읽고 쓴다) | `ios/BoxScan/PrivacyInfo.xcprivacy` |
| `Python.framework` | 파일 시각 `C617.1`(앱 안의 파일), 저장 공간 `E174.1`(쓸 자리가 있는지), 켜진 뒤의 시간 `35F9.1`(앱 안에서 걸린 시간) | `ios/Python.xcprivacy`. `ios/python.sh`가 Python을 풀 때 넣는다 |
| `_ssl.framework`, `_hashlib.framework` | 파일 시각 `C617.1` | python.org의 Python 3.15.3에 처음부터 들어 있다. OpenSSL이 든 모듈이라 어차피 있어야 한다([Apple](https://developer.apple.com/support/third-party-SDK-requirements/), 원문) |

추적하지 않고, 모으는 개인정보도 없다고 적었습니다. Python의 버전을 올리면 python.org의 것이 그대로 있는지 다시 봅니다.

```sh
find ios/Python.xcframework -name '*.xcprivacy'
```

- **나와야 하는 것:** 기기 종류마다 `Python.framework/PrivacyInfo.xcprivacy`, `_ssl.xcprivacy`, `_hashlib.xcprivacy`.

### 9.2 형식 보기

```sh
plutil -lint ios/BoxScan/PrivacyInfo.xcprivacy ios/Python.xcprivacy
```

- **통과:** 둘 다 `OK`입니다. **2026-12-29:** 그랬습니다. 앱의 것은 만든 앱의 바로 아래에 같은 이름으로 들어갑니다.
- **안 되면:** 앱에 없으면 Xcode의 왼쪽 목록에서 파일을 눌러 `Target Membership`에 `BoxScan`이 있는지 봅니다.

### 9.3 어느 것이 그 기능을 쓰는지 찾기

Python이나 꾸러미를 바꾼 뒤에 봅니다. `ios/check_app.py`도 같은 방법으로 찾아 파일과 견줍니다.

```sh
APP=~/boxscan-check/mine/Build/Products/Release-iphonesimulator/BoxScan.app
for f in "$APP/BoxScan" "$APP"/Frameworks/*.framework/* "$APP"/PlugIns/*.appex/*; do
  [ -f "$f" ] && file "$f" | grep -q Mach-O || continue
  found=$(nm -u "$f" 2>/dev/null | awk '{print $NF}' | grep -xE '_(stat|fstat|lstat|fstatat|getattrlist|fgetattrlist|getattrlistat|getattrlistbulk|statfs|statvfs|fstatfs|fstatvfs|mach_absolute_time)(\$INODE64)?' | sort -u | tr '\n' ' ')
  [ -n "$found" ] && echo "$(basename "$f"): $found"
done
```

- **나와야 하는 것(2026-12-29):**

  ```text
  Python: _fstat _fstatat _fstatfs _lstat _mach_absolute_time _stat _statfs
  _hashlib: _fstat _stat
  _ssl: _fstat _lstat _stat
  ```

- **통과:** 이름이 나온 것마다 아래 표의 까닭을 적은 파일이 그 프레임워크 안에 있습니다. `BoxScan`은 나오지 않습니다. 앱의 Swift 코드가 쓰는 것은 앱 설정(`UserDefaults`)뿐입니다.
- **안 되면:** 모듈의 것은 `lib-dynload`의 모듈 옆에 `_이름.xcprivacy`로 두면 Python의 빌드 스크립트가 그 프레임워크로 옮깁니다. `ios/python.sh`가 Python을 풀 때 넣게 하고 `TRIMMED`의 숫자를 올립니다.

| 나온 이름 | 종류 | 까닭 |
| --- | --- | --- |
| `_stat`, `_fstat`, `_lstat`, `_fstatat`, `_getattrlist` 등 | `NSPrivacyAccessedAPICategoryFileTimestamp` | `C617.1`: 앱 안의 파일 |
| `_statfs`, `_statvfs`, `_fstatfs`, `_fstatvfs` | `NSPrivacyAccessedAPICategoryDiskSpace` | `E174.1`: 쓸 자리가 있는지 |
| `_mach_absolute_time` | `NSPrivacyAccessedAPICategorySystemBootTime` | `35F9.1`: 앱 안에서 걸린 시간 |

### 9.4 앱스토어의 개인정보 항목

기기 안에서만 다루는 데이터는 적지 않아도 됩니다. 목록을 받을 때 그 사이트가 보는 IP 주소도, 받은 쪽이 보관하지 않고 요청에 답하는 데만 쓰면 적지 않아도 된다고 합니다([Apple](https://developer.apple.com/app-store/app-privacy-details/), 원문). 남의 사이트가 보관하는지는 우리가 알 수 없으니 내기 전에 그 쪽을 한 번 더 읽습니다. 개인정보처리방침의 웹 주소는 있어야 합니다.

## 10. 속도와 발열

**아래 값은 모두 아이폰의 시간이 아닙니다.** 아이폰 칸은 11장에서 채웁니다.

- **안드로이드(가상):** 사용자의 Windows PC의 가상 휴대폰에서 2026-12-29에 실제 박스의 사본(936마리)으로 쟀습니다([android-app.md](android-app.md) 8.3). `*`는 지어낸 박스 900마리로 쟀습니다([phone-apps.md](phone-apps.md) 8.10).
- **아이폰 시뮬레이터:** 사용자의 Mac(Apple M5)의 iPhone 17 시뮬레이터(iOS 27.3)에서 2026-12-30에 쟀습니다. 박스는 지어낸 900마리(실제 종과 기술), 보스는 그날 목록의 레이드 10마리와 맥스배틀 1마리입니다. 인터넷은 막아 두고, 앱을 완전히 끈 뒤 세 번씩 재어 가운데 값을 적었습니다. 시뮬레이터는 Mac의 프로세서로 돌아 아이폰보다 빠를 수 있습니다.

| 항목 | 안드로이드(가상) | 아이폰 시뮬레이터 | 아이폰에서 재는 법 | 아이폰 |
| --- | --- | --- | --- | --- |
| 켜기, 새로 깐 뒤 처음 | 데이터 0.97 · Python 0.68 · 프로그램 0.85초 | Python 0.59 · 프로그램 0.35초. 켠 뒤 첫 화면은 0.8초, 내 박스는 2.8초에 나온다 | `추천 계산 시험`의 `켜는 데` | 잴 것 |
| 켜기, 그다음부터 | 첫 화면까지 0.8~1.2초 | Python 0.18 · 프로그램 0.09초. 켠 뒤 첫 화면은 0.8초, 스캔 목록은 1.4초, 내 박스는 2.1초에 나온다 | 앱을 완전히 껐다가 두 번 | 잴 것 |
| 5성 보스 하나 | 1.7~1.8초(고치기 전 15.5~15.8초) | 0.43초(그란돈) | `시간 재기`, 세 번([iphone-app.md](iphone-app.md) 8.2) | 잴 것 |
| 박스 | 목록 0.10~0.15초 | 목록 0.03초. 화면이 다 나올 때까지 처음 0.71초, 그다음부터 0.06초 | 눈으로 본다. 1초가 넘는 것 같으면 화면 기록으로 찍어 센다 | 잴 것 |
| 계산하는 동안 박스 | 목록 0.25~0.43초 | 목록 0.04초. 화면은 처음 0.42초, 그다음부터 0.06초 | 배틀이 계산하는 동안 `박스`를 연다 | 잴 것 |
| 그날의 레이드 보스 모두 | 15마리에 43초 | 10마리에 6.3초. 첫 카드는 1.35초 | `배틀`을 열고 마지막 카드까지 | 잴 것 |
| 가장 센 한 마리를 뺀 뒤 다시 | 15초 | 0.77초 | 박스에서 제거하고 `배틀`. 끝나면 되돌린다 | 잴 것 |
| 저장된 추천만 꺼낼 때 | 15마리에 1.8초 | 10마리에 0.87초 | 다 계산한 뒤 앱을 껐다가 켜고 `배틀` | 잴 것 |
| 미리 계산이 다 끝날 때까지 | 17마리에 62초\*(기다리는 20초는 빼고) | 11마리에 5초쯤. 켜고 20초를 기다린 뒤 시작해 25초에 끝난다 | 앱을 켠 채 1분, 2분, 3분 두었다가 `배틀`을 열어, 모든 카드가 바로 나오는 때를 찾는다 | 잴 것 |
| 미리 계산하는 동안 박스 목록 / 그때 연 보스 | 0.12초 / 2.1~2.6초\*(미리 계산하지 않을 때와 0.1초 안에서 같다) | 0.01초 / 0.35~0.64초(미리 계산하지 않을 때는 0.31~0.62초) | 위와 함께 | 잴 것 |
| 육성 목록 전체 / 첫 항목(6.6) | 32종에 82초 / 50초 | 재지 않음 | `육성 목록 뽑기`를 누르고 첫 항목과 `다 뽑았습니다`까지. 끝난 뒤 뜨거운지도 본다 | 잴 것 |
| 모든 날씨 비교 / 취소한 뒤 다음 답 | 10초 / 0.1초 | 2.6초 / 0.02초 | `보스 직접 계산`. 취소는 탭 막대 위의 단추 | 잴 것 |
| 18초짜리 녹화 읽기 | 9초 | 2.6~2.8초(그린 화면. GitHub의 Mac에서는 13초) | 비슷한 길이의 화면 기록. 시험 기록에 시간이 나온다 | 잴 것 |
| 메모리: 모든 탭 / 추천 뒤 | 207~210 / 196~314 MB | 181 MB(지어낸 300마리. 6.2가 보스 45마리를 한 번 더 계산하게 고친 뒤로는 259 MB) / 87~118 MB | `추천 계산 시험`의 `기록 복사` 마지막 줄 | 잴 것 |
| 10분 스캔의 발열과 배터리 | 가상 휴대폰이라 뜻이 없다 | 되지 않는다 | 시험 기록의 발열, 직접 적은 배터리 % | 잴 것 |

아이폰은 ▶로 넣은 앱에서, 충전기를 빼고, 앱을 새로 켠 뒤에 잽니다. 미리 계산해 둔 보스는 바로 나옵니다. `그날의 레이드 보스 모두`와 `한 마리를 뺀 뒤`는 앱을 새로 넣었거나 박스를 바꾼 뒤 20초 안에 `배틀`을 열어 잽니다. 싸워 본 결과는 앱이 꺼지면 잊습니다. 앱을 껐다 켠 뒤에 한 마리를 빼면 처음만큼 걸립니다(시뮬레이터에서 5.5초).

- **통과(제안):** 보스 하나가 3초 안, 계산하는 동안에도 다른 화면이 1초 안. 마지막 판단은 사용자가 답답하지 않은지입니다. 시뮬레이터에서는 통과했습니다.
- **안 되면:** 숫자를 사용자에게 보이고 정합니다. 순서는 (1) 미리 계산이 되는지(4.1, 5.5), (2) 도는 표시(3.5), (3) 가장 무거운 계산만 빠른 언어로 옮기기([iphone-app.md](iphone-app.md) 8장)입니다.

잰 값은 여기와 [iphone-app.md](iphone-app.md) 9.6에 기종, iOS 버전, 날짜와 함께 적습니다.

## 11. 실제 아이폰 시험

스캔하는 방법은 [iphone-app.md](iphone-app.md) 3장에 있습니다. 여기는 순서와 통과 기준입니다. 아이폰을 만지는 일은 사용자가 하고, Claude는 `기록 복사`로 받은 글과 보낸 파일을 봅니다. **시작하기 전에 박스를 컴퓨터에 백업해 둡니다.** 기종, iOS 버전, 배터리 %, 남은 저장 공간을 적어 둡니다. 모두 *아이폰에서 확인 전*입니다.

| 차례와 할 일 | 나와야 하는 것 | 통과 | 안 되면 |
| --- | --- | --- | --- |
| 1. 앱을 넣고 연다(7.1) | 첫 화면, 설정의 `박스 n마리` | 마릿수가 컴퓨터와 같다 | 13.3 |
| 2. Wi-Fi에서 `배틀`을 열고 `갱신`을 누른다 | `보스 목록 방금 확인` | 받지 못했다는 글이 없다 | 화면의 까닭을 5.2의 표에서 찾는다 |
| 3. `추천 계산 시험 › 시간 재기` | 시간 셋과 파티 6마리 | 10장의 기준 | 10장 |
| 4. `스캔` 탭에서 `스캔 시작`을 누르고 5마리를 스캔한다 | 게임 위 작은 창, 다이내믹 아일랜드, 소리. 중지하면 확인 화면 | 5마리가 모두 나온다 | `시험 기록`의 네 질문을 복사한다. 하나도 못 읽었으면 `전체 화면 공유`를 골랐는지 본다 |
| 5. 값을 게임과 견주고 저장한다 | 종, CP, HP, 기술, IV, 레벨 | 5마리의 값이 모두 맞다. 박스가 저장한 만큼 는다. 아래로 내려 보던 박스나 배틀로 돌아가면 보던 자리다(3.5의 끝) | 틀린 칸과 근거 사진을 적는다. 같은 스캔을 컴퓨터로 보내 견준다 |
| 6. 작은 창을 `가는 띠`, `안 띄움`으로 바꿔 한 번씩 더 | 창의 모양이 바뀐다 | CP와 이름을 가리지 않는 모양을 하나 찾았다 | `시험 기록`의 가렸는지 묻는 줄 |
| 7. 박스와 배틀을 열어 두고, 스캔하지 않고 게임을 15분 한 뒤 돌아온다 | 화면이 그대로거나 다시 읽힌다 | 빈 화면이 없고 저장한 것이 모두 있다 | 앱이 처음부터 켜졌으면 아이폰의 `설정 › 개인정보 보호 및 보안 › 분석 및 향상 › 분석 데이터`에서 그 시각의 `BoxScan`과 `JetsamEvent` 파일을 찾는다(메뉴 이름은 확인 전) |
| 8. 스캔하면서 게임을 10분 한다 | 10분에 스스로 끝나고, 남은 화면을 읽은 뒤 저장한다 | 도중에 끊기지 않고, 발열이 `심각`까지 가지 않고, 저장한 수가 넘긴 수와 같다 | 끊겼으면 앱을 다시 연다. 마저 읽어 `확인할 스캔`에 나와야 한다. 배터리 %와 시험 기록을 적는다 |
| 9. 아이폰의 화면 기록으로 1분 찍고 `녹화한 영상에서 읽기` | 읽는 동안의 진행, 확인 화면 | 4와 같은 포켓몬이면 값도 같다 | 까닭을 적는다 |
| 10. 백업을 받아 `파일`과 컴퓨터에 두고, 하나를 고친 뒤 그 백업으로 복원한다 | 검사 통과, 복원 | 고치기 전으로 돌아오고 마릿수가 같다 | 옛 박스가 `backups`에 저절로 남아 있다 |
| 11. 마지막으로 받은 지 5분이 지난 뒤, Wi-Fi를 끄고 모바일 데이터만 켠 채 `갱신`을 누른다 | `보스 목록 방금 확인` | `방금`이다. `5분 전`이면 새로 묻지 않은 것이라 조금 더 기다려 다시 한다 | 받지 못했다고 나오면 4.15로 간다 |
| 12. 다시 5분이 지난 뒤 비행기 모드를 켜고, 앱을 껐다 켜서 `갱신`을 누른다 | 전에 받은 목록과 `받는 곳에 연결하지 못했습니다`, 다시 확인할 시각 | 박스, 추천, 스캔 확인이 모두 된다. 비행기 모드를 끄고 돌아오면 바로 다시 받는다 | 화면을 찍어 둔다 |
| 13. 옛 목록이 든 앱을 위에 다시 넣는다(5.3의 준비와 ▶) | 박스와 목록이 그대로 | 마릿수가 같고 보스 목록이 옛것으로 돌아가지 않는다 | 5.3 |
| 14. 60 MB에 가까운 백업을 골라 본다(있을 때만) | 검사 통과나 너무 크다는 글 | 앱이 꺼지지 않는다 | 3.2 |
| 15. 다음 날 앱을 열어 `배틀`을 본다. `설정 › 셀룰러`에서 이 앱이 쓴 양도 본다 | 누르지 않아도 1분 안에 `방금 확인`이 된다. 하루에 1 MB보다 적다 | 저절로 받고, 쓴 양이 크게 넘지 않는다 | 어느 목록을 되풀이해 받는지 5.2처럼 본다 |
| 16. `파일` 앱에서 `나의 iPhone › 박스 스캔`을 연다. 시뮬레이터(iOS 27.3)에서는 열리지 않았다 | `.boxscan` 파일과 `backups` | 폴더가 열리고, 파일을 길게 눌러 공유할 수 있다 | 앱의 `컴퓨터로 보내기`와 백업의 공유 단추로 보낸다 |
| 17. `컴퓨터로 보내기`를 누르고 AirDrop으로 Mac에 보낸다 | Mac의 받은 파일에 `.boxscan` | 컴퓨터의 박스 스캔에서 열린다 | 케이블로 연결해 Finder에서 가져온다 |
| 18. `배틀 › 다른 보스 계산`에서 보스 이름을 적고 자판의 확인 글쇠를 누른다. 글자 크기를 키우고 한 번 더 | 추천 | 계산이 시작된다. 큰 글자에서도 줄 끝이 화면 안에 있다 | 3.3, 4.9 |

아이폰의 백업에서 되살리는 것(4.6)은 다른 아이폰이나 초기화가 있어야 하므로 사용자가 원할 때만 합니다. 그때는 백업 파일(10번)을 먼저 받아 둡니다.

끝나면 [iphone-app.md](iphone-app.md) 7장, 8.5, 9.6의 "확인하지 못했습니다"에서 확인한 것을 표로 옮깁니다.

## 12. 남에게 나눠 주기 전에 풀 것

### 12.1 지금 갈 수 있는 곳

| 어디 | 지금 | 까닭 |
| --- | --- | --- |
| 내 아이폰 (내 박스) | **갈 수 있다** | 개인 시험이다. 게임 약관의 위험은 남는다(12.3) |
| 가족이나 친구의 아이폰에 직접 넣기 | 안 된다 | 게임 데이터를 남에게 주는 것도 재배포다. 앱은 만들 수 있다(4.10) |
| TestFlight, 앱스토어 | 안 된다 | 위의 것에 더해 9장, 유료 계정, 12.2~12.5 |

내 박스로 만든 앱은 끝까지 내 아이폰에만 넣습니다.

### 12.2 이름과 상표

앱 이름 `박스 스캔`과 아이콘에는 게임의 것이 없습니다. 심사 지침은 허락 없이 남의 이름과 아이콘을 앱의 이름과 아이콘에 쓰지 말라고 하고(4.1(c)), 키워드에 남의 상표를 넣지 말라고 합니다(2.3.7). 그래서 키워드에는 게임 이름을 넣지 않고, 설명 글에는 무엇을 읽는 앱인지 밝히느라 한 번만 적습니다. 그것도 걸릴 수 있습니다. 게임 그림과 게임 화면은 스토어 사진에 넣지 않습니다. 포켓몬 이미지는 남에게 줄 앱에 들어가지 않습니다(4.10).

### 12.3 게임 데이터와 목록의 조건, 게임 약관

조건은 두 앱이 같습니다. 출처마다의 사용권과 바꿀 수 있는 출처는 [android-release.md의 표](android-release.md#게임-데이터의-조건-1번)에, 약관은 [그 아래](android-release.md#게임-약관-3번)에 있습니다. 요약하면 이렇습니다.

- 지금 쓰는 게임 마스터, 보스 목록, 이벤트 달력에는 다시 나눠 줘도 된다는 허락이 없습니다. 분명한 허락이 있는 곳은 ScrapedDuck(출처 표시, 무료, 무광고)과 PvPoke(MIT)뿐입니다.
- 앱스토어는 한 가지를 더 요구합니다. 남의 서비스 내용을 쓰려면 그 서비스의 약관이 허락해야 하고, 심사하는 쪽이 요청하면 허락을 보여 줘야 합니다(5.2.2). **허락 없이 내면 증명할 것이 없습니다.**
- 게임 약관은 서비스와 콘텐츠를 긁어 가는 일을 금지합니다. 화면을 읽는 앱에 걸릴 수 있는 문구이고, 어떤 방법을 골라도 이 위험은 남습니다.

### 12.4 암호화 신고

`Info.plist`의 `ITSAppUsesNonExemptEncryption`은 지금 `false`입니다. 인터넷에 접속하지 않던 때에 적은 것입니다. `false`는 앱과 앱에 든 라이브러리가 암호화를 쓰지 않거나 면제되는 것만 쓸 때의 답입니다([Apple](https://developer.apple.com/documentation/bundleresources/information-property-list/itsappusesnonexemptencryption), 원문). 이제 Python에 든 OpenSSL로 HTTPS에 접속하므로 다시 봐야 합니다.

- iOS의 암호화만 쓰면 서류가 필요 없다고 합니다. 5.1의 (나)로 바꾸고 `_ssl`과 `_hashlib`을 빼면 여기에 해당할 것으로 봅니다.
- 표준 알고리즘이라도 iOS의 것이 아니면, 프랑스에 낼 때 신고서가 필요하다고 합니다(발췌). 한국에만 내면 해당하지 않을 것으로 보지만 확인하지 못했습니다.
- 내 아이폰에만 넣을 때는 묻지 않습니다.

### 12.5 심사에서 걸릴 만한 곳

[심사 지침](https://developer.apple.com/app-store/review/guidelines/)은 2026-10-16에 고쳐진 것을 읽었습니다(원문). 화면을 읽는 앱이나 게임을 돕는 앱을 따로 말한 곳은 없었습니다.

| 지침 | 이 앱의 무엇 | 할 일 |
| --- | --- | --- |
| [화면 속 화면](https://developer.apple.com/documentation/avkit/adopting-picture-in-picture-in-a-custom-player)은 사용자가 누를 때만 열어야 하고, 지키지 않으면 거절한다 | 게임으로 가면 작은 창이 저절로 열린다(`StatusWindow.swift:49`). 내용도 영상이 아니라 읽은 결과다 | 가장 걸리기 쉬워 보인다. 저절로 여는 것을 끄고 누르게 할지, 다이내믹 아일랜드와 소리만 쓸지 사용자가 정한다 |
| 2.5.4 백그라운드는 정한 목적에만 | `audio`와 `screen-capture`를 쓴다. 스캔하는 동안 소리 연결을 켜 둔다(`Sounds.swift:32`~`42`) | `audio` 없이도 게임 뒤에서 소리가 나는지 실제 아이폰에서 본다. 필요하면 심사 글에 까닭을 적는다 |
| 2.5.14 화면 기록은 동의와 분명한 표시 | iOS의 창에서 사용자가 고르고, 읽는 동안 iOS의 표시가 떠 있다 | 무엇이 사진으로 남는지 시작하기 전에 보이는지 본다 |
| 5.2.2 남의 서비스 | 게임 데이터와 목록 | 12.3 |
| 4.2 웹 화면을 다시 싼 앱 | 박스와 배틀은 웹 화면이다. 인터넷의 사이트가 아니라 앱에 든 것이고, 스캔과 찾기는 앱의 화면이다 | 심사 글에 적는다 |
| 4.2.3 다른 앱이 없어도 돼야 한다 | 게임이 없어도 직접 추가, 추천, 백업, 녹화 읽기가 된다 | 보기 영상을 준다 |
| 2.5.2 코드를 내려받지 않는다 | Python은 앱에 든 코드만 돌리고, 인터넷에서는 목록만 받는다 | 그대로 둔다 |
| 5.1.1 개인정보처리방침 | 앱 안과 웹 양쪽에 있어야 한다 | 앱 안에는 있다(4.8). 문의처를 적고, 같은 글을 웹에 올린다 |

심사하는 사람은 게임을 하지 않으므로 써 보는 방법을 영어로 적습니다(초안).

> Box Scan has no accounts. It uses the internet only to download public lists of current raid bosses and events; nothing is uploaded. It reads the screen only after the user taps "스캔 시작" (Start scan) and agrees in the system's own window, and iOS shows its indicator the whole time. Reading ends with "중지하고 저장" (Stop and save) or after ten minutes. To try it without the game: (1) Save the sample video from the link below to Photos. (2) In Box Scan tap "녹화한 영상에서 읽기" (Read from a recording) and choose the video. (3) The Pokémon that were read open in the app, each with a button that saves it. Everything that is read stays on the iPhone. Box Scan is an unofficial tool made by an individual. It is not affiliated with or endorsed by the owners of the game.

보기 영상은 실제 게임이 아니라 지어낸 화면으로 만듭니다. 6.2가 만드는 `made-up.mov`를 쓸 수 있습니다. 18초짜리에 두 마리가 나오고, 시뮬레이터에서는 이 순서대로 됐습니다(2026-12-30).

### 12.6 사용자가 정할 것

| | 정할 것 | 추천 | 까닭 |
| --- | --- | --- | --- |
| 1 | 어디까지 나눠 줄지 | 내 아이폰까지. 2~4번이 풀린 뒤에 TestFlight, 그다음 공개 | 12.1 |
| 2 | 공개판의 게임 데이터 | 사용권이 분명한 출처로 새로 만든다 | [android-release.md](android-release.md) 2장 1번과 같은 결정이다. 한 번 정하면 두 앱에 쓴다 |
| 3 | 공개판도 지금의 사이트에서 목록을 스스로 받게 할지, 끄는 단추를 둘지 | 그 사이트들에 먼저 묻는다 | [android-release.md](android-release.md) 2장 2번과 같다 |
| 4 | 목록을 받는 길 | 내 아이폰은 지금대로, 앱스토어는 Swift로(5.1의 나) | OpenSSL에 따라오는 신고와 개인정보 파일을 줄인다 |
| 5 | 게임 위 작은 창과 `audio` | 공개판은 누를 때만 열리게 | 12.5 |
| 6 | 앱스토어용 번들 ID | 게임 이름이 없는 것 | 올린 뒤에는 바꿀 수 없다(7.3) |
| 7 | 공개할 문의처 | 공개해도 되는 이메일 | 개인정보처리방침에 있어야 한다 |
| 8 | Apple 개발자 등록(유료) | 11장이 끝나고 1~3번을 정한 뒤 | 그 전에는 무료 계정으로 된다. 등록하면 팀이 바뀔 수 있다(7.3) |
| 9 | 내는 나라 | 한국만 | 앱이 한국어이고 게임 화면도 한국어만 읽는다. 12.4도 간단해진다 |

## 13. 확인표, 첫 지시문, 막힐 때

### 13.1 전체 확인표

표시한 것은 2026-12-29~30에 Mac과 시뮬레이터에서 했습니다.

**준비**

- [x] 남아 있던 변경을 사용자와 정했다 (1.1)
- [x] 이 작업이 든 판을 받았다 (1.2)
- [x] 도구 버전이 맞다 (1.3)
- [x] `sh ios/python.sh`를 다시 했고 패키지에 certifi가 있다 (1.4)
- [ ] GitHub의 아이폰 검사가 이 커밋에서 초록이다 (1.6). `7dcc93b`에서는 초록이었다. 그 뒤로는 한 번만 Mac을 받았고 자체 시험이 실패했다. 고친 시험은 GitHub에서 아직 돌지 않았다

**시뮬레이터**

- [x] `swift test`에 실패와 건너뜀이 없다 (6.1)
- [x] 고치지 않은 앱이 자체 시험을 통과한다 (6.2)
- [x] 앱이 화면에 있는지 Python에 알린다 (4.1)
- [x] 인터넷에 대한 문구를 고쳤다 (4.2)
- [x] 목록을 받고, 열린 화면이 스스로 바뀐다 (5.2)
- [x] 새로 받은 목록이 옛 앱의 것으로 덮이지 않는다 (5.3)
- [x] 정해 둔 네 곳에만 접속한다 (5.4)
- [x] 추천을 미리 계산하고(5.5), 스캔하면 멈춘다(4.1의 시험)
- [x] 화면마다 사진을 봤다. 어두운 화면, 큰 글씨, 작은 화면 (6.3, 6.4)
- [ ] 육성 목록을 뽑고, 취소하고, 이어서 뽑았다 (6.6)
- [x] 업데이트로 깔아도 박스가 남는다 (6.5)

**내 아이폰**

- [ ] 무료 계정으로 넣었다 (7.1)
- [ ] 5마리의 값이 게임과 같다 (11장 4~5)
- [ ] 추천 시간을 쟀다 (11장 3, 10장)
- [ ] 육성 목록이 걸린 시간을 쟀고, 뽑는 동안 화면이 꺼지지 않는다 (6.6, 10장)
- [ ] 게임을 하고 돌아와도 빈 화면이 없다 (11장 7)
- [ ] 10분 스캔이 끊기지 않는다 (11장 8)
- [ ] 백업하고 복원했다 (11장 10)
- [ ] 모바일 데이터와 비행기 모드에서 봤다 (11장 11~12)

**결함과 빠진 것**

- [x] 진행 표시와 취소 (4.3)
- [x] 저장 공간이 꽉 찼을 때 (4.4)
- [x] 끝까지 읽지 못한 영상 (4.5)
- [x] 아이폰의 백업에 들어가는 것 (4.6)
- [x] 백업의 스캔 사진 칸 (4.7)
- [x] 큰 파일의 메모리와 자판 (3.2, 3.3)

**남에게 줄 앱**

- [x] 개인정보처리방침, 사용권과 출처, 비공식 안내 (4.8)
- [ ] 개인정보처리방침의 문의처를 적었다 (12.6의 7번)
- [x] 웹 화면의 글씨 크기 (4.9)
- [x] 박스 없이 게임 데이터만 든 앱 (4.10)
- [x] 번들 ID를 한 곳에서 정한다 (4.11)
- [x] 개인정보 파일 (9장)
- [x] 검사하는 스크립트 (4.13)
- [ ] 사용자가 아홉 가지를 정했다 (12.6)
- [ ] 서명된 앱이 8장을 통과한다 (7.2)
- [ ] **내보낸 앱으로** 스캔 한 번, 추천 하나를 했다 (3.1)
- [x] 이 문서와 iphone-app.md에 해 본 날짜와 값을 적었다. 아이폰에서 해 본 뒤에 한 번 더 적는다

### 13.2 다음 Claude 세션에 처음 붙여 넣을 글

```text
docs/iphone-release.md를 처음부터 끝까지 읽고, "순서" 표에서 아직 끝나지 않은 것을 이어서 해 줘. 다음은 5번, 내 아이폰에 넣고 시험하는 일이야.

- 먼저 CLAUDE.md, AGENTS.md, harness/README.md, docs/iphone-app.md도 읽어.
- 시작하기 전에 1.1~1.4를 다시 하고 6.1과 6.2를 한 번 돌려. 단계마다 적힌 "통과"를 확인한 뒤에 다음으로 가. 안 되면 "안 되면"을 따르고, 그래도 안 되면 나온 글을 그대로 보여 주고 멈춰.
- 이 Mac에 커밋하지 않은 변경이 있으면 버리지 말고 나에게 먼저 보여 줘.
- "확인 전"인 단계를 해 봤으면 그 표시를 지우고 날짜와 나온 값을 문서에 적어. 해 보지 않은 것을 확인했다고 적지 마.
- 내 박스가 든 앱은 내 아이폰과 이 Mac의 시뮬레이터에만 넣어. 저장소, GitHub, 다른 사람에게 보내지 마.
- 팀 번호, 비밀번호, 계정은 저장소에 적지 마.
- push, main에 합치기, Apple 계정에 무엇을 만들거나 제출하는 일, 돈이 드는 일은 나에게 먼저 물어봐.
- 아이폰을 만져야 하는 단계에서는 무엇을 누르면 되는지 짧게 알려 주고 기다려.
- 12장의 "사용자가 정할 것"에 오면 멈추고 물어봐.
- 보고는 한국어로, 쉽고 짧게.
```

### 13.3 막힐 때

| 보이는 것 | 까닭과 할 일 |
| --- | --- |
| `There is no XCFramework found at …/ios/Python.xcframework` | `sh ios/python.sh`를 하지 않았다(1.4) |
| `준비해 둔 Python이나 패키지가 지금 코드와 다릅니다` | `uv.lock`이나 Python이 바뀌었다. 전과 같은 명령을 다시 한다 |
| `한 번에 한 아키텍처만 빌드합니다` | Xcode 위쪽에서 아이폰이나 시뮬레이터 하나를 고른다 |
| `xcodebuild`가 Xcode가 필요하다고 한다 | 묶음의 첫 줄에 1.3의 `export DEVELOPER_DIR=…`를 넣는다 |
| 빌드가 끝났는데 `error: the following command failed with exit code 0 but produced no further output`이 보인다 | 앱은 만들어졌고 명령도 0으로 끝난다. 그냥 둔다(Xcode 27.3에서 나온다) |
| 서명 오류, 프로필을 만들 수 없음 | `Signing & Capabilities`에서 BoxScan과 BoxScanLive **두 곳 모두** 팀을 골랐는지 본다. App ID를 7일에 10개까지 만들 수 있다. 문장을 적어 둔다 |
| 아이폰이 `신뢰하지 않는 개발자`라고 한다, 개발자 모드가 없다 | [iphone-app.md](iphone-app.md) 2장 4번과 6번 |
| 앱이 며칠 뒤 열리지 않는다 | 무료 계정의 7일이 지났다. ▶를 다시 누른다. **앱을 지우지 않는다**(박스가 함께 지워진다) |
| 아이폰에 박스 스캔이 두 개다 | 팀이나 번들 ID가 바뀌었다(7.3). 어느 쪽에 박스가 있는지 보기 전에 지우지 않는다 |
| 첫 화면에 `박스를 열지 못했습니다` | 까닭이 함께 나온다. `내용 복사`로 받는다 |
| 목록을 받지 못했다는 글 | 5.2의 표 |
| 화면만 봐서는 까닭을 모르겠다 | 앱이 남긴 말을 본다. 시뮬레이터: `xcrun simctl spawn booted log show --last 5m --style compact --predicate 'process == "BoxScan"'`. 아이폰: Xcode에서 ▶로 켜고 아래쪽 창을 본다 |
| 스캔이 바로 끝난다 | 화면을 잠갔거나 iOS의 창에서 멈췄다. 시험 기록의 끝난 까닭을 본다 |
| 확인할 스캔이 `읽는 중`에서 끝나지 않는다 | 앱을 완전히 껐다가 다시 연다. 이어서 읽는다. 저장 공간을 본다 |
| 박스가 줄었거나 비었다 | **아무것도 저장하지 말고 멈춘다.** 앱의 `백업과 복원`에 저절로 남은 백업이 있는지 본다 |

## 14. 출처와 확인하지 못한 것

### 14.1 공식 문서 (2026-12-29에 확인)

*원문*은 페이지를 직접 읽은 것이고, *발췌*는 도구가 뽑아 준 문장으로 확인한 것입니다. 올리기 전에 다시 봅니다.

| 무엇 | 출처 |
| --- | --- |
| 무료 계정의 한도 | [원문](https://developer.apple.com/help/account/basics/about-your-developer-account) |
| 유료로 등록할 때 팀이 바뀌는 방식 | [원문](https://help.apple.com/xcode/mac/current/en.lproj/dev17411c009.html). 번호 이야기는 없다 |
| 무료 팀이 등록한 App ID | [원문: Apple 엔지니어의 포럼 답](https://developer.apple.com/forums/thread/843925) |
| 묶고 내보내기 | 원문: [준비](https://developer.apple.com/documentation/xcode/preparing-your-app-for-distribution), [나눠 주기](https://developer.apple.com/documentation/xcode/distributing-your-app-for-beta-testing-and-releases), [내보내면 생기는 파일](https://help.apple.com/xcode/mac/current/en.lproj/deva1f2ab5a2.html) |
| 프로필 읽기 | [원문](https://developer.apple.com/documentation/technotes/tn3125-inside-code-signing-provisioning-profiles) |
| iOS에서의 Python, 심사에 걸리는 코드 빼기, 모듈 옆의 개인정보 파일 | [원문](https://docs.python.org/3.15/using/ios.html), [빌드 스크립트](https://raw.githubusercontent.com/python/cpython/3.15/Platforms/Apple/testbed/Python.xcframework/build/utils.sh) |
| 까닭을 적어야 하는 기능 | 원문: [설명](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api), [종류와 까닭](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitype)(끝부분은 읽지 못함), [파일](https://developer.apple.com/documentation/bundleresources/privacy-manifest-files) |
| 개인정보 파일이 필요한 라이브러리 | [원문](https://developer.apple.com/support/third-party-SDK-requirements/) |
| 심사 지침 | [원문](https://developer.apple.com/app-store/review/guidelines/), 2026-10-16판 |
| 화면 속 화면 | [원문](https://developer.apple.com/documentation/avkit/adopting-picture-in-picture-in-a-custom-player) |
| 개인정보 항목 | [원문](https://developer.apple.com/app-store/app-privacy-details/) |
| 2027년 4월부터 iOS 27 SDK로 만들어야 올릴 수 있다. 이 앱은 이미 iOS 27 이상이다 | [원문](https://developer.apple.com/app-store/submitting/) |
| 암호화 신고 | [원문](https://developer.apple.com/documentation/security/complying-with-encryption-export-regulations), [필요한 서류](https://developer.apple.com/help/app-store-connect/reference/app-information/export-compliance-documentation-for-encryption)(발췌) |
| 소켓과 모바일 데이터, VPN | [원문](https://developer.apple.com/library/archive/documentation/NetworkingInternetWeb/Conceptual/NetworkingOverview/CommonPitfalls/CommonPitfalls.html). 더는 고치지 않는 옛 문서다 |
| 아이폰의 백업에 넣을 것 | [원문](https://developer.apple.com/documentation/foundation/optimizing-your-app-s-data-for-icloud-backup) |
| 웹 화면의 크기 | 원문: [`pageZoom`](https://developer.apple.com/documentation/webkit/wkwebview/pagezoom), [`-webkit-text-size-adjust`](https://developer.apple.com/library/archive/documentation/AppleApplications/Reference/SafariWebContent/AdjustingtheTextSize/AdjustingtheTextSize.html)(2016년의 옛 문서) |
| certifi의 사용권 | 원문: [certifi](https://pypi.org/project/certifi/)(MPL 2.0), [MPL 2.0](https://www.mozilla.org/en-US/MPL/2.0/) 3.1, 3.2 |

### 14.2 확인하지 못한 것

- **실제 아이폰의 모든 것.** 이 문서의 결과는 모두 이 Mac의 시뮬레이터(iOS 27.3)에서 나왔습니다. 화면 바로 읽기, 다이내믹 아일랜드, 작은 창, 발열, 배터리, 빠르기는 시뮬레이터로 알 수 없습니다
- 앱 안의 Python이 실제 아이폰에서도 certifi로 HTTPS에 접속되는지(시뮬레이터에서는 된다, 5.2), 모바일 데이터만으로 되는지
- 아이폰의 백업(iCloud, 컴퓨터)에서 되살린 앱, AirDrop, `파일` 앱에서 이 앱의 폴더 열기, 화면 읽어 주기(VoiceOver)
- 화면 공유를 거절했을 때와, 앱이 꺼져 끊긴 스캔을 마저 읽는 것. 시뮬레이터에서는 화면을 받을 수 없습니다
- 비행기 모드 자체. 인터넷이 없는 것은 시뮬레이터의 앱만 막아서 봤습니다(5.4)
- 어두운 화면에서 앱을 켤 때의 첫 바탕색과 어두운 아이콘
- 웹 화면이 화면을 켜 두게 하는 `navigator.wakeLock`이 앱 안의 WKWebView에서 되는지(6.6)
- 내 박스로 만든 앱(`--data data`)과, Xcode에서 팀을 고른 채로 돌린 6.2
- 무료 계정이 `screen-capture` 백그라운드를 허락하는지, 유료로 등록하면 팀 번호가 바뀌는지
- `ExportOptions.plist`에 적는 방법의 이름. `xcodebuild -help`에 나오거나, Xcode에서 한 번 내보내면 생깁니다
- OpenSSL이 든 채로 `ITSAppUsesNonExemptEncryption`이 `false`여도 되는지. App Store Connect의 물음은 들어가야 보입니다
- 심사하는 쪽이 저절로 열리는 작은 창, `audio`, 다른 앱의 화면을 읽는 앱을 어떻게 보는지
- 아이폰 `분석 데이터`의 메뉴 이름. 공식 도움말을 읽지 못했습니다
