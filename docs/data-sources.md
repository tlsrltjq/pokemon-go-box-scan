# 외부 자료 출처

이 앱이 인터넷에서 받아 오는 자료를 한곳에 모았습니다. Mac에서 처음 설치하거나 자료를 갱신할 때, 무엇을 어디서 받아 어디에 두는지 이 문서만 보면 알 수 있게 했습니다.

## 한눈에 보기

| 자료 | 받는 곳 | 받는 때 | 저장 위치 | Git에 넣는가 |
| --- | --- | --- | --- | --- |
| 현재 레이드·맥스배틀 보스 | pokemon-go-api | 3시간이 지나면 저절로 | `data/raid-bosses/<UTC 시각>-pokemon-go-api/` | 아니요 |
| 이벤트 달력, 레이드 라인업 | ScrapedDuck(LeekDuck 정리), LeekDuck | 3시간이 지나면 저절로 | `data/events/<UTC 시각>-ScrapedDuck/` | 아니요 |
| 필드 리서치 | ScrapedDuck(LeekDuck 정리) | 12시간이 지나면 저절로 | `data/research/<UTC 시각>-ScrapedDuck/` | 아니요 |
| 포켓몬·폼·그림자 출시 목록 | PvPoke 게임 데이터 | 하루가 지나면 저절로 | `data/availability/<UTC 시각>-PvPoke/` | 아니요 |
| 메가·다이맥스·거다이맥스 출시 목록 | Bulbapedia(커뮤니티 위키) | 사흘이 지나면 저절로 | `data/releases/<UTC 시각>-Bulbapedia/` | 아니요 |
| 기준 데이터(종족값·CP 배율·기술·한국어 이름) | alexelgt/game_masters, PoGo API, PokeAPI | `reference update` 명령이나 스캔 화면의 `기준 데이터 받기`를 쓸 때만 | `data/reference/<버전>/` | 아니요 |
| 포켓몬 이미지 | Pokémon Showdown 픽셀 스프라이트 | `내 박스`·`레이드 추천`·`이벤트`의 `포켓몬 이미지 받기`를 누를 때만 | `data/sprites/` | 아니요(개인 사용만) |

위의 목록 다섯은 `serve`로 켠 서버와 휴대폰 앱이 저절로 새로 받습니다([목록을 저절로 새로 받기](#목록을-저절로-새로-받기), 2026-12-29 사용자 결정. 그 전에는 누를 때만 받았습니다). 화면의 `갱신`과 `raids update` 명령은 다섯을 바로 확인합니다. 휴대폰 앱은 기준 데이터와 이미지를 받지 않습니다. 앱을 만들 때 컴퓨터에 있던 것이 들어갑니다.

인터넷에 접속하는 곳은 이것이 전부입니다. 코드에서는 `urlopen`을 부르는 세 곳, `boxscan/gamedata/download.py`(목록 다섯), `boxscan/gamedata/reference.py`, `boxscan/gamedata/sprites.py`뿐입니다. 영상 처리, OCR, 레벨 계산, 추천, 화면 표시는 받아 둔 자료만 쓰고 외부에 접속하지 않습니다. 웹 페이지도 외부 글꼴·스크립트·이미지를 불러오지 않습니다.

외부로 보내는 것은 받을 파일의 주소와, 그 파일을 지난번에 받을 때 출처가 붙여 준 표시뿐입니다. 박스 값, 영상, 판독 결과, 별명은 보내지 않습니다. 포켓몬 이미지도 2026-12-31부터는 기준 데이터에 있는 것을 모두 받아, 어떤 포켓몬을 가졌는지 드러나지 않습니다(전에는 박스에 있는 포켓몬의 이미지를 받았습니다). 받는 프로그램을 밝히는 말(`User-Agent`)은 누구나 똑같고 사용자를 알 수 있는 것이 없습니다. 기준 데이터를 받을 때만 이 프로그램의 이름이 들어갑니다(`boxscan-reference/0.3`). 다만 출처 사이트에는 웹페이지를 볼 때와 같이 요청이 온 인터넷 주소(IP)와 시각이 보입니다.

`data/` 폴더 전체는 `.gitignore`에 들어 있어 커밋되지 않습니다.

**이 자료를 담아 만든 휴대폰 앱은 자기 휴대폰에만 넣습니다.** 자료마다 다시 나눠 줘도 되는지와, 공개판에서 바꿀 수 있는 출처는 [android-release.md](android-release.md) 2장에 있습니다.

## 목록을 저절로 새로 받기

2026-12-29에 사용자가 "앱이나 웹에서 자동갱신을 시키고싶은데"라고 해서 넣었습니다. 다른 앱은 어떻게 하는지 먼저 찾아보고 간격을 정했습니다.

**언제 받나**

- 컴퓨터: `serve`로 켠 서버가 켜질 때와 켜져 있는 동안, 오래된 목록만 받습니다. 화면을 열어 두지 않아도 됩니다.
- 휴대폰 앱: 앱이 화면에 있는 동안만 받습니다. 열거나 돌아왔을 때 오래된 것이 있으면, 저장된 목록을 먼저 보여 주고 뒤에서 받아 바꿉니다. 화면에 없을 때와 스캔하는 동안에는 받지 않습니다.
- 한 주소를 5분 안에 두 번 묻지 않습니다. `갱신`을 거듭 눌러도 같습니다. ScrapedDuck이 그렇게 부탁하고, GitHub도 5~10분 된 사본으로 답해서 더 물어도 새것이 없습니다.

| 목록 | 오래된 것으로 보는 때 | 까닭(2026-12-29에 확인) |
| --- | --- | --- |
| 보스 | 3시간 | 출처의 계획은 하루 8번이지만 12월 22~29일에는 하루 2.3번 돌았고, 내용이 바뀐 것은 5~9월에 하루 0.6번이었다. 더 자주 물어도 빨라지지 않는다. 우리가 더하는 늦음은 평균 1시간 반이다 |
| 이벤트 달력, 레이드 라인업 | 3시간 | 하루 4번쯤 새로 만들어지고 거의 날마다 바뀐다 |
| 이벤트 안내 페이지 | 24시간 | 바뀌었는지만 물을 방법이 없어 볼 때마다 통째로 온다. 얼마나 자주 물어도 되는지 LeekDuck이 적어 둔 것도 없다 |
| 필드 리서치 | 12시간 | 거의 달마다 한 번 바뀐다. 바뀐 날을 반나절 안에 따라잡는다 |
| 포켓몬·폼 출시 목록(PvPoke) | 24시간 | 이틀에 한 번꼴로 바뀌고 다섯 가운데 가장 크다 |
| 메가·다이맥스 출시 목록(Bulbapedia) | 72시간 | 한 주에 세 쪽 가운데 한 쪽이 바뀌었다. 다섯 가운데 이곳만 이름을 밝히지 않은 프로그램을 막는다 |

**얼마나 받나.** 바뀌었는지부터 묻고(`ETag`, `Last-Modified`), 바뀐 파일만 압축해서 받습니다. 바뀌지 않은 주소 하나에 4~6 KB가 들고 대부분은 암호화된 연결을 여는 데 쓰입니다. 하루에 컴퓨터를 온종일 켜 두면 약 0.36 MB, 앱을 세 번 열면 약 0.25 MB, 한 번 열면 약 0.2 MB로 셈했습니다. 처음 한 번은 약 0.3 MB입니다. 예전의 `갱신`은 누를 때마다 1.5 MB를 받았습니다. 모바일 데이터에서도 똑같이 받는 까닭입니다.

**받은 뒤.** 내용이 같으면 새 버전을 만들지 않고 확인한 때만 `data/lists.json`에 적습니다. 그래서 `확인한 때`와 `지금 내용을 받은 때`가 따로 있습니다. 내용이 바뀌었으면 새 버전을 만들고, 새 보스의 추천을 바로 뒤에서 계산하고, 열려 있는 화면은 1분 안에 스스로 바뀝니다. 고른 등급, 펼친 카드, 찾던 글자, 보던 자리는 그대로 둡니다. 받은 원본은 다음에 견주려고 `data/downloads/`에 두고, 30일 동안 쓰지 않은 것은 지웁니다. 휴대폰 앱을 새 판으로 바꿔도 휴대폰이 받은 더 새 목록이 남습니다.

**받지 못했을 때.** 있던 목록을 그대로 쓰고, 화면에 마지막으로 확인한 때와 까닭, 다시 확인할 때를 작게 보여 줍니다.

| 무슨 일 | 다시 확인하는 때 |
| --- | --- |
| 연결되지 않음 | 2분, 5분, 15분 뒤, 그다음부터 1시간마다. 앱을 열거나 돌아오면 바로(30초 안에는 한 번만) |
| 출처에 문제가 있음, 읽을 수 없는 내용이 옴 | 15분, 1시간 뒤, 그다음부터 그 목록의 간격대로 |
| 출처가 내주지 않거나 파일이 없음(401·403·404·410) | 15분 뒤, 그다음부터 하루에 한 번 |
| 출처가 쉬어 달라고 함(`Retry-After`) | 위의 때와 출처가 말한 때 가운데 늦은 쪽(길어도 하루) |

**다른 앱에서 배운 것(2026-12-29 조사).** 공개된 소스와 도움말에서 읽었고, 방식만 참고했습니다.

- 목록을 저장해 두는 앱은 거의 모두 저장된 것을 먼저 보여 주고 뒤에서 받습니다. 오래된 것으로 보는 때는 [Pokebattler](https://www.pokebattler.com/raids) 30분, [PokéZoneBuddy](https://github.com/dannymarx/PokeZoneBuddy) 30분, [PokeTrack](https://github.com/dskmusic/poketrack) 1시간, 뉴스 앱 [NetNewsWire](https://github.com/Ranchero-Software/NetNewsWire) 15분, 팟캐스트 앱 [AntennaPod](https://github.com/AntennaPod/AntennaPod) 12시간처럼 10분에서 12시간 사이입니다.
- 저장된 것이 있으면 실패해도 화면을 가리지 않고 작게 적습니다. 연결 문제는 확인한 것으로 치지 않습니다.
- 앱이 화면에 없을 때 받는 일은 [Android](https://developer.android.com/develop/background-work/background-tasks/persistent/getting-started/define-work)도 [Apple](https://developer.apple.com/documentation/backgroundtasks/bgtaskrequest/earliestbegindate)도 시각을 보장하지 않습니다. 저장된 것을 먼저 보여 주면 잃는 것은 열고 나서 몇 초뿐이라 넣지 않았습니다. Android 15부터는 떠난 앱의 연결이 끊기므로, 그때 끊긴 받기는 실패로 적지 않습니다.
- 끄는 설정은 주로 화면에 없을 때도 받거나 큰 파일을 받는 앱에 있었습니다. 우리는 그렇지 않아 지금은 넣지 않았습니다. **앱을 남에게 나눠 줄 때 다시 정합니다.** 누르지 않아도 출처 사이트에 IP 주소가 가기 때문입니다.
- Poke Genie, Calcy IV, GO Hub가 언제 새로 받는지는 공개된 글에서 찾지 못했습니다.

**확인한 것(2026-12-29).** 새 코드로 실제 출처에서 받아 봤습니다(임시 폴더). 처음에는 주소 13개가 모두 답했고 푼 크기로 1.5 MB였습니다. 5분 뒤 다시 물으니 9개는 바뀌지 않았다고 답했고(Bulbapedia 세 쪽 포함), 그런 답이 없는 이벤트 페이지 4개만 통째로 왔습니다. 하루에 받는 양은 이렇게 잰 값으로 셈한 것이고 실제 휴대폰에서 하루를 재지는 않았습니다. 안드로이드 앱은 서명된 출시용 빌드를 가상 휴대폰에서 켜고, 비행기 모드를 켜고 끄며 실제 출처에서 받아 봤습니다([android-app.md](android-app.md) 8.4). 아이폰 앱은 같은 날 Mac의 시뮬레이터에서 받아 봤습니다. 목록 다섯을 처음 받을 때 주소 13개, 240 KB쯤이었습니다([iphone-release.md](iphone-release.md) 5장). 실제 아이폰에서는 아직 받아 보지 않았습니다.

코드는 `boxscan/battle/sources.py`(간격, 실패한 뒤의 때), `boxscan/battle/refresher.py`(때가 되면 받기), `boxscan/gamedata/download.py`(바뀐 것만 받기), `boxscan/server/web/lists.js`(화면이 스스로 바뀌기)에 있습니다.

## Mac에서 한 번에 받기

```sh
uv run --locked python -m boxscan reference update   # 기준 데이터, 약 20MB
uv run --locked python -m boxscan raids update       # 보스 목록, 이벤트 달력, 리서치, 출시 목록
uv run --locked python -m boxscan serve
```

둘째 줄은 건너뛰어도 됩니다. `serve`가 켜지면서 없는 목록을 받습니다.

포켓몬 이미지는 명령이 없고 화면에서 받습니다. 기준 데이터를 받은 뒤 `내 박스`·`레이드 추천`·`이벤트`에서 `포켓몬 이미지 받기`를 한 번 누르면, 기준 데이터에 있는 모든 포켓몬과 모습을 이로치까지 받습니다(약 2,700장, 3 MB). 박스가 늘어도 다시 누를 일이 없습니다. 새 포켓몬이 나와 기준 데이터를 갱신했을 때 한 번 더 누르면 되고, 이미 받은 파일은 다시 받지 않습니다. 휴대폰 앱에는 앱을 만들 때 컴퓨터에 있던 이미지가 들어가므로, 앱을 만들기 전에 눌러 둡니다.

설치 단계의 `brew install`, `git clone`, `uv sync`는 Homebrew·GitHub·PyPI에서 도구와 패키지를 받습니다. 앱이 실행 중에 접속하는 곳은 아닙니다.

## 자료별 상세

### 기준 데이터

| 파일 | 주소 | 쓰는 곳 |
| --- | --- | --- |
| `game_master.json` | https://raw.githubusercontent.com/alexelgt/game_masters/master/GAME_MASTER.json | 종족값, 정수 레벨 CP 배율, 기술 위력·에너지, 배울 수 있는 기술, 메가·원시회귀, 타입 상성, 회피 설정 |
| `pokemon_stats.json` | https://pogoapi.net/api/v1/pokemon_stats.json | 게임 마스터에 없는 종의 종족값, 교차 검사 |
| `cp_multiplier.json` | https://pogoapi.net/api/v1/cp_multiplier.json | CP 배율 교차 검사 |
| `pokemon_species_names.csv` | https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/pokemon_species_names.csv | 한국어·영어 종 이름 ↔ 도감 번호 |
| `move_names.csv` | https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/move_names.csv | 한국어 기술 이름 |

- 받은 원본과 정리한 `reference.json`, 받은 시각·주소·SHA-256이 담긴 `manifest.json`을 버전 폴더에 두고 `data/reference/current`가 쓰는 버전을 가리킵니다. 새 자료가 검사를 통과하지 못하면 이전 버전을 계속 씁니다.
- 앱을 업데이트한 뒤에는 내려받지 않고 정리 파일만 다시 만드는 `reference rebuild`로 충분한 경우가 많습니다(메가 설정, 회피 설정처럼 새로 읽는 값이 생겼을 때).
- 게임 마스터는 게임 파일에서 추출한 비공식 자료이고 저장소에는 교육용이라고만 적혀 있습니다. PokeMiners 게임 마스터가 2026-08-29 이후 갱신되지 않아 2026-11-15에 alexelgt로 바꿨습니다.
- 재배포 조건(2026-12-29 확인): alexelgt/game_masters와 pogoapi.net에는 사용권이 없어 다시 나눠 줘도 된다고 볼 수 없습니다. PokeAPI는 BSD-3이라 고지문을 넣으면 됩니다. 그래서 저장소에 넣지 않고 사용자가 직접 받게 합니다.

### 현재 레이드·맥스배틀 보스

| 파일 | 주소 |
| --- | --- |
| `raidboss.json` | https://pokemon-go-api.github.io/pokemon-go-api/api/raidboss.json |
| `maxbattles.json` | https://pokemon-go-api.github.io/pokemon-go-api/api/maxbattles.json |

- 출처: [pokemon-go-api](https://github.com/pokemon-go-api/pokemon-go-api). LeekDuck 레이드 보스 페이지와 Snacknap 맥스배틀 목록을 다시 정리한 자료입니다. 하루 8번 새로 만들 계획이지만 실제로는 덜 돕니다(12월 22~29일에 하루 2.3번, 7월에는 5.2번).
- 맥스배틀 목록(`maxbattles.json`)은 이 컴퓨터에 남은 20벌(12월 8~29일) 모두에서 비어 있었습니다. 저절로 받아도 채워지지 않습니다.
- 최근 20개 버전을 남기고(휴대폰 앱은 목록마다 2개), 실패하면 이전 목록을 씁니다. 다른 공급원과의 비교는 README의 `지금 열린 레이드`에 있습니다.
- 재배포 조건(2026-12-29 확인): 저장소에 사용권이 없고 `composer.json`에는 독점이라고 적혀 있습니다. 원천인 Snacknap의 약관은 긁어 가기를 금지합니다. 다시 나눠 줄 수 없는 것으로 봅니다.

### 이벤트 달력

| 파일 | 주소 |
| --- | --- |
| `events.json` | https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/events.json |
| `research.json`(필드 리서치, `data/research/`에 저장) | https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/research.json |
| `raid-lineups.json` | https://leekduck.com/raids/manifest.json |
| 7일 안의 이벤트 안내 페이지(15개까지) | https://leekduck.com/ 아래의 그 이벤트 페이지 |

- 출처: [ScrapedDuck](https://github.com/bigfoott/ScrapedDuck). LeekDuck 이벤트 목록을 LeekDuck의 허락을 받아 정리한 자료입니다.
- 이용 조건: ScrapedDuck·LeekDuck 출처 표시, 유료화·광고 수익 금지. 화면 아래에 출처를 표시합니다. 개인 사용에는 문제가 없지만 유료 앱에는 쓸 수 없습니다. 아래 두 줄은 LeekDuck에서 직접 읽는 것이라 ScrapedDuck이 받은 허락에 들어가지 않습니다. LeekDuck에는 다시 써도 된다는 조건이 적혀 있지 않습니다(2026-12-29 확인).
- `레이드 추천`과 `이벤트` 화면은 저장된 달력과 저장된 보스 목록을 현지 시각으로 맞춰 보고 어긋나면 알립니다. 이때도 내려받지 않습니다(README `목록과 달력 맞춰 보기`).
- 최근 10개 버전을 남기고, 실패하면 이전 달력을 씁니다. 달력 항목을 누르면 LeekDuck 안내 페이지가 브라우저 새 탭으로 열립니다(사용자가 누를 때만).

### 포켓몬 이미지

| 종류 | 주소 형식 | 저장 이름 |
| --- | --- | --- |
| 기본 | `https://play.pokemonshowdown.com/sprites/gen5/<이름>.png` | `<도감 번호>.png` |
| 모습·메가 | `.../gen5/typhlosion-hisui.png`, `.../gen5/charizard-megax.png` | `157-hisui.png`, `6-megax.png` |
| 이로치 | `https://play.pokemonshowdown.com/sprites/gen5-shiny/<이름>.png` | `<도감 번호>[-모습].s.png` |

- 출처: [Pokémon Showdown sprites](https://play.pokemonshowdown.com/sprites/)의 5세대 스타일 픽셀 스프라이트(96×96, 배경 투명, 장당 약 1KB).
- 이름은 기준 데이터의 영어 종 이름(글자만, 소문자)과 모습으로 만듭니다. 지역 모습은 `alola`·`galar`·`hisui`·`paldea`, 메가는 `mega`·`megax`·`megay`, 원시회귀는 `primal`, 나머지 폼은 게임 데이터 모습 이름(`therian` 등)을 씁니다. 기본 모습(`Normal`, 화신폼 등)은 모습 없이 받습니다.
- **무엇을 받나:** 기준 데이터에 있는 모든 종과 모습(지역 모습, 폼, 행사 옷), 메가와 원시회귀, 그리고 각각의 이로치입니다. 보스 목록과 일정에만 나오는 모습도 받습니다. 2026-12-31에 사용자가 "그냥 모든 포켓몬을 한번에 줘야할거같은데"라고 해서 바꿨습니다. 전에는 박스와 보스 목록, `순위`에 나오는 것만 받아서, 앱을 만든 뒤에 잡은 포켓몬은 앱에 그림이 없었습니다.
- **출처에 있는 것만 묻기:** 기준 데이터에는 출처에 없는 행사 옷이 많습니다. 그래서 먼저 출처의 목록 쪽 둘(`.../sprites/gen5/`, `.../sprites/gen5-shiny/`, 각각 약 0.45 MB)을 읽고, 거기 있는 것만 받습니다. 목록을 읽지 못하면 하나씩 묻습니다. 2026-12-31의 목록으로 세면 이름 3,128개 가운데 2,698개가 출처에 있고 430개가 없습니다.
- **출처에 없는 것:** 기본 모습의 이미지를 대신 보여 주고, 이름과 물어본 때를 `data/sprites/absent.json`에 적습니다. 30일이 지나면 단추가 `새 포켓몬 이미지 확인`이 되고, 누르면 다시 찾습니다. 전에는 `<이름>.png.none` 파일로 기억해 다시는 묻지 않았습니다. 그 파일은 다음에 이미지를 받을 때 지웁니다. 이미지를 하나도 받지 않았을 때는 이름의 첫 글자를 흐리게 보여 줍니다.
- **출처의 이름이 다른 모습:** 저장 이름은 게임 데이터의 것이고 받는 주소만 출처의 이름입니다. 안농의 `!`·`?`, 깝질무와 트리토돈의 동쪽바다, 암컷의 모습이 따로 있는 포켓몬, 지가르데 10%폼, 마기아나의 500년 전의 색, 노고고치의 세 마디 모습처럼 21가지입니다(`sprites.py`의 `SOURCE_FORMS`).
- **받다가 끊기면:** 열두 장을 잇달아 받지 못하면 그만둡니다. 다시 누르면 남은 것부터 받습니다.
- `data/sprites/manifest.json`에 출처와 받은 시각, 파일 수를 남깁니다.
- 게임 회사의 저작물입니다. 내 컴퓨터에서 개인적으로 보는 용도로만 받고 저장소에 넣거나 다시 배포하지 않습니다. 공개 출시 때는 쓸 수 없습니다. 이용 조건은 따로 확인하지 않았습니다.
- **2026-12-31:** 새 방식은 가짜 출처로 확인했습니다(`tests/test_sprites.py`, 그리고 웹 화면에서 단추를 눌러 모두 받기, 한 달 뒤 다시 확인하기, 인터넷이 없을 때). 목록 쪽을 읽는 부분은 그날 받아 둔 실제 쪽으로 봤습니다. 그날 22:34에 실제 출처에서도 데이터 폴더의 사본으로 단추를 눌러 받았습니다. 없던 466개를 찾아 20장을 받았고 446개는 출처에 없었습니다. 받지 못한 것은 없고, 바로 한 번 더 누르니 아무것도 묻지 않았습니다(두 번 합쳐 3.7초). 모두 2,700장(2.7 MB)이 됐고, 위에서 센 대로 이름 3,128개 가운데 2,698개가 있고 430개는 출처에 없습니다. 나머지 두 장은 보스 목록에만 나오는 메가눈여아의 것입니다. 빠진 것은 없습니다. 이 이미지를 넣은 아이폰 앱도 시뮬레이터에서 봤습니다. 게임 데이터의 1,024종이 이로치까지 모두 나오고, 지어낸 박스 900마리에서 이미지가 빠진 줄이 없습니다.

### 출시 목록

`순위` 화면이 게임에 나온 것만 보여 주려고 씁니다. 게임 데이터에는 아직 나오지 않은 포켓몬·폼·메가·거다이맥스도 들어 있고(2026-12-08 코라이돈, 가라르 불비달마 달마모드, 이올브의 거다이맥스 기술), 출시된 다이맥스 종 목록은 아예 없기 때문입니다.

| 파일 | 주소 | 쓰는 곳 |
| --- | --- | --- |
| `dynamax.wiki` 등 위키 원문 3개 | `https://bulbapedia.bulbagarden.net/w/index.php?title=<페이지>&action=raw` (Dynamax_(GO), Gigantamax_(GO), Mega_Evolution_(GO)) | 메가·원시, 다이맥스, 거다이맥스의 출시일 |
| `gamemaster.json` | https://raw.githubusercontent.com/pvpoke/pvpoke/master/src/data/gamemaster.json | 종·지역 모습·폼·그림자의 출시 여부(`released`) |

- Bulbapedia: 사람이 고치는 커뮤니티 위키(CC BY-NC-SA, 비상업 조건)입니다. 출시일 표를 읽어 오늘까지 나온 것만 씁니다. 표에서 읽은 줄이 너무 적으면 형식이 바뀐 것으로 보고 이전 목록을 씁니다. 코드는 `boxscan/gamedata/releases.py`.
- PvPoke: 커뮤니티 PvP 도구의 게임 데이터(코드와 데이터 MIT 라이선스)로, 폼·그림자·메가마다 `released` 표시가 있습니다. 2026-12-08 기준 약 0.9MB, 1,753개 항목 중 1,623개가 출시로 표시되어 있습니다. PvPoke와 게임 데이터의 폼 이름(`kyurem_white` ↔ `White`, `tauros_aqua` ↔ `Paldea_Aqua`)을 맞추는 규칙과 기본 폼("Normal")을 정하는 규칙은 `boxscan/gamedata/availability.py`에 있습니다. PvPoke에 없는 폼은 나오지 않은 것으로 봅니다. 읽은 항목이 1,000개보다 적거나 형식이 다르면 이전 목록을 씁니다.
- 두 자료 모두 원문·읽은 표·SHA-256이 담긴 `manifest.json`을 버전 폴더에 두고 최근 5개 버전을 남깁니다. 실패하면 `레이드 추천`에 이유를 알리고 이전 목록을 씁니다. 목록을 받기 전에는 순위가 게임 데이터의 모든 폼·메가를 쓰고 화면 위에 그렇다고 알립니다.
- 둘 다 2차 자료라 틀릴 수 있습니다. 공개 출시 때는 Bulbapedia의 비상업 조건을 다시 확인해야 합니다.

## 다시 받기와 지우기

| 하고 싶은 일 | 방법 |
| --- | --- |
| 기준 데이터 갱신 | `reference update` (이전 버전도 남고, `저장 공간 정리`에서 최근 두 버전만 남김) |
| 보스 목록·이벤트·출시 목록 갱신 | 버튼 또는 `raids update` |
| 포켓몬 이미지를 처음부터 다시 받기 | `data/sprites/` 폴더를 지우고 `포켓몬 이미지 받기` |
| 출처에 없다고 기억한 이미지만 다시 시도 | 30일이 지나면 단추로 다시 찾는다. 바로 하려면 `data/sprites/absent.json`을 지우고 `포켓몬 이미지 받기` |
| 받은 자료가 언제 어디서 왔는지 확인 | 각 폴더의 `manifest.json` |

## 계산에 쓰지만 받지 않는 값

레이드·맥스배틀 등급표(보스 HP, CP 배율), 그림자 레이드 격앙 수치처럼 게임 마스터에 없는 값은 공개 자료를 보고 코드에 적었습니다. 참고한 페이지와 확인 날짜는 README의 `레이드 추천`, `맥스배틀 추천`과 `boxscan/battle/raid.py`·`boxscan/battle/max_battle.py` 등급표의 `sources`와 `raid.py`의 `SHADOW_SOURCES`에 있습니다. 앱이 이 페이지에 접속하지는 않습니다.
