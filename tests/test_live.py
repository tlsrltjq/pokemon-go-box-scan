import json
import stat
import sys
import textwrap
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from boxscan.scan import analysis, ivbars, live
from boxscan.platforms import mac
from boxscan.store import JobStore
from test_ivbars import synthetic_frame, to_ppm

FPS = 10
HEIGHT = 720  # the IV band is rows 446-661 of a 720 px tall frame, like a phone screen at 332 px wide

FAKE_CAPTURE = textwrap.dedent("""
    import json, sys, time
    folder, plan, band_path = sys.argv[1], json.loads(sys.argv[2]), sys.argv[3]
    bands = json.load(open(band_path))
    out = sys.stdout.buffer
    for second, key in enumerate(plan):
        open(f"{folder}/frame-{second + 1:03d}.jpg.partial", "wb").write(b"jpeg")
        import os; os.replace(f"{folder}/frame-{second + 1:03d}.jpg.partial", f"{folder}/frame-{second + 1:03d}.jpg")
        for _ in range(%d):
            out.write(bytes.fromhex(bands[key])); out.flush(); time.sleep(0.002)
""" % FPS)


def full_frame(values) -> bytes:
    """A whole 332 x 720 frame (PPM) with the synthetic bars in the IV band."""
    band = synthetic_frame(values)
    white = bytes([252]) * (band.width * 3)
    top = int(HEIGHT * ivbars.SEARCH_TOP)
    rows = top * [white] + [band.rgb] + (HEIGHT - top - band.height) * [white]
    rgb = b"".join(rows)
    return f"P6\n{band.width} {HEIGHT}\n255\n".encode() + rgb


def lines(*texts):
    return [{"text": text, "confidence": 1.0, "box": [0, i * 10, 10, 10]} for i, text in enumerate(texts)]


DETAIL = lines("cP1234", "120 / 120 HP")
APPRAISAL = lines("공격", "방어", "HP", "이 물몬(을)를 잡은 날과 장소는 2020-01-")


def fake_recognize(screens: dict[int, list]):
    calls = []

    def recognize(paths):
        calls.append([p.name for p in paths])
        return {p: {"lines": screens.get(int(p.stem.split("-")[-1]), []), "width": 720} for p in paths}
    recognize.calls = calls
    return recognize


class Fixture(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = JobStore(self.root / "data")
        script = self.root / "fake_capture.py"
        script.write_text(FAKE_CAPTURE, encoding="utf-8")
        bands = {"none": full_frame(None).hex(), "bars": full_frame((15, 14, 13)).hex()}
        (self.root / "bands.json").write_text(json.dumps(bands), encoding="utf-8")
        self.script = script

    def command(self, plan):
        return lambda tool, window, folder: [sys.executable, str(self.script), str(folder), json.dumps(plan),
                                             str(self.root / "bands.json")]


class SessionTests(Fixture):
    def test_capture_reads_bars_and_screens_into_a_scan(self):
        plan = ["none", "none", "none", "bars", "bars", "bars", "none"]
        recognize = fake_recognize({1: DETAIL, 2: DETAIL, 3: DETAIL, 4: APPRAISAL, 5: APPRAISAL, 6: APPRAISAL})
        manager = live.Manager(self.store, tool=lambda: Path("/bin/true"), recognize=lambda: recognize,
                               command=self.command(plan))
        scan_id = manager.start(7, "테스트 창")
        session = manager.session
        session.update_seconds = 0.05
        self.assertTrue(session.finished.wait(30))
        job = self.store.get(scan_id)
        self.assertEqual((job["status"], job["analysis_status"]), ("ready", "done"))
        self.assertTrue(job["filename"].startswith("실시간 캡처 ") and job["filename"].endswith("· 테스트 창"))
        status = manager.status()
        self.assertEqual((status["running"], status["frames"], status["appraisals"], status["seconds"]),
                         (False, 7, 1, 7.0))
        # The checklist for the Pokémon on screen: detail and appraisal read, no move lines shown, so it
        # was looked at for its CP and IV only and is complete (README "IV만 보고 넘기기").
        self.assertEqual(status["current"]["has"], {"detail": True, "appraisal": True})
        self.assertEqual((status["current"]["number"], status["current"]["species"], status["current"]["complete"]),
                         (1, "물몬", True))
        result = json.loads((self.root / "data" / scan_id / analysis.RESULT).read_text(encoding="utf-8"))
        (individual,) = result["individuals"]
        self.assertEqual((individual["cp"]["value"], individual["species"]["value"]), (1234, "물몬"))
        (window,) = individual["appraisals"]
        self.assertEqual(window["iv"], {"attack": 15, "defense": 14, "stamina": 13})
        self.assertEqual(window["start_seconds"], 3.0)  # bars from the 4th second
        self.assertTrue((self.root / "data" / scan_id / window["evidence"]).is_file())
        self.assertEqual(result["recognizer"]["iv"], "ivbars/332px-10fps-live")
        # Every frame is read once, in order, across the periodic updates.
        read = [name for call in recognize.calls for name in call]
        self.assertEqual(read, [f"frame-{n:03d}.jpg" for n in range(1, 8)])
        saved = json.loads((self.root / "data" / scan_id / analysis.LIVE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(len(saved["windows"]), 1)

        # Re-analysis of a live scan (no video) reuses the saved appraisal windows.
        with mock.patch.object(analysis.ocr, "recognize", lambda images, tool=None: recognize(images)):
            again = analysis.analyze_scan(self.store, scan_id, "ffmpeg-not-needed")
        self.assertEqual(again["individuals"][0]["appraisals"][0]["iv"], window["iv"])

    def test_stop_ends_early_and_one_capture_at_a_time(self):
        manager = live.Manager(self.store, tool=lambda: Path("/bin/true"), recognize=lambda: fake_recognize({}),
                               command=self.command(["none"] * 300))
        manager.start(1)
        manager.session.update_seconds = 0.05
        with self.assertRaises(live.LiveError):
            manager.start(2)
        live.wait_until(lambda: manager.status()["frames"] >= 1, 10)
        stopped = manager.stop()
        self.assertFalse(stopped["running"])
        self.assertLess(stopped["seconds"], 300)
        # No readings: the scan still finishes and shows no individuals.
        self.assertEqual(self.store.get(stopped["scan_id"])["analysis_status"], "done")

    def test_failed_helper_reports_its_message(self):
        manager = live.Manager(self.store, tool=lambda: Path("/bin/true"), recognize=lambda: fake_recognize({}),
                               command=lambda tool, window, folder: [
                                   sys.executable, "-c",
                                   "import sys; sys.stderr.buffer.write('창을 찾지 못했습니다.'.encode()); sys.exit(1)"])
        scan_id = manager.start(1)
        self.assertTrue(manager.session.finished.wait(30))
        job = self.store.get(scan_id)
        self.assertEqual((job["analysis_status"], job["analysis_error"]), ("failed", "창을 찾지 못했습니다."))

    def test_restart_closes_captures_left_running(self):
        for scan_id, readable in (("a", True), ("b", False)):
            (self.root / "data" / scan_id).mkdir()
            self.store.create(scan_id, "실시간", status="ready")
            self.store.set_analysis(scan_id, "live")
            if readable:
                (self.root / "data" / scan_id / analysis.RESULT).write_text("{}", encoding="utf-8")
        live.Manager(self.store, tool=lambda: Path("/bin/true"))
        self.assertEqual(self.store.get("a")["analysis_status"], "done")
        self.assertEqual(self.store.get("b")["analysis_status"], "failed")


class ProgressTests(Fixture):
    def individual(self, cp=None, hp=None, fast=None, charged=(), iv=None):
        return {"species": {"value": "물몬"}, "cp": {"value": cp} if cp else None,
                "max_hp": {"value": hp} if hp else None, "start_seconds": 3,
                "moves": {"fast": {"value": fast} if fast else None, "charged": [{"value": c} for c in charged]},
                "appraisals": [{"iv": iv}] if iv is not None else []}

    def test_checklist_follows_the_last_individual(self):
        self.assertIsNone(live.progress([]))
        done = self.individual(1234, 120, "물튀기기", ("파도",), {"attack": 15, "defense": 14, "stamina": 13})
        partial = self.individual(1000, None, "물튀기기")
        state = live.progress([done, partial])
        self.assertEqual((state["number"], state["has"], state["complete"]),
                         (2, {"detail": False, "moves": False, "appraisal": False}, False))
        self.assertTrue(live.progress([done])["complete"])
        unsettled = self.individual(1234, 120, "물튀기기", ("파도",), iv=None)
        unsettled["appraisals"] = [{"iv": None}]  # bars seen but still moving
        self.assertFalse(live.progress([unsettled])["has"]["appraisal"])

    def test_previous_pokemon_tells_what_was_skipped(self):
        """The page warns when the user moved on before every screen of a Pokémon was read."""
        self.assertIsNone(live.progress([self.individual(1234, 120)])["previous"])
        skipped = self.individual(1234, 120, "물튀기기")  # detail and fast attack, no charged, no appraisal
        previous = live.progress([skipped, self.individual(987)])["previous"]
        self.assertEqual((previous["number"], previous["cp"], previous["has"], previous["complete"]),
                         (1, 1234, {"detail": True, "moves": False, "appraisal": False}, False))
        self.assertNotIn("previous", previous)  # only one step back
        done = self.individual(1234, 120, "물튀기기", ("파도",), {"attack": 15, "defense": 14, "stamina": 13})
        self.assertTrue(live.progress([done, self.individual(987)])["previous"]["complete"])

    def test_max_pokemon_also_need_their_max_moves(self):
        done = self.individual(1234, 120, "물튀기기", ("파도",), {"attack": 15, "defense": 14, "stamina": 13})
        dynamax = {**done, "max_state": {"value": "dynamax"}, "max_moves": []}
        state = live.progress([dynamax])
        self.assertEqual((state["has"]["max_moves"], state["complete"]), (False, False))
        self.assertTrue(live.progress([{**dynamax, "max_moves": [{"name": "다이스트림", "level": 1}]}])["complete"])
        self.assertNotIn("max_moves", live.progress([done])["has"])  # not asked for other Pokémon

    def test_a_pokemon_passed_with_cp_and_iv_only_is_complete(self):
        """README "IV만 보고 넘기기": not scrolled to the moves, so they are not asked for, and the
        Pokémon after it does not warn about them. Once a move is read, both are needed again."""
        iv = {"attack": 15, "defense": 14, "stamina": 13}
        light = {**self.individual(1234, 120, iv=iv), "max_state": {"value": "dynamax"}, "max_moves": []}
        state = live.progress([light])
        self.assertEqual((state["has"], state["complete"]), ({"detail": True, "appraisal": True}, True))
        self.assertTrue(live.progress([light, self.individual(987)])["previous"]["complete"])
        scrolled = self.individual(1234, 120, "물튀기기", (), iv)
        self.assertEqual(live.progress([scrolled])["has"]["moves"], False)

    def test_settled_bars_count_while_the_appraisal_is_still_open(self):
        (self.root / "data" / "s").mkdir()
        session = live.Session(self.store, "s", ["true"], fake_recognize({}))
        bars = ivbars.read_bars(synthetic_frame((15, 14, 13)))
        session.readings = [(tick, bars) for tick in range(10)]
        session.ticks = 10  # bars still on screen at the last tick
        (window,) = session._windows(closed_only=True)
        self.assertEqual(window["iv"], {"attack": 15, "defense": 14, "stamina": 13})
        session.readings = [(tick, bars) for tick in range(3)]  # 0.3 s: still filling
        session.ticks = 3
        self.assertEqual(session._windows(closed_only=True), [])


class AssembleTests(unittest.TestCase):
    def test_box_list_screens_are_not_candidates(self):
        box_list = [{"frame": n, "seconds": n - 1, "duration": 1, "screen": "DETAIL", "cp": 3598} for n in (1, 2)]
        detail = [{"frame": n, "seconds": n - 1, "duration": 1, "screen": "DETAIL", "cp": 1234,
                   "hp": {"current": 120, "max": 120}} for n in (3, 4)]
        result = analysis.assemble("s", box_list + detail, [], None, "x")
        self.assertEqual([i["frames"] for i in result["individuals"]], [[3, 4]])


class RefreshTests(Fixture):
    def test_a_pass_with_nothing_new_does_not_rewrite_the_result(self):
        self.store.create("s", "실시간", status="ready")
        folder = self.root / "data" / "s"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "frame-001.jpg").write_bytes(b"")
        recognize = fake_recognize({1: DETAIL})
        session = live.Session(self.store, "s", ["true"], recognize)
        with mock.patch.object(analysis, "write_result", wraps=analysis.write_result) as write:
            session._refresh(closed_only=True)
            written = write.call_count
            session._refresh(closed_only=True)  # no new frame, same bars
            self.assertEqual(write.call_count, written)
            (folder / "frame-002.jpg").write_bytes(b"")
            session._refresh(closed_only=True)
            self.assertGreater(write.call_count, written)
        self.assertEqual(session.current["has"]["detail"], True)


class MegaStateTests(unittest.TestCase):
    def test_timer_counts_as_mega_only_without_the_mega_button(self):
        def individual(button):
            return {"species": {"value": "한카리아스"}, "nickname": None, "code": None, "cp": None, "max_hp": None,
                    "appraisals": [], "moves": {"fast": None, "charged": []},
                    "mega_timer": {"value": True, "votes": 3}, "mega_button": {"value": button, "votes": 3 if button else 0}}
        evolved, waiting = individual(None), individual(True)
        analysis.apply_reference(evolved, None)
        analysis.apply_reference(waiting, None)
        self.assertTrue(evolved["state"]["mega_active"])
        self.assertFalse(waiting["state"]["mega_active"])
        self.assertIsNone(waiting["state"]["temp_evolution"])


class NicknameCodeTests(unittest.TestCase):
    def test_species_name_is_taken_off_before_reading_the_number(self):
        def individual(nickname, code):
            return {"species": {"value": "폴리곤2"}, "nickname": {"value": nickname, "votes": 1, "observations": 1},
                    "code": {"value": code, "votes": 1, "observations": 1} if code else None,
                    "cp": None, "max_hp": None, "appraisals": [], "moves": {"fast": None, "charged": []}}
        named = individual("폴리곤201", "201")  # frame reading: three trailing digits
        analysis.apply_reference(named, None)
        self.assertEqual(named["code"]["value"], "01")
        plain = individual("폴리곤2", None)
        analysis.apply_reference(plain, None)
        self.assertIsNone(plain["code"])


class SuspectMoveTests(unittest.TestCase):
    def test_misread_or_unlearnable_charged_moves_are_dropped_next_to_valid_ones(self):
        def annotate(moves, data, species, form):  # what the dictionary would say
            for move in moves["charged"]:
                move.update({"화풀이": {"match": "exact"}, "대지의힘": {"match": "exact", "marker_kind": "not_in_learnset"},
                             "히푸이": {"match": "none"}}[move["value"]])
        individual = {"species": {"value": "랜드로스"}, "cp": None, "max_hp": None, "appraisals": [],
                      "moves": {"fast": None, "charged": [{"value": "화풀이", "votes": 4}, {"value": "히푸이", "votes": 1},
                                                          {"value": "대지의힘", "votes": 2}]}}
        with mock.patch.object(analysis.move_dictionary, "annotate", annotate):
            analysis.apply_reference(individual, None)
        self.assertEqual([m["value"] for m in individual["moves"]["charged"]], ["화풀이"])
        alone = {**individual, "moves": {"fast": None, "charged": [{"value": "히푸이", "votes": 1}]}}
        with mock.patch.object(analysis.move_dictionary, "annotate", annotate):
            analysis.apply_reference(alone, None)
        self.assertEqual([m["value"] for m in alone["moves"]["charged"]], ["히푸이"])  # nothing better: kept, shown in orange

    def test_mega_evolution_requirement_is_never_taken_as_a_learned_move(self):
        def annotate(moves, data, species, form):  # 레쿠쟈: 화룡점정 is shown locked on every frame
            for move in moves["charged"]:
                move.update({"화룡점정": {"match": "exact", "name": "화룡점정", "marker_kind": "mega_required",
                                         "reason": "메가진화 조건 기술"},
                             "원시의힘": {"match": "exact", "name": "원시의힘"}}[move["value"]])
        individual = {"species": {"value": "레쿠쟈"}, "cp": None, "max_hp": None, "appraisals": [],
                      "moves": {"fast": None, "charged": [{"value": "화룡점정", "votes": 6}, {"value": "원시의힘", "votes": 3}]}}
        with mock.patch.object(analysis.move_dictionary, "annotate", annotate):
            analysis.apply_reference(individual, None)
        self.assertEqual([m["value"] for m in individual["moves"]["charged"]], ["원시의힘"])
        self.assertEqual(individual["moves"]["locked"], [{"name": "화룡점정", "reason": "메가진화 조건 기술"}])
        alone = {**individual, "moves": {"fast": None, "charged": [{"value": "화룡점정", "votes": 6}]}}
        with mock.patch.object(analysis.move_dictionary, "annotate", annotate):
            analysis.apply_reference(alone, None)
        self.assertEqual(alone["moves"]["charged"], [])  # even alone: an empty slot beats a wrong move


class HiddenCpTests(unittest.TestCase):
    def test_power_up_cost_replaces_a_cp_hidden_behind_the_pokemon(self):
        from test_reference_level import IV, synthetic_reference
        data = synthetic_reference()

        def individual(power_up):
            return {"species": {"value": "테스트몬1"}, "cp": {"value": 24, "votes": 2, "observations": 2},
                    "cp_candidates": [24], "max_hp": {"value": 58}, "appraisals": [{"iv": IV}],
                    "moves": {"fast": None, "charged": []}, "power_up": power_up}

        hidden = individual({"stardust": 4000, "candy": 3})  # "CP24" for 246: the last digit was covered
        analysis.apply_reference(hidden, data)
        self.assertEqual((hidden["cp"]["value"], hidden["cp"]["corrected_from"], hidden["cp"]["source"]), (246, 24, "power_up"))
        self.assertEqual((hidden["level"]["status"], hidden["level"]["levels"]), ("RESOLVED_BY_CONSTRAINTS", [25.5]))
        unread = individual(None)  # no cost read: nothing is guessed
        analysis.apply_reference(unread, data)
        self.assertEqual((unread["cp"]["value"], unread["level"]["status"]), (24, "CONFLICT"))


class CpCorrectionTests(unittest.TestCase):
    def test_a_cp_that_fits_hp_and_iv_replaces_a_glitchy_vote(self):
        from boxscan.gamedata import level

        def estimate(data, species, iv, cp, max_hp, temp=None, form=None):
            status = level.RESOLVED if cp == 3492 else level.CONFLICT
            return {"status": status, "levels": [35.5] if cp == 3492 else [], "form": None}

        individual = {"species": {"value": "망나뇽"}, "cp": {"value": 349, "votes": 3, "observations": 4},
                      "cp_candidates": [349, 3492, 192], "max_hp": {"value": 167},
                      "appraisals": [{"iv": {"attack": 15, "defense": 13, "stamina": 10}}],
                      "moves": {"fast": None, "charged": []}}
        with mock.patch.object(analysis.level, "estimate", estimate):
            analysis.apply_reference(individual, None)
        self.assertEqual(individual["cp"]["value"], 3492)
        self.assertEqual(individual["cp"]["corrected_from"], 349)
        self.assertEqual(individual["level"]["levels"], [35.5])
        # Without IV nothing is guessed.
        alone = {**individual, "cp": {"value": 349, "votes": 3, "observations": 4}, "appraisals": []}
        with mock.patch.object(analysis.level, "estimate", estimate):
            analysis.apply_reference(alone, None)
        self.assertEqual(alone["cp"]["value"], 349)


@unittest.skipIf(sys.platform == "win32", "가짜 창 목록 도구가 셸 스크립트라 Windows에서 실행되지 않음(실시간 캡처는 Mac 전용)")
class WindowListTests(Fixture):
    def tool(self, body: str) -> Path:
        path = self.root / "tool.sh"
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return path

    def test_mirroring_windows_come_first(self):
        windows = [{"id": 1, "app": "Safari", "bundle": "com.apple.Safari", "title": "문서", "width": 800, "height": 600},
                   {"id": 2, "app": "iPhone 미러링", "bundle": "com.apple.ScreenContinuity", "title": "", "width": 330,
                    "height": 700}]
        tool = self.tool(f"echo '{json.dumps({'windows': windows}, ensure_ascii=False)}'")
        listed = live.list_windows(tool)
        self.assertEqual([(w["id"], w["suggested"]) for w in listed], [(2, True), (1, False)])

    def test_quicktime_iphone_preview_is_suggested(self):
        """An iPhone on a cable shown in QuickTime's movie recording window (AirPlay to Mac is full screen only)."""
        windows = [{"id": 1, "app": "QuickTime Player", "bundle": "com.apple.QuickTimePlayerX", "title": "영상.mov",
                    "width": 800, "height": 600},
                   {"id": 2, "app": "QuickTime Player", "bundle": "com.apple.QuickTimePlayerX", "title": "동영상 녹화",
                    "width": 330, "height": 700},
                   {"id": 3, "app": "QuickTime Player", "bundle": "com.apple.QuickTimePlayerX", "title": "Movie Recording",
                    "width": 330, "height": 700}]
        tool = self.tool(f"echo '{json.dumps({'windows': windows}, ensure_ascii=False)}'")
        listed = live.list_windows(tool)
        self.assertEqual({w["id"]: w["suggested"] for w in listed}, {1: False, 2: True, 3: True})
        self.assertEqual(listed[-1]["id"], 1)

    def test_quicktime_capture_keeps_the_screen_edge(self):
        """QuickTime has no window frame: the game's coloured edge must not be trimmed as one ("plain")."""
        windows = [{"id": 2, "app": "QuickTime Player", "bundle": "com.apple.QuickTimePlayerX", "title": "동영상 녹화",
                    "width": 350, "height": 756},
                   {"id": 5, "app": "iPhone 미러링", "bundle": "com.apple.ScreenContinuity", "title": "", "width": 330,
                    "height": 700}]
        tool = self.tool(f"echo '{json.dumps({'windows': windows}, ensure_ascii=False)}'")
        manager = live.Manager(self.store, tool=lambda: tool)
        manager.windows()
        self.assertEqual(manager._stream_command(tool, 2, self.root)[-1], "plain")
        self.assertEqual(manager._stream_command(tool, 5, self.root)[-1], str(ivbars.REFERENCE_WIDTH))
        self.assertEqual(manager._stream_command(tool, 9, self.root)[-1], str(ivbars.REFERENCE_WIDTH))  # not listed

    def test_missing_permission_explains_the_setting(self):
        with self.assertRaises(live.LiveError) as raised:
            live.list_windows(self.tool('echo \'{"error": "permission"}\'; exit 2'))
        self.assertIn("화면 기록 권한", str(raised.exception))


class BandTests(unittest.TestCase):
    def test_band_crop_reads_the_same_bars_as_the_video_path(self):
        frame = next(ivbars.read_ppm_stream(__import__("io").BytesIO(full_frame((3, 9, 15)))))
        bars = ivbars.read_bars(ivbars.band(frame))
        self.assertEqual([b["iv"] for b in bars], [3, 9, 15])
        self.assertEqual([b["row"] for b in bars], [100, 130, 160])  # rows inside the band, as from FFmpeg


@unittest.skipUnless(sys.platform == "darwin" and mac.swiftc(), "macOS swiftc 필요")
class CaptureToolTests(unittest.TestCase):
    def test_tool_builds_and_lists_windows_or_asks_for_permission(self):
        import subprocess
        with TemporaryDirectory() as temporary:
            tool = mac.compile_swift(live.SOURCE, "window_capture", Path(temporary))
            if __import__("os").environ.get("CI"):
                return  # hosted runners have no screen session to ask; compiling is the check there
            completed = subprocess.run([str(tool), "list"], capture_output=True, text=True, timeout=60)
        # Without Screen Recording permission (as on CI) the helper says so instead of failing silently.
        self.assertIn(completed.returncode, (0, 2), completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertTrue("windows" in payload if completed.returncode == 0 else payload["error"] == "permission")

    @unittest.skipUnless(__import__("shutil").which("ffmpeg"), "FFmpeg 필요")
    def test_crop_finds_the_phone_inside_gray_frame_and_black_padding(self):
        # Like a mirroring window that shrank after the capture started: gray window frame and toolbar,
        # the phone screen, then black padding to the right and below.
        import subprocess
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            image = folder / "window.png"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0xd8d8d8:s=720x1583",
                            "-vf", "drawbox=x=553:y=0:w=167:h=1583:color=black:t=fill,"
                                   "drawbox=x=0:y=1186:w=720:h=397:color=black:t=fill,"
                                   "drawbox=x=13:y=66:w=527:h=1107:color=0x3080c0:t=fill",
                            "-frames:v", "1", str(image)], check=True, timeout=30)
            tool = mac.compile_swift(live.SOURCE, "window_capture", folder / "tooling")
            completed = subprocess.run([str(tool), "crop", str(image)], capture_output=True, text=True, timeout=60)
        rect = json.loads(completed.stdout)
        for key, expected in (("x", 13), ("y", 66), ("width", 527), ("height", 1107)):
            self.assertAlmostEqual(rect[key], expected, delta=2, msg=key)


class PlatformTests(unittest.TestCase):
    def test_live_capture_is_mac_only_and_says_what_to_do_instead(self):
        with mock.patch.object(live.sys, "platform", "win32"):
            reason = live.unavailable()
            with self.assertRaises(live.LiveError) as raised:
                live.build_tool()
        self.assertIn("녹화 영상 올리기", reason)
        self.assertEqual(str(raised.exception), reason)
        with mock.patch.object(live.sys, "platform", "darwin"):
            self.assertIsNone(live.unavailable())


class LiveApiTests(Fixture):
    def setUp(self):
        super().setUp()
        from starlette.testclient import TestClient
        from boxscan.server.app import create_app
        self.recognize = fake_recognize({1: DETAIL, 2: DETAIL})
        # Long enough (about 6 s of frames) that the capture is still running when the test stops it: with 200
        # frames it could end on its own before the test looked, on a busy computer (2026-12-09).
        self.manager = live.Manager(self.store, tool=lambda: Path("/bin/true"), recognize=lambda: self.recognize,
                                    command=self.command(["none"] * 3000))
        self.client = TestClient(create_app(self.root / "data", live_manager=self.manager), base_url="http://localhost")
        self.addCleanup(self.client.close)

    def test_start_watch_and_stop(self):
        status = self.client.get("/api/live").json()
        self.assertIsNone(status["session"])
        self.assertEqual(status["unavailable"], live.unavailable())  # the scan page opens the upload tab when set
        self.assertEqual(self.client.post("/api/live/stop").status_code, 409)
        for bad in ({}, {"window_id": "7"}, {"window_id": True}, {"window_id": 0}):
            self.assertEqual(self.client.post("/api/live/start", json=bad).status_code, 422)
        response = self.client.post("/api/live/start", json={"window_id": 7, "label": "iPhone 미러링"})
        self.assertEqual(response.status_code, 202, response.text)
        scan_id = response.json()["id"]
        self.manager.session.update_seconds = 0.05
        self.assertEqual(self.client.post("/api/live/start", json={"window_id": 7}).status_code, 409)
        self.assertTrue(live.wait_until(
            lambda: self.client.get(f"/api/scans/{scan_id}").json()["analysis"]["individuals"], 15))
        scan = self.client.get(f"/api/scans/{scan_id}").json()
        self.assertEqual(scan["analysis"]["status"], "live")  # partial result while capturing
        self.assertTrue(scan["live"]["running"])
        self.assertEqual(self.client.get(scan["frames"][0]).status_code, 200)
        stopped = self.client.post("/api/live/stop").json()
        self.assertFalse(stopped["running"])
        scan = self.client.get(f"/api/scans/{scan_id}").json()
        self.assertEqual((scan["analysis"]["status"], scan["live"]["running"]), ("done", False))
        self.assertEqual(scan["analysis"]["individuals"][0]["cp"]["value"], 1234)

    def test_permission_error_is_shown(self):
        def denied():
            raise live.LiveError(live.PERMISSION)
        self.manager._tool = denied
        response = self.client.get("/api/live/windows")
        self.assertEqual(response.status_code, 409)
        self.assertIn("화면 기록 권한", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
