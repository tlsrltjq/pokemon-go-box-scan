"""The route helper that took FastAPI's place (boxscan/server/routing.py): what a handler is given, how its answer
is sent, and how a value that cannot be read is refused. The texts read and refused are those FastAPI 0.162.4
read and refused (compared on 2026-12-24, when it was still installed)."""
import asyncio
import contextlib
import errno
import sqlite3
import unittest
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import PurePosixPath
from uuid import UUID

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.testclient import TestClient

from boxscan.server.routing import FULL, READERS, Routes, http_error, write_error

ID = "22222222-2222-4222-8222-222222222222"


class Kind(Enum):
    RAID = "raid"


@dataclass
class Pair:
    left: int
    right: str


def has_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def app() -> Starlette:
    routes = Routes()

    @routes.get("/items/{item_id}/{number}")
    def item(item_id: UUID, number: int, request: Request, note: str | None = None, deep: bool = False):
        return {"item_id": item_id, "kind": type(item_id).__name__, "number": number, "note": note, "deep": deep,
                "path": request.url.path}

    @routes.get("/needs")
    def needs(count: int, name: str):
        return {"count": count, "name": name}

    @routes.get("/plain")
    def in_a_thread():
        return {"loop": has_loop()}

    @routes.get("/async")
    async def on_the_loop():
        return {"loop": has_loop()}

    @routes.get("/values")
    def values():
        return {"이름": "가", "n": 1.5, "none": None, "path": PurePosixPath("a/b"), "id": UUID(ID),
                "day": date(2026, 12, 24), "set": {3}, "kind": Kind.RAID, "pair": Pair(1, "x"), "tuple": (1, 2)}

    @routes.get("/nothing")
    def nothing():
        return None

    @routes.get("/text")
    def text():
        return PlainTextResponse("as it is", status_code=203)

    @routes.get("/unknown")
    def unknown():
        return {"value": object()}

    @routes.post("/things", status_code=201)
    async def make(request: Request):
        return {"got": (await request.body()).decode()}

    @routes.get("/things")
    def things():
        return []

    @routes.delete("/things/{name}", status_code=204)
    def remove(name: str):
        return {"ignored": name}

    @routes.get("/taken")
    def taken():
        raise HTTPException(409, "이미 있습니다.", headers={"X-Why": "taken"})

    @routes.get("/full/{what}")
    def full(what: str):
        if what == "disk":
            raise OSError(errno.ENOSPC, "No space left on device")
        if what == "database":
            with contextlib.closing(sqlite3.connect(":memory:")) as db:
                db.execute("CREATE TABLE t (text)")
                db.execute("PRAGMA max_page_count = 1")
                db.execute("INSERT INTO t VALUES (?)", ("x" * 100_000,))
        raise FileNotFoundError(errno.ENOENT, "No such file or directory")

    @routes.get("/listed")
    def listed():
        raise HTTPException(409, {"detail": "nested", "items": [1]})

    return Starlette(routes=routes.routes, exception_handlers={
        HTTPException: http_error, OSError: write_error, sqlite3.OperationalError: write_error})


class Handlers(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app(), base_url="http://localhost", raise_server_exceptions=False)

    def test_values_of_the_path_and_after_the_question_mark(self):
        answer = self.client.get(f"/items/{ID.upper()}/7?note=%EA%B0%80&deep=yes&other=1")
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json(), {"item_id": ID, "kind": "UUID", "number": 7, "note": "가", "deep": True,
                                         "path": f"/items/{ID.upper()}/7"})
        defaults = self.client.get(f"/items/{ID}/007").json()
        self.assertEqual((defaults["number"], defaults["note"], defaults["deep"]), (7, None, False))
        # the last of a value given twice, and an empty text is a text
        self.assertEqual(self.client.get(f"/items/{ID}/1?note=a&note=b").json()["note"], "b")
        self.assertEqual(self.client.get(f"/items/{ID}/1?note=").json()["note"], "")

    def test_a_value_that_cannot_be_read_is_refused(self):
        wrong = self.client.get("/items/nope/x?deep=maybe")
        self.assertEqual(wrong.status_code, 422)
        self.assertEqual(wrong.json(), {"detail": [
            {"type": "uuid_parsing", "loc": ["path", "item_id"], "msg": "Input should be a valid UUID", "input": "nope"},
            {"type": "int_parsing", "loc": ["path", "number"],
             "msg": "Input should be a valid integer, unable to parse string as an integer", "input": "x"},
            {"type": "bool_parsing", "loc": ["query", "deep"],
             "msg": "Input should be a valid boolean, unable to interpret input", "input": "maybe"}]})
        missing = self.client.get("/needs?count=3")
        self.assertEqual(missing.status_code, 422)
        self.assertEqual(missing.json(), {"detail": [
            {"type": "missing", "loc": ["query", "name"], "msg": "Field required", "input": None}]})
        self.assertEqual(self.client.get("/needs?count=&name=a").status_code, 422)
        self.assertEqual(self.client.get("/needs?count=3&name=a").json(), {"count": 3, "name": "a"})

    def test_the_same_texts_are_read_as_before(self):
        whole, truth, identifier = (READERS[kind][0] for kind in (int, bool, UUID))
        simple = ID.replace("-", "")
        for read, taken, refused in [
            (whole, {"12": 12, " 12 ": 12, "+3": 3, "-3": -3, "1_000": 1000, "1.0": 1, "1.00": 1, "007": 7, "\t7\t": 7},
             ["", "abc", "1.5", "1.", ".0", "1e3", "0x10", "1__0", "_1", "- 1", "1,000", "１", "०१", "1" * 5000]),
            (truth, {"true": True, "TRUE": True, "1": True, "on": True, "Y": True, "t": True, "yes": True,
                     "false": False, "0": False, "OFF": False, "n": False, "F": False, "no": False},
             ["", "2", "maybe", " true ", "\ttrue", "yes ", "1.0", "-1"]),
            (identifier, {ID: UUID(ID), ID.upper(): UUID(ID), simple: UUID(ID), "{" + ID + "}": UUID(ID),
                          "urn:uuid:" + ID: UUID(ID)},
             ["", "nope", ID[:-1], ID + " ", " " + ID, "{" + simple + "}", "urn:uuid:" + simple, "URN:UUID:" + ID,
              "{" + ID, "2222-2222-2222-4222-8222-222222222222", simple[:8] + "-" + simple[8:], ID[:-1] + "G"]),
        ]:
            for text, value in taken.items():
                self.assertEqual(read(text), value, text)
            for text in refused:
                with self.assertRaises(ValueError, msg=text):
                    read(text)

    def test_a_plain_function_runs_in_a_thread_and_an_async_one_on_the_loop(self):
        self.assertEqual(self.client.get("/plain").json(), {"loop": False})
        self.assertEqual(self.client.get("/async").json(), {"loop": True})

    def test_what_a_handler_returns(self):
        answer = self.client.get("/values")
        self.assertEqual(answer.headers["content-type"], "application/json")
        self.assertEqual(answer.content.decode(), (
            '{"이름":"가","n":1.5,"none":null,"path":"a/b","id":"' + ID + '","day":"2026-12-24","set":[3],'
            '"kind":"raid","pair":{"left":1,"right":"x"},"tuple":[1,2]}'))
        self.assertEqual(self.client.get("/nothing").content, b"null")
        self.assertEqual(self.client.get("/things").content, b"[]")
        text = self.client.get("/text")
        self.assertEqual((text.status_code, text.text), (203, "as it is"))
        made = self.client.post("/things", content="몸".encode())
        self.assertEqual((made.status_code, made.json()), (201, {"got": "몸"}))
        gone = self.client.delete("/things/a")
        self.assertEqual((gone.status_code, gone.content), (204, b""))
        self.assertEqual(gone.headers["content-type"], "application/json")
        self.assertNotIn("content-length", gone.headers)
        self.assertEqual(self.client.get("/unknown").status_code, 500)

    def test_refusals_are_json_with_a_detail(self):
        taken = self.client.get("/taken")
        self.assertEqual((taken.status_code, taken.json()), (409, {"detail": "이미 있습니다."}))
        self.assertEqual(taken.headers["x-why"], "taken")
        self.assertEqual(self.client.get("/listed").json(), {"detail": {"detail": "nested", "items": [1]}})
        self.assertEqual((self.client.get("/nope").status_code, self.client.get("/nope").json()),
                         (404, {"detail": "Not Found"}))
        other = self.client.put("/things")  # the first route of that path says what it allows, as before
        self.assertEqual((other.status_code, other.json()), (405, {"detail": "Method Not Allowed"}))
        self.assertEqual(other.headers["allow"], "POST")
        self.assertEqual(self.client.head("/things").status_code, 405)  # FastAPI did not answer HEAD either
        self.assertEqual(self.client.get("/things/").status_code, 200)  # a slash too many is sent on to the route

    def test_a_full_disk_is_said_and_other_errors_are_the_programs_own(self):
        for what in ("disk", "database"):
            answer = self.client.get(f"/full/{what}")
            self.assertEqual((answer.status_code, answer.json()), (507, {"detail": FULL}), what)
        self.assertEqual(self.client.get("/full/nothing").status_code, 500)

    def test_a_handler_that_does_not_fit_its_path_is_found_when_the_app_is_made(self):
        routes = Routes()
        with self.assertRaises(TypeError):
            @routes.get("/a/{name}")
            def forgot():
                return None
        with self.assertRaises(KeyError):
            @routes.get("/b")
            def a_kind_not_read(ratio: float):
                return None
        self.assertEqual(routes.routes, [])


if __name__ == "__main__":
    unittest.main()
