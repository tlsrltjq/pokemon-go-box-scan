import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from starlette.testclient import TestClient

from boxscan.box import boxlist
from boxscan.server.app import create_app
from boxscan.box.box import BoxStore
from boxscan.store import JobStore


def line(text, x, y, w=110, h=30):
    return {"text": text, "confidence": 1.0, "box": [x, y, w, h]}


# The top of a real box list frame (2026-12-01 live capture, 720 px): CP above, name below, three a row,
# with the A-Z scroll index on the right edge and the header above the grid.
GRID = [
    line("09:41", 56, 33), line("911/950", 306, 160), line("Q 검색", 313, 261),
    line("cP2835", 65, 327), line("cP2351", 293, 327), line("cP 1463", 519, 327),
    line("그란돈10", 81, 490), line("그란돈11", 306, 490), line("그란돈12", 532, 490),
    line("cP970", 76, 583), line("cp1524", 293, 583), line("cP447", 530, 583),
    line("그란돈13", 81, 750), line("그랑블루01", 295, 750), line("A", 607, 700, 24, 27),
    line("•깜놀버슬", 537, 750),
    line("cp1133", 65, 1500),  # cut off at the bottom: no name, not a tile
]
SPECIES = {"그란돈", "그랑블루", "깜놀버슬", "근육몬"}


def entry(pid, species, cp, code=None, nickname=None, shiny=False):
    return {"id": pid, "species": species, "cp": cp, "code": code, "nickname": nickname, "shiny": shiny}


class BoxListTests(unittest.TestCase):
    def test_reads_tiles_by_column_and_skips_labels_and_cut_tiles(self):
        tiles = boxlist.tiles(GRID, 720)
        self.assertEqual([(t["name"], t["cp"]) for t in tiles], [
            ("그란돈10", 2835), ("그란돈11", 2351), ("그란돈12", 1463),
            ("그란돈13", 970), ("그랑블루01", 1524), ("깜놀버슬", 447)])
        self.assertEqual(boxlist.tiles(GRID[:5] + [line("그란돈10", 81, 490)], 720), [])  # a detail screen
        seen = boxlist.read_frames([{"frame": 1, "ocr": GRID}, {"frame": 2, "ocr": GRID}])
        self.assertEqual(len(seen), 6)  # scrolling shows a tile again: once each

    def test_matches_by_number_then_species_and_cp_and_lists_the_rest(self):
        entries = [entry("a", "그란돈", 2835, "10"), entry("b", "그란돈", 2300, "11"),
                   entry("c", "깜놀버슬", 447), entry("d", "근육몬", 1133), entry("e", "근육몬", 1133),
                   entry("f", "그랑블루", 1524, "01", shiny=True)]
        tiles = [{"name": "그란돈10", "cp": 2835}, {"name": "그란돈11", "cp": 2351},
                 {"name": "깜놀버슬", "cp": 447}, {"name": "근육몬", "cp": 1133}, {"name": "그란돈", "cp": 999},
                 {"name": "그랑블루01", "cp": 1524}, {"name": "피카츄", "cp": 10}, {"name": "깜놀버술", "cp": 447},
                 {"name": "그란돈10", "cp": 2885}]
        result = boxlist.match(tiles, entries, SPECIES | {"피카츄"})
        by = {(r["name"], r["cp"]): r for r in result}
        self.assertEqual(by[("그란돈10", 2835)]["status"], "match")  # see below
        self.assertEqual((by[("그란돈11", 2351)]["pokemon_id"], by[("그란돈11", 2351)]["note"]), ("b", "박스 CP 2300"))
        self.assertEqual(by[("근육몬", 1133)]["status"], "ambiguous")
        self.assertEqual(by[("그란돈", 999)]["status"], "cp_mismatch")
        self.assertEqual(by[("피카츄", 10)]["status"], "not_in_box")
        self.assertTrue(by[("그랑블루01", 1524)]["flags"]["shiny"])
        # One letter off in a short name is not guessed as another species.
        self.assertEqual((by[("깜놀버슬", 447)]["pokemon_id"], by[("깜놀버술", 447)]["status"]), ("c", "not_in_box"))
        # A misread CP (2885) makes two tiles point at 그란돈 10: the one with the box CP is the tile.
        self.assertEqual((by[("그란돈10", 2885)]["status"], by[("그란돈10", 2885)]["note"]),
                         ("duplicate", "그란돈10 칸을 잘못 읽은 것"))
        # Two readings and neither has the box CP: nothing is guessed.
        two = boxlist.match([{"name": "그란돈11", "cp": 2351}, {"name": "그란돈11", "cp": 2357}], entries, SPECIES)
        self.assertEqual([r["status"] for r in two], ["ambiguous", "ambiguous"])

    def test_shiny_search_frame_misreads(self):
        """2026-12-01 '색이 다른' search (94 found): the sparkles beside CP garble its first letters."""
        frame = [line("09:41", 56, 33), line("Q(94)", 320, 158, 60, 27), line("색이 다른 X", 205, 260),
                 line("P100", 80, 402, 70, 20), line("마그마그", 85, 553),  # cut under the search bar
                 line("P2372", 70, 645, 120, 36), line("또 2300", 296, 645, 120, 36), line("5579", 530, 645, 100, 70),
                 line("가이오가03", 70, 810), line("가이오가06", 296, 810), line("거북왕03", 530, 810),
                 line("5P604", 300, 900, 100, 52), line("$p66>", 530, 902, 100, 70), line("cP446", 80, 905),
                 line("누리공", 85, 1074), line("꾸꾸리", 310, 1074), line("대도각참02", 520, 1074)]
        self.assertEqual([(t["name"], t["cp"]) for t in boxlist.tiles(frame, 720)], [
            ("가이오가03", 2372), ("가이오가06", 2300), ("꾸꾸리", 604), ("대도각참02", 66), ("누리공", 446)])
        self.assertEqual(boxlist.search_count([{"frame": 1, "ocr": frame}]), 94)

    def test_a_tile_read_badly_while_scrolling_is_its_clean_reading(self):
        entries = [entry("a", "리자몽", 799, "05"), entry("b", "테일로", 145), entry("c", "블루", 922)]
        tiles = [{"name": "리자몽05", "cp": 799, "column": 0, "frame": 17},
                 {"name": "리지", "cp": 799, "column": 0, "frame": 14},  # a letter lost
                 {"name": "테일로", "cp": 145, "column": 1, "frame": 52},
                 {"name": "테일로", "cp": 745, "column": 1, "frame": 56},  # one digit off
                 {"name": "블루", "cp": 922, "column": 2, "frame": 32},
                 {"name": "브르", "cp": 8922, "column": 2, "frame": 30},  # the sparkles as a digit
                 {"name": "분이벌레 황야", "cp": 197, "column": 2, "frame": 26},  # really not in the box
                 {"name": "리지", "cp": 799, "column": 1, "frame": 15},  # another column: another tile
                 {"name": "테일로", "cp": 745, "column": 1, "frame": 90}]  # far away: another tile
        result = boxlist.match(tiles, entries, {"리자몽", "테일로", "블루", "분이벌레"})
        self.assertEqual([r["status"] for r in result], [
            "match", "duplicate", "match", "duplicate", "match", "duplicate", "not_in_box", "not_in_box",
            "cp_mismatch"])
        self.assertEqual(result[1]["note"], "리자몽05 칸을 잘못 읽은 것")


class BoxListApiTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = JobStore(Path(temporary.name) / "data")
        self.client = TestClient(create_app(self.store.root), base_url="http://localhost")
        self.addCleanup(self.client.close)
        self.box = BoxStore(self.store.root)
        self.scan_id = "11111111-1111-4111-8111-111111111111"
        self.store.create(self.scan_id, "박스목록.mp4")
        self.store.claim()
        self.store.finish(self.scan_id)
        folder = self.store.root / self.scan_id
        folder.mkdir()
        (folder / "analysis.json").write_text(json.dumps({
            "individuals": [], "frames": [{"frame": 1, "ocr": GRID}], "unassigned_appraisals": []},
            ensure_ascii=False), encoding="utf-8")

    def test_marks_the_tiles_found_in_the_box_once_with_history(self):
        first = self.box.add({"species": "깜놀버슬", "cp": 447})
        other = self.box.add({"species": "그랑블루", "cp": 1524, "nickname": "그랑블루01"})
        listed = self.client.get(f"/api/scans/{self.scan_id}/box-list").json()
        found = [t for t in listed["tiles"] if t["status"] == "match"]
        self.assertEqual({t["pokemon_id"] for t in found}, {first["id"], other["id"]})
        url = f"/api/scans/{self.scan_id}/box-list/apply"
        done = self.client.post(url, json={"flag": "shiny", "pokemon_ids": [first["id"], other["id"]]})
        self.assertEqual((done.status_code, len(done.json()["changed"])), (200, 2))
        again = self.client.post(url, json={"flag": "shiny", "pokemon_ids": [first["id"]]})
        self.assertEqual(again.json()["changed"], [])  # already marked: no new revision
        saved = self.box.get(first["id"])
        self.assertEqual((saved["shiny"], saved["revision"], saved["revisions"][0]["source"]["kind"]),
                         (True, 2, "box_list"))
        self.assertEqual(self.client.post(url, json={"flag": "cp", "pokemon_ids": [first["id"]]}).status_code, 422)
        self.assertEqual(self.client.post(url, json={"flag": "shiny", "pokemon_ids": []}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
