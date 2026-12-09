# 프로젝트 점검표

2026-12-09 사용자 요청으로 만든 점검표입니다. 위에서부터 한 항목씩 확인하고, 확인한 결과와 날짜를 항목 아래 `결과:` 줄에 적습니다. 각 항목의 `지금 본 것`은 이 표를 만들 때 코드에서 센 값이며, 판단이 아니라 출발점입니다.

판정은 세 가지로 적습니다.

- **괜찮음**: 지금 구조로 충분하고 손댈 이유가 없음
- **고칠 것**: 고칠 값어치가 있음(무엇을, 왜, 얼마나 큰 일인지 함께 적음)
- **나중에**: 문제는 맞지만 지금 쓰임에서는 아프지 않음(언제 다시 볼지 적음)

규칙의 기준은 [CLAUDE.md](../CLAUDE.md)와 [README](../README.md), [기획서](spec-v1.2.md)입니다. 테스트는 `uv run --locked python -m unittest discover -s tests -v`로 돌립니다.

## 0. 한눈에 보기 (2026-12-09)

| 구분 | 크기 |
|---|---|
| Python 모듈 (`boxscan/*.py`) | 36개, 11,688줄 |
| 운영체제별 모듈 (`boxscan/platforms/`) | `mac`(Swift 2개), `windows`(PowerShell 1개), 308줄 |
| 웹 화면 (`boxscan/server/web/`) | HTML 6개, JS 7개, CSS 1개, 5,772줄 |
| 테스트 (`tests/`) | 파일 30개, 7,205줄, 테스트 390개 (Mac 전용 7개 건너뜀) |
| 함수 | 602개, 100줄 넘는 것 8개, 60줄 넘는 것 20개 |
| 120자 넘는 줄 | 250줄 (160자 넘는 줄 51줄) |

## 1. 폴더와 파일 구조

- [x] **1-1. 폴더가 하는 일과 맞게 나뉘어 있는가**
  - 확인 방법: `boxscan/`, `boxscan/platforms/`, `boxscan/server/web/`, `tests/`, `docs/`, `harness/`, `data/`의 역할을 한 줄씩 적어 보고, 한 줄로 안 써지는 폴더가 있는지 봅니다.
  - 지금 본 것: Python 모듈 36개가 `boxscan/` 한 곳에 평평하게 있습니다. 판독(`analysis`, `fields`, `ivbars`, `ocr`, `video`, `live`), 박스(`box`, `review`, `autosave`, `backup`, `export`), 전투(`raid`, `max_battle`, `raid_bosses`, `rankings`), 외부 자료(`reference`, `events`, `releases`, `sprites`)가 섞여 있습니다.
  - 판단 기준: 파일을 찾을 때 이름만으로 바로 찾는지, 하위 폴더(예: `scan/`, `box/`, `battle/`, `sources/`)로 나눴을 때 얻는 것이 바꾸는 비용보다 큰지.
  - 제안 (2026-12-09, 아직 판정 전): 나눈다면 이 모양입니다. 괄호 안은 지금 모듈입니다.
    ```
    boxscan/
      scan/       판독: 영상 → 후보 (video, analysis, fields, ivbars, ocr, live, hangul, moves, accuracy)
      box/        박스: 저장·규칙·내보내기 (box, review, autosave, evolution, backup, export, ai_export, boxlist, profiles)
      battle/     전투: 계산·보스·순위 (raid, max_battle, raid_bosses → bosses + recommend, rankings, prewarm)
      gamedata/   게임·외부 자료 (reference, species, forms, level, events, releases, availability, sprites)
      server/     웹: app.py(create_app) + routes/ 기능별 APIRouter + web/ 정적 파일
      platforms/  운영체제별 OCR·캡처 (그대로)
      store.py    스캔 작업 저장소
      __main__.py 명령줄
    ```
  - 순서 제안:
    1. 2-1의 (가)~(다)처럼 규칙을 `api.py`에서 도메인으로 옮기기.
    2. `api.py`를 `APIRouter`로 나누기.
    3. 폴더 옮기기.

    폴더 옮기기는 마지막에 하고, 한 번에 다 옮기기보다 묶음 하나씩 옮기는 것이 낫습니다. 파일을 옮기면 `git blame`이 끊기는 것은 `git log --follow`로 메울 수 있습니다. 하지만 Mac 세션도 같은 저장소에 push하므로, 옮기는 동안 그쪽 작업과 충돌이 납니다. 옮기기 전에 두 쪽 작업을 모두 push하고 맞춰야 합니다.
  - 결과 (2026-12-09): **진행 중**. 1(규칙을 도메인으로)과 2(`APIRouter`로 나누기)를 마쳤습니다. `api.py`는 1,206줄에서 168줄이 되어 앱 만들기·안전 검사·프로필 경로·백그라운드 작업만 남았고, 경로 61개는 `boxscan/server/routes/`의 8개 파일로 갔습니다(`context.py`가 저장소·프로필별 박스·기준 데이터·지금 보스 목록을 묶어 넘김). 경로 본문은 그대로 옮겼고, 실제 데이터에서 읽기 경로 37개의 응답이 나누기 전 서버와 바이트까지 같았습니다. 3(폴더 옮기기)도 같은 날 했습니다(사용자: Mac에 올릴 작업 없음).
    - 모양은 제안대로 `gamedata/`·`scan/`·`box/`·`battle/`·`server/`(app.py·routes/·web/)이고, `store.py`·`__main__.py`·`platforms/`는 그대로입니다. 파일은 `git mv`로 옮겨 이력이 이어집니다.
    - 제안과 다르게 둔 것: `accuracy`는 저장한 박스와 비교하므로 `box/`로, `sources`(바깥 목록 갱신)는 보스 목록을 부르므로 `battle/`로, `boxview`는 메가 모습 계산(`raid`)을 쓰므로 `battle/`로 갔습니다. `live`가 쓰던 `moves_shown`은 `scan/analysis`로 옮겼고, `live`도 `video`처럼 자동 저장을 부르는 쪽(`server/app.py`)에서 받습니다.
    - 그래서 패키지가 한쪽으로만 기댑니다: `gamedata` ← `scan` ← `box`, `battle` → `gamedata`, 맨 위에 `server`·`__main__`. `tests/test_layers.py`가 이 방향을 지킵니다.
    - 실제 데이터에서 API 응답이 옮기기 전 서버와 같았습니다. Mac 전용 테스트 7개(Vision OCR·실시간 캡처)는 Mac에서 `git pull` 뒤 한 번 돌려 확인해야 합니다.

- [ ] **1-2. 사용자 데이터와 코드가 섞이지 않는가**
  - 확인 방법: `git status --ignored`, `.gitignore`, `data/` 아래에 무엇이 있는지 봅니다. 영상·프레임·DB·내보낸 파일이 저장소에 들어간 적이 있는지 `git log --stat -- data/`로 확인합니다.
  - 기준: CLAUDE.md "사용자 영상, 프레임, OCR 결과, DB, 내보낸 파일은 로컬 데이터로 관리".
  - 결과:

- [ ] **1-3. 문서가 지금 코드와 맞는가**
  - 확인 방법: README의 기능 표, `docs/spec-v1.2.md`의 API 목록과 `api.py`의 실제 경로(`@app.get`/`@app.post`)를 맞대 봅니다. `docs/archive/`에 옮길 지난 문서가 있는지 봅니다.
  - 결과:

## 2. 아키텍처

- [x] **2-1. 계층이 지켜지는가 (웹 → API → 도메인 → 저장소)**
  - 확인 방법: `api.py`의 경로 함수에서 입력 검사·계산·저장 외의 판단(규칙)이 들어 있는 곳을 찾습니다.
  - 지금 본 것: `api.py`의 `create_app`이 함수 하나로 1,155줄이고 경로 함수가 모두 그 안의 중첩 함수입니다. `raid_recommend`, `max_recommend`처럼 입력 검사를 경로 안에서 직접 하는 곳이 있습니다. FastAPI를 쓰는 모듈은 `api.py` 하나뿐이라 웹 틀은 한 곳에 갇혀 있습니다.
  - 판단 기준: 같은 규칙을 명령줄(`__main__.py`)과 웹이 따로 구현하고 있지는 않은지, 경로를 기능별 `APIRouter`로 나눌 값어치가 있는지.
  - 고친 것 (2026-12-09, 같은 날 사용자 요청): (가)~(다)를 고쳤습니다.
    - (가): `raid_bosses.listing_now`. 웹 `raid_listing`과 명령줄 `raids show`·`raids update`가 함께 씁니다. 실제 데이터로 명령줄이 웹과 같은 레이드 22개·맥스배틀 1개를 보이는 것을 확인했습니다.
    - (나): `autosave.match_target`. 검토 카드 제안(`api._code_match`는 모양만 바꿈)과 자동 저장(`autosave.plan`)이 함께 쓰고, 카드도 자동 저장과 같은 정리한 종·IV를 씁니다. 실제 스캔 2개(25마리)에서 카드 제안·자동 저장 판단·진화 의심이 고치기 전 서버와 모두 같았습니다.
    - (다): 새 모듈 `boxscan/battle/sources.py`의 `refresh`. 웹 `갱신`과 명령줄 `raids update`가 함께 씁니다.
    - 테스트: 명령줄과 화면의 보스 목록이 같은지, 뒤 단계가 실패해도 나머지를 받는지 테스트를 더했습니다. 전체 392개 통과(Mac 전용 7개 건너뜀).
    - 작은 것들도 고쳤습니다(같은 날): 다른 모듈이 쓰던 밑줄 함수 7개를 공개 이름으로(`raid.types_of`·`find_move`·`mega_plus_move`, `events.english_names`, `releases.fetch_limited`, `analysis.load_reference`, `accuracy.duplicate_candidates`), 웹 경로 13곳의 기준 데이터 읽기를 `reference.load_or_none` 하나로, `_with_family`를 새 모듈 `boxscan/battle/boxview.py`로. 실제 데이터에서 박스 목록 910마리·스캔 2개·보스 목록이 고치기 전 서버와 같았습니다.
    - `APIRouter` 나누기도 했습니다(같은 날, 1-1 결과). `approve`도 이제 `json_body`로 요청을 읽습니다.
  - 결과 (2026-12-09): **고칠 것**. 경로 하나하나는 얇은데, 규칙 세 가지가 `api.py` 안에 있거나 두 곳에 따로 있습니다.
    - 경로 62개, 보조 함수 19개가 모두 `create_app` 안에 있습니다. 가장 긴 경로가 57줄(`raid_recommend`)이고, 대부분 입력 검사 후 도메인 함수를 부르는 얇은 모양입니다.
    - **(가) 지금 보스 목록을 정하는 규칙이 `api.py`에만 있습니다.** `raid_listing`(`api.py:394`)은 출처 목록(`raid_bosses.mapped`)에 이벤트 달력을 맞추고(`with_calendar`), 달력의 맥스배틀(`calendar_max`)과 사용자가 고른 등급을 더합니다. 명령줄 `raids show`(`__main__.py:185`)는 `mapped`만 부릅니다. 그래서 **명령줄과 웹이 다른 보스 목록을 보여 줍니다.** 2026-12-09 같은 데이터로 확인한 결과, 명령줄은 레이드 14개·맥스배틀 0개이고 웹은 레이드 22개·맥스배틀 1개(이브이)입니다. 이 규칙은 `raid_bosses`의 함수 하나(예: `current_bosses(data_dir, reference)`)로 옮기고 둘 다 그것을 부르면 됩니다.
    - **(나) 스캔 후보가 어느 박스 개체를 갱신하는지(기획서 6.3) 두 곳에서 따로 판단합니다.** 화면 제안은 `api.py:903 _code_match`, 자동 저장은 `autosave.plan`(`autosave.py:100` 부근)입니다. 둘 다 별명 번호 → `by_code`, 번호가 없으면 그 종의 유일한 개체 + 같은 IV로 고르는데, 쓰는 종이 다릅니다. 화면은 화면에서 읽은 종을 쓰고, 자동 저장은 정리한(`review.normalize`) 종을 먼저 씁니다. 지금은 대개 같은 답을 내지만, 한쪽만 고치면 화면 제안과 자동 저장이 어긋납니다. `autosave`나 `review`에 함수 하나(예: `match_target(individual, values, box)`)로 모으면 됩니다.
    - **(다) 외부 자료 갱신 순서가 두 곳에 따로 있습니다.** 보스 목록 → 이벤트 달력 → 다이맥스·메가 출시 목록 → 포켓몬·폼 출시 목록의 네 단계와 "실패하면 기존 것 유지"가 `api.py:429 raids_refresh`와 `__main__.py:185`에 각각 쓰여 있습니다. 한 단계를 더하면 두 곳을 고쳐야 합니다. `raid_bosses`나 새 모듈에 `refresh_sources(data_dir, fetch)` 하나로 모으면 됩니다.
    - 작은 것들:
      - `api.py`가 `raid._types`, `raid._move`처럼 `raid`의 밑줄 함수를 직접 씁니다. `rankings.py`·`raid_bosses.py`도 마찬가지입니다. 타입·기술 조회는 공개 함수로 바꿀 후보입니다.
      - `reference.load(store.root)`를 `try … except (OSError, ValueError, KeyError)`로 감싼 같은 모양이 `api.py`에 13번 나옵니다(`load_reference()` 보조 함수가 있는데도). `approve`는 `_json_body` 대신 JSON을 직접 읽습니다.
      - 개체에 사탕 계열·메가 미리보기·타입·폼 선택지를 붙이는 `_with_family`(`api.py:981`)도 박스 화면용 도메인 규칙이라 `box` 쪽 함수가 어울립니다.
    - `APIRouter`로 나누기: 위 (가)~(다)를 도메인으로 옮긴 뒤에 하면 됩니다. 옮기고 나면 경로 파일은 입력 검사와 호출만 남아 나누기 쉽습니다. 나눌 묶음은 스캔·실시간 캡처, 박스·사탕·아이템, 레이드·맥스배틀·순위, 백업·내보내기, 프로필·이미지입니다.

- [ ] **2-2. 운영체제에 매인 코드가 `platforms/`에만 있는가**
  - 확인 방법: `grep -rn "subprocess\|sys.platform\|platform.system" boxscan/*.py`로 운영체제 기능을 부르는 곳을 찾습니다.
  - 지금 본 것: OCR·화면 캡처는 `platforms/mac`, `platforms/windows`로 나뉘어 있습니다. `analysis.py`, `ivbars.py`, `live.py`도 `subprocess`를 부르는데, ffmpeg 같은 공용 도구인지 운영체제 전용 기능인지 확인이 필요합니다.
  - 기준: CLAUDE.md "OCR·화면 캡처처럼 운영체제에 매인 코드는 운영체제별 모듈로, 판독 규칙·박스·추천은 운영체제와 무관하게".
  - 결과:

- [ ] **2-3. 로컬 전용 원칙이 지켜지는가**
  - 확인 방법: 인터넷에 나가는 코드(`urllib`, `http`, `requests`)를 모두 찾아, 각각 사용자가 누른 버튼에서만 나가는지, 박스 내용을 보내지 않는지 봅니다.
  - 기준: 게임 계정 접근·자동 조작·외부 AI 호출 없음, 로그인·서버·자동 업로드 없음.
  - 결과:

- [ ] **2-4. "추출 결과"와 "저장된 개체"가 구분되는가**
  - 확인 방법: 스캔 결과가 박스 DB에 들어가는 길을 모두 따라갑니다. 사용자 승인(`approve`), 자동 저장(`autosave.py` 규칙 통과 + 이력에 자동 저장 표시 + 되돌리기), 재스캔 적용이 각각 어디서 일어나는지 봅니다.
  - 기준: CLAUDE.md의 저장 규칙.
  - 결과:

- [ ] **2-5. 계산을 어디서 하는가 (서버 프로세스 / 계산 프로세스)**
  - 확인 방법: 무거운 계산(`raid.recommend`, `max_battle.recommend`, `rankings.compute`, `sprite_targets`)이 불리는 곳마다 서버 이벤트 루프 안인지, 스레드인지, 계산 프로세스(`raid_bosses.compute`·`_run`)인지 표로 적습니다.
  - 지금 본 것: 2026-12-09부터 보스 추천은 모두 계산 프로세스에서 합니다. 순위(`rankings`)와 이미지 상태(`sprite_targets`)는 서버 프로세스에서 계산합니다.
  - 결과:

## 3. 모듈 경계

- [x] **3-1. 의존 방향이 한쪽으로 흐르는가 (순환 없음)**
  - 확인 방법: 아래 명령으로 모듈 사이 `import`를 그려 봅니다(같은 패키지 안 `from . import`만 셈).
    ```
    uv run --locked python -c "import ast,pathlib;[print(p.stem, sorted({(n.module or '').split('.')[0] or a.name for n in ast.walk(ast.parse(p.read_text(encoding='utf-8'))) if isinstance(n,ast.ImportFrom) and n.level==1 for a in n.names})) for p in sorted(pathlib.Path('boxscan').glob('*.py'))]"
    ```
  - 지금 본 것: 순환이 하나 있었습니다. `analysis → video → autosave → analysis`(+`accuracy`). `video.py`가 함수 안에서 `autosave`를 늦게 불러(`video.py:86`) 실행은 되지만, 판독 파이프라인이 박스 저장 규칙을 알고 있는 모양입니다.
  - 판단 기준: 영상 처리가 끝난 뒤 자동 저장을 부르는 일을 호출하는 쪽(작업자·`api.py`)으로 옮기면 순환이 풀리는지.
  - 결과 (2026-12-09): **고침**. `video.run_next`·`record_analysis`가 분석이 끝난 뒤 부를 함수(`after`)를 받고, 작업자(`__main__.py`)가 `autosave.after_analysis`를 넘깁니다. `video.py`는 이제 `autosave`를 모릅니다. 위 명령으로 다시 그려 보면 패키지 안에 순환이 없습니다. `video.py`가 `autosave`를 다시 불러오지 않는지 테스트로 지킵니다.

- [ ] **3-2. 많이 기대는 모듈이 안정적인가**
  - 지금 본 것: 다른 모듈이 많이 부르는 순서로 `reference` 18곳, `forms` 8곳, `box`·`store` 7곳, `analysis`·`level`·`species` 6곳입니다. 반대로 많이 부르는 쪽은 `api` 26개, `__main__` 15개, `analysis` 10개입니다.
  - 확인 방법: `reference.py`(748줄)가 게임 데이터 읽기 외의 일까지 하고 있지 않은지, 바뀔 때 몇 곳이 깨지는지 봅니다.
  - 결과:

- [x] **3-3. 한 모듈이 한 가지 일을 하는가**
  - 확인 방법: 300줄 넘는 모듈마다 "이 모듈은 ___를 한다"를 한 문장으로 써 봅니다.
  - 지금 본 것: `api.py` 1,296줄, `raid.py` 1,053줄, `raid_bosses.py` 874줄(보스 목록 매핑 + 달력 대조 + 추천 캐시 + 계산 프로세스), `fields.py` 760줄, `reference.py` 748줄, `box.py` 662줄.
  - 판단 기준: `raid_bosses.py`처럼 한 문장에 "그리고"가 두 번 넘게 들어가면 나눌 후보.
  - 다시 본 것 (2026-12-09, 패키지 나누기 뒤): 300줄 넘는 모듈 12개를 한 문장씩 써 봤습니다.
    | 모듈 | 줄 | 한 문장 | 판단 |
    |---|---|---|---|
    | `battle/raid_bosses.py` | 898 | 지금 보스 목록을 내려받아 저장**하고**, 게임 데이터에 맞추**고**, 이벤트 달력과 대조**하고**, 보스별 추천을 캐시하며 계산 프로세스를 돌린다 | **고칠 것** |
    | `battle/raid.py` | 1,053 | 레이드 한 판을 시뮬레이션해 파티를 추천한다. 그런데 전투 공통 부품(`Move`·`find_move`·`types_of`·`damage`·`dodge_settings`·`rank`·`TYPE_NAMES`)도 여기 있어 `max_battle`·`rankings`·`boxview`가 레이드 모듈에 기댑니다 | 나중에 |
    | `scan/fields.py` | 760 | OCR 줄에서 칸 값을 뽑**고** 프레임을 개체별로 묶는다 | 나중에 |
    | `box/accuracy.py` | 332 | 판독이 저장값과 얼마나 맞는지 잰다. 자동 저장 문턱(`gate`)도 여기 있음 | 괜찮음 |
    | `gamedata/reference.py` 757, `box/box.py` 662, `battle/max_battle.py` 565, `scan/analysis.py` 511, `battle/rankings.py` 431, `gamedata/events.py` 380, `server/routes/scans.py` 350, `scan/live.py` 313 | | 한 가지 일(기준 데이터, 박스 저장소, 맥스배틀 계산, 판독 파이프라인, 순위, 이벤트 달력, 스캔 경로, 실시간 캡처) | 괜찮음 |
  - 고친 것 (2026-12-09, 같은 날 사용자 요청): (가)를 고쳤습니다. `raid_bosses.py`가 `bosses.py`(328줄)·`boss_calendar.py`(345줄)·`boss_recommend.py`(250줄)로 나뉘었고, 기대는 방향은 `boss_calendar` → `bosses` ← `boss_recommend` 한쪽입니다. 다른 모듈이 쓰던 `_known_form`·`_order`는 `known_form`·`order_key`로 공개했습니다. 추천 저장 파일의 키는 그대로라 저장된 추천을 다시 계산하지 않습니다. 실제 데이터에서 읽기 경로 37개 응답이 나누기 전 서버와 같았습니다. 같이 고친 것: 실시간 캡처 API 테스트가 바쁜 컴퓨터에서 가끔 실패하던 것(가짜 캡처가 테스트가 보기 전에 끝남)을 가짜 캡처를 길게 해 고쳤습니다.
  - 결과 (2026-12-09): **고칠 것** 하나, 나중에 둘.
    - (가) `raid_bosses.py`를 셋으로: `bosses.py`(목록 내려받기·저장·게임 데이터에 맞추기·고른 등급, 약 350줄), `boss_calendar.py`(이벤트 달력으로 지금 보스 맞추기·달력 맥스배틀·대조, 약 250줄), `recommend.py`(보스별 추천 캐시·계산 프로세스·요약, 약 250줄). 바깥에서 가장 많이 쓰는 것은 `recommend`(27곳)·`use_processes`·`calendar_max`·`cached`입니다.
    - (나) 나중에: `raid.py`의 전투 공통 부품을 `battle/common.py`로. `max_battle`이 레이드 모듈에서 기본 부품을 가져오는 모양이 풀립니다.
    - (다) 나중에: `fields.py`의 프레임 묶기(`group_frames`·`vote`·`_summarize` 등)를 따로. 한 문장에 "그리고"가 하나라 급하지 않습니다.

- [ ] **3-4. 웹 화면 JS의 경계**
  - 확인 방법: `common.js`에 화면 공용 기능만 있는지, 화면별 JS(`scan.js` 1,230줄, `box.js` 880줄, `raids.js` 545줄)가 서로의 함수를 기대지 않는지 봅니다. 레이드·맥스배틀 화면이 `raids.js`를 함께 쓰는 방식도 봅니다.
  - 결과:

## 4. 코드 작성 방식

- [ ] **4-1. 함수 길이**
  - 지금 본 것: 100줄 넘는 함수 8개입니다. `api.py:88 create_app` 1,155줄, `__main__.py:36 main` 241줄, `max_battle.py:222 simulate` 165줄, `raid.py:313 simulate` 147줄, `raid.py:557 _recommend` 144줄, `review.py:65 normalize` 123줄, `analysis.py:228 apply_reference` 109줄, `raid_bosses.py:457 calendar_check` 106줄.
  - 판단 기준: 시뮬레이션처럼 한 흐름으로 읽혀야 하는 함수는 길어도 괜찮음. 여러 일을 차례로 하는 함수는 나눌 후보.
  - 결과:

- [ ] **4-2. 줄 길이와 읽기 쉬움**
  - 지금 본 것: 120자 넘는 줄 250줄, 160자 넘는 줄 51줄. `pyproject.toml`에는 포매터·린터 설정(ruff, black, 줄 길이)이 없습니다.
  - 판단 기준: 정해 둔 줄 길이가 있는지, 없으면 하나 정할지(ruff 같은 도구를 넣을지).
  - 결과:

- [ ] **4-3. 예외 처리**
  - 확인 방법: `except Exception`과 넓은 `except (OSError, ValueError, KeyError)`가 오류를 삼켜 버리는 곳을 찾습니다.
  - 지금 본 것: `except Exception`이 `api.py` 1, `autosave.py` 1, `live.py` 1, `prewarm.py` 2, `video.py` 1곳.
  - 판단 기준: 삼킨 오류가 사용자 화면이나 로그에 남는지.
  - 결과:

- [ ] **4-4. 주석과 이름**
  - 확인 방법: 주석이 "왜"를 말하는지(날짜와 측정값이 붙은 결정 기록), 이름이 한 가지 뜻으로 쓰이는지 봅니다(예: `entries`, `box`, `data`, `reference`가 같은 것을 가리키는지).
  - 결과:

- [ ] **4-5. 타입 표시**
  - 확인 방법: 공개 함수에 타입 표시가 있는지, `dict`로 주고받는 큰 구조(개체, 보스, 추천 요약)에 정해진 모양(`TypedDict`·`dataclass`)이 있는지 봅니다.
  - 결과:

- [x] **4-6. CSS가 덮어쓰기로 쌓여 있지 않은가**
  - 지금 본 것: `style.css`(1,024줄)에 날짜가 붙은 덮어쓰기 구역이 여러 겹입니다. `open layout`(Fewer boxes), `내 박스`, `레이드 추천`, `이벤트`, `내 박스 도구`, `색과 입력칸`(2026-12-09) 등이 있고, 같은 선택자(예: `.field input`)를 여러 번 다시 정의합니다. `!important` 6곳.
  - 판단 기준: 마지막 덮어쓰기를 원래 자리에 합쳐 한 번만 정의할지.
  - 고친 것 (2026-12-09, 같은 날 사용자 요청): (가)·(나)를 고쳤습니다. `style.css`가 1,024줄에서 814줄로, 규칙이 900개에서 699개로 줄었습니다. 안 쓰는 규칙 72개를 지웠고, 같은 선택자에서 뒤 규칙이 덮어써 효과가 없던 값 210개를 지웠습니다. 남은 덮어쓰기는 원래 자리로 합쳤습니다. 날짜 붙은 덮어쓰기 구역(`open layout`, `Tomato`, `색과 입력칸`)은 주제별 자리로 옮기고 없앴습니다. 같은 선택자가 두 곳에 나오는 것은 17개 남았습니다. 이것은 묶음 규칙과 자기 규칙의 조합으로 일부러 둔 것입니다. 예: 입력칸 모양은 `입력칸` 구역의 묶음 규칙 한 곳에, 크기는 각 자리 규칙에 둡니다. 같은 속성을 뒤에서 다시 바꾸는 곳은 묶음의 변형 2곳만 남았습니다(`.candy-fields`의 배경과 편집 패널 체크 묶음의 안쪽 여백). `!important`는 6줄에서 5줄로 줄었습니다. 확인: 고치기 전 CSS와 후 CSS를 같은 화면에 번갈아 넣고 모든 요소(::before·::after 포함)의 계산된 스타일을 비교했습니다. 대상은 화면 6개(스캔·내 박스·레이드·맥스배틀·이벤트·순위)이고, 너비 1400·1000·700·375px와 밝은·어두운 모드에서 비교했습니다. 마우스 올림·초점 상태, 보스 패널·포켓몬 패널·수정 폼·도구 5개·계산기 대화상자를 연 상태, 실제 데이터에 없는 저장 전 후보 행·편집 입력칸을 같은 구조로 넣은 상태도 비교했습니다. 모두 차이가 0이었습니다. 1px을 일부러 바꾸면 391곳이 잡히는 것으로 비교가 동작함을 확인했습니다.
    - 찾은 버그와 고친 것: 저장 전 후보 행에서 판독이 의심스러운 입력칸(`.cand input.doubt`)의 노란 테두리·배경이 12-09 `색과 입력칸` 이후 보이지 않았습니다. 입력칸 묶음 규칙과 우선순위가 같고 뒤에 있어서 덮어썼습니다. 정리와 따로, 같은 날 사용자 요청으로 고쳤습니다. 의심 규칙을 입력칸 규칙 뒤로 옮기고 `:not(:focus)`를 붙였습니다. 이제 마우스를 올려도 노란 표시가 남고, 입력 중에는 빨간 테두리가 보입니다. 화면에서 노란 테두리가 다시 보이는 것을 확인했습니다.
  - 결과 (2026-12-09): **고칠 것** 둘, 그대로 둘 것 하나. 규칙 900개, 선택자 743개 가운데 122개를 두 번 넘게 정의합니다. 같은 선택자·같은 화면 크기에서 뒤 규칙이 앞 값을 바꾸는 곳이 243곳입니다.
    - (가) **안 쓰는 규칙 69개.** 레이드 추천·이벤트를 개편(2026-11-29)하기 전 클래스 31개(`boss-card`, `quick-row`, `timeline`, `live-card`, `day-pill`, `toolbar-left` 등)를 어느 화면·스크립트도 만들지 않습니다. 지워도 화면은 그대로입니다. `t-*`(타입 색)과 `c-*`(칸 이름)은 스크립트가 이름을 조립해 쓰므로 남깁니다.
    - (나) **같은 선택자를 구역마다 다시 정의.** 입력칸 `.field input`은 기본(131줄) → `open layout`(583줄) → `색과 입력칸`(971줄) 세 번입니다. 색 `:root`는 3줄의 값을 938줄이 모두 바꾸고, 카드·폼·패널 테두리는 기본에서 그렸다가 574줄에서 모두 지웁니다. 뒤 값만 원래 자리에 남기고 날짜 붙은 덮어쓰기 구역을 없앱니다. 확인은 화면 7개(스캔, 내 박스, 레이드, 맥스배틀, 레이드 추천, 이벤트, 순위)의 모든 요소 계산된 스타일을 고치기 전후로 비교해(밝은·어두운 모드) 같아야 합니다.
    - (다) `!important` 12곳(6줄): `[hidden]`과 좁은 화면 열 숨기기(743줄)는 그대로 둡니다. `.inline-field input`·`.max-move input/select`(283·355·356·987줄)는 입력칸 규칙과 우선순위를 다투느라 붙은 것이라 (나)를 하면서 줄일 수 있으면 줄입니다.

## 5. 속도

- [ ] **5-1. 화면마다 여는 시간** (2026-12-09 이 PC, 실제 박스 910마리)
  - 지금 본 것: 레이드 추천 약 0.8초(저장된 추천 0.14초), 내 박스 목록 그리기 0.03초 + `api/pokemon` 0.2초, 순위 0.28초, 이벤트·스캔 0.1초 안팎.
  - 확인 방법: 브라우저 개발자 도구 Network 탭, 또는 `curl -w "%{time_total}" http://127.0.0.1:8000/p/<프로필>/api/...`. `localhost` 대신 `127.0.0.1`로 재야 curl의 IPv6 지연 0.2초가 빠집니다.
  - 확인할 곳: iPhone Safari(같은 Wi-Fi)에서 같은 화면을 열었을 때.
  - 결과:

- [ ] **5-2. 계산 시간**
  - 지금 본 것: 새 보스 하나 1.5~15초, 날씨 비교를 포함한 다른 보스 계산 41초(한카리아스 3성), 미리 계산 한 바퀴 81초(보스 23개). 시뮬레이션 메모는 서버를 다시 켜면 비고, 맥스배틀에는 아직 쓰지 않습니다.
  - 판단 기준: 사용자가 기다리는 계산인지, 뒤에서 도는 계산인지.
  - 결과:

- [ ] **5-3. 계산 중에도 화면이 빠른가**
  - 확인 방법: 다른 보스 계산을 하나 걸어 두고, 그동안 `api/pokemon`, `api/events`, `api/rankings`를 잽니다.
  - 지금 본 것: 0.04~0.36초(2026-12-09).
  - 결과:

- [ ] **5-4. 데이터가 커질 때**
  - 확인 방법: 박스 2,000마리·5,000마리를 합성해서 `api/pokemon`, 순위, 미리 계산 시간이 어떻게 늘어나는지 봅니다. 늘어나는 모양이 마리 수에 비례하는지, 그보다 가파른지 봅니다.
  - 결과:

## 6. 데이터와 안정성

- [ ] **6-1. SQLite를 여러 곳에서 동시에 쓸 때**
  - 확인 방법: 박스 DB를 여는 곳(`box.py`, `backup.py`, `accuracy.py`)의 `timeout`, 트랜잭션, 쓰기 잠금을 봅니다. 서버와 명령줄, 스캔 작업자가 함께 쓸 때 잠김이 나는지 봅니다.
  - 결과:

- [ ] **6-2. 저장 형식이 바뀔 때**
  - 확인 방법: DB 스키마·추천 캐시·백업 파일에 버전이 있는지, 예전 데이터를 열 때 옮기는 코드와 테스트가 있는지 봅니다.
  - 결과:

- [ ] **6-3. 백업과 복원**
  - 확인 방법: 복원 전에 자동 백업이 되는지, 백업이 반쯤 써진 채로 남지 않는지(`.partial` 같은 방식), 실제로 복원해 본 기록이 있는지 봅니다.
  - 결과:

- [ ] **6-4. 프로필이 서로 섞이지 않는가**
  - 확인 방법: 프로필 경로(`/p/<id>/`)마다 박스, 캐시, 최근 설정(`recent_options`)이 나뉘는지 봅니다.
  - 결과:

## 7. 테스트

- [ ] **7-1. 전용 테스트 파일이 없는 모듈**
  - 지금 본 것: `analysis`, `api`, `fields`, `forms`, `level`, `ocr`, `reference`, `review`, `store`, `video`(+`__main__`). 다른 테스트 파일에서 함께 다루는 경우가 있으니(예: `ReviewTests`는 `test_box.py` 안), 실제로 빠진 동작이 있는지 봅니다.
  - 결과:

- [ ] **7-2. 테스트가 합성 입력만 쓰는가**
  - 기준: CLAUDE.md "합성 입력만 테스트나 CI에 사용".
  - 확인 방법: `tests/`에서 `data/`나 실제 영상·DB 경로를 찾습니다.
  - 결과:

- [ ] **7-3. 실제 기기·전투 수치 검증 범위**
  - 확인 방법: README와 `docs/raid-validation.md`에서 "확인함"과 "확인 안 함"이 구분돼 있는지 봅니다(예: Mac Vision 대 Windows OCR 같은 프레임 비교, 이벤트 3성 라이츄가 알로라 모습인지).
  - 결과:

## 8. 보안과 개인정보

- [ ] **8-1. 집 네트워크 모드(`--lan-ip`)**
  - 확인 방법: 접속 암호(12자 이상, Basic 인증), 허용 호스트(`TrustedHostMiddleware`), 다른 사이트 요청 막기(Origin 검사)가 모든 쓰기 요청에 걸리는지 봅니다.
  - 결과:

- [ ] **8-2. 브라우저에 남는 것**
  - 지금 본 것: 응답은 기본 `no-store`, 포켓몬 이미지만 하루 캐시(2026-12-09), 큰 응답은 gzip.
  - 결과:

- [ ] **8-3. 내보낸 파일과 로그에 개인정보가 남는가**
  - 확인 방법: 내보내기(`export.py`, `ai_export.py`)와 서버 로그에 들어가는 값을 봅니다.
  - 결과:

## 9. 개발 환경

- [ ] **9-1. 같은 결과가 다시 나오는가**
  - 확인 방법: `uv.lock`으로 의존성이 고정되는지, Mac과 Windows에서 같은 테스트가 같은 결과를 내는지(Mac 전용 7개 제외) 봅니다.
  - 결과:

- [ ] **9-2. 줄바꿈과 인코딩**
  - 지금 본 것: `.gitattributes`는 `* text=auto`이고 `*.md`, `*.py`만 `eol=lf`로 정해 두었습니다. 그래서 Windows 작업 폴더에서 웹 파일(`box.js`, `style.css` 등)은 CRLF가 되고, 커밋할 때마다 "LF will be replaced by CRLF" 경고가 나옵니다.
  - 판단 기준: `*.js`, `*.css`, `*.html`도 `eol=lf`로 정할지.
  - 결과:

## 확인 순서 제안

영향이 큰 것부터 보려면 이 순서를 권합니다.

1. 2-1과 3-3(`api.py` 크기와 계층)
2. 3-1(순환 의존)
3. 4-6(CSS 덮어쓰기)
4. 5-4(박스가 커질 때)
5. 7-1(빠진 테스트)

나머지는 위에서부터 차례로 봅니다.
