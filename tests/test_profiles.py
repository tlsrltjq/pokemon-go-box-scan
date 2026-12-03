"""Profiles: one user's game accounts, each with its own box (docs/profiles.md). Synthetic data only."""
import json
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from boxscan import autosave, backup, profiles
from boxscan.api import create_app
from boxscan.box import BoxStore
from boxscan.store import JobStore

from test_accuracy import IV, candidate

VALUES = {"species": "하나몬", "cp": 500, "max_hp": 80,
          "iv": {"attack": 15, "defense": 14, "stamina": 13}}


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_there_is_no_built_in_profile(self):
        """2026-12-03: 기본 (the data folder itself) is gone; the user adds profiles one by one."""
        self.assertEqual(profiles.listing(self.root), [])
        self.assertIsNone(profiles.first(self.root))
        self.assertEqual(profiles.folder(self.root, "default"), self.root)  # still the command line's box
        (self.root / "profiles.json").write_text(json.dumps({"profiles": [
            {"id": "default", "name": "본계", "color": profiles.COLORS[0]}]}), encoding="utf-8")
        self.assertEqual(profiles.listing(self.root), [])  # an old 기본 entry is not listed
        made = profiles.create(self.root, "부계")
        self.assertEqual(profiles.first(self.root), made["id"])
        self.assertEqual([p["id"] for p in json.loads((self.root / "profiles.json").read_text(encoding="utf-8"))["profiles"]],
                         [made["id"]])

    def test_an_older_box_in_the_data_folder_becomes_a_profile(self):
        BoxStore(self.root).list()  # an empty box stays where it is, unseen
        self.assertIsNone(profiles.adopt_root(self.root))
        store = JobStore(self.root)
        store.create("old", "예전.mp4")
        store.create("other", "부계.mp4", profile="p-abcdef")
        box = BoxStore(self.root)
        box.add(VALUES)
        (self.root / "settings.json").write_text('{"auto_save": true}', encoding="utf-8")
        (self.root / "profiles.json").write_text(json.dumps({"profiles": [
            {"id": "default", "name": "본계", "color": profiles.COLORS[2]}]}), encoding="utf-8")
        adopted = profiles.adopt_root(self.root)
        self.assertEqual((adopted["name"], adopted["color"]), ("본계", profiles.COLORS[2]))  # its old name and color
        folder = self.root / "profiles" / adopted["id"]
        self.assertEqual(len(BoxStore(folder).list()), 1)
        self.assertTrue(autosave.enabled(folder))
        self.assertFalse((self.root / "box.sqlite3").exists())
        self.assertEqual(store.get("old")["profile"], adopted["id"])  # its scans go along
        self.assertEqual(store.get("other")["profile"], "p-abcdef")
        self.assertEqual(profiles.listing(self.root), [adopted])
        self.assertIsNone(profiles.adopt_root(self.root))  # once

    def test_create_rename_and_remove(self):
        made = profiles.create(self.root, " 부계 ")
        self.assertRegex(made["id"], r"^p-[0-9a-f]{6}$")
        self.assertEqual(made["name"], "부계")
        self.assertTrue((self.root / "profiles" / made["id"]).is_dir())
        for bad in ("", " ", "가" * 21, "줄\n바꿈", None, "부계"):
            with self.subTest(bad=bad), self.assertRaises(profiles.ProfileError):
                profiles.create(self.root, bad)
        self.assertEqual(profiles.update(self.root, made["id"], name="셋째")["name"], "셋째")
        with self.assertRaises(profiles.ProfileError):
            profiles.update(self.root, "default", name="본계")
        with self.assertRaises(profiles.ProfileError):
            profiles.update(self.root, made["id"], color="#000000")
        (self.root / "profiles" / made["id"] / "marker").write_text("x")
        kept = Path(profiles.remove(self.root, made["id"]))
        self.assertTrue((kept / "marker").is_file())  # moved aside, not deleted
        self.assertIsNone(profiles.get(self.root, made["id"]))
        with self.assertRaises(profiles.ProfileError):
            profiles.remove(self.root, "default")

    def test_scans_belong_to_a_profile(self):
        store = JobStore(self.root)
        store.create("a", "기본.mp4")
        store.create("b", "부계.mp4", profile="p-abcdef")
        store.create("c", "기본도.mp4", profile="default")
        self.assertEqual([job["id"] for job in store.all("default")], ["a", "c"])
        self.assertEqual([job["id"] for job in store.all("p-abcdef")], ["b"])
        self.assertEqual(len(store.all()), 3)
        self.assertEqual(profiles.of_job(store.get("a")), "default")


class ProfileApiTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "data"
        self.store = JobStore(self.root)
        self.client = TestClient(create_app(self.root), base_url="http://localhost")
        self.addCleanup(self.client.close)
        self.other = self.client.post("/api/profiles", json={"name": "부계"}).json()
        self.prefix = f"/p/{self.other['id']}"

    def add(self, prefix=""):
        response = self.client.post(f"{prefix}/api/pokemon", json={"values": VALUES})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_each_profile_has_its_own_box_and_numbers(self):
        mine = self.add()
        theirs, second = self.add(self.prefix), self.add(self.prefix)
        # Numbered per profile: two of the species in the other profile, one in this one.
        self.assertEqual((mine["code"], theirs["code"], second["code"]), (None, None, "02"))
        self.assertEqual([e["id"] for e in self.client.get("/api/pokemon").json()["pokemon"]], [mine["id"]])
        self.assertEqual([(e["id"], e["code"]) for e in self.client.get(f"{self.prefix}/api/pokemon").json()["pokemon"]],
                         [(theirs["id"], "01"), (second["id"], "02")])
        self.assertEqual(self.client.get(f"{self.prefix}/api/pokemon/{mine['id']}").status_code, 404)
        self.assertTrue((self.root / "profiles" / self.other["id"] / "box.sqlite3").is_file())

    def test_pages_and_unknown_profiles(self):
        page = self.client.get(f"{self.prefix}/box")
        self.assertEqual(page.status_code, 200)
        self.assertIn("text/html", page.headers["content-type"])
        bare = self.client.get(self.prefix, follow_redirects=False)
        self.assertEqual((bare.status_code, bare.headers["location"]), (307, f"{self.prefix}/"))
        self.assertEqual(self.client.get("/p/p-000000/api/pokemon").status_code, 404)
        self.assertEqual(self.client.get("/p/부계/api/pokemon").status_code, 404)  # the id, not the name
        self.assertEqual(self.client.get("/p/default/api/pokemon").status_code, 404)  # no 기본 profile
        listed = self.client.get(f"{self.prefix}/api/profiles").json()
        self.assertEqual(listed["current"], self.other["id"])
        self.assertEqual([p["name"] for p in listed["profiles"]], ["부계"])
        # a page without a profile opens the first one the user added
        for page in ("/", "/box", "/raid?species=x", "/events"):
            moved = self.client.get(page, follow_redirects=False)
            self.assertEqual((moved.status_code, moved.headers["location"]), (307, self.prefix + page), page)
        self.assertEqual(self.client.get("/api/pokemon").status_code, 200)  # requests keep the data folder's box

    def test_pages_ask_for_a_profile_until_there_is_one(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        with TestClient(create_app(Path(temporary.name)), base_url="http://localhost") as fresh:
            page = fresh.get("/box", follow_redirects=False)
            self.assertEqual(page.status_code, 200)  # common.js shows the first-profile form
            self.assertEqual(fresh.get("/api/profiles").json()["profiles"], [])

    def test_profile_changes_are_checked(self):
        self.assertEqual(self.client.post("/api/profiles", json={"name": ""}).status_code, 422)
        self.assertEqual(self.client.post("/api/profiles", json={"name": "부계"}).status_code, 422)
        self.assertEqual(self.client.post("/api/profiles", json={"name": "셋째"},
                                          headers={"Origin": "http://evil.test"}).status_code, 403)
        renamed = self.client.patch(f"/api/profiles/{self.other['id']}", json={"name": "둘째"})
        self.assertEqual(renamed.json()["name"], "둘째")
        self.assertEqual(self.client.delete("/api/profiles/default").status_code, 422)
        self.add(self.prefix)
        removed = self.client.delete(f"/api/profiles/{self.other['id']}")
        self.assertEqual(removed.status_code, 200)
        self.assertTrue((Path(removed.json()["kept_at"]) / "box.sqlite3").is_file())
        self.assertEqual(self.client.get(f"{self.prefix}/api/pokemon").status_code, 404)

    def test_upload_and_scan_list_follow_the_profile(self):
        uploaded = self.client.post(f"{self.prefix}/api/scans", params={"filename": "부계.mp4"}, content=b"video",
                                    headers={"Content-Type": "application/octet-stream"}).json()
        self.assertEqual(self.store.get(uploaded["id"])["profile"], self.other["id"])
        self.assertEqual([s["id"] for s in self.client.get(f"{self.prefix}/api/scans").json()["scans"]],
                         [uploaded["id"]])
        self.assertEqual(self.client.get("/api/scans").json()["scans"], [])

    def scan(self, profile_id):
        scan_id = "33333333-3333-4333-8333-333333333333"
        self.store.create(scan_id, "합성.mp4", profile=profile_id)
        self.store.claim()
        self.store.finish(scan_id)
        self.store.set_analysis(scan_id, "done")
        individual = candidate([1], "하나몬", 500, 80)
        individual.update(start_seconds=0, end_seconds=2)
        individual["appraisals"] = [{"iv": IV, "stable_seconds": 1, "start_seconds": 0}]
        (self.root / scan_id).mkdir()
        (self.root / scan_id / "analysis.json").write_text(json.dumps({
            "individuals": [individual], "frames": [], "unassigned_appraisals": [],
            "recognizer": {"ocr": "fake"}, "created_at": "2026-01-01T00:00:00+00:00"}, ensure_ascii=False),
            encoding="utf-8")
        return scan_id

    def test_a_scan_saves_into_its_own_profile_whatever_page_it_is_opened_from(self):
        scan_id = self.scan(self.other["id"])
        shown = self.client.get(f"/api/scans/{scan_id}").json()  # opened without the prefix
        self.assertEqual(shown["profile"]["name"], "부계")
        saved = self.client.post(f"/api/scans/{scan_id}/individuals/0/approve", json={"values": VALUES})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.client.get("/api/pokemon").json()["pokemon"], [])
        self.assertEqual(len(self.client.get(f"{self.prefix}/api/pokemon").json()["pokemon"]), 1)

    def test_auto_save_is_a_profile_setting(self):
        self.assertEqual(self.client.put(f"{self.prefix}/api/settings", json={"auto_save": True}).json(),
                         {"auto_save": True})
        self.assertEqual(self.client.get("/api/settings").json(), {"auto_save": False})
        self.assertTrue(autosave.enabled(self.root / "profiles" / self.other["id"]))
        self.assertFalse(autosave.enabled(self.root))

    def test_backups_are_per_profile(self):
        self.add(self.prefix)
        made = self.client.post(f"{self.prefix}/api/backups", json={}).json()
        self.assertEqual(made["box"]["pokemon"], 1)
        self.assertEqual([b["name"] for b in self.client.get(f"{self.prefix}/api/backups").json()["backups"]],
                         [made["name"]])
        self.assertEqual(self.client.get("/api/backups").json()["backups"], [])
        path = self.root / "profiles" / self.other["id"] / "backups" / made["name"]
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(json.loads(archive.read("manifest.json"))["profile"],
                             {"id": self.other["id"], "name": "부계"})
        # Restoring it without a profile replaces only the data folder's own box.
        restored = self.client.post("/api/backups/preview", content=path.read_bytes(),
                                    headers={"Content-Type": "application/octet-stream"}).json()
        self.assertEqual(restored["summary"]["profile"]["name"], "부계")
        done = self.client.post("/api/backups/restore", json={"token": restored["token"]})
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(len(self.client.get("/api/pokemon").json()["pokemon"]), 1)
        self.assertEqual(len(self.client.get(f"{self.prefix}/api/pokemon").json()["pokemon"]), 1)

    def test_daily_backup_covers_every_profile(self):
        self.add()
        self.add(self.prefix)
        for profile in profiles.listing(self.root):
            backup.ensure_recent(self.root, box_dir=profiles.folder(self.root, profile["id"]), profile=profile)
        self.assertEqual(list((self.root / "backups").glob("boxscan-auto-*.zip")), [])  # not a profile
        self.assertEqual(len(list((self.root / "profiles" / self.other["id"] / "backups").glob("boxscan-auto-*.zip"))), 1)

    def test_worker_auto_save_goes_to_the_scans_profile(self):
        scan_id = self.scan(self.other["id"])
        autosave.set_enabled(self.root, True)  # the data folder's box on, 부계 off: nothing is saved
        autosave.after_analysis(self.store, scan_id)
        self.assertEqual(BoxStore(self.root / "profiles" / self.other["id"]).list(), [])
        self.assertEqual(BoxStore(self.root).list(), [])


if __name__ == "__main__":
    unittest.main()
