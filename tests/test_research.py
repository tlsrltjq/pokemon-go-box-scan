import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from boxscan.gamedata import research

from test_raid import reference


def research_list() -> list:
    """A synthetic research.json in ScrapedDuck's shape (2026-12-15), with the fake species Flame, Wave, Leaf."""
    return [
        {"text": "<span>Catch 3 Pokémon</span>", "type": None,
         "rewards": [{"name": "Wave", "canBeShiny": True, "combatPower": {"min": 347, "max": 378}},
                     {"name": "Alolan Flame", "canBeShiny": False, "combatPower": {"min": 300, "max": 330}}]},
        {"text": "Catch a Dragon-type Pokémon", "type": "catch",
         "rewards": [{"name": "Leaf", "canBeShiny": False, "combatPower": {"min": -1, "max": 0}}]},
        {"text": "Make 3 Excellent Throws in a row", "type": "throw",
         "rewards": [{"name": "Leaf 6", "canBeShiny": False}, {"name": "Leaf 7", "canBeShiny": False},
                     {"name": "Unknownmon", "canBeShiny": False}, {"name": "Leaf 7"}]},
        {"text": "Do something new", "type": "explore", "rewards": [{"name": "Wave"}]},
        {"text": "Earn 3 Candies walking with your buddy", "type": "buddy", "rewards": []},  # no Pokémon: left out
        "junk", {"rewards": [{"name": "Wave"}]},
    ]


class ResearchTests(unittest.TestCase):
    def test_task_texts_in_korean(self):
        cases = {
            "Catch 3 Pokémon": "포켓몬 3마리 잡기",
            "Catch a Dragon-type Pokémon": "드래곤 타입 포켓몬 1마리 잡기",
            "Catch 7 different species of Pokémon": "서로 다른 포켓몬 7종 잡기",
            "Catch 5 Pokémon while in a party": "파티 플레이 중 포켓몬 5마리 잡기",
            "Make 10 Curveball Throws": "커브볼 스로 10번",
            "Make 5 Great Curveball Throws in a row": "그레이트 커브볼 스로 5번 연속",
            "Make 2 Excellent Throws": "엑설런트 스로 2번",
            "Win a three-star raid or higher": "3성 이상 레이드 1번 이기기",
            "Win 5 raids": "레이드 5번 이기기",
            "Explore 2 km": "2km 걷기",
            "Hatch an Egg": "알 1개 부화시키기",
            "Spin 3 PokéStops or Gyms": "포켓스톱이나 체육관 3곳 돌리기",
            "Power up Pokémon 3 times": "포켓몬 3번 강화하기",
            "Earn 2 Candies walking with your buddy": "파트너와 걸어서 사탕 2개 얻기",
            "Send 3 Gifts and add a sticker to each": "스티커를 붙여 선물 3개 보내기",
            "Trade a Pokémon": "포켓몬 1번 교환하기",
            "Defeat a Team GO Rocket Grunt": "로켓단 조무래기 1번 이기기",
        }
        for text, korean in cases.items():
            with self.subTest(text=text):
                self.assertEqual(research.korean_task(text), korean)
        self.assertIsNone(research.korean_task("Catch 3 Shiny-type Pokémon"))  # not a type: stays English
        self.assertIsNone(research.korean_task("Do something new"))

    def test_parse_keeps_tasks_with_pokemon_and_reads_cp(self):
        tasks = research.parse(json.dumps(research_list()).encode())
        self.assertEqual([t["text"] for t in tasks],
                         ["Catch 3 Pokémon", "Catch a Dragon-type Pokémon", "Make 3 Excellent Throws in a row",
                          "Do something new"])
        self.assertEqual(tasks[0]["type"], "event")  # no type: the event's own tasks
        self.assertEqual(tasks[0]["rewards"][0], {"name": "Wave", "shiny": True, "cp_min": 347, "cp_max": 378})
        self.assertEqual((tasks[1]["rewards"][0]["cp_min"], tasks[1]["rewards"][0]["cp_max"]), (None, None))
        for bad in (b"not json", b'{"tasks": []}'):
            with self.subTest(bad=bad), self.assertRaises(research.ResearchError):
                research.parse(bad)

    def test_view_groups_by_kind_in_korean_and_keeps_numbered_patterns(self):
        listing = {"manifest": {"version": "v", "source": "ScrapedDuck", "source_home": "h",
                                "fetched_at": "2026-12-15T00:00:00+00:00"},
                   "tasks": research.parse(json.dumps(research_list()).encode())}
        shown = research.view(listing, reference())
        self.assertEqual(shown["count"], 4)
        self.assertEqual([(g["type"], g["name"]) for g in shown["groups"]],
                         [("event", "이벤트"), ("catch", "잡기"), ("throw", "던지기"), ("explore", "탐험")])
        first = shown["groups"][0]["tasks"][0]
        self.assertEqual((first["text"], first["english"]), ("포켓몬 3마리 잡기", "Catch 3 Pokémon"))
        self.assertEqual([(r["name"], r["form"], r["best_cp"], r["shiny"]) for r in first["rewards"]],
                         [("물몬", None, 378, True), ("불꽃몬 (알로라)", "Alola", 330, False)])
        self.assertEqual([r["types"] for r in first["rewards"]], [["WATER"], ["FIRE"]])  # the tile colour
        throws = shown["groups"][2]["tasks"][0]["rewards"]
        # numbered patterns stay apart (얼루기: each pattern is collected), a repeated name shows once
        self.assertEqual([(r["name"], r["mapped"]) for r in throws],
                         [("풀몬 6", True), ("풀몬 7", True), ("Unknownmon", False)])
        self.assertEqual(shown["groups"][3]["tasks"][0]["text"], "Do something new")  # unknown: English
        self.assertEqual(research.view(None, None), {"version": None, "groups": [], "count": 0})

    def test_research_page_is_its_own_screen(self):
        from starlette.testclient import TestClient
        from boxscan.server.app import create_app
        with TemporaryDirectory() as folder, TestClient(create_app(Path(folder)), base_url="http://localhost") as client:
            page = client.get("/research")
            self.assertEqual(page.status_code, 200)
            self.assertIn('id="quest-tabs"', page.text)
            self.assertNotIn("<details", page.text)  # 2026-12-15 사용자 요청: nothing folded on this page
            self.assertNotIn('id="research"', client.get("/events").text)  # moved off the 이벤트 page
            self.assertEqual(client.get("/api/research").json()["groups"], [])

    def test_update_keeps_the_previous_list_when_a_download_fails(self):
        with TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            self.assertIsNone(research.current(data_dir))
            asked = []
            manifest = research.update(data_dir, fetch=lambda url: asked.append(url) or json.dumps(research_list()).encode(),
                                       now=datetime(2026, 12, 15, tzinfo=timezone.utc))
            self.assertEqual(asked, [research.URL])
            self.assertEqual((manifest["count"], manifest["rewards"]), (4, 8))

            def offline(url):
                raise OSError("offline")
            for broken in (offline, lambda url: b"[]", lambda url: b"{}"):
                with self.subTest(broken=broken), self.assertRaises((OSError, ValueError)):
                    research.update(data_dir, fetch=broken, now=datetime(2026, 12, 16, tzinfo=timezone.utc))
            again = research.update(data_dir, fetch=lambda url: json.dumps(research_list()).encode(),
                                    now=datetime(2026, 12, 16, tzinfo=timezone.utc))
            self.assertEqual(again["version"], manifest["version"])  # it says the same: no new version
            self.assertEqual(research.current(data_dir)["manifest"]["version"], manifest["version"])
            for hour in range(1, 9):  # old downloads are pruned
                tasks = json.dumps(research_list()).replace("Do something new", f"Do {hour} new things").encode()
                research.update(data_dir, fetch=lambda url: tasks, now=datetime(2026, 12, 16, hour, tzinfo=timezone.utc))
            self.assertEqual(len([p for p in research.root(data_dir).iterdir() if p.is_dir()]), research.KEEP_VERSIONS)


if __name__ == "__main__":
    unittest.main()
