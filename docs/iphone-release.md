# 아이폰 앱 출시 준비

- 문서 ID: `pokemon-go-box-scan-iphone-release`
- 작성일: 2026-12-29 (Asia/Seoul)
- 상태: **Mac에서 할 일을 적은 순서다. 여기 적은 일은 아직 하나도 하지 않았다.** 아이폰 앱은 2026-12-28의 것(커밋 `a291c53`)까지 시뮬레이터에서 됐고, 실제 아이폰에는 넣어 본 적이 없다.
- 결정: 2026-12-29 사용자가 안드로이드에서 한 출시 준비를 Mac에서 아이폰에도 똑같이 하기로 하고, 그 과정을 문서로 남기게 했다.
- 관련: 앱을 처음 넣는 법과 구조는 [iphone-app.md](iphone-app.md), 안드로이드에서 한 일은 [android-release.md](android-release.md)와 [android-app.md](android-app.md), 두 앱이 함께 쓰는 것은 [phone-apps.md](phone-apps.md), 자료의 출처는 [data-sources.md](data-sources.md)

안드로이드 앱에서 한 출시 준비를 아이폰 앱에도 하는 순서입니다. 이 작업을 처음 보는 Mac의 Claude 세션과 사용자가 읽습니다. 이 문서와 저장소만 있으면 처음부터 끝까지 할 수 있게 적었습니다. 법률 자문이 아닙니다.

## 읽는 법

- 단계마다 붙여 넣을 명령, **나와야 하는 것**, **통과**, **안 되면**이 있습니다. 명령은 모두 저장소 폴더에서 실행합니다.
- ***Mac에서 확인 전***: 이 문서는 Windows PC에서 썼고, 거기서는 아이폰 앱을 만들거나 켤 수 없습니다. 이 표시가 있는 단계는 저장소의 스크립트와 공식 문서를 읽고 적은 것입니다. 해 본 뒤에는 표시를 지우고 날짜와 나온 값을 적어 주세요.
- `WebScreen.swift:114` 같은 줄 번호는 2026-12-29의 것입니다(`ios/`는 커밋 `a291c53`에서 바뀌지 않았습니다). Swift 파일은 `ios/BoxScan/`이나 `ios/ScanCore/Sources/ScanCore/`에 있습니다. 그 뒤에 고쳤으면 조금 밀립니다.
- 만든 것과 기록은 저장소 밖의 `~/boxscan-check`(시험)와 `~/boxscan-release`(출시용)에 둡니다.
- 비밀번호, 키, 팀 번호, 계정은 이 저장소에 적지 않습니다. 공개 저장소입니다.
- 두 앱에 공통인 것(Apple 계정과 비용, 나눠 주는 방법 고르기, TestFlight와 앱스토어의 공통 요건, 화면 사진 규격)은 사용자가 따로 정리합니다. 여기에는 이 앱에서 달라지는 것만 있습니다.

## 한눈에

| 무엇 | 지금 (2026-12-29) |
| --- | --- |
| 앱이 하는 일 | 스캔, 확인과 저장, 박스, 추천, 일정, 육성, 녹화 영상 읽기가 시뮬레이터에서 된다. 게임 화면을 바로 읽는 것은 실제 아이폰에서만 볼 수 있고 아직 못 봤다 |
| 함께 쓰는 Python과 웹 화면 | 2026-12-29에 많이 바뀌었다(빨라진 추천, 목록 저절로 받기, 추천 미리 계산). 그것이 든 아이폰 앱은 아직 만들어 보지 않았다 |
| 새로 만들거나 고칠 것 | 열다섯 가지(4장). 내 아이폰에서 쓰기 전에 먼저 할 것은 4.1과 4.2다 |
| 내 아이폰에 넣기 | 무료 Apple 계정으로 될 것으로 본다(7.1) |
| 남에게 주기 | **지금 것은 주면 안 된다.** 재배포 허락이 없는 게임 데이터가 들어가고, 개인정보처리방침과 사용권 화면이 없다(4.8, 12장) |
| 앱스토어 | 게임 데이터, 이름, 약관의 문제를 사용자가 정한 뒤에 한다. 유료 계정도 그때 필요하다(12장) |

## 순서

| 차례 | 할 일 | 장 | 사용자가 할 일 |
| --- | --- | --- | --- |
| 1 | 저장소와 도구 준비 | 1장 | 남아 있는 변경을 어떻게 할지 정하기 |
| 2 | 아직 고치지 않은 앱을 시뮬레이터에서 시험 | 6장 | 없음 |
| 3 | 앱이 화면에 있는지 Python에 알리기, 인터넷 문구 고치기 | 4.1, 4.2 | 없음 |
| 4 | 다시 시뮬레이터에서 시험, 목록 받기와 미리 계산 보기 | 6장, 5장 | 없음 |
| 5 | 내 박스로 만들어 내 아이폰에 넣고 시험 | 7.1, 11장 | 아이폰과 게임 |
| 6 | 안드로이드에서 찾은 결함 고치기 | 3장, 4.3~4.7 | 없음 |
| 7 | 남에게 줄 앱에 필요한 것 만들기 | 4.8~4.14, 9장 | 문의처 정하기 |
| 8 | 속도와 발열 적기 | 10장 | 아이폰으로 재기 |
| 9 | **멈춤.** 어디까지 나눠 줄지 정하기 | 12장 | 정하기 |
| 10 | 서명된 출시용 앱을 만들고 점검 | 7.2, 8장 | 유료 계정, 제출 |

5번에서 실제 아이폰의 첫 결과가 나옵니다. 글자가 읽히지 않거나 너무 느리면 6번부터는 뜻이 없으니, 그때는 사용자에게 알리고 다시 정합니다.

## 1. 시작 전

### 1.1 남아 있는 변경부터 보기

```sh
git status --short
git diff --stat
```

- **나와야 하는 것:** 아무것도 없습니다. 다만 기록에는 이 Mac에 아이폰 앱의 커밋하지 않은 변경 13개가 있다고 돼 있습니다. 그 뒤에 `a291c53`으로 커밋됐을 수도 있습니다.
- **통과:** 비어 있거나, 남은 파일마다 무엇인지 알고 어떻게 할지 사용자와 정했습니다.
- **안 되면:** 지우거나 되돌리지 말고 사용자에게 보여 줍니다. 남길 것이면 브랜치를 따로 만들어 커밋합니다. `ios/BoxScan.xcodeproj/project.pbxproj`에 적힌 팀 번호(`DEVELOPMENT_TEAM`)는 커밋하지 않습니다.

### 1.2 이 작업이 든 판 받기

아이폰 앱은 `a291c53`까지 만들어져 있습니다. 그 뒤의 커밋은 `ios/`를 고치지 않고 함께 쓰는 Python과 웹 화면, 안드로이드 앱만 바꿨습니다(2.2).

```sh
git fetch origin
git switch main
git pull --ff-only
ls docs/iphone-release.md boxscan/battle/refresher.py boxscan/battle/prewarm.py boxscan/server/presence.py
git merge-base --is-ancestor a6d08f8 HEAD && echo 있음 || echo 없음
```

- **나와야 하는 것:** 파일 이름 넷과 `있음`.
- **통과:** 파일 넷이 모두 있습니다. 여러 커밋을 하나로 묶어 합쳤으면 `없음`이 나올 수 있습니다. 그때는 파일로 봅니다.
- **안 되면:** 파일이 없으면 이 작업이 아직 올라오지 않은 것입니다. 2026-12-29에는 Windows PC의 `claude/android-release-428571` 브랜치에만 있었습니다. 올리고 합칠지 사용자에게 묻습니다.
- **육성 목록 뽑기(6.6)** 는 그 위에 따로 만든 `claude/growth-list` 브랜치에 있습니다. 받은 판에 들어 있으면 `ls boxscan/server/growth_runs.py`가 파일 이름을 냅니다. 없으면 그 기능은 아직 합치지 않은 것이니 6.6과 표에서 `육성 목록`이라고 적힌 줄은 건너뜁니다.

### 1.3 도구 버전 보기

*Mac에서 확인 전*

```sh
sw_vers -productVersion
uname -m
xcodebuild -version
xcode-select -p
xcrun simctl list runtimes
uv --version
```

- **나와야 하는 것:** `27.…`, `arm64`, `Xcode 27.…`, `/Applications/Xcode.app/Contents/Developer`, `iOS 27.…`가 있는 줄, `uv 0.…`. 2026-12-28에 이 Mac은 macOS 27.2.1, Xcode 27.3, 시뮬레이터 iOS 27.3이었습니다.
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
| `sh ios/python.sh --game data` | 게임 데이터만. 누구의 박스도 없다 | 남에게 줄 앱. **아직 없는 선택지다. 4.10에서 만든다** |

2026-12-29에 `uv.lock`이 바뀌었으므로(인증서 꾸러미 certifi) 전에 했더라도 다시 해야 합니다. 하지 않으면 Xcode의 빌드가 `준비해 둔 Python이나 패키지가 지금 코드와 다릅니다`라며 멈춥니다. *certifi가 든 뒤로는 Mac에서 확인 전*

```sh
sh ios/python.sh --made-up
```

- **나와야 하는 것:** 처음에는 Python 86 MB를 받고, 끝에 이렇게 나옵니다.

  ```text
  == 준비됐습니다
     Python …, 패키지 …, 시험 데이터 …
     패키지: anyio-4.16.0 certifi-2026.10.23 et_xmlfile-2.0.0 idna-3.20 openpyxl-3.1.5 starlette-1.10.0
     이제 Xcode에서 ios/BoxScan.xcodeproj를 열어 실행하세요.
  ```

- **통과:** 오류 없이 끝나고 패키지에 `certifi`가 있습니다.
- **안 되면:**
  - `지금 준비된 시험 데이터는 내 박스의 사본입니다. …`: 어느 쪽인지 물은 것입니다. `--data data`나 `--made-up`을 붙입니다.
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
| `--game data`(4.10) | `false` | 0 | 아무것도 없음 |

- **통과:** 남에게 줄 앱이면 `"made_up": false`, `"box": 0`이고 `find`가 아무것도 내지 않습니다.
- **안 되면:** 그 상태로 만든 앱은 남에게 주지 않습니다. 다시 준비하고 다시 빌드합니다.

### 1.6 GitHub의 검사부터 보기

`main`에 올리면 GitHub의 가상 Mac이 아이폰 앱을 만들어 시뮬레이터에서 스스로 시험합니다(`.github/workflows/iphone.yml`). 바뀐 Python이 아이폰 앱에서 되는지 여기서 먼저 알 수 있습니다.

```sh
gh run list --workflow=iphone.yml --limit 3
```

- **나와야 하는 것:** `completed success … main push` 꼴의 줄. 맨 위가 지금 커밋의 것입니다.
- **통과:** 지금 커밋의 줄이 `success`입니다. 마지막으로 본 것은 `a291c53`의 `52372635833`이고 26분 걸렸습니다(2026-12-28).
- **안 되면:** `cancelled`는 GitHub에 남는 Mac이 없어서일 때가 많습니다. `gh run view 번호`로 까닭을 보고 `gh run rerun 번호 --failed`로 다시 부탁합니다. `failure`이면 `gh run view 번호 --log-failed`로 봅니다. 화면 사진과 앱이 한 말은 `gh run download 번호 -n python-in-app`으로 받습니다. `gh`가 없으면 GitHub 웹의 Actions에서 같은 것을 봅니다.

## 2. 안드로이드에서 한 일과 아이폰에서 할 일

### 2.1 기능으로 본 차이

스캔, 확인과 저장, 박스, 배틀, 일정, 육성, 찾기, 프로필, 백업과 복원, 녹화 영상 읽기, 업데이트해도 박스가 남는 것은 두 앱이 같습니다. 다른 것만 적습니다.

| 무엇 | 안드로이드 | 아이폰 (`ios/`를 읽고 확인) | 할 일 |
| --- | --- | --- | --- |
| 개인정보처리방침 | 설정에서 연다 | 없다 | 4.8 |
| 비공식 앱 안내 | 설정에 있다 | 없다 | 4.8 |
| 게임 데이터의 출처, 오픈소스 사용권 | 설정에서 연다 | 없다. 웹 화면 아래의 출처 안내만 보인다 | 4.8 |
| 오래 걸리는 계산의 진행 표시 | `추천을 계산하는 중입니다 · 3/8` | 추천에는 없다. 파일 만들기만 `파일을 만드는 중입니다`가 나오고 숫자가 없다(`AppTabs.swift:18`) | 4.3 |
| 계산 취소 | 바로 멈춘다 | 추천에는 단추가 없다. 파일 만들기는 표시만 닫히고 계산은 끝까지 돈다(`Program.swift:253`) | 4.3 |
| 목록 저절로 받기 | 된다 | 함께 쓰는 Python과 웹 화면에 들어 있다. 돌려 보지 않았다 | 5장 |
| 추천 미리 계산 | 된다 | 위와 같다. 앱이 화면에 있는지 알리지 않아 어긋나는 때가 있다 | 4.1 |
| 새 휴대폰으로 옮기기 | 휴대폰끼리 바로 옮긴다. 가상 휴대폰에서 흉내 내 봤다 | 아이폰의 백업(iCloud, 컴퓨터)에 박스와 스캔이 들어간다(`DataFolder.swift:62`). 되살려 본 적은 없고, 사용자가 정한 맥스배틀 등급이 빠진다 | 4.6 |
| 큰 글씨 | 앱과 웹 화면이 모두 따라간다 | 앱이 그리는 화면만 따라간다. **웹 화면은 전혀 따라가지 않는다** | 4.9 |
| 저장 공간이 꽉 찼을 때 | 스캔을 끝내고 까닭을 말한다 | 읽던 화면이 말없이 빠진다 | 4.4 |
| 끝까지 읽지 못한 영상 | 읽은 데까지 저장한다 | 읽은 것까지 버린다 | 4.5 |
| 백업에 스캔 사진 넣기 | 칸을 감췄다 | 칸이 있다. 64 MB가 넘으면 앱에서 되돌리지 못한다 | 4.7 |
| 박스 없이 게임 데이터만 든 앱 | `-PgameData` | 없다 | 4.10 |
| 만든 앱의 점검 | `android/check_app.py` | 없다 | 4.13 |

### 2.2 커밋마다

`a291c53` 뒤에 이 작업으로 들어간 커밋을 순서대로 모두 적었습니다(2026-12-29). 아이폰 쪽은 이렇게 나눴습니다. **이미 있음**은 아이폰 앱이 먼저 갖고 있던 것, **다시 볼 것**은 함께 쓰는 Python이나 웹 화면이 바뀌어 아이폰에서 한 번 봐야 하는 것, **새로 만들 것**은 Swift로 만들어야 하는 것입니다.

| 커밋 | 한 일 | 아이폰 |
| --- | --- | --- |
| `c60772e` | 레이드 추천을 같은 답으로 더 빨리 계산 | **다시 볼 것.** 시간을 다시 잰다(10장) |
| `25a522e` | 안드로이드 앱 안에서 Python 프로그램을 켜는 바탕 | **이미 있음.** `ios/python.sh`, `Engine.swift`, `DataFolder.swift`, `Place.swift` |
| `e3f7629` | 녹화한 화면 영상을 읽는 바탕 | **이미 있음.** `Recording.swift`(`a291c53`) |
| `25c1170` | 확인·저장, 박스, 배틀, 일정, 육성을 앱 안에서 | **이미 있음.** `AppTabs.swift`, `Program.swift`, `WebScreen.swift`, `ReviewView.swift`, `SearchView.swift`, `SettingsView.swift`, `TrialView.swift` |
| `6f44d62` | 큰 파일의 메모리, 사라진 화면, 자판에 가린 곳 | 사라진 화면은 **이미 있음**(`WebScreen.swift:181`, `274`). 메모리와 자판은 **다시 볼 것**(3.2, 3.3) |
| `6d9b81c` | 서명된 출시용 빌드와 만들어진 앱의 점검 | **새로 만들 것**(4.10, 4.13, 7.2) |
| `7a09d20` | 웹 화면의 데이터 안내를 남이 받은 앱에도 맞게 | **다시 볼 것.** 레이드, 맥스배틀, 이벤트, 리서치 화면 아래의 안내(6.3) |
| `768bfb0` | 사용권 화면이 꺼지던 것, 새 휴대폰으로 옮기기, 글씨 크기 | 사용권 화면과 웹 화면의 글씨 크기는 **새로 만들 것**(4.8, 4.9). 옮기기는 **이미 있음**(`DataFolder.swift:62`), 해 본 적은 없다(11장) |
| `b5a9a17` | 휴대폰 시험과 GitHub 검사를 앱 안의 Python에 맞춤 | **이미 있음.** `ios/simulator-test.sh`, `.github/workflows/iphone.yml` |
| `a541912` | 앱 안의 개인정보처리방침 | **새로 만들 것**(4.8) |
| `16d53cd` | 출시용 빌드에서만 스캔이 시작되지 않던 것 | 같은 까닭은 없다. 그래도 한 번 본다(3.1) |
| `0350ac5` | 오래 걸리는 계산의 진행 표시와 취소 | Python 쪽은 **이미 있음**(`boxscan/server/phone.py`의 `progress`, `give_up`). Swift 쪽은 **새로 만들 것**(4.3) |
| `31a6e60` | 비공식 앱 안내와 게임 데이터 출처 | **새로 만들 것**(4.8) |
| `83f5206` | 읽은 스캔이 `읽은 포켓몬 없음`으로 보이던 것 | **다시 볼 것.** 함께 쓰는 Python에서 고쳤다(3.4) |
| `d8e7b24` | 웹 창 기능을 이미 확인했다고 Lint에 알림 | 해당 없음. 안드로이드의 검사 도구 이야기다 |
| `9887d86` | 게임 위 창의 권한은 꺼 두었을 때만 안내 | 해당 없음. 아이폰의 작은 창(PiP)은 권한을 묻지 않는다 |
| `b2a5f0b` | 기억해 둔 계산 결과를 더 빨리 꺼내기 | **다시 볼 것.** `c60772e`와 함께 잰다 |
| `09c9941` | 저장 공간이 꽉 찼을 때 그렇다고 알리기(Python) | **다시 볼 것.** 4.4의 시험에서 함께 본다 |
| `afcca90` | AI에게 줄 파일은 멈추면 만들지 않기 | **다시 볼 것.** 4.3을 만든 뒤에 본다 |
| `a34ae17` | 저장 공간이 꽉 차거나 영상을 끝까지 못 읽어도 읽은 것은 남기기 | **새로 만들 것**(4.4, 4.5) |
| `6692656` | 두 번의 검토에서 나온 작은 문제들 | 맥스배틀 등급의 백업과 스캔 사진 칸은 **새로 만들 것**(4.6, 4.7). 켜지는 동안 고른 화면이 열리는 것은 **이미 있음**(`AppTabs.swift:80`) |
| `f6935e9` | 남에게 줄 앱에 주인의 것이 섞여 들지 않게 | **새로 만들 것**(4.10, 4.13) |
| `0b33da7` | 도는 표시가 계산을 늦추던 것 | **다시 볼 것**(3.5) |
| `8e8aef2` | 계산 중 표시가 멎은 것처럼 보이지 않게 | 위와 함께 본다 |
| `389a556` | 시스템의 "응답하지 않음" 창이 앱을 가려도 시험이 이어지게 | 해당 없음. 안드로이드의 창이다 |
| `7cb2323` | 안드로이드 앱 출시 준비와 데이터의 조건(문서) | 이 문서가 그 짝이다 |
| `0433ecd` | 안드로이드 앱이 추천까지 하게 된 것에 맞춤(문서) | [iphone-app.md](iphone-app.md)도 함께 고쳤다 |
| `ea8e5f9` | 바뀐 목록만 받고, 내용이 같으면 새 판을 만들지 않음 | **다시 볼 것.** 앱 안의 Python이 인터넷에 접속되는지(5장) |
| `0a4c3c6` | 화면에 자리를 내주며 추천을 미리 계산하는 방식 | 계산은 **다시 볼 것**(5.5), 앱이 화면에 있는지 알리기는 **새로 만들 것**(4.1) |
| `2b2b94a` | 오래된 목록을 저절로 새로 받고, 열린 화면이 스스로 바뀜 | **다시 볼 것**(5장). 앱의 문구는 **새로 만들 것**(4.2) |
| `0b7ced5` | 아이폰 앱의 Python에 인증서 꾸러미를 넣음 | **다시 볼 것.** `sh ios/python.sh`를 다시 실행한다(1.4) |
| `ad46bd0` | 물어보지 않고도 "방금 확인"이라고 하던 것 | **다시 볼 것**(3.5) |
| `4386e04` | 파티를 고르는 도중에도 비켜 주고, 가망 없는 파티를 더 일찍 버리기 | **다시 볼 것.** 미리 계산하는 동안 연 보스(5.5)와 추천 시간(10장) |
| `aea05f2` | 그림이 없는 앱에서 깨진 그림 표시가 잠깐 비치던 것 | **다시 볼 것.** 함께 쓰는 화면에서 고쳤다. 포켓몬 이미지가 없는 앱(4.10)에서 `배틀`을 열어 본다 |
| `a6d08f8` | 안드로이드 앱이 목록을 스스로 받고 추천을 미리 계산하게 잇기 | **새로 만들 것**: 앱이 화면에 있는지 알리기(4.1), 문구(4.2), 백업에서 뺄 것(4.6), 개인정보처리방침에 적을 사이트(4.8). 인터넷 권한과 Google의 부품을 막는 설정은 해당 없음. 아이폰에는 그런 권한이 없고 그런 부품을 쓰지 않는다 |
| `0077fed` | 목록과 미리 계산을 적고 시간을 다시 잰 문서 | 10장의 안드로이드 값이 거기서 왔다 |
| `e51b2eb` | 육성 목록: 파티를 어림하는 셈을 더 빨리 | **다시 볼 것.** 추천의 답은 그대로다 |
| `bd13e4c` | 육성 목록: 진화에 드는 사탕과 아이템을 기준 데이터에 더함 | **다시 볼 것.** Mac의 옛 기준 데이터는 읽을 때 저절로 다시 만들어진다. 앱에는 `sh ios/python.sh`를 다시 실행해야 들어간다(1.4) |
| `c97b25d` | 육성 목록: 다음에 키울 포켓몬을 고르는 계산 | **다시 볼 것**(6.6) |
| `5f5f809` | 육성 목록: 화면, 취소와 이어서 하기 | **다시 볼 것**(6.6). 앱이 화면에 있는지 알리기(4.1)를 만들면 더 바로 쉰다 |
| `2f79397` | 육성 목록: 효율이 비슷한 후보의 순서 | **다시 볼 것**(6.6) |
| `92b5e9e`, `1fe1b48` | 육성 목록: `찾기`의 설명, 글의 줄바꿈 | `찾기`의 설명은 **새로 만들 것**(6.6 끝). 줄바꿈은 함께 쓰는 화면이라 할 것이 없다 |
| `9ff3779` | 사탕 수만 고칠 때 XL과 에너지 기록은 그대로 두기 | **다시 볼 것.** 6.6의 `숫자 칸`에서 함께 본다 |
| `759163d` | 육성 목록: 따로 받은 검토에서 나온 문제들 | **다시 볼 것**(6.6) |
| `a335242`와 그 뒤의 문서 커밋 | 육성 목록의 속도, 설계, 확인 | [growth-list.md](growth-list.md) |
| 이 문서를 더한 커밋 | 문서 | `git log -1 -- docs/iphone-release.md`로 찾는다. 그 뒤의 커밋은 `git log --oneline 그커밋..HEAD`로 보고 이 표에 더한다 |

## 3. 안드로이드에서 찾은 결함이 아이폰에도 있나

코드를 읽어 짐작한 것과, 실제로 보는 방법입니다. 고치는 방법은 4장에 있습니다.

### 3.1 출시용 빌드에서만 스캔이 시작되지 않던 것 (`16d53cd`)

안드로이드에서는 출시용 빌드가 쓰지 않는 코드를 빼면서 글자 읽기 부품까지 뺐습니다. 아이폰 앱에는 그 과정이 없고, Xcode의 ▶도 시뮬레이터 시험도 출시용과 같은 Release로 만듭니다.

```sh
grep -n buildConfiguration ios/BoxScan.xcodeproj/xcshareddata/xcschemes/BoxScan.xcscheme | cut -c 1-60
```

- **나와야 하는 것:** `LaunchAction`(▶), `ProfileAction`, `ArchiveAction`이 `Release`이고 `TestAction`과 `AnalyzeAction`이 `Debug`입니다.
- **통과:** 위와 같고, **내보낸 앱(7.2)을 실제 아이폰에 넣어 스캔 한 번과 추천 하나가 됩니다.** 화면 받기는 시뮬레이터에서 되지 않아 다른 방법으로는 알 수 없습니다. 내보낸 앱은 서명이 다르고, 쓰지 않는 이름표를 지우는 과정이 하나 더 있습니다.
- **안 되면:** ▶로 넣은 앱에서도 같은지 봅니다. ▶에서는 되고 내보낸 앱에서만 안 되면 8장의 점검부터 합니다.

### 3.2 큰 파일의 메모리 (`6f44d62`)

아이폰 앱도 화면이 보낸 파일을 여러 번 복사합니다. 웹 화면이 준 것을 모으고(`WebScreen.swift:114`), 앞에 머리말을 붙이고(`Engine.swift:140`), Python의 것으로 옮깁니다(`PythonHost.m:119`). 답도 같은 길로 돌아옵니다(`PythonHost.m:124`, `Engine.swift:152`). 파일은 64 MB까지 받으므로 한때 200 MB가 넘을 수 있습니다. 재 보지 않았습니다.

- **보는 법:** `SelfTest.swift`의 `limits()`에 60 MB를 `api/backups/preview`로 보내는 줄을 더하고, 그동안 0.1초마다 `DeviceWatch.memory()`를 읽어 가장 큰 값을 `SELFTEST` 줄로 적습니다. 그다음 6.2를 돌립니다. *Mac에서 확인 전*
- **나와야 하는 것:** 백업이 아니라는 답(400번대)과 메모리의 가장 큰 값.
- **통과(제안):** 보내기 전보다 200 MB 넘게 늘지 않습니다. 시뮬레이터는 메모리가 모자라도 앱을 끄지 않으므로 숫자로 봅니다. 실제 아이폰에서는 백업을 골라 봅니다(11장).
- **안 되면:** 복사를 줄입니다. 안드로이드는 화면이 보낸 것을 복사하지 않고 넘깁니다(`Engine.kt`의 `request`). 아이폰에서는 `PythonHost.m`이 머리말과 본문을 따로 받아 Python의 바이트 하나에 바로 쓰게 하면 두 번이 줄어듭니다.

### 3.3 자판에 가린 곳 (`6f44d62`)

아이폰의 웹 화면은 탭 막대 아래까지 이어집니다(`WebScreen.swift:321`). 2026-12-28에 화면 자판으로 값을 고쳐 저장하는 것은 됐지만([iphone-app.md](iphone-app.md) 9.6), 가리는 곳을 따로 찾아보지는 않았습니다.

- **보는 법:** 시뮬레이터의 `I/O › Keyboard › Toggle Software Keyboard`로 화면 자판을 켭니다. `박스 › + 직접 추가`의 맨 위 칸과 맨 아래 칸, 확인 화면의 별명 칸, `찾기`의 칸을 하나씩 누르고 글자를 넣습니다. 작은 iPhone(SE)에서도 봅니다. *Mac에서 확인 전*
- **나와야 하는 것:** 누른 칸이 자판 위로 올라옵니다.
- **통과:** 적는 칸과 저장 단추가 보이고, 종 이름의 추천 목록이 창 전체를 가리지 않습니다.
- **안 되면:** 웹 화면의 공통 부분(`boxscan/server/web/style.css`의 `html.in-app`)에서 고칩니다. 안드로이드에도 걸리므로 두 앱에서 봅니다.

### 3.4 `읽은 포켓몬 없음` (`83f5206`)

두 마리를 읽은 스캔이 `읽은 포켓몬 없음`으로 남을 때가 있었습니다. 화면을 푼 뒤 판독을 시작하기 전의 짧은 틈에 `끝났다`고 답했기 때문입니다. 아이폰 앱도 한가하다는 답을 받으면 더 묻지 않아(`Program.swift:302`) 같은 문구가 나올 수 있었습니다(`402`, `408`). 함께 쓰는 Python에서 고쳤습니다.

```sh
grep -a 'SELFTEST scan of' ~/boxscan-check/first/selftest.txt
```

- **나와야 하는 것:** 6.2를 돌린 뒤 `SELFTEST scan of 2: box 300 -> 301, 2마리 중 1마리 저장`.
- **통과:** 6.2를 세 번 돌려도 그렇게 나오고, 사진 `waiting.png`와 `recorded.png`의 목록에 `읽은 포켓몬 없음`이 없습니다.
- **안 되면:** 1.2의 판이 맞는지부터 봅니다. 맞으면 `boxscan/scan/`의 `JobStore.finish`와 `Program.swift`의 `look()`을 함께 봅니다.

### 3.5 나머지

| 결함 (안드로이드에서 고친 커밋) | 아이폰의 코드 | 보는 법 |
| --- | --- | --- |
| 추천을 계산하기 시작하면 멈출 수 없고, 화면을 떠나도 끝까지 돌아 다음 계산이 늦어짐 (`0350ac5`) | **같다.** 웹 창이 그만두라고 해도 답을 버릴 뿐이다(`WebScreen.swift:55`). 요청에 번호가 없어 멈추라고 할 수도 없다(`Engine.swift:139`) | `배틀 › 레이드 › 다른 보스 계산`에서 `모든 날씨와 비교`를 켜고 계산을 시작한 뒤 창을 닫고 다른 보스를 계산한다. 두 번째가 한참 늦으면 같은 결함이다 |
| 저장 공간이 꽉 차면 읽은 화면이 말없이 빠짐 (`a34ae17`) | **같다.** 그림을 못 쓰면 적어만 두고 넘어가고(`ScanWriter.swift:206`~`212`), 글자를 못 쓴 것은 적지도 않는다(`296`~`300`) | 단위 시험으로 본다(4.4). 시뮬레이터는 Mac의 디스크를 쓰므로 채워 보지 않는다 |
| 영상을 끝까지 읽지 못하면 읽은 포켓몬까지 버림 (`a34ae17`) | **같다.** 어떤 오류든 `writer.drop`으로 간다(`Recording.swift:123`~`139`). 아이폰은 영상을 복사해 읽으므로 원본을 지워도 괜찮고, 뒤가 깨진 영상에서 생긴다 | 뒤가 깨진 영상으로 단위 시험을 한다(4.5) |
| 영상을 가져오지 못한 까닭 | **아이폰에만 있다.** 까닭이 무엇이든 iCloud 탓으로 말한다(`ScanModel.swift:274`) | 4.4에서 함께 고친다 |
| 앱을 켜지 못했을 때의 안내에 저장 공간 이야기가 없음 (`a34ae17`) | **같다**(`AppTabs.swift:195`) | 4.4에서 함께 고친다 |
| 스캔 사진까지 넣은 백업은 앱에서 되돌릴 수 없음 (`6692656`) | **같다.** 칸이 보인다(`boxscan/server/web/box.js:937`은 안드로이드에서만 감춘다). 64 MB가 넘으면 화면이 거절하고 까닭은 말한다 | `설정 › 백업과 복원`에 `판독 프레임·분석 결과 포함`이 보인다 |
| 새 휴대폰으로 옮길 때 사용자가 정한 맥스배틀 등급이 빠짐 (`6692656`) | **같다.** 등급이 든 폴더를 통째로 백업에서 뺀다(`DataFolder.swift:31`, `65`) | 코드로 충분하다(4.6) |
| 글씨 크기를 바꿔도 웹 화면은 그대로 (`768bfb0`) | **더하다.** 처음부터 따르지 않는다. `ios/`에 웹 화면의 글씨 크기를 정하는 곳이 없다 | 6.4의 큰 글씨 사진에서 박스 화면을 본다 |
| 도는 표시가 계산만큼의 CPU를 씀 (`0b33da7`) | 모른다. `AppTabs.swift:20`, `WebScreen.swift:322`의 `ProgressView`. iOS가 그리는 방식이 달라 괜찮을 것으로 보지만 재지 않았다 | `AI용 md 내보내기`를 표시가 있을 때와 뺐을 때 한 번씩 재서 견준다. 10% 넘게 차이 나면 고친다 |
| 사용권 화면을 열면 앱이 꺼짐 (`768bfb0`) | 화면이 아직 없다 | 4.8에서 이름이 같은 사용권이 둘 있어도 되게 만든다 |
| iOS가 웹 창의 메모리를 거둬 가면 빈 화면 (`6f44d62`) | 고쳐져 있다(`WebScreen.swift:181`, `274`). 2026-12-28에 시뮬레이터에서 봤다 | 실제 아이폰에서 한 번 더 본다(11장) |
| 켜지는 동안 고른 화면을 잊음 (`6692656`) | 없다(`AppTabs.swift:80`, `WebScreen.swift:189`) | 앱을 켜자마자 `일정`을 누른다 |
| 앱에서 할 수 없는 일이 적힌 안내 (`7a09d20`, `2b2b94a`) | 웹 화면은 고쳐졌다. Swift의 문구가 남았다(`SettingsView.swift:36`, `121`, `TrialView.swift:148`) | 4.2 |
| 취소한 `AI용 md`가 다 된 것처럼 나옴 (`afcca90`) | 지금은 없다. 취소하면 답을 버린다(`Program.swift:239`) | 4.3을 만든 뒤에 한 번 취소해 본다 |
| 몇 분 안에 `갱신`을 다시 누르면 받지 않고도 "방금 확인"이라고 함 (`ad46bd0`) | 함께 쓰는 부분에서 고쳤다 | 5.2의 앱에서 `갱신`을 2분 간격으로 두 번 누른다. 두 번째에는 `2분 전에 확인했습니다. 바뀐 것이 없습니다.`가 나온다 |
| 미리 계산하는 동안 연 보스가 몇 배 늦게 나옴 (`4386e04`) | 함께 쓰는 부분에서 고쳤다 | 5.5 |
| 웹 화면 부품이 스스로 Google에 접속함 | 안드로이드의 부품 이야기다. 아이폰의 WebKit이 스스로 어디에 접속하는지는 보지 않았다 | 5.4 |

아이폰에만 있는 문제가 하나 더 있습니다. 앱이 화면에 있는지 Python에 알리지 않아서, 스캔을 막 시작했을 때 추천 미리 계산이 나란히 돌 수 있습니다(4.1).

## 4. Mac에서 만들 것

번호 순서대로 합니다. 하나를 마칠 때마다 6.1과 6.2를 돌리고, 주제별로 커밋합니다. `ios/BoxScan/`에 새로 둔 파일은 저절로 앱에 들어갑니다(Xcode의 동기화되는 폴더). 모두 아직 만들지 않은 것이라 *Mac에서 확인 전*입니다.

### 4.1 앱이 화면에 있는지 Python에 알리기 (먼저)

앱 안의 Python은 사용자가 앱을 보고 있을 때만 목록을 받고 추천을 미리 계산합니다. 아이폰 앱은 그것을 알려 주지 않아서, Python은 화면이 마지막으로 무언가를 물은 뒤 90초 동안을 보고 있는 것으로 여깁니다(`boxscan/server/presence.py`). 그대로도 돌아가지만 두 가지가 어긋납니다.

- `스캔` 탭에는 웹 화면이 없어서, 앱을 보고 있어도 90초가 지나면 멈춥니다. 뽑고 있던 `육성 목록`도 같습니다. `육성` 탭으로 돌아가면 이어집니다.
- 배틀 화면을 보다가 바로 스캔을 시작하면, 길면 90초 동안 스캔 옆에서 계산이 돕니다. iOS는 다른 앱 뒤에서 CPU를 오래 많이 쓰는 앱을 끕니다([iphone-app.md](iphone-app.md) 4장). **이것을 만들기 전에는 스캔하기 전에 `스캔` 탭에서 2분 기다립니다.**

| | |
| --- | --- |
| 파일 | `Engine.swift`에 `attend(shown:scanning:)`를 더한다. `PythonHost.call("attend", with:)`에 `{"shown": true, "scanning": false}`를 주면 `{"at_work": true}`가 온다. Objective-C 파일은 고치지 않는다 |
| 부르는 때 | Python이 켜진 바로 뒤에 한 번(`Program.swift:82`~`86`), 앱이 앞뒤로 바뀔 때마다(`ScanModel.swift:74`~`79`), 스캔 단계가 바뀔 때마다. `shown`은 앱이 앞에 있는지, `scanning`은 `phase`가 `.home`이 아닌지다 |
| 조심할 것 | 켜기 전에 알린 것은 잊힌다. 화면 스레드에서 부르지 않는다(계산하는 동안에는 답이 늦다). 한 번에 하나씩 차례로 부른다. 순서가 뒤바뀌면 거꾸로 남는다 |
| 본보기 | `Engine.kt`의 `attend`, `Program.kt`의 `attend()` |
| 다 됐다고 보는 기준 | `스캔` 탭을 3분 보고 있어도 미리 계산이 이어진다. 스캔을 시작하면 1초 안에 멈춘다. 앱을 떠났다가 돌아오면 다시 시작한다 |
| 시험 | `SelfTest.swift`에서 세 가지로 불러 답을 본다. (앞, 스캔 안 함)은 `true`, (앞, 스캔 중)은 `false`, (뒤, 스캔 안 함)은 `false`. 지어낸 데이터로도 된다 |

### 4.2 인터넷에 대한 문구

목록을 받게 된 뒤로 맞지 않는 문구가 셋 있습니다. 안드로이드의 문구(`SettingsScreen.kt`, `TrialScreen.kt`)와 같게 합니다.

| 어디 | 새 문구 |
| --- | --- |
| `SettingsView.swift:36` | 로그인이 없고, 읽은 것은 밖으로 보내지 않습니다. 인터넷은 보스, 이벤트, 필드 리서치, 출시 목록을 새로 받을 때만 씁니다. 앱을 보고 있는 동안 목록이 오래되면 저절로 받으며, 보통 하루에 1 MB가 되지 않습니다. |
| `SettingsView.swift:121`의 마지막 문장 | 보스 목록과 일정은 앱이 저절로 새로 받습니다. 앱을 다시 설치하면 게임의 기준 데이터가 새것으로 바뀌고 박스는 그대로 남습니다. |
| `TrialView.swift:148` | 컴퓨터에서 쓰는 계산 코드가 이 아이폰 안에서 그대로 돕니다. 계산에는 인터넷도 컴퓨터도 쓰지 않습니다. |

- **다 됐다고 보는 기준:** `grep -rn '인터넷' ios --include='*.swift'`에 접속하지 않는다는 문장이 없습니다.
- **시험:** 6.2의 사진 `trial.png`와 설정 화면을 봅니다.

### 4.3 오래 걸리는 계산의 진행 표시와 취소

| | |
| --- | --- |
| 파일 | `Engine.swift:137`: 요청에 `"id"`를 넣고 `progress(id)`와 `giveUp(id)`를 더한다. `phone.progress`는 `{"done": 3, "of": 8}`, `phone.give_up`은 `{"known": true}`를 준다 |
| | 새 파일 `ios/BoxScan/Calculations.swift`: 지금 도는 계산을 알고, 0.4초마다 진행을 묻고, 1.5초가 넘으면 막대를 보인다 |
| | `WebScreen.swift:31`~`57`: 추천을 계산하는 요청만 맡긴다. 웹 창이 `stop`을 부르면 계산도 멈춘다 |
| | `Program.swift:228`~`253`: 파일 만들기에도 번호를 주고, `giveUpFile()`이 계산까지 멈춘다 |
| | `AppTabs.swift:18`~`26`: `추천을 계산하는 중입니다 · 3/8`, `파일을 만드는 중입니다 · 5/16`과 `취소` |
| | `Place.swift`: 주소의 마지막이 `recommend`인지 답하는 `calculates` |
| 본보기 | `Calculations.kt`, `WebTab.kt`의 `heard`, `AppScreen.kt`의 `WorkingBar`, `Program.kt`의 `giveUpFile`, `Place.kt`의 `calculates` |
| 다 됐다고 보는 기준 | 1.5초가 넘는 계산에 막대와 숫자가 보인다. 취소하면 1초 안에 다음 계산이 시작한다. 화면을 떠나면 저절로 멈춘다. 끝난 보스의 결과는 남고, `배틀`을 다시 누르면 남은 보스부터 이어서 계산한다 |
| 시험 | `PlaceTests`에 `calculates`. `SelfTest.swift`에 모든 날씨 비교를 시작하고 멈춘 뒤 다음 요청이 걸린 시간(안드로이드의 `WalkTest.aCalculationIsStopped`) |

숫자를 모를 때는 0/0이 옵니다. 그때는 숫자 없이 보여 줍니다.

### 4.4 저장 공간이 꽉 찼을 때

| | |
| --- | --- |
| 파일 | `ScanWriter.swift:202`~`218`, `296`~`300`: 세 장을 이어서 쓰지 못하면 스캔을 끝내고 까닭을 말한다. `ScanModel.swift:274`: 저장 공간이 모자란 오류면 그렇게 말한다. `AppTabs.swift:195`: 켜지 못했을 때의 안내에 저장 공간을 더한다 |
| 본보기 | `a34ae17`: `ScanWriter.kt`, 문구 `화면을 저장하지 못해 스캔을 끝냈습니다.` |
| 다 됐다고 보는 기준 | 앱이 꺼지지 않고 까닭을 말한다. 찍은 화면은 지우지 않는다. 공간을 비우고 다시 열면 `확인할 스캔`으로 돌아온다 |
| 시험 | `ScanTests`에서 쓸 수 없게 만든 폴더로 스캔한다(안드로이드의 `ScanTest.aFullPhoneIsSaidAndSpoilsNothing`) |

### 4.5 끝까지 읽지 못한 영상

| | |
| --- | --- |
| 파일 | `Recording.swift:122`~`142`: 읽기를 시작한 뒤에 난 오류면 버리지 말고 `writer.finish`로 읽은 데까지 묶는다. 하나도 읽지 못했을 때만 버린다. 어디까지 읽었는지와 까닭을 화면에 보인다 |
| 본보기 | `Recording.kt`, `RecordingTest.kt` |
| 다 됐다고 보는 기준 | 뒤가 깨진 영상에서 앞의 포켓몬이 저장되고, 까닭이 보인다. 사용자가 버리기를 고른 것은 전처럼 버린다 |
| 시험 | `RecordingTests`에서 지어낸 영상의 뒤를 깨뜨려 읽는다. 목차가 뒤에 있는 영상은 자르면 아예 열리지 않으므로, 목차를 앞에 둔 영상(`AVAssetWriter`의 `shouldOptimizeForNetworkUse`)을 만들어 쓴다 |

### 4.6 아이폰의 백업에 넣을 것과 뺄 것

지금은 게임 데이터 폴더를 모두 백업에서 빼는데, 그 가운데 `raid-bosses`에 사용자가 정한 맥스배틀 등급(`max-tiers.json`)이 들어 있습니다. 거꾸로 새로 생긴 `downloads`(받은 원본)와 `lists.json`(언제 확인했는지)은 백업에 들어갑니다.

| | |
| --- | --- |
| 파일 | `DataFolder.swift:62`~`65`. `raid-bosses`는 백업에 넣고, `downloads`와 `lists.json`은 뺀다. `gameData`(31행)는 새 빌드가 무엇을 바꿀지도 정하므로 그 목록을 고치지 말고, 백업에서 뺄 이름을 따로 둔다. `lists.json`은 쓸 때마다 새 파일이 되어 표시가 사라지지만, 앱을 켤 때마다 다시 붙이므로 그것으로 충분하다 |
| 본보기 | `android/app/src/main/res/xml/data_extraction_rules.xml`, `6692656` |
| 다 됐다고 보는 기준 | 등급 파일에는 백업에서 빼라는 표시가 없고, `downloads`와 `lists.json`에는 있다 |
| 시험 | `DataFolderTests`의 `testOnlyTheGameDataIsLeftOutOfABackup`을 고친다. 백업에서 되살려 보는 것은 11장 |

### 4.7 백업의 스캔 사진 칸

`boxscan/server/web/box.js:937`의 조건에서 안드로이드를 가리는 부분을 빼면 두 앱 모두 `판독 프레임·분석 결과 포함`을 감춥니다. 함께 쓰는 파일이므로 고친 뒤 Python 시험을 모두 돌립니다. 다 됐다고 보는 기준은 아이폰 앱에는 칸이 없고 컴퓨터의 화면에는 그대로 있는 것입니다. 스캔은 전처럼 하나씩 `컴퓨터로 보내기`로 보냅니다.

### 4.8 개인정보처리방침, 사용권과 데이터 출처, 비공식 앱 안내

내 아이폰에만 넣을 때는 없어도 됩니다. 남에게 주기 전에는 있어야 합니다.

| | |
| --- | --- |
| 파일 | 글 두 개 `ios/BoxScan/privacy.md`, `ios/BoxScan/licences.txt`와 그것을 보여 주는 화면(새 Swift 파일). `SettingsView.swift`에 `개인정보처리방침`, `오픈소스와 데이터 출처` 두 줄과 비공식 앱 안내 |
| 본보기 | `android/app/src/main/assets/privacy.md`와 `licences.txt`, `LicencesScreen.kt`, `SettingsScreen.kt` |
| 다 됐다고 보는 기준 | 두 글이 끝까지 넘어가고 앱이 꺼지지 않는다(이름이 같은 항목이 둘 있어도). 앱에 든 꾸러미마다 이름, 버전, 사용권이 있다. 남에게 줄 앱에는 `[문의처]`가 남아 있지 않다 |
| 시험 | `tests/test_phone_app.py`의 `PackagesTests`처럼, `uv.lock`에서 아이폰에 들어가는 꾸러미와 그 버전을 글과 견주는 Python 시험. `SelfTest.swift`에서 두 화면을 열고 끝까지 넘긴다 |

안내 문장은 안드로이드와 같습니다: "박스 스캔은 개인이 만든 비공식 앱입니다. 포켓몬 GO를 운영하는 Scopely, 포켓몬컴퍼니, 닌텐도와 관계가 없고 이들이 승인한 앱이 아닙니다. 포켓몬과 포켓몬 GO는 각 권리자의 상표입니다."

**개인정보처리방침에서 아이폰만 다른 것**

- 화면은 늘 전체를 받습니다. 스캔하는 동안 연 다른 앱과 알림도 사진으로 남습니다.
- 고른 영상은 앱 안에 사본을 만들어 읽고, 다 읽으면 지웁니다.
- 스캔 파일은 `파일` 앱의 `나의 iPhone › 박스 스캔`에서 보입니다.
- 아이폰의 백업(iCloud, 컴퓨터)에 박스와 스캔이 들어갑니다. 안드로이드는 클라우드에 넣지 않으므로 그 문장을 그대로 옮기면 틀립니다.
- 글자는 Apple의 Vision이 이 아이폰 안에서 읽습니다. ML Kit, WebView, Play 서비스 이야기는 뺍니다.
- 권한은 화면 공유(스캔할 때마다 iOS의 창)뿐입니다. 인터넷에서 받는 사이트는 안드로이드와 같습니다.

**사용권 글에서 아이폰만 다른 것**

- certifi가 더 있습니다. MPL 2.0이라, 앱처럼 실행하는 모양으로 나눠 줄 때는 소스를 어디서 받을 수 있는지도 알려야 합니다(MPL 3.2). certifi의 PyPI 주소를 적습니다. 다른 꾸러미는 안드로이드의 글에 있는 것과 같습니다.
- Python은 3.15입니다. 함께 들어가는 소프트웨어(OpenSSL, libffi, expat, zlib 등)의 사용권은 [Python 문서의 목록](https://docs.python.org/3.15/license.html)에서, 앱에 실제로 든 모듈(`BoxScan.app/Frameworks`)에 맞춰 고릅니다. 그 목록도 다 적은 것은 아니라고 돼 있습니다.
- Chaquopy, AndroidX, ML Kit, Kotlin은 뺍니다.

### 4.9 웹 화면의 글씨 크기

| | |
| --- | --- |
| 파일 | `WebScreen.swift`의 `WebTab`: 화면이 열릴 때와 글씨 크기가 바뀔 때(`UIContentSizeCategory.didChangeNotification`) 웹 화면에 크기를 알린다. `AppTabs.swift:122`: 위쪽 고르기 단추의 폭 190이 큰 글씨에서 모자라지 않게 한다 |
| 방법 | 글자만 키우는 CSS `-webkit-text-size-adjust`를 먼저 해 본다. 안드로이드의 `textZoom`과 같은 뜻이다. `WKWebView.pageZoom`은 그림과 칸까지 화면 전체를 키운다 |
| 본보기 | `WebTab.kt`의 `textZoom` |
| 다 됐다고 보는 기준 | 아이폰의 글씨를 크게 하면 박스와 배틀의 글씨도 커진다. 열려 있던 화면도 따라 바뀐다. 가장 큰 크기에서도 잘려서 못 읽는 곳이 없다 |
| 시험 | 6.4의 사진. 박스, 레이드, 확인 화면 |

### 4.10 박스 없이 게임 데이터만 든 앱

| | |
| --- | --- |
| 파일 | `ios/python.sh`: `--game DATA`를 더하고 `harness/phone_seed.py game`을 부른다. 40~74행의 선택지와 물음, 122~130행의 만들기를 고친다. 지금은 게임 데이터만 준비돼 있어도 "내 박스의 사본"이라고 묻는다 |
| | `Program.swift:108`: 프로필이 하나도 없으면 첫 프로필 `내 박스`를 만든다. 지금은 프로필 이름이 빈 채로 화면을 열려고 한다 |
| | `TrialView.swift:99`: 지어낸 것이 아니면 모두 "내 박스"라고 적는 문구 |
| 본보기 | `android/app/build.gradle.kts`의 `gameData`, `Program.kt`의 `loadProfiles` |
| 다 됐다고 보는 기준 | 1.5의 표 셋째 줄처럼 나온다. 새로 깐 앱이 빈 박스로 열리고, 직접 추가와 백업 되돌리기, 추천이 된다. 목록도 받는다 |
| 시험 | 5.2의 명령에서 준비만 `--game data`로 바꾼다. 전에 깐 앱은 먼저 지운다: `xcrun simctl uninstall "$SIM_UDID" app.boxscan.phone` |

### 4.11 번들 ID를 한 곳에서 정하기

`project.pbxproj`의 네 줄(372, 397, 416, 435)에 `app.boxscan.phone$(DEVELOPMENT_TEAM)`이 되풀이됩니다. 프로젝트 설정에 `BOXSCAN_ID = "app.boxscan.phone$(DEVELOPMENT_TEAM)"` 하나를 두고, 앱은 `$(BOXSCAN_ID)`, 다이내믹 아일랜드 쪽은 `$(BOXSCAN_ID).live`로 바꿉니다. 그러면 앱스토어용은 명령에 `BOXSCAN_ID=정한이름`만 붙이면 됩니다(7.3).

```sh
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -showBuildSettings BOXSCAN_ID=app.example.test | grep PRODUCT_BUNDLE_IDENTIFIER
```

- **통과:** `app.example.test`가 나오고, `BOXSCAN_ID`를 빼면 전과 같은 이름이 나옵니다.

### 4.12 개인정보 파일

9장에 있습니다.

### 4.13 만든 앱을 검사하는 스크립트

`ios/check_app.py`입니다. 무엇을 보는지는 8.2에 있습니다.

### 4.14 자체 시험에 더할 것

- `SelfTest.swift`: `attend`(4.1), 멈추기(4.3), 큰 파일의 메모리(3.2), 새 화면 둘(4.8).
- `simulator-test.sh:22`: 앱 이름이 `app.boxscan.phone`으로 고정돼 있어, Xcode에서 팀을 고른 뒤에는 앱을 찾지 못합니다. 빌드한 앱에서 읽게 합니다: `/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$APP/Info.plist"`.
- 다 됐다고 보는 기준: 6.2가 팀을 고르기 전과 뒤에 모두 끝까지 갑니다.

### 4.15 목록을 Swift로 받기 (필요할 때만)

5.1의 (나)입니다. 실제 아이폰의 모바일 데이터에서 목록을 받지 못하거나, 앱스토어에 올리기로 했을 때 만듭니다.

## 5. 목록 저절로 받기와 추천 미리 계산

무엇을 언제 받는지는 [data-sources.md](data-sources.md#목록을-저절로-새로-받기)에, 화면에서 어떻게 보이는지는 [android-app.md](android-app.md) 9.1에 있습니다. 두 가지 모두 함께 쓰는 Python과 웹 화면에 있어서 아이폰 앱에도 이미 들어갑니다. **아이폰에서는 한 번도 돌려 보지 않았습니다.**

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

*Mac에서 확인 전.* 지어낸 박스로 만든 앱은 목록을 받지 않으므로 내 박스로 만듭니다. 내 박스가 든 앱은 이 Mac의 시뮬레이터에만 둡니다.

보스 목록은 3시간이 지나면 저절로 받습니다. 그래서 목록을 일부러 옛것으로 바꾸고 보스 하나를 빼는 작은 도구를 먼저 만듭니다. Mac의 `data` 폴더는 건드리지 않습니다. 이 도구가 하는 일은 Windows에서 목록의 사본으로, 인터넷 없이 해 봤습니다.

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
sh ios/python.sh --data data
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

빌드는 경고만 내고 끝나고, 마지막 줄에 `app.boxscan.phone: 12345`처럼 켜진 앱의 번호가 나옵니다. Xcode에서 팀을 고른 뒤라면 앱 이름 뒤에 팀 번호가 붙으니 이 장의 `app.boxscan.phone`을 모두 그 이름으로 바꿉니다. 이제 앱에서 `배틀`을 열고 1분 뒤에 봅니다.

```sh
. ~/boxscan-check/simulator.env
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
cat "$D/lists.json"
cat "$D/raid-bosses/current"
ls "$D/downloads"
```

- **나와야 하는 것:** `lists.json`의 `bosses`에 새 `version`과 방금의 `checked_at`(세계 표준시라 한국보다 9시간 이르다). `current`가 `20261201…`이 아닌 새 이름. `downloads`에 파일 몇 개. 배틀 화면에 `보스 목록 방금 확인`이나 `1분 전 확인`과, 뺐던 보스.
- **통과:** 위의 네 가지가 모두 맞고 `lists.json`에 `error`가 없습니다. 이벤트도 3시간이 지났으면 같습니다. 리서치(12시간), 출시 목록(24·72시간)은 오래되지 않았으면 줄이 없을 수 있습니다.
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
- **통과:** 그동안 펼쳐 둔 카드와 보던 자리가 그대로입니다.
- **안 되면:** 다른 탭에 갔다 오면 바뀌는지 봅니다. 그때만 바뀌면 웹 창이 화면을 숨은 것으로 여기는 것입니다. 1분마다 묻는 코드는 `boxscan/server/web/lists.js`에 있습니다.

**시뮬레이터에서 받아진 것이 아이폰에서도 받아진다는 증거는 아닙니다.** 시뮬레이터의 앱은 Mac의 파일을 볼 수 있어 Mac의 인증서를 찾았을 수도 있습니다. 실제 아이폰에서 한 번 더 봅니다(11장).

### 5.3 새로 받은 목록이 다음 빌드의 옛 목록으로 덮이지 않는지

*Mac에서 확인 전.* 새로 만든 앱을 넣으면 게임 데이터와 목록이 그 앱에 든 것으로 바뀝니다(`DataFolder.swift:110`). 그다음 Python이 켜지면서, 아이폰이 스스로 받은 목록이 더 새것이면 받아 둔 원본(`downloads`)에서 되살립니다(`sources.restore`). Python 쪽은 시험(`tests/test_sources.py`)이 봅니다.

5.2를 마친 상태에서, 옛 목록이 든 앱을 새로 만들어 위에 넣습니다.

```sh
. ~/boxscan-check/simulator.env
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
echo "넣기 전: $(cat "$D/raid-bosses/current")"
sh ios/python.sh --data data
uv run --locked python ~/boxscan-check/older.py ios/python-build/seed/raid-bosses
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -configuration Release \
  -destination "platform=iOS Simulator,id=$SIM_UDID" -derivedDataPath ~/boxscan-check/mine -quiet build
xcrun simctl terminate "$SIM_UDID" app.boxscan.phone
xcrun simctl install "$SIM_UDID" ~/boxscan-check/mine/Build/Products/Release-iphonesimulator/BoxScan.app
xcrun simctl launch "$SIM_UDID" app.boxscan.phone
sleep 20
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
echo "넣은 뒤: $(cat "$D/raid-bosses/current")"
grep '"made"' "$D/seed.json"
```

- **나와야 하는 것:** `넣기 전`과 `넣은 뒤`의 이름이 같고, `made`는 방금 만든 시각(세계 표준시)입니다.
- **통과:** 두 이름이 같습니다. `made`가 방금이 아니면 새 데이터가 들어가지 않은 것이라 이 시험으로 알 수 없습니다.
- **안 되면:** 두 이름이 다르면 되살리지 못한 것입니다. 인터넷이 되면 곧 새로 받으므로 `20261201…`이 아니라 방금 시각의 이름일 수도 있습니다. `$D/downloads`와 `$D/lists.json`이 남아 있는지 보고, 사라졌으면 `DataFolder.swift`가, 남아 있으면 `sources.restore`가 원인입니다.

### 5.4 어디에 접속하는지, 인터넷이 없을 때

시뮬레이터에는 비행기 모드가 없고, Mac의 Wi-Fi를 끄면 Claude 세션도 끊깁니다. 비행기 모드와 모바일 데이터는 실제 아이폰에서 봅니다(11장).

앱이 어디에 접속하는지는 시뮬레이터에서 볼 수 있습니다. *Mac에서 확인 전.* `배틀`에서 `갱신`을 누르고 바로 여러 번 실행합니다.

```sh
lsof -nP -i -a -c BoxScan
```

- **나와야 하는 것:** 잠깐 HTTPS(443) 연결이 보이고 곧 사라집니다. `LISTEN`은 없습니다.
- **통과:** 연결한 주소가 목록이 있는 네 곳(`pokemon-go-api.github.io`, `raw.githubusercontent.com`, `leekduck.com`, `bulbapedia.bulbagarden.net`)의 것입니다.
- **안 되면:** 다른 주소가 있으면 무엇이 접속했는지 알 때까지 남에게 주지 않습니다. WebKit은 이름이 다른 프로세스(`com.apple.WebKit.…`)로 돌므로 그것도 함께 봅니다.

### 5.5 미리 계산 보기

*Mac에서 확인 전.* 4.1을 만든 뒤에 합니다. 5.2의 앱을 켜고 `스캔` 탭에서 가만히 둡니다. 박스나 보스 목록이 바뀐 뒤 앱을 켜 둔 채 20초쯤 지나면 지금 열린 보스를 하나씩 계산해 저장합니다. 안드로이드의 가상 휴대폰에서는 보스 17마리에 62초가 걸렸습니다([phone-apps.md](phone-apps.md) 8.10). 계산할 때마다 저장한 파일이 늘어납니다.

```sh
. ~/boxscan-check/simulator.env
D="$(xcrun simctl get_app_container "$SIM_UDID" app.boxscan.phone data)/Library/Application Support/data"
ls "$D/raid-bosses/cache" | wc -l
```

- **나와야 하는 것:** 1분 간격으로 실행하면 숫자가 늘다가 멈춥니다.
- **통과:** 멈춘 뒤 `배틀`을 열면 카드가 계산을 기다리지 않고 나옵니다. 숫자가 느는 동안에도 박스 화면은 1초 안에 열리고, `다른 보스 계산`으로 연 보스가 평소보다 눈에 띄게 늦지 않습니다. 스캔을 시작하면 멈추는 것은 시뮬레이터에서 볼 수 없어 4.1의 시험으로 봅니다.
- **안 되면:** 숫자가 그대로면 지어낸 박스로 만든 앱인지, 4.1의 `attend`가 `true`를 돌려주는지 봅니다.

## 6. 시뮬레이터 시험

### 6.1 판독 규칙과 파일

```sh
(cd ios/ScanCore && DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer swift test)
```

- **나와야 하는 것:** 끝에 `Executed 47 tests, with 0 failures`. 2026-12-28에 사용자의 Mac에서 36개, 그 뒤 녹화 읽기의 시험 11개가 더해져 GitHub의 Mac에서 47개가 돌았습니다(실행 번호 `52372635833`).
- **통과:** 실패가 없고, 이 Mac에서는 건너뛴 것도 없습니다. GitHub에서는 Apple Vision을 쓰는 둘(`testAppleVisionReadsTheSame`, `testAppleVisionReadsItToo`)을 건너뜁니다.
- **안 되면:** `skipped`의 까닭은 바로 앞줄에 있습니다. 규칙이 다르다고 나오면 [iphone-app.md](iphone-app.md) 4장의 "규칙이 두 벌인 이유와 맞추는 방법"을 봅니다.

### 6.2 앱의 자체 시험

지어낸 박스로 앱을 만들어 사람이 쓰듯 한 바퀴 돕니다. 켜기, 추천, 스캔 확인과 저장, 녹화 읽기, 프로필, 모든 화면, 그리고 다른 박스로 만든 앱을 위에 깔아도 박스가 남는지까지 봅니다. **그 시뮬레이터에 있던 박스 스캔 앱은 데이터와 함께 지워집니다.** Claude 세션은 오래 걸리는 명령이니 뒤에서 돌립니다.

```sh
sh ios/python.sh --made-up
bash ios/simulator-test.sh ~/boxscan-check/first
```

- **나와야 하는 것:** GitHub에서 2026-12-28의 앱으로 나온 것에서 추렸습니다. 시간은 Mac마다 다릅니다.

  ```text
  simulator: iPhone 17, iOS 27.…
  frameworks: 55 (Python itself and one for each binary module)
  packages: anyio-4.16.0 certifi-2026.10.23 et_xmlfile-2.0.0 …
  SELFTEST python 3.15.3 loading … preparing … compiled false home /p/… made-up true seed 300 box 300
  SELFTEST runs 200:… 200:… 200:… party 6 memory …MB
  SELFTEST refresh 502 …
  SELFTEST large 413 휴대폰 앱은 이렇게 큰 파일을 받지 않습니다.
  SELFTEST scan of 2: box 300 -> 301, 2마리 중 1마리 저장
  SELFTEST recording 720×1560 of 18.00 s read in … s: 6 pictures, 0 not read, 2 Pokémon, 영상이 끝남
  SELFTEST page box letters … problems []
  SELFTEST DONE
  the first build's data is still on the simulator
  ```

- **통과:** 명령이 0으로 끝나고, `SELFTEST DONE`이 네 번 나오고, `packages`에 `certifi`가 있습니다. `~/boxscan-check/first`에 화면 사진이 열일곱 장 있습니다.
- **안 되면:**

| 나온 글 | 할 일 |
| --- | --- |
| The trial's data is not the made-up one | `sh ios/python.sh --made-up`을 먼저 한다 |
| this Mac has no iOS simulator | 1.3을 본다 |
| `error: Python 준비가 안 됐습니다` 또는 `준비해 둔 Python이나 패키지가 지금 코드와 다릅니다` | `sh ios/python.sh --made-up`을 다시 한다 |
| SELFTEST FAILED … | 뒤에 까닭이 있다. `selftest.txt`와 마지막 사진을 함께 본다 |
| 앱을 찾지 못한다 | Xcode에서 팀을 고른 뒤라면 앱 이름 뒤에 팀 번호가 붙는다(4.14). 그 변경을 잠시 되돌리거나 4.14를 먼저 한다 |

녹화의 줄이 `Apple Vision cannot read here`이면 앱이 아니라 그 Mac의 문제입니다. 사용자의 Mac에서는 나오지 않아야 합니다.

### 6.3 화면마다 볼 것

자체 시험은 스크립트 오류와 저장된 값을 보고, 보기 좋은지는 보지 않습니다. 사진을 하나씩 열어 봅니다. 지어낸 앱에는 보스 목록과 일정이 없으므로 `raid`, `max`, `events`, `research`는 5.2의 앱에서도 봅니다. 누르는 일은 `simctl`로 되지 않습니다. 사용자가 누르거나 `SelfTest.swift`에 더합니다.

| 화면 | 사진 | 볼 것 |
| --- | --- | --- |
| 첫 화면 | `home.png` | `스캔 시작`이 늘 아래에 있다. `녹화한 영상에서 읽기`가 있다 |
| 설정 | 없음 | 문구(4.2). 새로 만든 줄 둘과 비공식 안내(4.8) |
| 추천 계산 시험 | `trial.png` | 세 번의 시간. 문구(4.2) |
| 추천 | `battle.png`, `party.png` | 파티 6마리. 잘린 글자가 없다 |
| 레이드 | `raid.png`, 5.2의 앱 | `보스 목록 방금 확인`, `갱신`(2026-12-29에 새로 보인다). 받는 동안 펼친 카드가 닫히지 않는다 |
| 맥스배틀 | `max.png`, 5.2의 앱 | 위와 같다 |
| 이벤트, 리서치 | `events.png`, `research.png`, 5.2의 앱 | 화면 아래 출처 안내에 앱에서 못 하는 일이 없다 |
| 박스 | `box.png` | 이름과 숫자가 잘리지 않는다 |
| 목표, 순위 | `growth.png`, `rankings.png` | 열린다. `목표` 위쪽에 `육성 목록 뽑기`가 있다. 지어낸 앱에는 강화 비용과 보스가 없어, 누르면 까닭을 말한다. 뽑아지는 것은 5.2의 앱에서 본다(6.6) |
| 스캔 확인 | `waiting.png`, `review.png`, `saved.png` | 두 마리, 근거 사진, `2마리 중 1마리 저장` |
| 녹화 읽기 | `recorded.png` | 다른 탭에 있으면 끌려가지 않고 `스캔` 탭에 숫자가 붙는다 |
| 프로필, 공유 | `profiles.png`, `share.png` | 이름이 보인다. iOS의 공유 창이 뜬다 |

### 6.4 어두운 화면, 큰 글씨, 작은 화면

*Mac에서 확인 전.* 값의 이름이 맞지 않으면 `xcrun simctl ui`만 실행해 도움말을 봅니다. 5.2의 앱을 켜고 박스 탭을 연 뒤에 합니다.

```sh
. ~/boxscan-check/simulator.env
xcrun simctl ui "$SIM_UDID" appearance dark
xcrun simctl ui "$SIM_UDID" content_size accessibility-extra-large
sleep 2
xcrun simctl io "$SIM_UDID" screenshot ~/boxscan-check/large-dark.png
xcrun simctl ui "$SIM_UDID" appearance light
xcrun simctl ui "$SIM_UDID" content_size large
```

- **나와야 하는 것:** 어두운 바탕에 큰 글씨인 사진. 4.9를 만들기 전에는 웹 화면의 글씨가 그대로입니다.
- **통과:** 읽지 못하게 잘리거나 겹친 곳이 없습니다. 같은 것을 화면이 작은 iPhone SE에서도 봅니다.
- **안 되면:** 웹 화면이면 `boxscan/server/web/style.css`에서, 앱이 그린 화면이면 그 Swift 파일에서 고칩니다.

### 6.5 업데이트로 깔아도 박스가 남는지

6.2의 뒷부분이 스스로 봅니다: 박스가 120마리인 앱을 위에 깔아도 301마리가 남습니다. 내 박스로 만든 앱에서는 5.3을 하면서 설정의 `박스 n마리`가 앞뒤로 같은지 봅니다. 줄었으면 바로 멈추고 `DataFolder.swift`를 봅니다. 박스가 사라지는 결함은 다른 무엇보다 먼저 고칩니다.

### 6.6 육성 목록 뽑기

2026-12-29에 만든 기능입니다([growth-list.md](growth-list.md)). 함께 쓰는 Python과 웹 화면에만 있어 `ios/`는 고치지 않았습니다. **아이폰에서는 돌려 보지 않았습니다.** 실제 게임 데이터와 박스가 든 앱(5.2)으로 봅니다.

| 볼 것 | 어떻게 | 통과 |
| --- | --- | --- |
| 뽑아진다 | `육성`에서 `육성 목록 뽑기` | 항목이 하나씩 나오고 `다 뽑았습니다`. 같은 박스면 컴퓨터에서 뽑은 것과 같다 |
| 취소 | 도는 동안 `취소` | 1초 안에 멈추고, 나온 항목은 남는다. 4.3을 만들지 않았어도 된다. 목록은 웹 화면이 직접 멈춘다 |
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

방법은 [iphone-app.md](iphone-app.md) 2장 그대로입니다. ▶도 Release로 만들므로 따로 출시용을 만들 필요가 없습니다. 여기서는 먼저 할 것과 조심할 것만 적습니다. *Mac에서 확인 전*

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

먼저 끝나 있어야 하는 것: 3장, 4.3~4.13, 9장, 실제 아이폰 시험(11장), 12.6에서 사용자가 정한 것. 계정 가입, 결제, 제출은 사용자가 합니다. `-allowProvisioningUpdates`는 사용자의 계정에 인증서와 App ID를 만들 수 있으니 **실행하기 전에 사용자에게 묻습니다.** *Mac에서 확인 전*

```sh
sh ios/python.sh --game data
mkdir -p ~/boxscan-release
xcodebuild -project ios/BoxScan.xcodeproj -scheme BoxScan -destination generic/platform=iOS \
  -archivePath ~/boxscan-release/BoxScan.xcarchive \
  DEVELOPMENT_TEAM=팀번호 BOXSCAN_ID=정한이름 -allowProvisioningUpdates archive
```

- **나와야 하는 것:** 끝에 `** ARCHIVE SUCCEEDED **`. 서명 없는 빌드에서는 GitHub의 Mac이 중간에 `error: the following command failed with exit code 0 but produced no further output`이라고 하고도 성공했습니다. 마지막 줄로 판단합니다.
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
2. 프로필마다 `설정 › 백업과 복원`에서 백업을 받아 `파일`과 컴퓨터 두 곳에 둡니다. 스캔 사진 칸은 비웁니다.
3. 맥스배틀 화면에서 직접 고친 등급을 적어 둡니다. 백업 파일에 들어가지 않습니다.
4. 새 앱을 넣습니다. **옛 앱은 지우지 않습니다.** 이름과 아이콘이 같으니 옛 앱을 다른 화면으로 옮겨 둡니다.
5. 새 앱에 프로필을 만들고 하나씩 복원합니다.
6. 프로필마다 `박스 n마리`가 옛 앱과 같은지 봅니다. 맥스배틀 등급과 설정을 다시 고릅니다.
7. 모두 맞으면 사용자가 옛 앱을 지웁니다.

- **통과:** 프로필마다 마릿수가 같고, 아무 포켓몬이나 셋을 골라 CP와 IV가 같습니다.
- **안 되면:** 옛 앱이 그대로 있으니 백업을 다시 받습니다. 하나라도 다르면 옛 앱을 지우지 않습니다.

**앱스토어용 번들 ID**는 App Store Connect에 앱을 만들기 전에 정합니다. 첫 빌드를 올린 뒤에는 바꿀 수 없습니다([Apple](https://developer.apple.com/documentation/xcode/preparing-your-app-for-distribution), 원문). **무료 팀으로는 그 ID로 한 번도 빌드하지 않습니다.** 무료 팀이 등록한 ID는 스스로 풀 수 없고, Apple 엔지니어의 답은 기다리거나 다른 ID를 쓰라는 것이었습니다([포럼](https://developer.apple.com/forums/thread/843925), 원문). 이름은 사용자가 정하고, 게임 이름은 넣지 않습니다. 4.11을 하면 명령에 `BOXSCAN_ID=정한이름`으로 줄 수 있습니다.

앱스토어용 앱도 옛 앱과는 다른 앱이므로, 내 아이폰에서 옮겨 갈 때 위의 순서를 한 번 더 합니다.

### 7.4 버전 올리기

`project.pbxproj`의 `MARKETING_VERSION`(313, 341행)이 사용자에게 보이는 이름이고 지금 0.1.0입니다. `CURRENT_PROJECT_VERSION`(304, 333행)은 올릴 때마다 키우는 숫자이고 지금 1입니다. 두 곳(Debug, Release)을 같게 고칩니다. 앱과 다이내믹 아일랜드 쪽이 함께 바뀝니다.

## 8. 만든 앱 확인

### 8.1 지금 손으로 보기

*Mac에서 확인 전.* `APP`에 볼 앱을 적습니다. `.ipa`는 `unzip -q BoxScan.ipa -d ~/boxscan-release/opened`로 풀면 `opened/Payload/BoxScan.app`에 있습니다. 서명은 내보낼 때 새로 하므로 마지막에는 `.ipa`를 봅니다.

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
echo "⑨ 소켓 서버"; find "$APP" -type d -name uvicorn
echo "⑩ 짝 없는 모듈"; find "$APP" -name '*.fwork' | while read -r f; do [ -e "$APP/$(cat "$f")" ] || echo "$f"; done
echo "⑪ 크기(MB)"; du -sm "$APP"
```

| | 남에게 줄 앱의 통과 | 안 되면 |
| --- | --- | --- |
| ① 데이터 | `"made_up": false`, `"box": 0`, `find`가 아무것도 내지 않는다 | **주지 않는다.** 1.4부터 다시 한다 |
| ② 서명 | `valid on disk`와 `satisfies its Designated Requirement` | 어느 파일인지 나온다. 모듈의 프레임워크이면 `ios/embed-python.sh`를 본다 |
| ③ 권한 | 앱 이름과 팀뿐이다. `get-task-allow`가 없거나 `false`다 | `true`이면 개발용 서명이다. 내보낸 `.ipa`를 보고 있는지 확인한다 |
| ④ 프로필 | 앱스토어용이면 `ProvisionedDevices`가 없다 | 내보낼 때 고른 방법을 다시 본다 |
| ⑤ 정보 | 정한 번들 ID, 올린 버전, `박스 스캔`, 화면 문구, 백그라운드는 `audio`와 `screen-capture` 둘뿐 | `Info.plist`와 `project.pbxproj` |
| ⑥ 개인정보 파일 | 앱의 바로 아래에 하나, 9장에서 넣은 프레임워크마다 하나 | 9장 |
| ⑦ 프로세서 | `arm64` | `-destination`을 본다 |
| ⑧ 시험 코드 | `0`. 견줄 것: 6.2가 만든 앱에서는 1 이상이다 | 시험 조건(`SELFTEST`)이 켜진 채 만든 것이다. 다시 만든다 |
| ⑨ 소켓 서버 | 아무것도 없다 | `ios/python.sh`의 `--prune uvicorn` |
| ⑩ 짝 없는 모듈 | 아무것도 없다 | Python이 그 모듈을 쓸 때 실패한다. 다시 빌드한다 |
| ⑪ 크기 | 50 MB 안팎. 2026-12-28에 지어낸 데이터로 46 MB, 묶으면 14 MB였다(GitHub, 서명 없이). 게임 데이터는 거기에 2 MB쯤 더한다 | 크게 다르면 `du -sm "$APP"/*`로 무엇이 큰지 본다 |

내 아이폰에 ▶로 넣은 앱은 ①이 내 박스이고 ③이 `true`인 것이 맞습니다.

### 8.2 스크립트로 만들기 (`ios/check_app.py`)

`android/check_app.py`를 본보기로 삼습니다. `.app`, `.xcarchive`, `.ipa`를 받고, 본 것을 한 줄씩 적고, 문제가 있으면 `문제: …`를 적고 1로 끝납니다. `--store`를 붙이면 남에게 줄 앱의 기준으로 봅니다.

| 보는 것 | 문제로 보는 때 |
| --- | --- |
| 누구의 데이터인가 | `--store`인데 지어낸 것이거나, `*.sqlite3`·`profiles.json`·`sprites`가 있다 |
| 목록이 얼마나 오래됐나 | 만든 때를 적기만 한다. 앱이 스스로 새로 받는다 |
| `Info.plist` | 화면 문구가 없다. 백그라운드가 정해 둔 둘과 다르다. 번들 ID가 `app.boxscan.phone팀번호` 꼴인데 `--store`다 |
| 서명 | `codesign --verify`가 실패한다. `--store`인데 `get-task-allow`가 `true`이거나 기기 목록이 있다 |
| 개인정보 파일 | 앱의 것이 없다. `_ssl`이나 `_hashlib`이 있는데 그 프레임워크에 없다. 형식이 틀리다(`plistlib`로 연다) |
| 시험 코드 | 실행 파일에 `SELFTEST request`가 있다 |
| 안에 든 것 | `uvicorn`이 있다. 짝 없는 `.fwork`가 있다. arm64가 아니다 |
| 글 | `--store`인데 `privacy.md`에 `[문의처]`가 남아 있다. `licences.txt`에 앱에 든 꾸러미가 빠졌다 |
| 크기 | 적기만 한다 |

- **다 됐다고 보는 기준:** `--game`으로 만든 앱은 통과하고, `--data`로 만든 앱과 `--made-up`으로 만든 앱은 `--store`에서 까닭을 대고 1로 끝납니다.
- **시험:** 폴더만으로 볼 수 있는 것(데이터, 글, 개인정보 파일)은 지어낸 폴더로 Python 시험을 씁니다. 서명은 Mac에서만 봅니다. GitHub 검사의 서명 없는 빌드에도 한 번 돌립니다.

## 9. 개인정보 파일 (`PrivacyInfo.xcprivacy`)

정해진 몇 가지 기능(파일 시각, 켜진 뒤의 시간, 남은 저장 공간, 앱 설정)을 쓰는 앱은 까닭을 적은 파일이 있어야 합니다. 없으면 App Store Connect가 받지 않습니다([Apple](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api), 원문). **그 기능을 쓰는 실행 파일이나 라이브러리마다 자기 폴더에 하나씩** 있어야 합니다. Python의 모듈은 하나하나가 따로 프레임워크이므로 거기에도 해당합니다. 내 아이폰에만 넣을 때는 필요 없습니다.

지금 `ios/`에는 이 파일이 하나도 없습니다. 아래는 모두 *Mac에서 확인 전*입니다.

### 9.1 먼저 볼 것

python.org가 나눠 주는 Python에 이미 들어 있는지 봅니다. CPython 저장소의 3.15에는 없었습니다(2026-12-29).

```sh
find ios/Python.xcframework -name '*.xcprivacy'
```

- **나와야 하는 것:** 아마 아무것도 나오지 않습니다.
- **통과:** 나온 것이 있으면 어느 모듈의 것인지 적어 두고, 9.3에서 그 모듈은 뺍니다.

### 9.2 앱의 것

`ios/BoxScan/PrivacyInfo.xcprivacy`로 저장합니다. 그 폴더에 두면 저절로 앱에 들어갑니다. Swift 코드가 앱 설정을 읽고 쓰는 곳은 `Program.swift:112`, `122`와 `ScanModel.swift:54`~`56`, `382`, `387`입니다. `CA92.1`은 자기 앱의 설정만 읽고 쓴다는 뜻입니다.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>NSPrivacyTracking</key>
	<false/>
	<key>NSPrivacyTrackingDomains</key>
	<array/>
	<key>NSPrivacyCollectedDataTypes</key>
	<array/>
	<key>NSPrivacyAccessedAPITypes</key>
	<array>
		<dict>
			<key>NSPrivacyAccessedAPIType</key>
			<string>NSPrivacyAccessedAPICategoryUserDefaults</string>
			<key>NSPrivacyAccessedAPITypeReasons</key>
			<array>
				<string>CA92.1</string>
			</array>
		</dict>
	</array>
</dict>
</plist>
```

```sh
plutil -lint ios/BoxScan/PrivacyInfo.xcprivacy
```

- **통과:** `OK`가 나오고, 빌드한 앱의 바로 아래에 같은 이름의 파일이 있습니다(8.1의 ⑥).
- **안 되면:** 앱에 없으면 Xcode의 왼쪽 목록에서 파일을 눌러 `Target Membership`에 `BoxScan`이 있는지 봅니다.

### 9.3 Python의 것

**OpenSSL이 든 두 모듈.** OpenSSL은 Apple이 개인정보 파일을 요구하는 라이브러리 목록에 있습니다([Apple](https://developer.apple.com/support/third-party-SDK-requirements/), 원문). Python에서는 `_ssl`과 `_hashlib`에 들어 있습니다. Python의 빌드 스크립트는 모듈 옆에 놓인 파일을 그 프레임워크로 옮겨 줍니다. 이름은 모듈 파일 이름의 **첫 점 앞까지**입니다: `_ssl.cpython-315-….so` 옆에 `_ssl.xcprivacy`.

- 내용은 9.2와 같은 틀에, 종류를 `NSPrivacyAccessedAPICategoryFileTimestamp`로, 까닭을 `C617.1`(앱 안의 파일)로 바꾼 것입니다. 아이폰용 Python을 나눠 주는 [BeeWare](https://raw.githubusercontent.com/beeware/Python-Apple-support/main/patch/Python/OpenSSL.xcprivacy)가 OpenSSL에 쓰는 것과 같습니다.
- 파일 하나를 `ios/OpenSSL.xcprivacy`로 두고, `ios/python.sh`가 Python을 푼 뒤(114행 다음) `lib-dynload`의 `_ssl.*.so`와 `_hashlib.*.so` 옆에 `_ssl.xcprivacy`, `_hashlib.xcprivacy`로 복사하게 합니다. 아이폰용과 시뮬레이터용 폴더에 모두 둡니다.
- 21행의 `TRIMMED`를 `3`으로 올립니다. 그래야 이미 풀어 둔 Python도 새로 풉니다.

**Python 자신과 다른 모듈.** 어느 것이 그 기능을 쓰는지는 만든 앱에서 찾습니다.

```sh
APP=~/boxscan-check/mine/Build/Products/Release-iphonesimulator/BoxScan.app
for f in "$APP/BoxScan" "$APP"/Frameworks/*.framework/* "$APP"/PlugIns/*.appex/*; do
  [ -f "$f" ] && file "$f" | grep -q Mach-O || continue
  found=$(nm -u "$f" 2>/dev/null | awk '{print $NF}' | grep -xE '_(stat|fstat|lstat|fstatat|getattrlist|fgetattrlist|getattrlistat|getattrlistbulk|statfs|statvfs|fstatfs|fstatvfs|mach_absolute_time)(\$INODE64)?' | sort -u | tr '\n' ' ')
  [ -n "$found" ] && echo "$(basename "$f"): $found"
done
```

- **나와야 하는 것:** `Python`에는 여러 개가, 몇몇 모듈에는 한두 개가 나올 것으로 봅니다.
- **통과:** 이름이 나온 것마다 아래 표의 까닭을 적은 파일이 그 프레임워크 안에 있습니다. `Python`은 `Python.xcframework`의 `Python.framework` 안에 `PrivacyInfo.xcprivacy`를 두고, 모듈은 위와 같이 옆에 둡니다.
- **안 되면:** `Validate App`(7.2)이 빠진 것을 이름으로 알려 줍니다. 그것을 더합니다.

| 나온 이름 | 종류 | 까닭 |
| --- | --- | --- |
| `_stat`, `_fstat`, `_lstat`, `_fstatat`, `_getattrlist` 등 | `NSPrivacyAccessedAPICategoryFileTimestamp` | `C617.1`: 앱 안의 파일 |
| `_statfs`, `_statvfs`, `_fstatfs`, `_fstatvfs` | `NSPrivacyAccessedAPICategoryDiskSpace` | `E174.1`: 쓸 자리가 있는지 |
| `_mach_absolute_time` | `NSPrivacyAccessedAPICategorySystemBootTime` | `35F9.1`: 앱 안에서 걸린 시간 |

`BoxScan`에 `_mach_absolute_time`이 나오면 9.2의 파일에도 더합니다. Swift 코드는 켜진 뒤의 시간을 `DispatchTime`(`ScanWriter.swift:235`, `ScanRunner.swift:61`)과 `CMClockGetHostTimeClock`(`StatusWindow.swift:103`)으로 읽는데, 이 이름들은 Apple의 목록에서 읽은 부분에 없었습니다.

### 9.4 앱스토어의 개인정보 항목

기기 안에서만 다루는 데이터는 적지 않아도 됩니다. 목록을 받을 때 그 사이트가 보는 IP 주소도, 받은 쪽이 보관하지 않고 요청에 답하는 데만 쓰면 적지 않아도 된다고 합니다([Apple](https://developer.apple.com/app-store/app-privacy-details/), 원문). 남의 사이트가 보관하는지는 우리가 알 수 없으니 내기 전에 그 쪽을 한 번 더 읽습니다. 개인정보처리방침의 웹 주소는 있어야 합니다.

## 10. 속도와 발열

안드로이드 값은 이 Windows PC의 가상 휴대폰에서 2026-12-29에 실제 박스의 사본(936마리)으로 잰 것입니다([android-app.md](android-app.md) 8.3). `*`는 지어낸 박스 900마리로 쟀습니다([phone-apps.md](phone-apps.md) 8.10). 앱의 `추천 계산 시험`과 시험 코드(`EngineTest.kt`, `WalkTest.kt`)로 쟀습니다. 시뮬레이터 값은 추천이 빨라지기 전인 2026-12-28의 것입니다. **둘 다 아이폰의 시간이 아닙니다.** 아이폰은 ▶로 넣은 앱에서, 충전기를 빼고, 앱을 새로 켠 뒤에 잽니다.

| 항목 | 안드로이드(가상) | 아이폰 시뮬레이터 | 아이폰에서 재는 법 | 아이폰 |
| --- | --- | --- | --- | --- |
| 켜기, 새로 깐 뒤 처음 | 데이터 0.97 · Python 0.68 · 프로그램 0.85초 | 0.9초(Python과 프로그램. 사용자의 Mac, 지어낸 박스) | `추천 계산 시험`의 `켜는 데` | 잴 것 |
| 켜기, 그다음부터 | 첫 화면까지 0.8~1.2초 | 0.3초(위와 같음) | 앱을 완전히 껐다가 두 번 | 잴 것 |
| 5성 보스 하나 | 1.7~1.8초(고치기 전 15.5~15.8초) | 0.65초(지어낸 300마리) | `시간 재기`, 세 번([iphone-app.md](iphone-app.md) 8.2) | 잴 것 |
| 박스 화면 | 0.10~0.15초 | 재지 않음 | 눈으로 본다. 1초가 넘는 것 같으면 화면 기록으로 찍어 센다 | 잴 것 |
| 계산하는 동안 박스 화면 | 0.25~0.43초 | 재지 않음 | 배틀이 계산하는 동안 `박스`를 연다 | 잴 것 |
| 그날의 레이드 보스 모두 | 15마리에 43초 | 재지 않음 | `배틀`을 열고 마지막 카드까지 | 잴 것 |
| 가장 센 한 마리를 뺀 뒤 다시 | 15초 | 재지 않음 | 박스에서 제거하고 `배틀`. 끝나면 되돌린다 | 잴 것 |
| 저장된 추천만 꺼낼 때 | 15마리에 1.8초 | 재지 않음 | 다 계산한 뒤 앱을 껐다가 켜고 `배틀` | 잴 것 |
| 미리 계산이 다 끝날 때까지 | 17마리에 62초\* | 재지 않음 | 4.1을 만든 뒤에. 앱을 켠 채 1분, 2분, 3분 두었다가 `배틀`을 열어, 모든 카드가 바로 나오는 때를 찾는다 | 잴 것 |
| 미리 계산하는 동안 박스 화면 / 그때 연 보스 | 0.12초 / 2.1~2.6초\*(미리 계산하지 않을 때와 0.1초 안에서 같다) | 재지 않음 | 위와 함께 | 잴 것 |
| 육성 목록 전체 / 첫 항목(6.6) | 32종에 82초 / 50초 | 재지 않음 | `육성 목록 뽑기`를 누르고 첫 항목과 `다 뽑았습니다`까지. 끝난 뒤 뜨거운지도 본다 | 잴 것 |
| 모든 날씨 비교 / 취소한 뒤 다음 답 | 10초 / 0.1초 | 재지 않음 | `보스 직접 계산`. 취소는 4.3을 만든 뒤에 | 잴 것 |
| 18초짜리 녹화 읽기 | 9초 | 13초(GitHub의 Mac) | 비슷한 길이의 화면 기록. 시험 기록에 시간이 나온다 | 잴 것 |
| 메모리: 모든 탭 / 추천 뒤 | 207~210 / 196~314 MB | 106 MB(사용자의 Mac), 178 MB(GitHub) / 재지 않음 | `추천 계산 시험`의 `기록 복사` 마지막 줄 | 잴 것 |
| 10분 스캔의 발열과 배터리 | 가상 휴대폰이라 뜻이 없다 | 되지 않는다 | 시험 기록의 발열, 직접 적은 배터리 % | 잴 것 |

미리 계산해 둔 보스는 바로 나옵니다. `그날의 레이드 보스 모두`와 `한 마리를 뺀 뒤`는 앱을 새로 넣었거나 박스를 바꾼 뒤 20초 안에 `배틀`을 열어 잽니다. 목록을 받게 되면서 앱을 켤 때 읽는 것이 늘었으므로(인증서와 안전한 연결) 켜는 시간을 다시 재야 합니다.

- **통과(제안):** 보스 하나가 3초 안, 계산하는 동안에도 다른 화면이 1초 안. 마지막 판단은 사용자가 답답하지 않은지입니다.
- **안 되면:** 숫자를 사용자에게 보이고 정합니다. 순서는 (1) 미리 계산이 되는지(4.1, 5.5), (2) 도는 표시(3.5), (3) 가장 무거운 계산만 빠른 언어로 옮기기([iphone-app.md](iphone-app.md) 8장)입니다.

잰 값은 여기와 [iphone-app.md](iphone-app.md) 9.6에 기종, iOS 버전, 날짜와 함께 적습니다.

## 11. 실제 아이폰 시험

스캔하는 방법은 [iphone-app.md](iphone-app.md) 3장에 있습니다. 여기는 순서와 통과 기준입니다. 아이폰을 만지는 일은 사용자가 하고, Claude는 `기록 복사`로 받은 글과 보낸 파일을 봅니다. **시작하기 전에 박스를 컴퓨터에 백업해 둡니다.** 기종, iOS 버전, 배터리 %, 남은 저장 공간을 적어 둡니다. 모두 *아이폰에서 확인 전*입니다.

| 차례와 할 일 | 나와야 하는 것 | 통과 | 안 되면 |
| --- | --- | --- | --- |
| 1. 앱을 넣고 연다(7.1) | 첫 화면, 설정의 `박스 n마리` | 마릿수가 컴퓨터와 같다 | 13.3 |
| 2. Wi-Fi에서 `배틀`을 열고 `갱신`을 누른다 | `보스 목록 방금 확인` | 받지 못했다는 글이 없다 | 화면의 까닭을 5.2의 표에서 찾는다 |
| 3. `추천 계산 시험 › 시간 재기` | 시간 셋과 파티 6마리 | 10장의 기준 | 10장 |
| 4. `스캔` 탭에서 2분 기다린 뒤(4.1을 만들었으면 바로) 5마리를 스캔한다 | 게임 위 작은 창, 다이내믹 아일랜드, 소리. 중지하면 확인 화면 | 5마리가 모두 나온다 | `시험 기록`의 네 질문을 복사한다. 하나도 못 읽었으면 `전체 화면 공유`를 골랐는지 본다 |
| 5. 값을 게임과 견주고 저장한다 | 종, CP, HP, 기술, IV, 레벨 | 5마리의 값이 모두 맞다. 박스가 저장한 만큼 는다 | 틀린 칸과 근거 사진을 적는다. 같은 스캔을 컴퓨터로 보내 견준다 |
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

아이폰의 백업에서 되살리는 것은 다른 아이폰이나 초기화가 있어야 하므로 사용자가 원할 때만 합니다. 4.6을 만든 뒤에 하고, 그때는 백업 파일(10번)을 먼저 받아 둡니다.

끝나면 [iphone-app.md](iphone-app.md) 7장, 8.5, 9.6의 "확인하지 못했습니다"에서 확인한 것을 표로 옮깁니다.

## 12. 남에게 나눠 주기 전에 풀 것

### 12.1 지금 갈 수 있는 곳

| 어디 | 지금 | 까닭 |
| --- | --- | --- |
| 내 아이폰 (내 박스) | **갈 수 있다** | 개인 시험이다. 게임 약관의 위험은 남는다(12.3) |
| 가족이나 친구의 아이폰에 직접 넣기 | 안 된다 | 게임 데이터를 남에게 주는 것도 재배포다. 4.8과 4.10도 없다 |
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
| 5.1.1 개인정보처리방침 | 앱 안과 웹 양쪽에 있어야 한다 | 4.8 |

심사하는 사람은 게임을 하지 않으므로 써 보는 방법을 영어로 적습니다(초안).

> Box Scan has no accounts. It uses the internet only to download public lists of current raid bosses and events; nothing is uploaded. It reads the screen only after the user taps "스캔 시작" (Start scan) and agrees in the system's own window, and iOS shows its indicator the whole time. Reading ends with "중지하고 저장" (Stop and save) or after ten minutes. To try it without the game: (1) Save the sample video from the link below to Photos. (2) In Box Scan tap "녹화한 영상에서 읽기" (Read from a recording) and choose the video. (3) The Pokémon that were read open in the app, each with a button that saves it. Everything that is read stays on the iPhone. Box Scan is an unofficial tool made by an individual. It is not affiliated with or endorsed by the owners of the game.

보기 영상은 실제 게임이 아니라 지어낸 화면으로 만듭니다. 6.2가 만드는 `made-up.mov`를 쓸 수 있습니다.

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

**준비**

- [ ] 남아 있던 변경을 사용자와 정했다 (1.1)
- [ ] 이 작업이 든 판을 받았다 (1.2)
- [ ] 도구 버전이 맞다 (1.3)
- [ ] `sh ios/python.sh`를 다시 했고 패키지에 certifi가 있다 (1.4)
- [ ] GitHub의 아이폰 검사가 이 커밋에서 초록이다 (1.6)

**시뮬레이터**

- [ ] `swift test`에 실패와 건너뜀이 없다 (6.1)
- [ ] 고치지 않은 앱이 자체 시험을 통과한다 (6.2)
- [ ] 앱이 화면에 있는지 Python에 알린다 (4.1)
- [ ] 인터넷에 대한 문구를 고쳤다 (4.2)
- [ ] 목록을 받고, 열린 화면이 스스로 바뀐다 (5.2)
- [ ] 새로 받은 목록이 옛 앱의 것으로 덮이지 않는다 (5.3)
- [ ] 정해 둔 네 곳에만 접속한다 (5.4)
- [ ] 추천을 미리 계산하고(5.5), 스캔하면 멈춘다(4.1의 시험)
- [ ] 화면마다 사진을 봤다. 어두운 화면, 큰 글씨, 작은 화면 (6.3, 6.4)
- [ ] 육성 목록을 뽑고, 취소하고, 이어서 뽑았다 (6.6)
- [ ] 업데이트로 깔아도 박스가 남는다 (6.5)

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

- [ ] 진행 표시와 취소 (4.3)
- [ ] 저장 공간이 꽉 찼을 때 (4.4)
- [ ] 끝까지 읽지 못한 영상 (4.5)
- [ ] 아이폰의 백업에 들어가는 것 (4.6)
- [ ] 백업의 스캔 사진 칸 (4.7)
- [ ] 큰 파일의 메모리와 자판 (3.2, 3.3)

**남에게 줄 앱**

- [ ] 개인정보처리방침, 사용권과 출처, 비공식 안내 (4.8)
- [ ] 웹 화면의 글씨 크기 (4.9)
- [ ] 박스 없이 게임 데이터만 든 앱 (4.10)
- [ ] 번들 ID를 한 곳에서 정한다 (4.11)
- [ ] 개인정보 파일 (9장)
- [ ] 검사하는 스크립트 (4.13)
- [ ] 사용자가 아홉 가지를 정했다 (12.6)
- [ ] 서명된 앱이 8장을 통과한다 (7.2)
- [ ] **내보낸 앱으로** 스캔 한 번, 추천 하나를 했다 (3.1)
- [ ] 이 문서와 iphone-app.md에 해 본 날짜와 값을 적었다

### 13.2 Mac의 Claude 세션에 처음 붙여 넣을 글

```text
docs/iphone-release.md를 처음부터 끝까지 읽고, 그 문서의 "순서" 표대로 아이폰 앱의 출시 준비를 해 줘.

- 먼저 CLAUDE.md, AGENTS.md, harness/README.md, docs/iphone-app.md도 읽어.
- 1장부터 차례로 하고, 단계마다 적힌 "통과"를 확인한 뒤에 다음으로 가. 안 되면 "안 되면"을 따르고, 그래도 안 되면 나온 글을 그대로 보여 주고 멈춰.
- 이 Mac에 남아 있는 커밋하지 않은 변경은 버리지 말고 나에게 먼저 보여 줘.
- "Mac에서 확인 전"인 단계를 해 봤으면 그 표시를 지우고 날짜와 나온 값을 문서에 적어. 해 보지 않은 것을 확인했다고 적지 마.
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

- **실제 아이폰의 모든 것**, 그리고 2026-12-29의 Python과 웹 화면이 든 아이폰 앱. 만들어 본 적도 없습니다.
- 앱 안의 Python이 아이폰에서 certifi로 HTTPS에 접속되는지, 모바일 데이터만으로 되는지
- 웹 화면이 화면을 켜 두게 하는 `navigator.wakeLock`이 앱 안의 WKWebView에서 되는지(6.6)
- 무료 계정이 `screen-capture` 백그라운드를 허락하는지, 유료로 등록하면 팀 번호가 바뀌는지
- `ExportOptions.plist`에 적는 방법의 이름. `xcodebuild -help`에 나오거나, Xcode에서 한 번 내보내면 생깁니다
- python.org가 나눠 주는 Python에 개인정보 파일이 있는지, Python의 어느 모듈에 파일이 더 필요한지
- OpenSSL이 든 채로 `ITSAppUsesNonExemptEncryption`이 `false`여도 되는지. App Store Connect의 물음은 들어가야 보입니다
- 심사하는 쪽이 저절로 열리는 작은 창, `audio`, 다른 앱의 화면을 읽는 앱을 어떻게 보는지
- `xcrun simctl ui`와 `lsof`, 아이폰 `분석 데이터`의 메뉴 이름. 공식 도움말을 읽지 못했습니다
