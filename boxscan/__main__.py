import argparse
import getpass
import ipaddress
import json
import os
import platform
import shutil
import sys
import time
from pathlib import Path

import uvicorn

from . import heartbeat
from .scan import ocr, phone
from .gamedata import reference
from .server.app import create_app
from .store import JobStore
from .scan.video import record_analysis, run_next


PROFILE_HELP = "박스를 고를 프로필 이름이나 ID (프로필이 하나뿐이면 생략)"


def box_target(data_dir: Path, value: str | None, command: argparse.ArgumentParser) -> tuple[dict | None, Path]:
    """The profile a box command works on and the folder its box is in (docs/profiles.md)."""
    from .box import profiles
    try:
        profile = profiles.for_command_line(data_dir, value)
    except profiles.ProfileError as error:
        command.error(str(error))
    if profile is None:
        print(f"프로필이 없어 데이터 폴더의 박스를 씁니다: {data_dir.resolve()}")
        return None, data_dir
    print(f"프로필: {profile['name']} ({profile['id']})")
    return profile, profiles.folder(data_dir, profile["id"])


def run_compare(args: argparse.Namespace, command: argparse.ArgumentParser) -> None:
    from . import compare
    from .box import growth
    from .box.box import BoxStore
    if sum(map(bool, (args.who, args.plan, args.goals))) != 1:
        command.error("고른 개체(예: 테오키스 06), --plan, --goals 중 하나를 적어 주세요.")
    _, box_dir = box_target(args.data_dir, args.profile, command)
    data = reference.load(args.data_dir)
    if data is None:
        raise SystemExit("기준 데이터가 없습니다. `reference update`를 실행하세요.")
    box = BoxStore(box_dir, lambda: data)
    entries = box.list()
    try:
        if args.goals:
            checked = growth.check(box.growth_plan(), entries, data) or {"goals": []}
            goals = [goal for goal in checked["goals"] if goal["state"] == "open"]
        else:
            if args.plan:
                plan = json.loads(args.plan.read_text(encoding="utf-8"))
            else:
                code = args.who[1] if len(args.who) > 1 else None
                plan = {"goals": [{"title": " ".join(args.who), "steps": [{
                    "from_species": args.who[0], "code": code, "iv": args.iv, "species": args.species,
                    "level": args.level, "fast": args.fast, "charged": args.charged}]}]}
            goals = growth.normalize(plan, entries, data)["goals"]
    except (OSError, ValueError) as error:
        command.error(str(error))
    if not goals:
        print("비교할 육성 목표가 없습니다.")
        return
    steps = [(goal["title"], step) for goal in goals for step in goal["steps"]]
    days = compare.AHEAD_DAYS if args.days is None else args.days
    when, unknown = compare.calendar_bosses(args.data_dir, data, days)
    bosses = list(dict.fromkeys([*compare.BOSSES, *compare.current_bosses(args.data_dir, data), *when]))
    print(f"보스 {len(bosses)}종(대표 보스, 지금 열린 5성·메가, {days}일 안에 열릴 5성·메가)으로 비교합니다.", flush=True)
    if when:
        print("일정에 있는 보스: " + ", ".join(f"{compare.boss_name(boss)} {dates}" for boss, dates in when.items()))
    if unknown:
        print("보스를 몰라 계산하지 못한 레이드 일정: " + ", ".join(unknown))
    found = compare.compare(
        data, entries, box.candies()["candies"], steps, bosses, workers=max(1, min(8, (os.cpu_count() or 2) // 2)),
        limit=args.limit, progress=lambda done, total: print(f"  {done}/{total}", file=sys.stderr, flush=True))
    print("\n".join(["", *compare.format_report(data, found, when)]))


def main() -> None:
    parser = argparse.ArgumentParser(description="Pokémon GO Box Scan")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--lan-ip", type=ipaddress.IPv4Address)
    serve.add_argument("--no-password", action="store_true",
                       help="--lan-ip와 함께: 접속 암호 없이 엽니다. 같은 Wi-Fi의 누구나 박스를 보고 고칠 수 있습니다.")
    worker = commands.add_parser("worker")
    worker.add_argument("--once", action="store_true")
    commands.add_parser("doctor")
    analyze = commands.add_parser("analyze", help="실험: 추출한 스캔에 OCR·IV 판독 실행")
    analyze.add_argument("scan_id")
    export_cmd = commands.add_parser("export", help="박스를 Excel 파일로 내보내기")
    export_cmd.add_argument("--output", type=Path, help="저장할 .xlsx 경로 (기본: 현재 폴더)")
    export_cmd.add_argument("--profile", help=PROFILE_HELP)
    backup_cmd = commands.add_parser("backup", help="박스 백업 만들기·검사·복원")
    backup_actions = backup_cmd.add_subparsers(dest="backup_action", required=True)
    backup_create = backup_actions.add_parser("create", help="백업 zip 만들기 (기본: 프로필 폴더의 backups/)")
    backup_create.add_argument("--output", type=Path)
    backup_create.add_argument("--with-scans", action="store_true", help="판독 프레임·분석 결과 포함 (그 프로필의 스캔만)")
    backup_create.add_argument("--with-videos", action="store_true", help="원본 영상도 포함 (--with-scans 필요)")
    backup_create.add_argument("--profile", help=PROFILE_HELP)
    backup_inspect = backup_actions.add_parser("inspect", help="백업을 바꾸지 않고 검사")
    backup_inspect.add_argument("path", type=Path)
    backup_restore = backup_actions.add_parser("restore", help="검사 후 현재 박스를 백업하고 복원")
    backup_restore.add_argument("path", type=Path)
    backup_restore.add_argument("--yes", action="store_true", help="확인 질문 없이 복원")
    backup_restore.add_argument("--profile", help=PROFILE_HELP + ". 복원한 스캔도 이 프로필에 붙음")
    ref = commands.add_parser("reference", help="레벨 계산용 기준 데이터 관리")
    ref.add_argument("action", choices=["update", "rebuild", "show"])
    raids_cmd = commands.add_parser("raids", help="현재 레이드·맥스배틀 보스 목록 갱신·확인")
    raids_cmd.add_argument("action", choices=["update", "show"])
    accuracy_cmd = commands.add_parser("accuracy", help="판독 후보와 저장한 값을 비교해 정확도·자동 저장 시뮬레이션 보기")
    accuracy_cmd.add_argument("scan_ids", nargs="*", help="비교할 스캔 ID (기본: 저장 기록이 있는 모든 스캔)")
    accuracy_cmd.add_argument("--details", action="store_true", help="틀린 값을 하나씩 보여 주기")
    accuracy_cmd.add_argument("--json", type=Path, help="결과를 JSON 파일로도 저장")
    accuracy_cmd.add_argument("--profile", help=PROFILE_HELP)
    compare_cmd = commands.add_parser(
        "compare", help="육성 추천 전 점검: 고른 개체를 같은 종의 다른 개체와 IV·비용·레이드 피해로 비교 (박스는 바꾸지 않음)")
    compare_cmd.add_argument("who", nargs="*", help="고른 개체: 종과 관리 번호 (예: 테오키스 06)")
    compare_cmd.add_argument("--iv", help="관리 번호가 없을 때 공격/방어/HP (예: 12/13/15)")
    compare_cmd.add_argument("--species", help="진화시킬 종")
    compare_cmd.add_argument("--level", type=float, help="목표 레벨")
    compare_cmd.add_argument("--fast", help="목표 노말 기술 (기본: 지금 기술)")
    compare_cmd.add_argument("--charged", action="append", help="목표 스페셜 기술, 두 번까지 (기본: 지금 기술)")
    compare_cmd.add_argument("--plan", type=Path, help="저장하기 전 육성 목표 JSON의 목표를 모두 비교")
    compare_cmd.add_argument("--goals", action="store_true", help="저장된 육성 목표 중 아직 달성하지 않은 것을 모두 비교")
    compare_cmd.add_argument("--limit", type=int, default=5, help="목표마다 계산할 다른 개체 수 (기본 5)")
    compare_cmd.add_argument("--days", type=int,
                             help="이벤트 일정에서 며칠 안에 열릴 레이드 보스까지 넣을지 (기본 28, 0이면 넣지 않음)")
    compare_cmd.add_argument("--profile", help=PROFILE_HELP)
    args = parser.parse_args()
    if args.command == "compare":
        run_compare(args, compare_cmd)
        return
    if args.command == "accuracy":
        from .box import accuracy
        _, box_dir = box_target(args.data_dir, args.profile, accuracy_cmd)
        try:
            report = accuracy.measure(args.data_dir, args.scan_ids or None, box_dir)
        except FileNotFoundError as error:
            accuracy_cmd.error(str(error))
        print("\n".join(accuracy.format_report(report, args.details)))
        if args.json:
            args.json.write_text(json.dumps(accuracy.to_json(report), ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"JSON: {args.json}")
        return
    if args.command == "serve":
        host = "127.0.0.1"
        password = None
        if args.no_password and not args.lan_ip:
            serve.error("--no-password는 --lan-ip와 함께 씁니다.")
        if args.lan_ip:
            networks = map(ipaddress.ip_network, ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"])
            if not any(args.lan_ip in network for network in networks):
                serve.error("--lan-ip에 이 컴퓨터의 집 네트워크 IPv4 주소를 지정하세요.")
            host = str(args.lan_ip)
            if args.no_password:
                print(f"접속 암호 없이 엽니다: 같은 Wi-Fi의 누구나 http://{host}:{args.port} 에서 박스를 보고 고칠 수 있습니다. "
                      "다 쓰면 Ctrl+C로 끄세요.", flush=True)
            else:
                password = getpass.getpass("iPhone에서 입력할 임시 접속 암호(12자 이상): ")
                if len(password) < 12:
                    serve.error("접속 암호는 12자 이상이어야 합니다.")
        from .box import profiles
        adopted = profiles.adopt_root(args.data_dir)  # an older version's 기본 box becomes a profile
        if adopted:
            print(f"데이터 폴더의 박스를 '{adopted['name']}' 프로필({adopted['id']})로 옮겼습니다.")
        # Recommendations are calculated in child processes so the pages stay quick meanwhile: one for the
        # background round and up to two for the user's own requests (boss_recommend.use_processes).
        workers = max(1, min(3, (os.cpu_count() or 2) - 1))
        uvicorn.run(create_app(args.data_dir, host, password, open_lan=args.no_password, auto_backup=True, prewarm=True,
                               calc_processes=workers, auto_refresh=True),
                    host=host, port=args.port, proxy_headers=False)
        return

    if args.command == "backup":
        from .box import backup, export

        def show(summary):
            box = summary["box"]
            print(f"만든 시각 {summary['created_at']} · 앱 {summary['app_version']} · "
                  f"박스 {box['pokemon']}개체(제거 {box['removed']}) · 이력 {box['revisions']}개 · "
                  f"기준 데이터 {summary['reference_version'] or '-'} · "
                  f"스캔 {summary['scans'] if summary['with_scans'] else '미포함'}"
                  f"{' · 원본 영상 포함' if summary['with_videos'] else ''}"
                  f"{' · 프로필 ' + summary['profile']['name'] if summary.get('profile') else ''}")

        if args.backup_action == "create":
            if args.with_videos and not args.with_scans:
                backup_create.error("--with-videos는 --with-scans와 함께 쓰세요.")
            profile, box_dir = box_target(args.data_dir, args.profile, backup_create)
            manifest = backup.create(args.data_dir, args.output, args.with_scans, args.with_videos,
                                     export.app_version(), box_dir=box_dir, profile=profile)
            print(f"백업을 만들었습니다: {manifest['path']} ({manifest['bytes']:,} bytes)")
            return
        if args.backup_action == "restore":
            profile, box_dir = box_target(args.data_dir, args.profile, backup_restore)
        try:
            summary = backup.inspect(args.path)
        except backup.BackupError as error:
            raise SystemExit(f"사용할 수 없는 백업입니다: {error}")
        show(summary)
        if args.backup_action == "inspect":
            print("검사를 통과했습니다. 아무것도 바꾸지 않았습니다.")
            return
        if not args.yes and input("현재 박스를 이 백업으로 바꿀까요? 현재 박스는 먼저 백업합니다. [y/N] ").strip().lower() != "y":
            raise SystemExit("복원하지 않았습니다.")
        result = backup.restore(args.data_dir, args.path, export.app_version(), box_dir=box_dir, profile=profile)
        print(f"복원했습니다. 복원 전 박스 백업: {result['safety_backup']} · 추가한 스캔 {result['scans_added']}개")
        return

    if args.command == "export":
        from .box import export
        from .box.box import BoxStore
        output = args.output or Path(export.filename())
        if output.suffix.lower() != ".xlsx":
            export_cmd.error("--output은 .xlsx 파일이어야 합니다.")
        _, box_dir = box_target(args.data_dir, args.profile, export_cmd)
        box = BoxStore(box_dir)
        entries = box.list()
        try:
            data = reference.load(args.data_dir)
        except (OSError, ValueError, KeyError):
            data = None
        output.write_bytes(export.workbook_bytes(entries, data, export.app_version(), box.candies()))
        print(f"{len(entries)}개체를 {output.resolve()}에 저장했습니다.")
        return

    if args.command == "reference":
        if args.action == "update":
            print("기준 데이터를 내려받습니다:")
            for name, url in reference.SOURCES.items():
                print(f"  {name} ← {url}")
            try:
                manifest = reference.update(args.data_dir)
            except (OSError, ValueError) as error:
                raise SystemExit(f"갱신하지 못했습니다. 기존 데이터를 유지합니다: {error}")
            print(f"버전 {manifest['version']} ({manifest['fetched_at']})")
        if args.action == "rebuild":
            try:
                manifest = reference.rebuild(args.data_dir)
            except (OSError, ValueError) as error:
                raise SystemExit(str(error))
            print(f"버전 {manifest['version']}의 정리 파일을 내려받기 없이 다시 만들었습니다.")
        data = reference.load(args.data_dir)
        if data is None:
            raise SystemExit("기준 데이터가 없습니다. `reference update`를 실행하세요.")
        print(f"현재 버전 {data.version} · 받은 시각 {data.fetched_at} · "
              f"포켓몬 {len(data.stats)}종 · 한국어 이름 {len(data.korean_names)}개 · "
              f"최대 레벨 {max(data.cpm)}")
        return

    if args.command == "raids":
        from .battle import boss_calendar, bosses
        if args.action == "update":
            from .gamedata import availability, events, releases
            from .battle import sources
            print("내려받습니다 (박스는 보내지 않음):")
            for name, url in bosses.SOURCES.items():
                print(f"  현재 보스 목록 ({bosses.SOURCE_NAME}) {name} ← {url}")
            print(f"  이벤트 달력 ({events.SOURCE_NAME}) ← {events.SOURCE_URL}")
            print(f"  다이맥스·거다이맥스·메가 출시 목록 ({releases.CREDIT})")
            print(f"  포켓몬·폼·그림자 출시 여부 ({availability.CREDIT}) ← {availability.PAGE_URL}")
            found = sources.refresh(args.data_dir)
            errors = found["errors"]
            for name, error in (found["bosses"] or {"errors": {}})["errors"].items():
                print(f"  보스 목록 {name}: 받지 못함 ({error})")
            calendar = found["events"]
            print(f"이벤트 달력: 갱신하지 못했습니다. 기존 달력을 유지합니다: {errors['events']}" if calendar is None else
                  f"이벤트 달력: 이벤트 {calendar['count']}개 · 이벤트 페이지에서 읽은 1·3성 보스 {calendar['page_raids']}개 이벤트 · "
                  f"레이드 라인업 {calendar.get('raid_lineups', 0)}개"
                  f" · 맥스배틀 등급 {calendar['page_tiers']}개")
            tasks = found["research"]
            print(f"필드 리서치: 갱신하지 못했습니다. 기존 목록을 유지합니다: {errors['research']}" if tasks is None else
                  f"필드 리서치: 과제 {tasks['count']}개 · 보상 포켓몬 {tasks['rewards']}개")
            released = found["releases"]
            print(f"출시 목록: 갱신하지 못했습니다. 기존 목록을 유지합니다: {errors['releases']}" if released is None else
                  "출시 목록: " + " · ".join(f"{kind} {count}줄" for kind, count in released["counts"].items()))
            known = found["availability"]
            print(f"출시 여부: 갱신하지 못했습니다. 기존 목록을 유지합니다: {errors['availability']}" if known is None else
                  f"출시 여부: 항목 {known['counts']['forms']}개 · 출시 {known['counts']['released']}개")
            if "bosses" in errors:
                raise SystemExit(f"보스 목록을 갱신하지 못했습니다. 기존 목록을 유지합니다: {errors['bosses']}")
        data = reference.load(args.data_dir)
        if data is None:
            raise SystemExit("기준 데이터가 없습니다. `reference update`를 실행하세요.")
        # The same list the pages show: the source list put right with the event calendar (boss_calendar.listing_now).
        result = boss_calendar.listing_now(args.data_dir, data)
        if result["version"] is None:
            raise SystemExit("저장된 보스 목록이 없습니다. `raids update`를 실행하세요.")
        print(f"목록 {result['version']} · 받은 시각 {result['fetched_at']}")
        for kind, title in (("raids", "레이드"), ("max_battles", "맥스배틀")):
            print(f"{title} {len(result[kind])}개")
            for boss in result[kind]:
                if boss["status"] == "ok":
                    print(f"  [{boss['tier_name']}] {boss['label']}" + "".join(f"\n      · {n}" for n in boss["notes"]))
                else:
                    print(f"  [매핑 실패] {boss['label']}: {boss['reason']}")
        return

    ffmpeg = shutil.which(os.environ.get("BOXSCAN_FFMPEG", "ffmpeg"))
    if args.command == "doctor":
        print(f"OS: {platform.platform()}")
        print(f"Python: {platform.python_version()}")
        print(f"FFmpeg: {ffmpeg or '없음 (Mac: brew install ffmpeg, Windows: winget install Gyan.FFmpeg)'}")
        engine = ocr.engine()
        print(f"OCR ({engine.name}): {engine.unavailable() or '사용 가능'}")
        version = reference.current_version(args.data_dir)
        print(f"기준 데이터: {version or '없음 (스캔 화면의 기준 데이터 받기, 또는 python -m boxscan reference update)'}")
        print(f"워커: {'켜져 있음' if heartbeat.status(args.data_dir)['running'] else '꺼져 있음 (python -m boxscan worker)'}")
        print(f"Data directory: {args.data_dir.resolve()}")
        raise SystemExit(0 if ffmpeg else 1)
    if not ffmpeg:
        parser.error("FFmpeg가 필요합니다. doctor 명령으로 환경을 확인하세요.")
    store = JobStore(args.data_dir)
    if args.command == "analyze":
        from .scan.analysis import RESULT, analyze_scan, summary_lines
        reason = ocr.unavailable()
        if reason and not phone.unpacked(store.root / args.scan_id):  # read on the phone: no OCR needed here
            analyze.error(reason)
        job = store.get(args.scan_id)
        if job is None or job["status"] != "ready":
            analyze.error("프레임 추출을 마친 스캔만 분석할 수 있습니다.")
        from .box.autosave import after_analysis
        record_analysis(store, args.scan_id, lambda scan_id: analyze_scan(store, scan_id, ffmpeg), after_analysis)
        job = store.get(args.scan_id)
        if job["analysis_status"] != "done":
            raise SystemExit(job["analysis_error"])
        result = json.loads((store.root / args.scan_id / RESULT).read_text(encoding="utf-8"))
        print("\n".join(summary_lines(result)))
        print(f"후보 결과: {store.root / args.scan_id / RESULT}")
        print("자동 판독 후보입니다. 원본 프레임과 비교한 뒤 사용하세요.")
        return
    from .scan.analysis import analyze_scan, make_analyzer
    from .box.autosave import after_analysis
    analyzer, message = make_analyzer(store, ffmpeg)
    print(f"Watching {store.root}", flush=True)
    print(message, flush=True)
    try:
        with heartbeat.beating(store.root, None if analyzer else message):
            while True:
                processed = run_next(store, ffmpeg, analyzer, after=after_analysis,  # the automatic save, when on
                                     phone_analyzer=lambda scan_id: analyze_scan(store, scan_id, ffmpeg))
                if args.once:
                    break
                if not processed:
                    time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
