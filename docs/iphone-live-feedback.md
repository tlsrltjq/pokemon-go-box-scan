# 게임 중에 "다 읽었음"을 알려 주는 방법 — 실현 가능성 검토

- 문서 ID: `pokemon-go-box-scan-iphone-live-feedback`
- 작성·확인일: 2026-11-29 (Asia/Seoul)
- 상태: **조사 기록.** 4장의 Mac 소리 개선(빠뜨림 경고·화면별 소리)은 2026-11-29 구현했다(음성 안내와 AirPlay 실기기 확인은 남음). iPhone 앱(5장)은 구현 전·결정 전이며 시제품은 만들지 않았다. 아래 "가능"은 문서·포럼에 근거한 판단이며 실기기에서 확인하지 않았다.
- 2026-12-23: 3.2의 제약은 iOS 26까지의 **방송 확장**에 대한 것이다. iOS 27부터는 앱 자신이 게임 뒤에서 화면을 읽고 소리·작은 창·다이내믹 아일랜드로 알릴 수 있어(문서와 다른 앱의 보고로 확인, 우리 앱의 실기기 확인은 전) 경로 2를 그 방식으로 만들었다([iphone-app.md](iphone-app.md)).
- 관련: [README](../README.md) "실시간 캡처", [iphone-offline-scan.md](iphone-offline-scan.md) 8장(ReplayKit을 채택하지 않은 이유), [mobile-architecture.md](mobile-architecture.md) 3.2장

## 1. 질문과 결론

질문: 녹화는 불편하다. 빨리 넘기다 보면 무엇이 찍혔는지 모르고, 나중에야 빠진 화면을 안다. 포켓몬 GO를 하는 동안 포켓몬마다 상세·기술·조사·맥스기술 화면을 읽었는지 바로 알려 줄 수 있는가.

결론:

1. **알려 주는 수단이 가장 큰 제약이다.** 판독(OCR·IV)은 어느 경로로도 된다. 그러나 포켓몬 GO가 앞에 있는 동안 iPhone 쪽에서 알림 배너·소리·진동을 확실히 낼 방법을 찾지 못했다(3.2). 배너가 뜨더라도 화면 위쪽(별명·CP 자리)을 가려 판독을 망칠 수 있다.
2. 그래서 **지금 가장 확실한 신호는 Mac 스피커의 소리**다. 이미 있는 실시간 캡처에 소리 종류를 늘리는 것이 비용 대비 효과가 가장 크다(경로 1, 반나절~1일).
3. 다만 지금은 "다 읽음" 소리만 있고 **"앞 포켓몬을 빠뜨리고 넘김" 경고는 없다.** 사용자의 불편(빨리 넘겨서 놓침)에 직접 닿는 것은 이 경고다(4장).
4. iPhone 앱(ReplayKit 방송 확장)은 Mac 곁을 떠나서 쓸 때만 의미가 있다. 그 경우에도 **기기 안 판독(경로 2)보다 Mac으로 프레임만 보내는 방식(경로 3)** 이 낫다. 시작 전에 "확장에서 소리·진동이 나는지"를 실기기 1일 실험으로 먼저 확인한다.

## 2. 세 경로 비교

| | 1. Mac 실시간 캡처 확장 | 2. iPhone 앱 · 방송 확장 안에서 판독 | 3. iPhone 앱 · 방송 확장이 Mac으로 프레임 전송 |
| --- | --- | --- | --- |
| 사용자가 하는 일 | iPhone 제어 센터 **화면 미러링**으로 Mac을 고르고, Mac 브라우저에서 `캡처 시작`. 휴대폰을 들고 게임 | 제어 센터 화면 기록을 길게 눌러 이 앱을 방송 대상으로 고름. Mac 불필요 | 2와 같이 방송 시작. Mac에서 서버가 켜져 있어야 함(같은 Wi-Fi) |
| 사용자가 보고 듣는 것 | Mac 화면의 체크리스트, Mac 스피커 소리(지금은 "다 읽음" 한 가지) | 확장은 화면이 없음. 신호는 소리·진동·배너뿐인데 셋 다 불확실(3.2) | Mac 화면·소리는 1과 같음. 휴대폰 쪽 신호는 2와 같은 문제 |
| 재사용 | `live.py`·`window_capture.swift`·`fields.py`·`analysis.py`·`ivbars.py` 전부 그대로. 바꿀 곳은 `live.progress()`와 `web/scan.js` 소리 | Python은 휴대폰에서 못 씀. `fields.parse_frame`·`group_frames`·`live.progress`·`ivbars` 판정을 Swift(또는 KMP)로 옮겨야 함 → 규칙 두 벌 | 판독은 전부 Mac 그대로. `live.Session`이 이미 "PPM 프레임 스트림 + 1초 JPEG 폴더"를 입력으로 받으므로, 소켓에서 같은 모양을 만들어 주는 수신부만 추가 |
| 주요 위험 | **AirPlay 미러링 창의 판독 정확도 미확인**(README 확인 범위). 휴대폰을 들고 하려면 iPhone 미러링이 아닌 AirPlay여야 함(3.1). Mac 소리가 들리는 거리 안에서만 | 확장 메모리 약 50MB(비공식)에서 Vision `.accurate` 한국어 OCR이 들어가는지 미확인. 알림 수단 불확실. 규칙 이중화 | 알림 수단은 2와 같음. 로컬 네트워크 권한·Wi-Fi 끊김. 프레임에 트레이너 이름이 들어가므로 LAN 밖으로 나가면 안 됨 |
| 대략 노력 | 반나절~1일 | 수 주(앱·확장·서명, 규칙 이식, 메모리 조정, 실기기 측정) | 1~2주(앱·확장·서명, Mac 수신 API, 인증) |
| 서명 | 필요 없음 | 무료 계정(7일마다 재설치) 또는 연 99달러([iphone-offline-scan.md 7장](iphone-offline-scan.md)) | 2와 같음 |
| 게임 입력·계정 | 없음(화면 읽기만) | 없음 | 없음 |

## 3. 확인한 사실과 미확인

### 3.1 경로 1: Mac 미러링

- **iPhone 미러링(macOS 앱)은 휴대폰을 든 채로 쓸 수 없다.** iPhone이 잠겨 있어야 하고, iPhone을 직접 쓰기 시작하면 미러링이 멈춘다([Apple 지원 120421](https://support.apple.com/en-us/120421), [iPhone 미러링 관리](https://support.apple.com/guide/personal-safety/manage-iphone-mirroring-on-your-iphone-or-mac-ips70daa1bcf/web)). 이 경우 게임은 Mac 트랙패드로 넘기게 되고, Mac 화면의 체크리스트가 바로 눈앞에 있으니 따로 알릴 필요가 적다.
- **휴대폰을 들고 하려면 AirPlay 화면 미러링**(iPhone 제어 센터 → 화면 미러링 → Mac)이다([AirPlay로 Mac에서 보기](https://support.apple.com/guide/mac-help/stream-video-and-audio-with-airplay-mchld7e543a0/mac)). 지원 Mac·macOS 조건은 [AirPlay to Mac 요구 사항](https://support.apple.com/108046/#airplaytomac)에서 확인한다(이번에 읽지 않음). `live.py`는 이미 AirPlay 창을 ★로 추천하지만, **AirPlay 창에서의 판독 정확도는 아직 확인하지 않았다**(README 2026-11-22 기록).
- 미확인: AirPlay 미러링 중 게임 소리가 Mac으로 넘어가는지, 그때 Mac의 알림음과 섞여 잘 들리는지.
- **휴대폰으로 알림을 보내는 확장은 권하지 않는다.** 방법은 (a) APNs 푸시 — iPhone 앱과 유료 개발자 계정·Apple 서버 경유가 필요, (b) 홈 화면에 추가한 웹 앱의 웹 푸시 — HTTPS와 Apple 푸시 서버 경유가 필요하다. 둘 다 지금 실시간 캡처의 "네트워크 전송 없음" 원칙을 깨고, 배너가 미러링되는 화면 위쪽을 가려 다음 포켓몬의 별명·CP 판독을 방해할 수 있다(추정, 미확인).

### 3.2 경로 2·3 공통: ReplayKit 방송 확장

| 항목 | 확인한 내용 | 근거 수준 |
| --- | --- | --- |
| 메모리 | 약 50MB를 넘으면 `EXC_RESOURCE ... limit = 50 MB`로 종료된다는 보고가 여럿. Apple 공식 수치·직원 확인은 찾지 못함 | 포럼 보고([651367](https://developer.apple.com/forums/thread/651367), [131210](https://developer.apple.com/forums/thread/131210)) |
| 알림 배너 | `broadcastStarted`에서는 배너가 뜨지만 `processSampleBuffer` 중에는 배너가 안 뜨고 알림 센터에만 쌓인다는 보고. "방송 확장이 도는 동안 타이머 알림 같은 배너도 막힌다". 2022-09 피드백(FB11549664) 후 Apple 답 없음 | 포럼 보고([700056](https://developer.apple.com/forums/thread/700056)) |
| 진동 | 화면 송출 중 `AudioServicesPlaySystemSound`를 포함한 햅틱이 동작하지 않는 것이 iOS 기본 동작이라는 제3자 SDK 안내. 방송 확장에서 직접 확인한 자료는 없음 | 제3자([ZEGOCLOUD FAQ](https://www.zegocloud.com/docs/faq/ios-haptic-feedback-issue)), **미확인** |
| 소리 | `AudioServicesPlaySystemSound`는 30초 이하 짧은 소리를 재생([Apple 문서](https://developer.apple.com/documentation/audiotoolbox/audioservicesplaysystemsound(_:))). 방송 확장 프로세스에서 게임 소리 위로 들리게 나는지는 자료 없음 | **미확인** |
| 본 앱 깨우기 | 확장은 `UIApplication.shared`를 쓸 수 없고 오래 도는 백그라운드 작업도 금지([App Extension 안내](https://developer.apple.com/library/archive/documentation/General/Conceptual/ExtensibilityPG/ExtensionOverview.html)). 위젯·Today 외 확장에서 본 앱을 여는 공식 방법은 없다는 포럼 답 | 공식 문서 + 포럼 |
| Live Activity | 갱신은 앱 프로세스(백그라운드 작업 포함)나 푸시로 한다. 위젯 확장에서 `update`가 안 됐다는 보고. 방송 확장에서 갱신 가능 여부는 자료 없음 | [Live Activities Q&A](https://developer.apple.com/news/?id=qpqf1gru), [포럼 735382](https://developer.apple.com/forums/thread/735382), **미확인** |
| 한국어 OCR | Vision 한국어는 `VNRecognizeTextRequestRevision3`부터. `.fast` 수준에서 한국어가 되는지는 확인 못 함 → 현재 Mac 설정(`.accurate`)을 써야 할 가능성이 큼 | [WWDC22 What's new in Vision](https://developer.apple.com/videos/play/wwdc2022/10024/), [포럼 121048](https://developer.apple.com/forums/thread/121048) |
| 로컬 네트워크(경로 3) | 앱 확장은 본 앱의 로컬 네트워크 권한 상태를 따른다. 백그라운드 확장이 권한 미결정 상태에서 접근하면 거부된다 → 본 앱을 먼저 열어 권한을 받아야 함. `NSLocalNetworkUsageDescription`은 본 앱 Info.plist에 | [TN3179](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy) (검색 요약으로 확인, 본문 직접 읽기는 실패) |
| 배터리·발열 | 공식 수치 없음. 포켓몬 GO 자체가 무겁고 그 위에 방송 인코딩·OCR이 더해짐. `ProcessInfo.thermalState`로 판독 빈도를 낮추는 설계가 필요 | **미측정** |

정리: 경로 2·3은 프레임을 받는 것까지는 문서상 가능하지만, **게임이 앞에 있는 동안 휴대폰이 사용자에게 신호를 보내는 공식·확실한 방법이 없다.** 이것이 시제품의 첫 확인 대상이다.

### 3.3 경로 2와 3의 차이

- 경로 2는 50MB 안에 Vision `.accurate` 모델 + 프레임 축소 + 판독 규칙을 넣어야 한다. 1179×2556 BGRA 한 장이 약 12MB이고, ReplayKit 버퍼가 밀리면 쓸 수 있는 메모리가 절반쯤으로 줄었다는 보고도 있다([651367](https://developer.apple.com/forums/thread/651367)). 또 판독 규칙을 Swift로 옮기면 `fields.py`와 두 벌이 되어, 규칙을 고칠 때마다 둘을 맞춰야 한다([mobile-architecture.md 4.5](mobile-architecture.md)).
- 경로 3은 확장이 프레임을 줄여서 보내기만 한다. 축소 프레임 크기를 `window_capture.swift`와 같게 맞추면(IV용 `ivbars.REFERENCE_WIDTH` 폭 10fps, OCR용 720px JPEG 1초 1장) Mac의 `live.Session`·`fields.py`·`analysis.py`를 바꾸지 않는다. AirPlay 미러링 압축을 거치지 않으므로 경로 1보다 프레임이 깨끗할 가능성이 있다(추정).
- 경로 3의 추가 이점: Mac 화면·창 선택이 필요 없고, Mac이 다른 방에 있어도 같은 Wi-Fi면 된다. 단, 그러면 Mac 소리가 안 들리므로 휴대폰 쪽 신호 문제가 그대로 남는다.

## 4. 권장: 경로 1을 먼저 다듬는다

사용자 불편의 핵심은 "빨리 넘겨서 놓친 것을 모른다"이다. 지금 실시간 캡처는 **다 읽었을 때만** 소리를 낸다. 빠뜨리고 넘겼을 때는 화면 체크리스트가 다음 포켓몬으로 바뀌어 버려 신호가 없다(`live.progress()`가 마지막 개체만 보고, `scan.js`는 `complete`일 때만 `chime()`).

| 바꿀 것 | 내용 | 파일 |
| --- | --- | --- |
| 빠뜨림 경고 | 새 개체가 시작될 때 바로 앞 개체가 미완성이면 낮은 경고음과 "앞 포켓몬: 기술 화면 빠짐" 표시. 앞 개체의 `has`를 함께 돌려준다 | `live.progress()`, `web/scan.js` |
| 화면별 짧은 소리 | 상세·기술·조사·맥스기술을 하나 읽을 때마다 짧은 "딸깍". 넘기는 박자를 소리로 익힐 수 있음 | `web/scan.js` |
| (선택) 음성 | 브라우저 `speechSynthesis`(Mac 안 한국어 음성)로 "기술 빠짐"처럼 짧게 말함. 외부 전송 없음. Mac 음성 품질·지연은 미확인 | `web/scan.js` |
| 실기기 확인 | AirPlay 미러링 창으로 실제 박스를 몇 마리 넘겨 판독 정확도와 소리가 들리는지 기록 | README 확인 범위 |

예상 노력: 반나절~1일(합성 테스트 포함). 휴대폰은 그대로 들고, Mac은 소리가 들리는 곳에 두면 된다.

## 5. 그다음에 할 수 있는 것 (Mac 곁을 떠나서도 쓰고 싶을 때)

1. **1일 실험(실기기 필수)**: 빈 방송 확장 하나로 포켓몬 GO를 앞에 둔 채 (a) 로컬 알림 배너, (b) `AudioServicesPlaySystemSound` 소리, (c) 진동, (d) 확장의 메모리 사용량(축소 프레임 + Vision `.accurate` 1장)을 확인한다. 무료 개발자 계정으로 가능.
2. (a)~(c) 중 하나라도 확실히 되면 **경로 3**으로 간다: 확장 → Mac 수신 API(LAN, 기존 `--lan-ip` 암호 재사용) → `live.Session`. 판독 결과(`progress`)를 같은 연결로 돌려받아 확장이 소리·진동을 낸다.
3. 셋 다 안 되면 휴대폰 쪽 실시간 알림은 접고, 경로 1(Mac 소리) 또는 기존 녹화 업로드로 남는다. 경로 2는 메모리·규칙 이중화 부담에 더해 알릴 수단까지 없으므로 권하지 않는다.

## 6. 규칙 준수

- 세 경로 모두 화면을 읽기만 한다. 게임 입력·자동 탭·접근성 조작·계정 접근을 하지 않는다([mobile-architecture.md 2장](mobile-architecture.md)의 결정과 같음).
- 경로 3의 프레임은 같은 Wi-Fi의 Mac으로만 보낸다. 외부 서버·외부 AI로 보내지 않는다. 경로 1에서 웹 푸시·APNs를 쓰지 않는 이유도 같다.
- 프레임·OCR 원문에는 트레이너 이름·장소가 들어가므로 지금처럼 로컬 데이터로만 다룬다.

## 7. 남은 결정

| 항목 | 선택지 |
| --- | --- |
| 4장(Mac 소리 다듬기) 진행 | 진행(권장) / 보류 |
| 휴대폰 쪽 실시간 알림 | 필요 없음(Mac 곁에서만 스캔) / 5장 1일 실험부터 |
| 서명(5장으로 갈 때) | 무료 계정(7일) / 연 99달러 |
