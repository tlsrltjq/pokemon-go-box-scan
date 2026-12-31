import json
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from boxscan.gamedata import sprites
from boxscan.gamedata.reference import BaseStats

from test_raid import mega_reference

PNG = sprites.PNG + b"fake image"


def nothing_listed():
    """The source's pages do not say what it has."""
    return None


class SpriteTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_names_follow_the_source(self):
        self.assertEqual(sprites.file_name(6, "megax", True), "6-megax.s.png")
        self.assertEqual((sprites.suffix("Galarian"), sprites.suffix("Hisuian"), sprites.suffix("Therian")), ("galar", "hisui", "therian"))
        self.assertEqual((sprites.suffix("Normal"), sprites.suffix("Incarnate")), (None, None))  # the plain sprite
        self.assertEqual(sprites.suffix("Alola", "MEGA_Y"), "megay")  # a mega form wins over the regular form
        for bad in ("../box.sqlite3", "1.png.exe", "1-a_b.png", "pm1.icon.png"):
            self.assertIsNone(sprites.NAME.fullmatch(bad))
        data = mega_reference()  # species 2 is "Wave" in the game master names
        self.assertEqual(sprites.url(data, "2-mega.s.png"), sprites.SHINY_URL + "wave-mega.png")
        self.assertEqual(sprites.url(data, "2.png"), sprites.BASE_URL + "wave.png")
        self.assertIsNone(sprites.url(data, "999.png"))

    def test_the_source_calls_some_forms_differently(self):
        data = mega_reference()
        data.stats[421] = [BaseStats(421, "Cherrim", "Overcast", 1, 1, 1)]
        self.assertEqual(sprites.url(data, "421-sunny.png"), sprites.BASE_URL + "cherrim-sunshine.png")
        self.assertEqual(sprites.url(data, "421-sunny.s.png"), sprites.SHINY_URL + "cherrim-sunshine.png")
        for name in sprites.SOURCE_FORMS:  # each is a name that the app looks for
            self.assertTrue(sprites.NAME.fullmatch(f"{name}.png"), name)

    def test_wanted_is_all_that_the_game_data_knows_and_what_only_a_list_names(self):
        data = mega_reference()  # species 1 to 3, a mega of 2
        data.stats[3].append(BaseStats(3, "Leaf", "Galarian", 1, 1, 1))
        data.type_forms, data.move_forms = {"1|Sunny": "Normal"}, {"3|White": "Normal"}
        data.types = {**data.types, "1|Fall_2019": ["FIRE"], "9|Normal": ["FIRE"]}  # 9 has no stats: no name either
        plain = ["1.png", "1-sunny.png", "1-fall2019.png", "2.png", "2-mega.png", "3.png", "3-galar.png", "3-white.png"]
        self.assertEqual(sprites.wanted(data), plain + [name.replace(".png", ".s.png") for name in plain])
        listed = [{"pokemon_id": 1, "temp": "MEGA"}, {"dex": 3}, {"dex": 9}, {"species": "x"}]
        self.assertEqual(sprites.wanted(data, listed)[16:], ["1-mega.png"])
        self.assertEqual(sprites.wanted(None, listed), [])

    def test_download_saves_remembers_missing_and_serves_fallbacks(self):
        asked = []

        data = mega_reference()

        def fetch(url):
            asked.append(url)
            if "-galar" in url:
                return None  # the source has no such file
            if "/flame" in url:
                raise OSError("offline")
            return PNG
        names = ["2.png", "2.s.png", "2-galar.png", "1.png", "999.png", "../evil.png"]
        result = sprites.download(self.root, names, data, fetch=fetch, listing=nothing_listed, workers=2)
        self.assertEqual((result["saved"], result["not_found"], result["failed"]), (2, 1, 1))
        self.assertEqual(len(asked), 4)  # only names in the pattern with a species are asked for
        self.assertIn(sprites.SHINY_URL + "wave.png", asked)
        # A 404 is not asked again soon. 999 is still open: the game data may know its English name one day.
        self.assertEqual(sprites.missing(self.root, names[:5]), ["1.png", "999.png"])
        self.assertEqual(sprites.find(self.root, 2, "galar", True).name, "2.s.png")  # no form: shiny plain
        self.assertEqual(sprites.find(self.root, 2, "galar").name, "2.png")
        self.assertIsNone(sprites.find(self.root, 1))
        status = sprites.status(self.root, names[:4])
        self.assertEqual((status["stored"], status["missing"], status["again"], status["wanted"]), (2, 1, 0, 4))
        asked.clear()
        listing = mock.Mock()
        sprites.download(self.root, names[:3], data, fetch=fetch, listing=listing)
        self.assertEqual((asked, listing.call_count), ([], 0))  # nothing left to fetch

    def test_what_the_source_does_not_list_is_not_asked_for(self):
        there, data = {sprites.BASE_URL + "wave.png", sprites.SHINY_URL + "wave.png"}, mega_reference()
        fetch = mock.Mock(return_value=PNG)
        names = ["2.png", "2.s.png", "2-mega.png", "2-fall2019.png"]
        result = sprites.download(self.root, names, data, fetch=fetch, listing=lambda: there)
        self.assertEqual((result["saved"], result["not_found"], fetch.call_count), (2, 2, 2))
        self.assertEqual(sprites.missing(self.root, names), [])

    def test_what_the_source_did_not_have_is_looked_for_again_after_a_month(self):
        data, names = mega_reference(), ["2.png", "2-mega.png"]
        there = {sprites.BASE_URL + "wave.png"}
        sprites.root(self.root).mkdir()
        old = sprites.root(self.root) / "2-mega.png.none"  # until 2026-12-31 it was never looked for again
        old.write_text("", encoding="utf-8")
        self.assertEqual(sprites.missing(self.root, names), names)
        sprites.download(self.root, names, data, fetch=lambda url: PNG, listing=lambda: there)
        self.assertFalse(old.exists())
        self.assertEqual((sprites.status(self.root, names)["missing"], sprites.status(self.root, names)["again"]), (0, 0))
        kept = sprites.root(self.root) / sprites.ABSENT
        for days, again in ((29, 0), (31, 1)):
            looked = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
            kept.write_text(json.dumps({"2-mega.png": looked}), encoding="utf-8")
            status = sprites.status(self.root, names)
            self.assertEqual((status["missing"], status["again"]), (0, again), days)
        there.add(sprites.BASE_URL + "wave-mega.png")  # the source has it now
        result = sprites.download(self.root, names, data, fetch=lambda url: PNG, listing=lambda: there)
        self.assertEqual((result["saved"], json.loads(kept.read_text(encoding="utf-8"))), (1, {}))
        kept.write_text("[1", encoding="utf-8")  # a spoilt file only means looking again
        self.assertEqual(sprites.missing(self.root, [*names, "3.png"]), ["3.png"])

    def test_without_a_connection_nothing_is_asked_and_nothing_is_taken_for_absent(self):
        fetch = mock.Mock()
        names = ["1.png", "2.png", "3.png"]
        result = sprites.download(self.root, names, mega_reference(), fetch=fetch,
                                  listing=mock.Mock(side_effect=OSError("offline")))
        self.assertEqual((result["failed"], result["errors"], fetch.call_count), (3, ["offline"], 0))
        self.assertEqual(sprites.missing(self.root, names), names)

    def test_a_source_that_stops_answering_is_left_alone(self):
        data = mega_reference()
        data.stats = {dex: [BaseStats(dex, f"Kind{dex}", "Normal", 1, 1, 1)] for dex in range(1, 101)}
        names, asked = [f"{dex}.png" for dex in data.stats], []

        def fetch(url):
            asked.append(url)
            if len(asked) > 10:
                raise OSError("timed out")
            return PNG
        result = sprites.download(self.root, names, data, fetch=fetch, listing=nothing_listed, workers=1)
        self.assertEqual((result["saved"], result["failed"], result["not_found"]), (10, 90, 0))
        self.assertEqual(len(asked), 10 + sprites.GIVE_UP)
        self.assertEqual(sprites.missing(self.root, names), names[10:])  # the next press goes on there

    def test_the_source_says_on_its_pages_what_it_has(self):
        links = "".join(f'<li><a class="row" href="./kind{n}-mega.png"><i></i></a></li>' for n in range(sprites.MIN_LISTED))
        page = f'<a href="../">..</a><a href="./?sort=name">name</a><a href="//example.com/x.png">x</a>{links}'.encode()

        def answers(*pages):
            return mock.patch.object(sprites, "_get", side_effect=pages)
        with answers(page, page) as asked:
            there = sprites._listing()
        self.assertEqual([call.args[0] for call in asked.call_args_list], [sprites.BASE_URL, sprites.SHINY_URL])
        self.assertEqual(len(there), 2 * sprites.MIN_LISTED)
        self.assertIn(sprites.SHINY_URL + "kind7-mega.png", there)
        # Another kind of page, none at all, or a refusal: then every image is asked for by itself.
        refused = urllib.error.HTTPError(sprites.BASE_URL, 403, "Forbidden", None, None)
        self.addCleanup(refused.close)
        for pages in ((page, b"<html>moved</html>"), (None,), (refused,)):
            with self.subTest(pages), answers(*pages):
                self.assertIsNone(sprites._listing())
        with answers(urllib.error.URLError("offline")), self.assertRaises(OSError):
            sprites._listing()

    def test_fetch_rejects_files_that_are_not_images(self):
        class Response:
            def __init__(self, data):
                self.data = data

            def read(self, limit):
                return self.data[:limit]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False
        with mock.patch("urllib.request.urlopen", return_value=Response(b"<html>")):
            with self.assertRaises(ValueError):
                sprites._fetch(sprites.BASE_URL + "wave.png")
        with mock.patch("urllib.request.urlopen", return_value=Response(PNG)):
            self.assertEqual(sprites._fetch(sprites.BASE_URL + "wave.png"), PNG)


class SpriteApiTests(unittest.TestCase):
    def test_images_are_served_only_after_the_user_downloads_them(self):
        from starlette.testclient import TestClient
        from boxscan.gamedata import reference as reference_module
        from boxscan.server.app import create_app
        from boxscan.box.box import BoxStore
        with TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            folder = data_dir / "reference" / "t"
            folder.mkdir(parents=True)
            (folder / "reference.json").write_text(json.dumps(reference_module.to_json(mega_reference())), encoding="utf-8")
            (data_dir / "reference" / "current").write_text("t", encoding="utf-8")
            BoxStore(data_dir).approve("scan", 1, {"species": "물몬", "dex": 2, "shiny": True}, {"scan_id": "scan", "individual": 1})
            client = TestClient(create_app(data_dir), base_url="http://localhost")
            missing = client.get("/api/sprite", params={"dex": 2})
            self.assertEqual((missing.status_code, missing.headers["cache-control"]), (404, "no-store"))
            status = client.get("/api/sprites").json()
            # Every species of the game data and the mega of 물몬, plain and shiny, whatever the box holds
            self.assertEqual((status["stored"], status["missing"]), (0, 8))
            with mock.patch.object(sprites, "_fetch", return_value=PNG) as fetch, \
                    mock.patch.object(sprites, "_listing", nothing_listed):
                result = client.post("/api/sprites/download").json()
                self.assertEqual(fetch.call_count, 8)
            self.assertEqual((result["saved"], result["missing"], result["again"]), (8, 0, 0))
            image = client.get("/api/sprite", params={"dex": 2, "shiny": "1"})
            self.assertEqual((image.status_code, image.headers["content-type"]), (200, "image/png"))
            self.assertEqual(image.content, PNG)
            # Images stay in the browser's cache for a day; the box and other answers are never kept.
            self.assertEqual(image.headers["cache-control"], "max-age=86400")
            self.assertEqual(client.get("/api/sprites").headers["cache-control"], "no-store")
            self.assertEqual(client.get("/api/sprite", params={"dex": 2, "temp": "MEGA"}).status_code, 200)
            self.assertEqual(client.get("/api/sprite", params={"dex": 3}).status_code, 200)  # not in the box
            self.assertEqual(client.post("/api/sprites/download", headers={"Origin": "http://evil.test"}).status_code, 403)
            entry = client.get("/api/pokemon").json()["pokemon"][0]
            self.assertEqual(entry["types"], ["WATER"])
            client.close()


if __name__ == "__main__":
    unittest.main()
