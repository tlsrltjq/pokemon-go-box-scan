import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from boxscan.scan import ocr
from boxscan.platforms import mac
from boxscan.scan.fields import nickname_code, parse_frame
from boxscan.scan.grouping import group_frames

FFMPEG = shutil.which(os.environ.get("BOXSCAN_FFMPEG", "ffmpeg"))


def lines(*texts):
    return [{"text": text, "confidence": 1.0, "box": [0, i * 10, 10, 10]} for i, text in enumerate(texts)]


def frame(number, *texts):
    return {"frame": number, "seconds": number - 1, "duration": 1, **parse_frame(lines(*texts))}


class FieldParserTests(unittest.TestCase):
    def test_detail_values_and_noise(self):
        found = parse_frame(lines("mll 5G", "cP1234", "Ⓡ별명테스트", "99 / 120 HP", "강화"))
        self.assertEqual(found["screen"], "DETAIL")
        self.assertEqual(found["cp"], 1234)
        self.assertEqual(found["hp"], {"current": 99, "max": 120})
        self.assertNotIn("species", found)

    def test_cropped_cp_and_impossible_hp_are_not_values(self):
        found = parse_frame(lines("CP3", "130 / 120 HP"))
        self.assertNotIn("cp", found)
        self.assertNotIn("hp", found)

    def test_appraisal_caption_gives_species_not_nickname(self):
        found = parse_frame(lines("Ⓡ별명테스트", "공격", "방어", "HP",
                                  "이 테스트몬(을)를 잡은 날과 장소는 2020-01-"))
        self.assertEqual(found["screen"], "APPRAISAL")
        self.assertEqual(found["species"], "테스트몬")

    def test_hidden_candy_xl_counts_as_zero_only_with_repeated_candy_readings(self):
        def with_candy(number, **resources):
            return {**frame(number, "CP1000"), "resources": {"family": "루기아", "candy": 19, **resources}}

        (hidden,) = group_frames([with_candy(1), with_candy(2)])
        self.assertEqual((hidden["resources"]["xl"], hidden["resources"]["xl_hidden"]), (0, True))
        (once,) = group_frames([with_candy(1), frame(2, "CP1000")])
        self.assertNotIn("xl", once["resources"])  # one reading is too little to say XL is gone
        (shown,) = group_frames([with_candy(1), with_candy(2, xl=7)])
        self.assertEqual(shown["resources"]["xl"], 7)
        self.assertNotIn("xl_hidden", shown["resources"])

    def test_lucky_label_needs_repeated_evidence(self):
        self.assertTrue(parse_frame(lines("Ⓡ별명", "반짝반짝 포컷몬", "CP1000"))["lucky"])
        lucky = [frame(n, "CP1000", "반짝반짝 포켓몬") for n in (1, 2)]
        plain = [frame(n, "CP1000", "10 / 10 HP") for n in (1, 2, 3)]
        self.assertTrue(group_frames(lucky)[0]["lucky"]["value"])
        self.assertIs(group_frames(plain)[0]["lucky"]["value"], False)
        self.assertIsNone(group_frames(plain[:1])[0]["lucky"]["value"])  # too little to say no

    def test_groups_split_on_confident_changes_only(self):
        frames = [
            frame(1, "CP1000", "100 / 100 HP"),
            frame(2, "CP1000", "100 / 100 HP"),
            frame(3, "CP1600", "100 / 100 HP"),  # one misread CP does not split
            frame(4, "이 하나몬(을)를 잡은 날과 장소는"),
            frame(5, "CP2000", "150 / 150 HP"),
            frame(6, "CP2000", "150 / 150 HP"),
            frame(7, "이 두나몬(을)를 잡은 날과 장소는"),
        ]
        first, second = group_frames(frames)
        self.assertEqual(first["frames"], [1, 2, 3, 4])
        self.assertEqual(first["cp"], {"value": 1000, "votes": 2, "observations": 3})
        self.assertEqual(first["species"]["value"], "하나몬")
        self.assertEqual(second["frames"], [5, 6, 7])
        self.assertEqual(second["max_hp"]["value"], 150)
        self.assertEqual((second["start_seconds"], second["end_seconds"]), (4, 7))

    def test_management_code_and_nickname(self):
        detail = boxed(("CP3818", 122, 44, 42, 19), ("2019", 290, 261, 31, 11),
                       ("R마기PK0042", 117, 295, 98, 20), ("반짝반짝 포컷몬", 129, 321, 72, 14),
                       ("188 / 188 HP", 137, 351, 56, 10), ("바위 / 악", 155, 451, 38, 10))
        found = parse_frame(detail)
        # The earlier "PK" form is still read; leading zeros name the same number.
        self.assertEqual((found["nickname"], found["code"]), ("R마기PK0042", "42"))
        self.assertEqual(parse_frame(lines("pk 3"))["code"], "03")
        for text in ("APK2", "PKO4", "PK0", "PK12345", "PK2 PK3"):  # no guessing, no ambiguity
            self.assertNotIn("code", parse_frame(lines(text)), text)

    def test_nickname_ending_in_a_number_is_the_code(self):
        def read(name):
            detail = boxed(("CP3492", 122, 44, 42, 19), (name, 117, 295, 98, 20), ("167 / 167 HP", 137, 351, 56, 10))
            return parse_frame(detail).get("code")
        self.assertEqual([read("R망나뇽01"), read("망나뇽 001"), read("망나뇽12"), read("망나뇽100")], ["01", "01", "12", "100"])
        for name in ("망나뇽", "망나뇽O1", "망나뇽1", "망나뇽1234"):  # no number, OCR guess, one digit, too long
            self.assertIsNone(read(name), name)
        self.assertEqual(nickname_code("R폴리곤201", "폴리곤2"), 1)  # what follows the species name
        self.assertIsNone(nickname_code("폴리곤2", "폴리곤2"))
        self.assertIsNone(nickname_code("마기01", "마기라스"))  # does not start with the species name
        self.assertNotIn("nickname", parse_frame(lines("CP1000")))

    def test_cp_candidates_keep_other_readings_of_the_cp_line(self):
        # 720 px wide: "CP34921" (extra digit), the number alone big and centred, and noise.
        found = parse_frame(boxed(("CP34921", 239, 90, 217, 48), ("17:15", 60, 33, 113, 29)), 720)
        self.assertNotIn("cp", found)
        self.assertEqual(found["cp_candidates"], [3492])
        alone = parse_frame(boxed(("3492", 287, 88, 142, 50), ("80", 618, 35, 56, 25), ("2018", 290, 600, 60, 20)), 720)
        self.assertEqual(alone["cp_candidates"], [3492])  # not the small battery or the date lower down
        self.assertEqual(parse_frame(boxed(("cP349", 241, 89, 150, 48)), 720)["cp_candidates"], [349])
        group = group_frames([{**frame(1, "cP349"), "cp_candidates": [349]}, {**frame(2, "cP349"), "cp_candidates": [349]},
                              {"frame": 3, "seconds": 2, "duration": 1, "cp_candidates": [3492]}])
        self.assertEqual(group[0]["cp_candidates"], [349, 3492])

    def test_max_moves_cut_short_in_some_frames_merge(self):
        from boxscan.scan.grouping import _max_moves
        frames = [{"max_moves": [{"name": "다이웜", "level": 2, "locked": False}, {"name": "다이리크", "level": None, "locked": True}]},
                  {"max_moves": [{"name": "다이웜", "level": 2, "locked": False}, {"name": "다이월", "level": 1, "locked": False},
                                 {"name": "다이리커버", "level": None, "locked": True}]},
                  {"max_moves": [{"name": "다이리커버리", "level": None, "locked": True}]}]
        self.assertEqual([m["name"] for m in _max_moves(frames)], ["다이웜", "다이월", "다이리커버리"])

    def test_next_pokemons_moves_shown_first_start_a_new_individual(self):
        # Swiping while scrolled down: the next Pokémon's moves appear before its CP does.
        def moves_frame(number, fast, charged):
            return {"frame": number, "seconds": number - 1, "duration": 1, "screen": "DETAIL_MOVES",
                    "moves": [{"name": fast, "role": "fast", "power": 10, "boost": None, "boost_kind": None},
                              {"name": charged, "role": "charged", "power": 90, "boost": None, "boost_kind": None}]}
        frames = [frame(1, "CP2500", "150 / 150 HP"), frame(2, "CP2500", "150 / 150 HP"),
                  moves_frame(3, "폭포오르기", "회전부리"), moves_frame(4, "폭포오르기", "회전부리"),
                  moves_frame(5, "머드샷", "대지의힘"), moves_frame(6, "머드샷", "대지의힘"),
                  frame(7, "CP3000", "180 / 180 HP"), frame(8, "CP3000", "180 / 180 HP")]
        first, second = group_frames(frames)
        self.assertEqual((first["frames"], second["frames"]), ([1, 2, 3, 4], [5, 6, 7, 8]))
        self.assertEqual((first["moves"]["fast"]["value"], second["moves"]["fast"]["value"]), ("폭포오르기", "머드샷"))

    def test_moves_only_frame_does_not_hide_the_next_pokemon(self):
        # One Pokémon every ~5 s: the next one's first detail frame (nickname garbled, CP hidden) and
        # then its moves screen come before its CP is read twice. The moves frame cannot conflict with
        # the previous Pokémon's single moves reading, so the frame after it decides.
        def moves_frame(number, fast, charged):
            return {"frame": number, "seconds": number - 1, "duration": 1, "screen": "DETAIL_MOVES",
                    "moves": [{"name": fast, "role": "fast", "power": 10, "boost": None, "boost_kind": None},
                              {"name": charged, "role": "charged", "power": 90, "boost": None, "boost_kind": None}]}
        frames = [frame(1, "CP3562", "156 / 156 HP"), moves_frame(2, "드래곤테일", "와이드브레이커"),
                  frame(3, "CP3562", "156 / 156 HP"), frame(4, "CP3562", "156 / 156 HP"),
                  frame(5, "160 / 160 HP"), moves_frame(6, "머드샷", "지진"),
                  frame(7, "CP3541", "160 / 160 HP"), frame(8, "CP3541", "160 / 160 HP")]
        first, second = group_frames(frames)
        self.assertEqual((first["frames"], second["frames"]), ([1, 2, 3, 4], [5, 6, 7, 8]))
        self.assertEqual((first["moves"]["fast"]["value"], second["moves"]["fast"]["value"]), ("드래곤테일", "머드샷"))
        # The same moves as the group's keep a lone odd reading inside it.
        frames = [frame(1, "CP3562", "156 / 156 HP"), moves_frame(2, "드래곤테일", "와이드브레이커"),
                  frame(3, "CP3562", "156 / 156 HP"), frame(4, "160 / 160 HP"),
                  moves_frame(5, "드래곤테일", "와이드브레이커"), frame(6, "CP3562", "156 / 156 HP")]
        (only,) = group_frames(frames)
        self.assertEqual(only["frames"], [1, 2, 3, 4, 5, 6])

    def test_dense_frames_fill_only_missing_moves(self):
        from boxscan.scan.analysis import assemble
        from boxscan.scan.grouping import fill_moves

        def moves_frame(seconds, *rows, **extra):
            return {"frame": None, "seconds": seconds, "duration": 0.1, "screen": "DETAIL_MOVES", **extra,
                    "moves": [{"name": n, "role": r, "power": 10, "boost": None, "boost_kind": None} for r, n in rows]}
        group = [frame(1, "CP3818", "188 / 188 HP"), {**frame(2, "CP3818", "188 / 188 HP"), "screen": "DETAIL_MOVES",
                 "moves": [{"name": "세차게휘두르기", "role": "charged", "power": 65, "boost": None, "boost_kind": None}]},
                 frame(3, "CP3818", "188 / 188 HP")]
        (individual,) = group_frames(group)
        dense = [moves_frame(1.4, ("fast", "물기"), ("charged", "세차게휘두르기")) for _ in range(5)]
        neighbour = [{**moves_frame(2.9, ("fast", "드래곤테일"), ("charged", "역린")), "cp": 3743}] * 3  # another CP
        self.assertEqual(fill_moves(individual, group, dense + neighbour), ["fast"])
        self.assertEqual(individual["moves"]["fast"]["value"], "물기")
        self.assertEqual(individual["moves"]["fast"]["source"], "dense")
        self.assertEqual([m["value"] for m in individual["moves"]["charged"]], ["세차게휘두르기"])
        self.assertEqual(individual["moves_recovery"], {"frames": 8, "dropped": 3, "with_moves": 5, "filled": ["fast"]})
        # Nothing to add: the slots stay as read.
        (full,) = group_frames([moves_frame(0, ("fast", "물기"), ("charged", "깨물어부수기"))])
        self.assertEqual(fill_moves(full, [], dense), [])
        self.assertEqual(full["moves"]["fast"]["value"], "물기")

        # assemble asks only for individuals with a missing move, over their own stretch.
        asked = []
        def recover(start, end):
            asked.append((start, end))
            return dense
        result = assemble("s", group + [frame(5, "CP2000", "150 / 150 HP"), {**frame(6, "CP2000", "150 / 150 HP"),
                          "moves": [{"name": "물대포", "role": "fast", "power": 5, "boost": None, "boost_kind": None},
                                    {"name": "하이드로펌프", "role": "charged", "power": 130, "boost": None,
                                     "boost_kind": None}]}], [], None, "x", recover)
        self.assertEqual(asked, [(0, 3)])
        self.assertEqual(result["individuals"][0]["moves"]["fast"]["value"], "물기")
        self.assertEqual(result["recognizer"]["moves_recovery"], "dense/10fps")
        self.assertNotIn("moves_recovery", result["individuals"][1])

    def test_iv_window_goes_to_the_pokemon_on_its_evidence_frame(self):
        from boxscan.scan.analysis import assemble
        frames = [frame(n, "CP3119", "140 / 140 HP", "R글레이시아01") for n in range(1, 6)] + \
                 [frame(n, "CP3080", "204 / 204 HP", "R멜메탈01") for n in range(6, 10)]
        iv = lambda a, d, s: {"attack": a, "defense": d, "stamina": s}
        # Swiped to the next Pokémon for a moment with the appraisal open: its bars were read.
        swiped = {"start_seconds": 1.0, "end_seconds": 4.0, "evidence_seconds": 2.5, "iv": iv(13, 15, 14),
                  "evidence_reading": {"cp": 3080, "max_hp": 204, "code": "01"}}
        own = {"start_seconds": 6.2, "end_seconds": 7.5, "evidence_seconds": 7.0, "iv": iv(13, 15, 14),
               "evidence_reading": {"cp": 3080, "max_hp": 204}}
        glaceon, melmetal = assemble("s", frames, [swiped, own], None, "x")["individuals"]
        self.assertEqual(glaceon.get("appraisals", []), [])
        self.assertEqual(len(melmetal["appraisals"]), 2)
        # A glitched CP alone does not move a window when the max HP agrees; no reading keeps the old rule.
        glitch = {"start_seconds": 1.0, "end_seconds": 4.0, "evidence_seconds": 2.5, "iv": iv(15, 14, 15),
                  "evidence_reading": {"cp": 349, "max_hp": 140}}
        plain = {"start_seconds": 1.0, "end_seconds": 4.0, "evidence_seconds": 2.5, "iv": iv(15, 14, 15)}
        for window in (glitch, plain):
            first, _ = assemble("s", frames, [window], None, "x")["individuals"]
            self.assertEqual([a["iv"] for a in first["appraisals"]], [iv(15, 14, 15)])
        nobody = {"start_seconds": 1.0, "end_seconds": 4.0, "evidence_seconds": 2.5, "iv": iv(1, 2, 3),
                  "evidence_reading": {"max_hp": 99}}
        result = assemble("s", frames, [nobody], None, "x")
        self.assertEqual(result["unassigned_appraisals"][0]["evidence_mismatch"], True)

    def test_recording_marked_all_shiny_makes_every_candidate_shiny(self):
        from boxscan.scan.analysis import assemble
        from boxscan.box.autosave import raw_values
        frames = [frame(1, "CP1000", "100 / 100 HP"), frame(2, "CP1000", "100 / 100 HP"),
                  frame(3, "CP2000", "150 / 150 HP"), frame(4, "CP2000", "150 / 150 HP")]
        marked = assemble("s", frames, [], None, "x", all_shiny=True)["individuals"]
        self.assertEqual([i["shiny"] for i in marked], [{"value": True, "source": "all_shiny"}] * 2)
        self.assertIs(raw_values(marked[0])["shiny"], True)
        (plain, _) = assemble("s", frames, [], None, "x")["individuals"]
        self.assertNotIn("shiny", plain)
        self.assertIsNone(raw_values(plain)["shiny"])  # not sent: an update keeps the saved value

    def test_dense_reader_failure_keeps_the_candidate_and_leaves_no_files(self):
        from boxscan.scan.analysis import RECOVER_DIR, dense_reader
        with TemporaryDirectory() as folder:
            read = dense_reader(str(Path(folder) / "no-ffmpeg"), Path(folder), None)
            self.assertEqual(read(3.0, 8.0), [])
            self.assertFalse((Path(folder) / RECOVER_DIR).exists())

    def test_crowned_zacian_and_eternatus_max_moves_are_read(self):
        from boxscan.scan.fields import parse_max_moves
        # 332 px frame: the header is centred over the middle column, names under the statuses.
        lines = boxed(("맥스기술", 139, 357, 49, 16), ("레벨 1", 65, 445, 26, 9), ("거수참", 59, 473, 35, 18),
                      ("레벨 1", 151, 445, 27, 10), ("다이월", 145, 473, 36, 16), ("LOCKED", 233, 445, 40, 10),
                      ("다이리커버리", 217, 473, 70, 16))
        self.assertEqual([m["name"] for m in parse_max_moves(lines, 332)], ["거수참", "다이월", "다이리커버리"])
        shield = boxed(("맥스기술", 139, 421, 50, 16), ("레벨 1", 65, 509, 26, 9), ("거수탄", 59, 539, 36, 16))
        self.assertEqual(parse_max_moves(shield, 332), [{"slot": 1, "name": "거수탄", "level": 1, "locked": False}])

    def test_max_moves_are_read_by_column(self):
        from boxscan.scan.fields import parse_max_moves
        # 2026-11-26 recordings: garbled names in the fixed columns (가디안 "다이웍", "다이리케버").
        fairy = boxed(("맥스기술", 139, 529, 48, 16), ("LOCKED", 145, 617, 40, 10), ("LOCKED", 233, 617, 37, 10),
                      ("다이페어리", 49, 647, 56, 12), ("다이웍", 147, 647, 34, 9), ("다이리케버", 219, 647, 47, 12))
        self.assertEqual([(m["name"], m["level"], m["locked"]) for m in parse_max_moves(fairy, 332)],
                         [("다이페어리", None, False), ("다이월", None, True), ("다이리커버리", None, True)])
        # Zacian: only LOCKED was read in columns 2 and 3, not their names.
        sword = boxed(("맥스기술", 139, 227, 49, 16), ("LOCKED", 145, 315, 39, 9), ("LOCKED", 231, 315, 42, 9),
                      ("거수참", 59, 345, 36, 16))
        self.assertEqual([(m["name"], m["locked"]) for m in parse_max_moves(sword, 332)],
                         [("거수참", False), ("다이월", True), ("다이리커버리", True)])
        # Eternatus: its move text says "맥스기술" mid-sentence above the real header; 720 px frame.
        eternatus = boxed(("포켓몬과 무한다이노가 가진 맥스기술 위력이", 72, 375, 498, 32), ("맥스기술", 312, 586, 97, 29),
                          ("LOCKED", 502, 772, 88, 31), ("레벨 1", 142, 774, 56, 27), ("LOCKED", 316, 774, 86, 27),
                          ("다이맥스포", 108, 838, 122, 32), ("맥스배틀에서 잡았다", 126, 1067, 199, 27))
        self.assertEqual([(m["slot"], m["name"], m["level"], m["locked"]) for m in parse_max_moves(eternatus, 720)],
                         [(1, "다이맥스포", 1, False), (2, "다이월", None, True), (3, "다이리커버리", None, True)])

    def test_max_moves_merge_by_column_and_keep_locked(self):
        from boxscan.scan.grouping import _max_moves
        # 윈디: the second frame missed LOCKED over 다이월; 다태우지네: "다이윌" in column 3's place.
        frames = [{"max_moves": [{"slot": 1, "name": "다이아크", "level": 1, "locked": False},
                                 {"slot": 2, "name": "다이월", "level": None, "locked": True},
                                 {"slot": 3, "name": "다이리커버리", "level": None, "locked": True}]},
                  {"max_moves": [{"slot": 1, "name": "다이아크", "level": 1, "locked": False},
                                 {"slot": 2, "name": "다이월", "level": None, "locked": False}]}]
        self.assertEqual([(m["name"], m["level"], m["locked"]) for m in _max_moves(frames)],
                         [("다이아크", 1, False), ("다이월", None, True), ("다이리커버리", None, True)])
        cut = [{"max_moves": [{"slot": 1, "name": "다이맥스포", "level": 1, "locked": False}]},
               {"max_moves": [{"slot": 1, "name": "다이액스포", "level": 1, "locked": False}]},
               {"max_moves": [{"slot": 1, "name": "다이맥스포", "level": 1, "locked": False}]}]
        self.assertEqual([m["name"] for m in _max_moves(cut)], ["다이맥스포"])  # one column, the most read name

    def test_garbled_max_attack_names_take_the_closest_game_name(self):
        from types import SimpleNamespace
        from boxscan.scan.analysis import known_max_moves
        data = SimpleNamespace(max_moves={"A": {"name": "다이맥스포"}, "B": {"name": "다이월"}, "C": {"name": None}})
        fixed = known_max_moves([{"name": "다이액스포", "level": 1, "locked": False},
                                 {"name": "거다이회심격", "level": None, "locked": False}], data)
        self.assertEqual([(m["name"], m.get("read_as")) for m in fixed], [("다이맥스포", "다이액스포"), ("거다이회심격", None)])

    def test_candy_xl_energy_and_stardust_are_read_from_numbers_above_labels(self):
        lines = boxed(("1,573,429", 96, 124, 117, 28), ("별의모래", 140, 160, 60, 18),
                      ("•20", 340, 124, 40, 28), ("그란든의 사당", 320, 160, 110, 18),
                      ("12", 120, 205, 40, 28), ("그란돈의 사탕XL", 95, 240, 120, 18),
                      ("0", 350, 205, 20, 28), ("그란돈 원시에너지", 310, 240, 130, 18),
                      ("강화", 60, 300, 40, 18), ("₩ 5,000", 200, 300, 70, 18))
        self.assertEqual(parse_frame(lines)["resources"], {"stardust": 1573429, "family": "그란든", "candy": 20,
                                                           "xl": 12, "energy": 0, "energy_kind": "원시"})
        self.assertNotIn("resources", parse_frame(boxed(("그란돈의 사탕", 320, 160, 110, 18))))  # no number above

    def test_candy_icon_read_as_a_digit_is_left_out(self):
        # Box sizes as Windows OCR gave them on a 720 px frame: digits are 24 px high, with the icon 33 px or more.
        def candy(*number, label="하나몬의 사당"):
            return parse_frame(boxed(*number, (label, 325, 1036, 110, 18)), 720).get("resources", {}).get("candy")

        self.assertEqual(candy(("9316", 310, 988, 96, 34)), 316)
        self.assertEqual(candy(("316", 354, 994, 52, 24)), 316)
        self.assertEqual(candy(("914", 319, 988, 78, 34)), 14)
        self.assertEqual(candy(("91", 328, 988, 60, 32)), 1)
        self.assertEqual(candy(("00", 328, 988, 60, 34)), 0)
        self.assertEqual(candy(("0 746", 310, 988, 96, 34)), 746)
        self.assertEqual(candy(("9 1,331", 310, 988, 121, 34)), 1331)
        self.assertEqual(candy(("0", 314, 988, 33, 33), ("414", 356, 994, 54, 24)), 414)  # the icon on its own
        self.assertEqual(candy(("0", 366, 994, 15, 24)), 0)  # a real 0
        self.assertEqual(candy(("918", 354, 994, 52, 24)), 918)  # 918 without the icon stays

    def test_garbled_candy_xl_labels_and_unread_counts(self):
        for label in ("하나몬의 사ÜXL", "하나몬의 사팅ⅨL", "하나몬의 사Eö\\XL", "하나몬의 사랑)(L", "0H나몬의 사렁ⅸL"):
            found = parse_frame(boxed(("<25", 538, 988, 78, 36), (label, 533, 1036, 135, 18)), 720)["resources"]
            self.assertEqual(found["xl"], 25, label)
        row = [("41", 362, 994, 35, 24), ("하나몬의 사탕", 325, 1036, 110, 18), ("하나몬의 사ÜXL", 533, 1036, 135, 18)]
        frames = [{"frame": n, "seconds": n - 1, "duration": 1, **parse_frame(boxed(*row), 720)} for n in (1, 2)]
        (unread,) = group_frames(frames)  # the label is there, so the count is unknown, not 0
        self.assertEqual(unread["resources"], {"family": "하나몬", "candy": 41})

    def test_previous_pokemons_candy_row_is_not_mixed_in(self):
        def frame(n, *row):
            return {"frame": n, "seconds": n - 1, "duration": 1, **parse_frame(boxed(*row), 720)}
        before = [("8", 370, 994, 16, 24), ("테라키온의 사탕", 316, 1036, 127, 18),
                  ("7", 591, 994, 16, 24), ("테라키온의 사탕XL", 524, 1036, 152, 18)]
        unread = [("13", 363, 994, 33, 24), ("토중몬의 사탕", 324, 1036, 109, 18), ("토중몬의 사탕XL", 532, 1036, 134, 18)]
        (one,) = group_frames([frame(1, *before), frame(2, *unread), frame(3, *unread)])
        self.assertEqual(one["resources"], {"family": "토중몬", "candy": 13})  # XL unknown, neither 7 nor 0
        # A neighbour with a similar name still differs in its candy count.
        similar = [(t.replace("테라키온", "토중문"), *box) for t, *box in before]
        (one,) = group_frames([frame(1, *similar), frame(2, *unread), frame(3, *unread)])
        self.assertEqual(one["resources"], {"family": "토중몬", "candy": 13})

    def test_candy_family_comes_from_the_candy_label_not_the_mega_energy(self):
        found = parse_frame(boxed(("200", 512, 1102, 52, 24), ("두나몬의 메가 에너지", 454, 1143, 166, 18),
                                  ("189", 512, 981, 52, 24), ("하나몬의 사당", 492, 1023, 91, 18)), 720)["resources"]
        self.assertEqual((found["family"], found["candy"], found["energy"]), ("하나몬", 189, 200))

    def test_garbled_candy_family_names(self):
        from types import SimpleNamespace
        from boxscan.scan.analysis import _same_family_name
        data = SimpleNamespace(korean_names={"울머기": 816, "메탕": 374, "아공이": 371, "애버라스": 246})
        self.assertTrue(_same_family_name("물미기", "울머기", data))
        self.assertTrue(_same_family_name("제당", "메탕", data))
        self.assertFalse(_same_family_name("아공이", "애버라스", data))  # the next Pokémon's candy

    def test_power_up_cost_is_read_on_the_button_row_only(self):
        lines = boxed(("강화", 60, 300, 40, 18), ("₩ 4,000", 200, 300, 70, 18), ("• 3", 330, 300, 30, 18),
                      ("해방", 60, 400, 40, 18), ("100,000", 200, 400, 70, 18), ("• 50", 330, 400, 30, 18))
        self.assertEqual(parse_frame(lines)["power_up"], {"stardust": 4000, "candy": 3})
        self.assertNotIn("power_up", parse_frame(boxed(("해방", 60, 400, 40, 18), ("100,000", 200, 400, 70, 18))))
        no_candy = parse_frame(boxed(("강화", 60, 300, 40, 18), ("1,900", 200, 300, 70, 18)))["power_up"]
        self.assertEqual(no_candy, {"stardust": 1900, "candy": None})

    def test_unlock_button_misread_is_not_a_move(self):
        lines = MOVE_SCREEN + boxed(("해바", 77, 530, 24, 11), ("100", 290, 530, 25, 11))
        self.assertNotIn("해바", [m["name"] for m in parse_frame(lines, 332)["moves"]])
        evolve = MOVE_SCREEN + boxed(("진화", 77, 530, 24, 11), ("50", 290, 530, 20, 11))
        self.assertNotIn("진화", [m["name"] for m in parse_frame(evolve, 332)["moves"]])

    def test_type_label_between_weight_and_height(self):
        from boxscan.scan.fields import parse_types
        row = [("83.2kg", 45, 385, 48, 18), ("1.11m", 241, 385, 46, 15), ("가장 무거움", 45, 403, 46, 12)]
        self.assertEqual(parse_types(boxed(*row, ("전기 / 강청", 143, 403, 50, 12)), 332), ["ELECTRIC", "STEEL"])
        self.assertEqual(parse_types(boxed(*row, ("얼음", 167, 395, 18, 11)), 332), ["ICE"])
        self.assertEqual(parse_frame(boxed(*row, ("물", 167, 400, 12, 11)), 332)["types"], ["WATER"])
        for text in ("왜머리 / 감", "룰", "전기 /", "불꽃 / 불꽃"):  # garbled, a one-letter guess, cut, repeated
            self.assertIsNone(parse_types(boxed(*row, (text, 143, 403, 50, 12)), 332), text)
        self.assertIsNone(parse_types(boxed(("얼음", 167, 395, 18, 11)), 332))  # no weight line to anchor it
        self.assertIsNone(parse_types(boxed(*row, ("얼음", 40, 403, 18, 11)), 332))  # not in the middle

    def test_ten_man_move_keeps_its_digits(self):
        # The third: the type's icon read as a letter. The fourth: spaces between the letters, as Windows OCR gives them.
        for text, name in (("• 10만볼트 |", "10만볼트"), ("5 1O만볼트", "10만볼트"), ("• 10만볼트 그", "10만볼트그"),
                           ("10 만 볼 트", "10만볼트"), ("0 만 볼 트", "만볼트"), ("210만볼트", "만볼트")):
            lines = boxed(("체육관 배틀 & 레이드배틀", 63, 400, 94, 11), ("테스트펀치", 43, 435, 50, 16),
                          ("12", 290, 434, 16, 14), (text, 37, 463, 70, 16), ("90", 288, 464, 18, 14))
            self.assertEqual([m["name"] for m in parse_frame(lines, 332)["moves"]], ["테스트펀치", name], text)

    def test_a_different_code_starts_a_new_individual(self):
        frames = [frame(n, "CP1000", code) for n, code in ((1, "PK1"), (2, "PK1"), (3, "PK2"), (4, "PK2"))]
        first, second = group_frames(frames)
        self.assertEqual((first["frames"], first["code"]["value"]), ([1, 2], "01"))
        self.assertEqual((second["frames"], second["code"]["value"]), ([3, 4], "02"))


def boxed(*items):
    """OCR lines with explicit boxes: (text, x, y, w, h). Layout mimics a 332 px wide frame."""
    return [{"text": t, "confidence": 1.0, "box": [x, y, w, h]} for t, x, y, w, h in items]


MOVE_SCREEN = boxed(
    ("체육관 배틀 & 레이드배틀", 63, 400, 94, 11), ("트레이너 배틀", 193, 400, 52, 12),
    ("테스트펀치", 43, 435, 50, 16), ("12", 290, 434, 16, 14),
    ("• 합성빔", 46, 463, 60, 16), ("90+18", 260, 464, 46, 14),
    ("기술 날씨 보너스", 67, 486, 66, 11),
    ("해방", 77, 505, 24, 11), ("100,000", 165, 503, 60, 16), ("100", 246, 505, 25, 11),
)


class MoveParserTests(unittest.TestCase):
    def test_reads_fast_and_charged_rows_with_weather_boost(self):
        found = parse_frame(MOVE_SCREEN, 332)
        self.assertEqual(found["screen"], "DETAIL_MOVES")
        self.assertEqual(found["moves"], [
            {"name": "테스트펀치", "power": 12, "boost": None, "boost_kind": None, "role": "fast"},
            {"name": "합성빔", "power": 90, "boost": 18, "boost_kind": "weather", "role": "charged"},
        ])

    def test_header_words_in_other_text_do_not_move_the_tab_header(self):
        # A Super Mega Raid note above the moves contains "레이드" too; the real tab header is lower.
        lines = boxed(("슈퍼 메가 레이드에서 잡은 테스트몬(은)는 최소", 120, 280, 160, 11)) + MOVE_SCREEN
        self.assertEqual([m["role"] for m in parse_frame(lines, 332)["moves"]], ["fast", "charged"])
        below = MOVE_SCREEN + boxed(("레이드에서 잡은 날", 60, 560, 80, 11))  # below the moves: ignored
        self.assertEqual([m["role"] for m in parse_frame(below, 332)["moves"]], ["fast", "charged"])

    def test_missing_fast_row_does_not_promote_the_charged_move(self):
        lines = [line for line in MOVE_SCREEN if line["text"] not in ("테스트펀치", "12")]
        self.assertEqual([m["role"] for m in parse_frame(lines, 332)["moves"]], ["charged"])

    def test_field_effect_use_button_is_not_a_move(self):
        # 필드 효과 panel below the moves: "사용한다" with its mega energy and candy cost on one row.
        panel = boxed(("테스트예지+", 34, 573, 58, 13), ("사용한다", 73, 617, 46, 12),
                      ("0 75", 172, 617, 35, 12), ("5", 262, 618, 6, 10))
        self.assertEqual([m["name"] for m in parse_frame(MOVE_SCREEN + panel, 332)["moves"]],
                         ["테스트펀치", "합성빔"])
        # A garbled label is still skipped by the cost in the middle of the row.
        garbled = boxed(("시옹한다", 73, 617, 46, 12), ("0 75", 172, 617, 35, 12), ("5", 262, 618, 6, 10))
        self.assertEqual(len(parse_frame(MOVE_SCREEN + garbled, 332)["moves"]), 2)

    def test_status_bar_clock_and_battery_are_not_a_move(self):
        # 2026-12-08 Windows OCR: the clock with its icons read as Hangul, the battery as the power.
        status = boxed(("16:3츜결", 39.7, 10.3, 43.3, 16), ("79", 290, 18.3, 11.3, 7))
        self.assertEqual([m["name"] for m in parse_frame(status + MOVE_SCREEN, 332)["moves"]],
                         ["테스트펀치", "합성빔"])
        scrolled = [line for line in MOVE_SCREEN if "배틀" not in line["text"]]
        self.assertEqual([m["name"] for m in parse_frame(status + scrolled, 332)["moves"]], ["테스트펀치", "합성빔"])
        self.assertNotIn("moves", parse_frame(status, 332))

    def test_name_read_with_spaces_between_letters_is_joined(self):
        # 2026-12-08 Windows OCR: "0 오버 히 트 -" for 오버히트 (레시라무, 샹델라), never read until then.
        spaced = [{**line, "text": "0 합 성 빔 -"} if line["text"] == "• 합성빔" else line for line in MOVE_SCREEN]
        self.assertEqual([(m["name"], m["power"], m["role"]) for m in parse_frame(spaced, 332)["moves"]],
                         [("테스트펀치", 12, "fast"), ("합성빔", 90, "charged")])
        # Without a power at the right such a line is not a move: captions read the same way stay out.
        caption = boxed(("레이드에서 잡음", 60, 560, 70, 12))
        bare = [line for line in spaced if line["text"] != "90+18"]
        found = parse_frame(bare + caption, 332)
        self.assertEqual([m["name"] for m in found["moves"]], ["테스트펀치"])
        self.assertNotIn("move_names", found)

    def test_names_read_without_a_power_are_kept_apart(self):
        # Windows OCR often misses the small power digits at the right (2026-12-08: 카운터, 미러코트).
        bare = [line for line in MOVE_SCREEN if line["text"] not in ("12", "90+18")]
        found = parse_frame(bare, 332)
        self.assertNotIn("moves", found)
        self.assertEqual([(m["name"], m["power"], m["role"]) for m in found["move_names"]],
                         [("테스트펀치", None, "fast"), ("합성빔", None, "charged")])
        # Only the missing power: the row with a power keeps its slot, the other row is apart.
        no_fast_power = [line for line in MOVE_SCREEN if line["text"] != "12"]
        found = parse_frame(no_fast_power, 332)
        self.assertEqual([(m["name"], m["role"]) for m in found["moves"]], [("합성빔", "charged")])
        self.assertEqual([(m["name"], m["role"]) for m in found["move_names"]], [("테스트펀치", "fast")])
        # Without the tab header the slot is unknown, so nothing is taken.
        self.assertNotIn("move_names", parse_frame([l for l in bare if "배틀" not in l["text"]], 332))
        # Never from the 맥스기술 section or its move names, never a mega "+" move.
        lower = boxed(("다이스트림", 40, 520, 60, 16), ("테스트예지+", 34, 573, 58, 13),
                      ("맥스기술", 40, 600, 50, 14), ("레벨", 40, 630, 30, 12))
        self.assertEqual([m["name"] for m in parse_frame(bare + lower, 332)["move_names"]], ["테스트펀치", "합성빔"])

    def test_group_lists_names_without_power_only_for_empty_slots(self):
        bare = [line for line in MOVE_SCREEN if line["text"] not in ("12", "90+18")]
        frames = [{"frame": n, "seconds": n, "duration": 1, "cp": 1000, **parse_frame(bare, 332)} for n in (1, 2)]
        (group,) = group_frames(frames)
        moves = group["moves"]
        self.assertIsNone(moves["fast"])
        self.assertEqual(moves["charged"], [])
        self.assertEqual([(o["value"], o["votes"]) for o in moves["name_only"]["fast"]], [("테스트펀치", 2)])
        self.assertEqual([(o["value"], o["votes"]) for o in moves["name_only"]["charged"]], [("합성빔", 2)])
        full = [{"frame": n, "seconds": n, "duration": 1, "cp": 1000, **parse_frame(MOVE_SCREEN, 332)} for n in (1, 2)]
        self.assertNotIn("name_only", group_frames(full)[0]["moves"])

    def test_scrolled_screen_without_header_marks_role_unknown(self):
        lines = [line for line in MOVE_SCREEN if "배틀" not in line["text"]]
        self.assertEqual({m["role"] for m in parse_frame(lines, 332)["moves"]}, {"unknown"})

    def test_group_votes_moves_across_frames(self):
        full = {"frame": 1, "seconds": 0, "duration": 1, "cp": 1000, **parse_frame(MOVE_SCREEN, 332)}
        partial = [line for line in MOVE_SCREEN if line["text"] not in ("테스트펀치", "12")]
        frames = [full, {**full, "frame": 2, **parse_frame(partial, 332)},
                  {**full, "frame": 3, "moves": [{"name": "합성빔", "power": 90,
                                                  "boost": 18, "boost_kind": "weather", "role": "unknown"}]}]
        (group,) = group_frames(frames)
        moves = group["moves"]
        self.assertEqual((moves["fast"]["value"], moves["fast"]["votes"]), ("테스트펀치", 1))
        self.assertEqual([(m["value"], m["votes"], m["observations"], m["power"], m["boost"])
                          for m in moves["charged"]], [("합성빔", 3, 3, 90, 18)])

    def test_power_cut_off_by_the_menu_button_counts_for_the_whole_reading(self):
        # 2026-12-08: the detail screen's lowest row runs under the menu button, 160 read as "0" there.
        def frame(number, power):
            return {"frame": number, "seconds": number, "duration": 1, "cp": 1000,
                    "moves": [{"name": "합성빔", "power": power, "boost": None, "boost_kind": None, "role": "charged"}]}
        (group,) = group_frames([frame(1, 0), frame(2, 0), frame(3, 160), frame(4, 0)])
        self.assertEqual(group["moves"]["charged"][0]["power"], 160)
        (group,) = group_frames([frame(1, 0), frame(2, 0)])  # nothing longer read: kept as read
        self.assertEqual(group["moves"]["charged"][0]["power"], 0)


class SpecialStateParserTests(unittest.TestCase):
    def test_purify_button_is_a_shadow_hint(self):
        self.assertTrue(parse_frame(lines("CP1000", "정화", "강화"))["purify_button"])
        self.assertNotIn("purify_button", parse_frame(lines("CP1000", "정화된 포켓몬", "강화")))

    def test_kyurem_fusion_buttons_are_not_moves(self):
        lines = list(MOVE_SCREEN) + boxed(("합체", 63, 300, 24, 12), ("30", 290, 300, 16, 12))
        self.assertNotIn("합체", [m["name"] for m in parse_frame(lines, 332)["moves"]])

    def test_mega_bonus_is_told_apart_from_weather(self):
        lines = boxed(("체육관 배틀 & 레이드배틀", 63, 270, 94, 11),
                      ("벌레먹기", 45, 305, 52, 19), ("5", 297, 305, 9, 14),
                      ("시저크로스", 47, 335, 62, 15), ("45", 287, 335, 19, 14),
                      ("마지막일침+", 43, 363, 76, 18), ("140+14", 255, 365, 52, 12),
                      ("메가진화 보너스", 72, 389, 59, 10))
        moves = parse_frame(lines, 332)["moves"]
        self.assertEqual([(m["name"], m["role"], m["boost"], m["boost_kind"]) for m in moves], [
            ("벌레먹기", "fast", None, None), ("시저크로스", "charged", None, None),
            ("마지막일침", "mega_plus", 14, "mega")])
        (group,) = group_frames([{"frame": 1, "seconds": 0, "duration": 1, "cp": 700, "moves": moves}])
        self.assertEqual([m["value"] for m in group["moves"]["charged"]], ["시저크로스"])
        self.assertEqual((group["moves"]["mega_plus"]["value"], group["moves"]["mega_plus"]["boost"]), ("마지막일침", 14))

    def test_max_state_moves_background_and_mega_timer(self):
        lines = boxed(("CP1714", 120, 10, 60, 20), ("드래곤 / 강철", 140, 200, 60, 12),
                      ("거다이맥스", 150, 225, 50, 12), ("남은 시간:", 150, 245, 40, 10),
                      ("맥스기술", 143, 303, 44, 12),
                      ("LOCKED", 145, 391, 40, 10), ("LOCKED", 234, 391, 39, 9), ("레벨 1", 63, 392, 27, 9),
                      ("거다이감쇠", 47, 419, 58, 16), ("다이월", 150, 419, 34, 14), ("다이리커버리", 217, 419, 70, 16),
                      ("이 포켓몬에 있는 배경은 이 포켓몬을 파트너 포켓몬으로", 40, 500, 250, 12))
        found = parse_frame(lines, 332)
        self.assertEqual((found["max_state"], found["background"], found["mega_timer"]), ("gigantamax", True, True))
        self.assertEqual(found["max_moves"], [
            {"slot": 1, "name": "거다이감쇠", "level": 1, "locked": False},
            {"slot": 2, "name": "다이월", "level": None, "locked": True},
            {"slot": 3, "name": "다이리커버리", "level": None, "locked": True}])
        dynamax = parse_frame(boxed(("CP1000", 120, 10, 60, 20), ("다이맥스", 150, 225, 50, 12)), 332)
        self.assertEqual(dynamax["max_state"], "dynamax")

    def test_max_moves_alone_make_it_dynamax(self):
        # 2026-12-03: 무한다이노 and the crowned 자시안·자마젠타 look like their usual selves, so the label
        # is missed; the 맥스기술 panel is only shown for 다이맥스 / 거다이맥스 Pokémon.
        moves = [{"slot": 1, "name": "다이맥스포", "level": 1, "locked": False},
                 {"slot": 2, "name": "다이월", "level": None, "locked": True}]
        (group,) = group_frames([{"frame": 1, "seconds": 0, "duration": 1, "cp": 1874, "max_moves": moves}])
        self.assertEqual(group["max_state"], {"value": "dynamax", "votes": 0, "from_max_moves": True})
        gmax = [{"slot": 1, "name": "거다이감쇠", "level": 1, "locked": False}]
        (group,) = group_frames([{"frame": 1, "seconds": 0, "duration": 1, "cp": 1714, "max_moves": gmax,
                                  "max_state": "dynamax"}])
        self.assertEqual(group["max_state"]["value"], "gigantamax")  # a G-Max move outranks a misread label
        (group,) = group_frames([{"frame": 1, "seconds": 0, "duration": 1, "cp": 700}])
        self.assertEqual(group["max_state"], {"value": None, "votes": 0})  # no label, no panel: unknown

    def test_max_at_the_top_level_reads_as_level_3(self):
        # 2026-11-30 QuickTime capture (720 px): 거수참 shows MAX! instead of 레벨 3.
        lines = boxed(("맥스기술", 310, 520, 100, 30),
                      ("MAX!", 145, 710, 50, 20), ("LOCKED", 320, 710, 80, 20), ("LOCKED", 510, 710, 80, 20),
                      ("거수참", 130, 775, 80, 28), ("월", 345, 775, 30, 28), ("리커버리", 500, 775, 100, 28))
        self.assertEqual(parse_frame(lines, 720)["max_moves"], [
            {"slot": 1, "name": "거수참", "level": 3, "locked": False},
            {"slot": 2, "name": "다이월", "level": None, "locked": True},
            {"slot": 3, "name": "다이리커버리", "level": None, "locked": True}])
        garbled = boxed(("맥스기술", 310, 520, 100, 30), ("MAXE", 145, 710, 50, 20), ("거수참", 130, 775, 80, 28))
        self.assertEqual(parse_frame(garbled, 720)["max_moves"][0]["level"], 3)

    def test_cp_with_its_last_digit_cut_off_stays_with_the_same_pokemon(self):
        def frame(n, cp):
            return {"frame": n, "seconds": n, "duration": 1, "cp": cp, "hp": {"current": 168, "max": 168}}
        frames = [frame(1, 2787), frame(2, 2787), frame(3, 278), frame(4, 278), frame(5, 278), frame(6, 278)]
        (group,) = group_frames(frames)
        self.assertEqual(group["cp"]["value"], 2787)
        other = [frame(1, 2787), frame(2, 2787), frame(3, 2786), frame(4, 2786)]
        self.assertEqual(len(group_frames(other)), 2)  # a different last digit is another Pokémon

    def test_mega_button_below_power_up_rules_out_the_timer(self):
        # 2026-11-30 capture: 한카리아스 not Mega Evolved, with a user tag "메가진화" under the HP line,
        # "남은 시간: 19:01" and the 메가진화 button below 강화.
        tag_only = boxed(("CP2787", 250, 90, 180, 50), ("168 / 168 HP", 300, 725, 120, 20),
                         ("메가진화", 300, 785, 120, 30), ("드래곤 / 땅", 315, 940, 100, 20),
                         ("남은 시간:", 370, 1030, 90, 22), ("강화", 170, 1375, 50, 30))
        found = parse_frame(tag_only, 720)
        self.assertTrue(found["mega_timer"])
        self.assertNotIn("mega_button", found)  # the tag above 강화 is not the button
        with_button = boxed(*[(line["text"], *line["box"]) for line in tag_only], ("메가진화", 180, 1495, 110, 30))
        self.assertTrue(parse_frame(with_button, 720)["mega_button"])
        base = {"frame": 1, "seconds": 0, "duration": 1, "cp": 2787, "mega_timer": True}
        (group,) = group_frames([base, {**base, "frame": 2, "seconds": 1, "mega_button": True}])
        self.assertEqual((group["mega_timer"]["value"], group["mega_button"]["value"]), (True, True))

    def test_second_charged_move_seen_once_is_kept_when_on_screen_with_the_first(self):
        first = {"frame": 1, "seconds": 0, "duration": 1, "cp": 100, "moves": [
            {"name": "가", "power": 5, "boost": None, "boost_kind": None, "role": "fast"},
            {"name": "나", "power": 45, "boost": None, "boost_kind": None, "role": "charged"}]}
        both = {**first, "frame": 2, "moves": first["moves"] + [
            {"name": "다", "power": 140, "boost": 14, "boost_kind": "mega", "role": "charged"}]}
        frames = [first, {**first, "frame": 3}, {**first, "frame": 4}, both]
        (group,) = group_frames(frames)
        self.assertEqual([m["value"] for m in group["moves"]["charged"]], ["나", "다"])
        self.assertEqual(group["moves"]["charged"][1]["boost_kind"], "mega")


@unittest.skipUnless(mac.swiftc() and FFMPEG, "Apple Vision OCR needs macOS with swiftc and FFmpeg")
class AppleVisionTests(unittest.TestCase):
    def test_tool_builds_and_reports_each_image(self):
        with TemporaryDirectory() as temporary:
            folder = Path(temporary)
            image = folder / "blank.png"
            subprocess.run(
                [FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=64x64",
                 "-frames:v", "1", str(image)],
                check=True, timeout=20,
            )
            tool = ocr.build_tool(folder / "tooling")
            result = ocr.recognize([image, folder / "missing.png"], tool)
        self.assertEqual(result[image]["width"], 64)
        self.assertEqual(result[image]["lines"], [])
        self.assertEqual(result[folder / "missing.png"]["error"], "unreadable image")
