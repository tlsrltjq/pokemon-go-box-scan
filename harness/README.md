# 검증

```sh
uv sync --locked
uv run --locked python -m unittest discover -s tests -v
git diff --check
```

테스트는 임시 데이터 디렉터리와 합성 영상을 사용합니다. FFmpeg를 설치하면 실제 인코딩, 업로드, 프레임 생성, 조회까지 검사합니다. FFmpeg가 없으면 이 테스트만 건너뜁니다. CI는 FFmpeg를 설치해 전체 테스트를 실행합니다. Apple Vision 도구 테스트는 macOS의 `swiftc`가 있을 때만 실행하며, 합성 빈 이미지로 컴파일과 결과 형식만 확인합니다. 실제 게임 화면의 OCR·IV 정확도는 `analyze` 결과를 원본 프레임과 비교해 따로 기록합니다.

아이폰 앱의 판독 규칙은 `ios/ScanCore`에서 `swift test`로 시험합니다(Mac 또는 Linux). `python harness/phone_cases.py`는 앱과 비교할 합성 사례의 답을 Python 규칙으로 새로 씁니다. 규칙을 고친 뒤 `tests/test_phone.py`가 요구하면 실행합니다. Mac에서는 합성 화면을 그려 스캔 파일까지 만드는 시험도 함께 돕니다. 한 번은 그린 글자를 그대로 넘기는 가짜 판독기로, 한 번은 Apple Vision으로 합니다. GitHub의 가상 Mac에서는 Apple Vision이 글자를 읽지 못해 뒤의 것을 건너뜁니다. `BOXSCAN_PHONE_FILE`에 경로를 주면 가짜 판독기로 만든 파일을 남기고, 같은 값으로 `tests/test_phone.py`를 돌리면 컴퓨터가 받은 값까지 비교합니다. GitHub의 `iPhone app` 검사가 이것과 앱 빌드를 함께 확인합니다.

공통 에이전트 안내 두 파일은 바이트 단위로 같아야 합니다. 커밋에 사용자 영상, 로컬 상태 및 비밀값이 포함됐는지 확인합니다. 변경 주제별로 파일을 스테이징하고 `type(scope): 요약`으로 커밋합니다.

Safari 실기기와 Pokémon GO 영상의 인식 정확도는 실제 Mac과 iPhone에서 확인합니다. 합성 영상 테스트 결과는 기기나 게임 화면 검증 결과로 기록하지 않습니다.
