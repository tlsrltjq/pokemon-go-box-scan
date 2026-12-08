# Windows에서 스캔하기 — Mac·Windows 모듈 분리 설계안

- 문서 ID: `pokemon-go-box-scan-windows-scan`
- 작성일: 2026-11-30 (Asia/Seoul)
- 상태: **5장 1·2단계 구현, 4단계(Windows 업로드 판독 흐름) 합성 영상으로 확인, 3단계(실제 프레임 비교) 남음.** 2026-11-30 프로젝트 규칙(CLAUDE.md·AGENTS.md)과 [기획서 v1.2](spec-v1.2.md) 1·3장을 "영상 처리와 OCR은 사용자 컴퓨터(Mac 또는 Windows) 안에서만"으로 개정했다. 8장의 나머지 결정은 남아 있다.
- 관련: [mobile-architecture.md](mobile-architecture.md) 4.3(OCR을 하나로 할지), [box-transfer.md](box-transfer.md)(휴대폰 박스를 웹에서 보기)

## 1. 질문과 결론

질문(2026-11-30 사용자): Windows용 스캔 모듈을 따로 만들어 붙이면 어떤가. Mac 전용 모듈과 Windows 전용 모듈을 나눠 진행하고 싶다.

결론:

1. **나눌 곳이 좁아서 해 볼 만하다.** 운영체제에 매인 것은 OCR과 실시간 캡처 둘뿐이다. 프레임 추출(FFmpeg), IV 막대 판독, 값 추출·개체 묶기, 박스, 추천은 Python이라 그대로 쓴다(2장).
2. **Windows 내장 OCR이 한국어를 지원한다.** 2026-11-30 이 Windows PC에서 `Windows.Media.Ocr`의 사용 가능 언어가 `ko`·`en-US`로 나왔다. 따로 설치할 것이 없고 네트워크를 쓰지 않는다.
3. **가장 큰 위험은 OCR 엔진이 바뀌면 판독 규칙이 다르게 동작하는 것이다.** `fields.py`는 Apple Vision의 줄 나눔과 상자 위치에 맞춰져 있다. 같은 실제 프레임을 두 OCR로 읽어 비교하는 단계(5장 3단계)를 건너뛰지 않는다.
4. **Windows는 녹화 영상 업로드부터 한다.** Windows에는 iPhone 화면을 창으로 띄우는 기본 방법이 없어 실시간 캡처는 뒤로 미룬다(6장).
5. 이 작업은 "휴대폰 앱이 기기 안에서 다 처리"(2026-11-30 결정)에도 쓰인다. 폰 앱도 다른 OCR(Android ML Kit 등)을 쓰게 되므로, OCR이 바뀌어도 규칙이 맞는지를 Windows에서 먼저 확인하는 셈이다.

## 2. 지금 코드에서 운영체제에 매인 곳

| 부분 | 파일 | 지금 | Windows에서 |
| --- | --- | --- | --- |
| 1초 프레임 추출 | `video.py` | FFmpeg 실행 | 그대로. FFmpeg 설치 필요(2026-11-30 이 PC에는 없음) |
| IV 막대 판독·근거 이미지·놓친 기술 재판독 | `ivbars.py`, `analysis.py` | FFmpeg + Python 픽셀 계산 | 그대로 |
| OCR | `ocr.py`, `vision_ocr.swift` | Swift 도구를 컴파일해 이미지 경로를 넘기고 JSON 줄을 받음 | **새 모듈** |
| 실시간 캡처 | `live.py`(`build_tool`·`list_windows`·`_stream_command`), `window_capture.swift` | ScreenCaptureKit, PPM 프레임 스트림 + 1초 JPEG 폴더 | **새 모듈**(뒤로 미룸) |
| 값 추출·개체 묶기·레벨·기술 대조 | `fields.py`, `analysis.py`, `level.py`, `moves.py` | Python | 그대로. 단 OCR 출력에 맞는지 비교 필요 |
| 박스·추천·이벤트·웹 화면 | `box.py`, `raid.py`, `max_battle.py`, `api.py`, `web/` | Python·HTML | 그대로. 2026-11-30 Windows에서 서버를 띄워 다섯 화면이 열리는 것을 확인 |

Mac 전용 부분은 이미 실행할 때 확인한다(`ocr.swiftc()`가 Mac이 아니면 `None`). 그래서 Windows에서도 서버는 뜨고, 스캔 화면은 "Mac에서만 실행할 수 있습니다"를 보여 준다.

## 3. 모듈 경계

### 3.1 OCR 엔진

모든 엔진은 지금 `vision_ocr.swift`와 같은 모양을 돌려준다.

```text
recognize(images) -> {path: {"width", "height", "lines": [{"text", "confidence", "box": [x, y, w, h]}], "error"?}}
```

- `box`는 **입력 프레임 기준** 픽셀, 왼쪽 위 원점. 엔진 안에서 이미지를 키워 읽더라도 좌표는 원래 프레임 크기로 되돌린다. `fields.py`가 프레임 폭 비율과 픽셀 크기를 쓰기 때문이다.
- `lines`는 위에서 아래 순서.
- `confidence`는 엔진이 주지 않으면 `null`. 지금 판독 규칙(`fields.py`·`analysis.py`)은 이 값을 쓰지 않는다(2026-11-30 확인).
- 엔진마다 `name`·`version`을 둔다. 지금 `analysis.json`의 `"ocr": recognizer_version()`(`apple-vision-accurate-ko-en/<해시>`) 자리에 Windows는 `windows-media-ocr-ko/<해시>`처럼 남겨, 어느 엔진으로 읽었는지 결과마다 알 수 있게 한다.
- `available()`은 쓸 수 있는지와 이유를 돌려준다(`doctor`와 스캔 화면 안내에 사용).

### 3.2 캡처 도구 (6장에서 다룸)

`list_windows() -> [{id, title, app, suggested}]`와 `stream_command(window, folder) -> argv`. 명령은 지금처럼 표준 출력에 작은 PPM 프레임을, `folder`에 1초마다 JPEG를 쓴다. `live.Session`은 바꾸지 않는다.

### 3.3 폴더 구조(안)

```text
boxscan/
  platforms/
    __init__.py        # sys.platform으로 엔진·캡처 도구 고르기, BOXSCAN_OCR로 직접 지정 가능
    mac/
      ocr.py           # 지금 ocr.py의 Swift 부분
      vision_ocr.swift
      window_capture.swift
    windows/
      ocr.py
      windows_ocr.ps1  # 또는 Python WinRT (4장)
  ocr.py               # 남겨 두고 platforms를 부르는 얇은 입구 (기존 import 유지)
```

Swift 파일을 옮겨도 내용 해시가 같으면 `recognizer_version`과 `.tooling/`의 컴파일 결과는 바뀌지 않는다.

## 4. Windows OCR 모듈

### 4.1 구현 방법

| 방법 | 장점 | 단점 |
| --- | --- | --- |
| **PowerShell 도우미 스크립트 (권장, 1판)** | Windows PowerShell 5.1에서 WinRT를 바로 부를 수 있어 새 의존성이 없음(2026-11-30 이 PC에서 `OcrEngine` 로드 확인). Swift 도우미와 같은 "이미지 경로를 넘기고 JSON 줄을 받는" 방식 | WinRT 비동기 호출을 PowerShell에서 기다리는 코드가 번거로움. 속도 미확인 |
| Python WinRT 패키지(`winrt-Windows.Media.Ocr` 등) | 같은 프로세스 안에서 호출, 빠를 가능성 | `uv.lock`에 Windows 전용 의존성(플랫폼 표시 `sys_platform == 'win32'`) 추가. 패키지 유지 상태 확인 필요 |
| C# 도우미 | 성능·타입 안전 | .NET SDK 설치·빌드 필요 |

먼저 PowerShell 도우미로 만들고, 실제 프레임 수백 장의 처리 시간이 느리면 Python WinRT로 바꾼다.

### 4.2 Windows에서 생기는 문제(이번에 본 것)

- **글자 인코딩**: 한국어 Windows의 기본 인코딩은 cp949다. 2026-11-30 Windows 단위 테스트에서 하위 프로세스의 한글 메시지가 깨져 1개가 실패했다(`PYTHONIOENCODING=utf-8`이면 통과). 도우미는 UTF-8로 출력하고(`[Console]::OutputEncoding`), `ocr.recognize`는 `encoding="utf-8"`로 읽는다.
- **열린 파일 잠금**: 같은 테스트에서 SQLite 파일이 열린 채라 임시 폴더를 지우지 못한 오류가 2개 있었다(백업 복원, 관리 번호 테스트). 확인 자체는 통과했다. 원인은 테스트가 `with sqlite3.connect(...)`(커밋만 하고 닫지 않음)를 쓴 것이었고, 앱 코드는 연결을 모두 닫는다. 2026-11-30 테스트를 고쳐 Windows에서 통과한다. 서버가 켜진 채 실제 백업을 복원하는 경우는 따로 확인한다.
- **작은 글자**: 판독 프레임은 332×720이다. 2026-11-30 합성 프레임(맑은 고딕 14·25pt)에서 1배는 `역린`을 `역 린`으로 쪼갰고, 2배는 `망나뇽`을 `망나능`으로 읽었고, 3배는 7줄을 모두 맞게 읽었다. 그래서 3배로 키워 읽고 좌표는 원래 프레임으로 되돌린다(3.1). 실제 게임 화면에서 맞는 배율은 3단계에서 다시 잰다.
- **줄 순서**: Windows OCR은 읽는 흐름대로 줄을 내놓아 기술 위력이 다음 기술 이름 뒤에 올 수 있다. 또 같은 행이라도 위쪽 좌표가 1~2px 달라 위쪽 좌표만으로 정렬하면 이름과 위력의 순서가 뒤바뀐다. 세로 중심이 줄 높이 절반 안에 드는 줄을 한 행으로 묶고, 행은 위에서 아래, 행 안은 왼쪽에서 오른쪽으로 정렬해 Vision과 같은 순서로 넘긴다.
- **스크립트 인코딩**: Windows PowerShell 5.1은 BOM 없는 UTF-8 스크립트를 cp949로 읽는다. 도우미 스크립트는 ASCII만 쓴다(테스트로 확인).
- **줄 나눔**: Windows OCR은 줄(`OcrLine`) 안에 단어(`OcrWord`)와 단어별 상자를 준다. Vision이 따로 내던 "기술 이름"과 "위력"을 한 줄로 합치면 `fields.py`의 짝짓기가 달라진다. 필요하면 단어 사이 간격이 큰 곳에서 줄을 나누는 보정을 Windows 모듈 안에 둔다(공통 규칙은 건드리지 않는 것이 우선).

## 5. 작업 단계

1. **OCR 경계 분리**(Mac 동작 그대로): `platforms/`와 엔진 고르기, `ocr.py`는 얇은 입구로. `analysis.json`에 엔진 이름 기록. 가짜 엔진으로 테스트. Mac에서 기존 테스트 전부 통과가 완료 기준.
   - 2026-11-30 구현: `boxscan/platforms/`(엔진 고르기, `BOXSCAN_OCR`로 직접 지정), `platforms/mac/`(Apple Vision 엔진, Swift 도구 두 개 이동), `ocr.py`는 엔진에 넘기는 입구. 엔진 이름(`apple-vision-accurate-ko-en/<해시>`)과 Swift 파일 내용은 그대로라 기존 `analysis.json`·`.tooling/` 컴파일 결과와 같다. Windows에서는 "Windows용 OCR 모듈은 아직 준비 중"을 `doctor`·워커·스캔에 보여 준다. 도우미 출력은 UTF-8로 읽는다(4.2). Windows 단위 테스트 265개 통과(15개 건너뜀: Mac·FFmpeg 필요, 가짜 창 목록 도구). 4.2의 SQLite 잠금 오류 2개는 앱이 아니라 테스트가 연결을 닫지 않아서였고 고쳤다. Mac 테스트는 push 후 CI(macOS)로 확인한다.
2. **Windows OCR 모듈**: PowerShell 도우미, UTF-8 출력, 좌표 되돌리기, `available()`·`doctor` 안내(FFmpeg는 `winget` 등 Windows 설치 안내). 테스트는 `sys.platform == "win32"`이고 한국어 OCR이 있을 때만 돌리며, 저장소에 넣은 합성 이미지(직접 그린 한글 CP·HP·기술 줄)로 확인한다.
   - 2026-11-30 구현: `boxscan/platforms/windows/`(엔진 `windows-media-ocr-ko`, 도우미 `windows_ocr.ps1`). 언어 `ko`, 3배 확대, 줄 상자는 단어 상자를 합친 것, confidence는 null. 한국어 OCR이 없으면 설치 위치(설정 > 시간 및 언어 > 언어 및 지역 > 한국어 > 광학 문자 인식)를 알려 준다. 도우미는 이 프로세스에만 `-ExecutionPolicy Bypass`를 주어 컴퓨터의 정책은 바꾸지 않는다. 합성 이미지는 저장소에 넣지 않고 테스트가 그때 그린다(System.Drawing).
   - 확인(이 Windows PC, 합성 프레임): 7줄(CP2795, 망나뇽, HP 165 / 165, 드래곤테일·15, 역린·150) 모두 맞고 상자가 원래 프레임 좌표. 기존 `fields.parse_frame`이 CP 2795와 기술 두 개(위력 15·150)를 뽑음(HP는 이 합성 배치에서 못 뽑음, 실제 화면 배치와 다름). 같은 프레임 60장을 6.8초(장당 약 0.1초, PowerShell 시작 포함)에 읽음. Windows 단위 테스트 271개 통과(15개 건너뜀).
3. **실제 프레임 비교**(사용자 데이터, 로컬에서만):
   - Mac에서 `python -m boxscan backup create --with-scans --with-videos`로 스캔이 든 백업을 만든다(프로필이 여럿이면 `--profile <이름>`; 2026-12-08 전에는 명령줄 백업이 프로필 박스를 담지 못했다). 프레임·`analysis.json`(Vision OCR 원문 포함)·원본 영상과 저장된 박스가 들어 있다.
   - 사용자가 직접 그 파일을 Windows로 옮겨, 별도 데이터 폴더(`--data-dir`)에 `backup restore`로 푼다. 트레이너 이름·장소가 든 개인 데이터이므로 클라우드 공유 링크 등에 올리지 않는다.
   - Windows에서 같은 스캔을 `analyze`로 다시 판독한 뒤 `accuracy`로 저장된 값과 비교한다. Mac(Vision)의 같은 수치와 나란히 기록한다(개체 수, 종·CP·HP·IV·기술 일치율, 확인 필요 후보 수).
   - 차이가 크면 4.2의 보정을 Windows 모듈에 넣고 다시 잰다. 공통 규칙을 고쳐야 하면 Mac 결과가 나빠지지 않는지 함께 확인한다.
   - 2026-12-03 첫 실제 영상(이 Windows PC, Mac 비교 없음): 카카오톡으로 옮긴 iPhone 화면 기록(884×1916 HEVC, 107초, 1.3Mbps)을 업로드해 프레임 107장 → 판독 후보 9개, 연결 못 한 IV 2개. 저장된 박스와 별명 번호로 대조했다(그사이 강화해서 CP·레벨은 비교 못 함).
     - IV: 읽은 9개(후보 7 + 미연결 2) 모두 박스 값과 같다. 다른 2개(개굴닌자·플라베베)는 박스에 없는 개체.
     - HP: 프레임으로 확인한 값과 모두 같음. 별명 번호: 후보 7개에서 맞음, 샹델라 2개는 상세 화면에서 못 읽음(평가 화면에서는 01·02로 읽음). 레벨은 6개에서 계산됨(종·IV가 다 있는 개체).
     - 종 이름: 9개 중 3개 틀림. `뮤츠02`를 `유츠`, `샹델라01·02`를 `상텔라`·`상델라`로 읽음(받침·모음 한 획). 음절 단위 `difflib` 비교로는 고칠 수 없는 거리(뮤츠/유츠 0.5, 샹델라/상텔라 0.33)라 종을 못 찾음 → 레벨 계산 안 됨, 샹델라 IV 2개는 평가 화면의 이름(`상델라`)이 후보 이름(`상텔라`)과 달라 연결 안 됨.
     - CP: 샹델라 2마리에서 끝자리를 잃음(3257 → 325, 3229 → 344·322). 불꽃 배경 위 숫자. 나머지 7마리는 화면 값과 같다.
     - 기술: 16개 중 4개를 사전에서 못 찾음(`병상청병`=병상첨병, `사이코행`=사이코팽, `하이드로개는`=하이드로캐논, 뮤츠의 설명 문구 `사용한다`). 종을 못 찾으면 배울 수 있는 기술 목록이 비어 보정도 안 된다.
     - 맥스기술·다이맥스: 이 영상의 개체에는 없음.
     - 2026-12-03 보정(`boxscan/hangul.py`, 운영체제와 무관): 종 이름이 게임 이름이 아니면 자모 단위로 0.75 이상 가깝고 하나뿐인 게임 이름으로 바꾼다(프레임을 묶기 전, IV 근거 프레임도). 기술은 기존 음절 단위 보정이 실패하면 배울 수 있는 기술 안에서 같은 방식으로 맞춘다. 별명 번호는 별명 앞부분이 종 이름과 자모로 가까우면 읽는다. 어느 프레임에서도 그대로 읽지 못한 종은 `species.read_as`에 읽은 값을 남기고, 자동 저장하지 않고 확인 목록에 올린다("종 이름을 비슷한 이름으로 고침").
     - 보정 후 같은 스캔을 `analyze`로 다시 판독(1분 47초): 9개 모두 종·IV·레벨이 나오고 미연결 IV 0개. 샹델라 CP는 종이 맞춰지자 기존 HP·IV 보정으로 3257·3229가 됨(화면 값과 같음). 기술은 병상첨병·사이코팽·하이드로캐논으로 맞춰지고 뮤츠의 `사용한다`만 남음. 자동 저장 규칙으로는 6개 통과, 3개(뮤츠·샹델라 2) 확인 필요.
     - 뮤츠의 `사용한다`는 설명 문구가 아니라 기술 아래 **필드 효과** 칸(미래예지+)의 `사용한다` 버튼이었다. 오른쪽 사탕 비용 `5`를 위력으로 읽었다. 2026-12-03 `fields.py`가 이 버튼 이름과, 줄 가운데에 비용 숫자가 있는 줄을 기술에서 뺀다. 저장된 OCR 원문으로 이 스캔 107장을 다시 읽으면 뮤츠 프레임 3장만 바뀌고(`사용한다` 빠짐) 다른 기술 줄은 그대로다.
     - 남은 일: 업로드 영상 프레임을 332px보다 크게 뽑아 읽기(규칙이 332·720px 둘 다 맞춰져 있음), Mac(Vision)과 같은 영상 비교.
4. **Windows 업로드 판독 흐름**: 워커·업로드·판독 카드·자동 저장을 Windows에서 처음부터 끝까지 확인. 안내 문구의 "Mac에서"를 운영체제에 맞게 바꾼다.
   - 2026-11-30 확인(이 Windows PC, FFmpeg 9.0.2 essentials를 `winget`으로 설치): 합성 영상(332×720, 4초, x264)을 업로드 API로 올려 워커가 프레임 4장 추출 → Windows OCR 판독 → `analysis.json`(`recognizer.ocr`가 `windows-media-ocr-ko/…`) → 스캔 화면 표시까지 됨. 판독 후보는 0개: 영상으로 다시 압축한 프레임에서 `CP2795`를 `GP2795`로 읽어 CP를 못 찾음(이름·HP·기술 두 개는 맞게 읽음). 실제 화면에서도 `CP`를 다른 글자로 읽는지 3단계에서 본다.
   - FFmpeg를 넣은 Windows 단위 테스트: 272개 중 265개 통과, 7개 건너뜀(Mac 전용). 영상 추출·HEVC MOV·업로드 흐름 테스트가 Windows에서 처음 실행됨.
   - 화면 문구: 실시간 캡처는 Mac에서만 된다고 알리고(`live.unavailable()`, `/api/live`의 `unavailable`), Windows에서는 스캔 화면이 `녹화 영상 올리기` 탭을 연다. "Mac에서 reference update" 같은 문구는 "이 컴퓨터에서"로 바꿈. README에 Windows 실행 절차 추가.
   - 남음: 판독 카드 저장·자동 저장을 Windows에서 실제 후보로 확인(합성 후보가 나오지 않아 못 함), 기준 데이터를 받은 상태의 추천 계산.
5. (나중에) **Windows 실시간 캡처**(6장).

## 6. Windows 실시간 캡처 (뒤로 미룸)

- 화면 캡처 자체는 `Windows.Graphics.Capture`로 창 하나를 읽을 수 있다(문서상, 미확인).
- 문제는 **휴대폰 화면을 Windows 창으로 띄우는 방법**이다. Windows에는 QuickTime 동영상 녹화나 AirPlay 수신 같은 iPhone 화면 띄우기가 기본으로 없다. 서드파티 AirPlay 수신 앱은 확인하지 않았다.
- Android 휴대폰이면 scrcpy 같은 도구로 USB 연결 화면을 창으로 띄울 수 있다(미확인). 그 경우 캡처 도구는 창 목록에서 그 창을 추천하면 된다.
- 그래서 Windows는 iPhone 화면 기록 파일을 올리는 경로를 먼저 완성한다. 녹화 파일은 [README](../README.md)의 "Mac 없이 녹화해 두었다가 올리기"와 같은 방법으로 옮긴다(Windows에서는 AirDrop 대신 케이블·파일 공유).

## 7. 규칙 준수

- 바뀌는 것: 실행 위치가 "Mac"에서 "Mac 또는 Windows, 사용자 컴퓨터 안"으로 넓어진다.
- 그대로인 것: 네트워크 전송 없음(Windows OCR은 기기 안), 외부 AI 호출 없음, 게임 입력·계정 접근 없음, 사용자 영상·프레임·OCR 결과는 로컬 데이터, 테스트와 CI는 합성 입력만.
- CI: 지금 macOS 실행기에서 돌린다. Windows 모듈을 넣으면 Windows 실행기 작업을 하나 추가해 Windows 전용 테스트를 돌린다(실제 OCR 정확도는 CI가 아니라 3단계 비교로 확인).

## 8. 남은 결정

| 항목 | 선택지 |
| --- | --- |
| 규칙·기획서 문구 | 2026-11-30 개정함 |
| Windows OCR 구현 | PowerShell 도우미(권장, 1판) / Python WinRT / C# |
| 판독 규칙 보정 위치 | Windows 모듈 안(권장) / 공통 규칙 |
| 실제 프레임 비교 자료 | Mac 백업(스캔 포함)을 Windows로 옮김 / 같은 녹화를 양쪽에 새로 올림 |
| Windows 실시간 캡처 | 업로드 완성 뒤 검토(권장) / 함께 진행 |

## 9. 확인하지 않은 것

- Windows OCR의 실제 포켓몬 GO 화면 판독 정확도와 줄 나눔, 332×720 프레임에서의 작은 글자 인식.
- 실제 프레임 600장 처리 속도(합성 60장은 6.8초).
- Windows의 FFmpeg 빌드로 iPhone HEVC 녹화를 읽는지.
- 서버가 켜진 채 실제 백업을 복원할 때 Windows 파일 잠금에 걸리는지(테스트의 잠금 오류는 테스트 쪽 원인으로 확인).
- `Windows.Graphics.Capture`, scrcpy, 서드파티 AirPlay 수신 앱의 동작.
