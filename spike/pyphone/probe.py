"""Tries this repository's Python where it is run: inside a phone app, or on a computer for comparison.

Every result is one printed line that begins with PYPROBE and holds one JSON object, short enough for a phone's
log: what the Python is and which modules it has, how long the first import of the program takes, the result of
every test file, and how long a made-up raid recommendation takes. Only made-up data is used.

Run from the top folder of the repository:  python spike/pyphone/probe.py
PYPROBE_BLOCK=fastapi,httpx  pretends that these packages are not installed, as on a phone.
PYPROBE_SKIP=tests,bench,abilities  leaves parts out.
"""
import faulthandler
import importlib
import importlib.abc
import json
import os
import platform
import random
import re
import sys
import sysconfig
import tempfile
import threading
import time
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path.cwd()
MODULES = ["sqlite3", "zipfile", "difflib", "hashlib", "ssl", "urllib.request", "asyncio", "threading",
           "subprocess", "multiprocessing", "concurrent.futures.process", "openpyxl", "anyio", "starlette",
           "httpx", "pydantic_core", "pydantic", "fastapi", "uvicorn"]
TYPES = ["NORMAL", "FIGHTING", "FLYING", "POISON", "GROUND", "ROCK", "BUG", "GHOST", "STEEL",
         "FIRE", "WATER", "GRASS", "ELECTRIC", "PSYCHIC", "ICE", "DRAGON", "DARK", "FAIRY"]


def say(kind: str, **values) -> None:
    """One line of the result. ASCII only and short (a phone's log cuts long lines), so texts are cut to fit."""
    for most in (None, 60, 30, 12):
        cut = {k: v[:most] if most and isinstance(v, str) else v for k, v in values.items()}
        line = json.dumps({"kind": kind, **cut}, ensure_ascii=True, separators=(",", ":"))
        if len(line) <= 900:
            break
    print("PYPROBE " + line, flush=True)


def short(error: BaseException, length: int = 150) -> str:
    return f"{type(error).__name__}: {error}".replace("\n", " ")[:length]


class Blocked(importlib.abc.MetaPathFinder):
    """Packages that are treated as not installed."""

    def __init__(self, names):
        self.names = set(names)

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in self.names:
            raise ModuleNotFoundError(f"No module named {name!r} (left out for the probe)", name=name)
        return None


def info() -> None:
    import sqlite3
    built = str(sysconfig.get_config_var("CONFIG_ARGS") or "")
    details = {"python": platform.python_version(), "implementation": sys.implementation.name,
               "platform": sys.platform, "machine": platform.machine(), "cpus": os.cpu_count(),
               "sqlite": sqlite3.sqlite_version, "executable": bool(sys.executable),
               "writes_bytecode": not sys.dont_write_bytecode,
               # how this Python was built: explains a difference in speed between two of the same version
               "built": {"known": bool(built), "pgo": "--enable-optimizations" in built, "lto": "--with-lto" in built,
                         "debug": hasattr(sys, "gettotalrefcount"),
                         "gil": getattr(sys, "_is_gil_enabled", lambda: True)()},
               "left_out": sorted(os.environ.get("PYPROBE_BLOCK", "").replace(",", " ").split())}
    for name in ("ios_ver", "android_ver"):
        reader = getattr(platform, name, None)
        if reader and sys.platform in ("ios", "android"):
            try:
                details["system"] = " ".join(str(part) for part in reader())[:120]
            except Exception as error:  # the probe goes on without the system's name
                details["system"] = short(error, 80)
    say("info", **details)


def modules() -> None:
    for name in MODULES:
        try:
            module = importlib.import_module(name)
            say("has", module=name, ok=True, version=str(getattr(module, "__version__", ""))[:24])
        except BaseException as error:  # a missing part may fail in any way; all of them mean "not here"
            say("has", module=name, ok=False, error=short(error))


def memory(when: str) -> None:
    """The most memory this process has held so far, and what it holds now where the system tells."""
    values = {}
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        values["peak_mb"] = round(peak / (1024 * 1024 if sys.platform in ("darwin", "ios") else 1024), 1)
    except Exception as error:  # no such module on Windows
        values["peak_error"] = short(error, 60)
    try:
        pages = int(Path("/proc/self/statm").read_text().split()[1])
        values["now_mb"] = round(pages * os.sysconf("SC_PAGE_SIZE") / 1024 / 1024, 1)
    except Exception:  # only Linux and Android have this file
        pass
    say("memory", when=when, **values)


def first_import() -> None:
    """Imports every module of the program once: with no saved bytecode this is what a first start costs.
    The time to compile the sources is measured apart: an app that carries compiled files does not pay it."""
    names, sources = [], []
    for path in sorted((ROOT / "boxscan").rglob("*.py")):
        parts = path.with_suffix("").relative_to(ROOT).parts
        if "__pycache__" in parts:
            continue
        sources.append(path)
        if parts[-1] != "__main__":
            names.append(".".join(parts[:-1] if parts[-1] == "__init__" else parts))
    started, size = time.perf_counter(), 0
    for path in sources:
        text = path.read_text(encoding="utf-8")
        size += len(text.encode("utf-8"))
        compile(text, str(path), "exec")
    say("compile", files=len(sources), kilobytes=round(size / 1024), seconds=round(time.perf_counter() - started, 3))
    started, failed = time.perf_counter(), 0
    for name in names:
        try:
            importlib.import_module(name)
        except BaseException as error:
            failed += 1
            say("import", module=name, ok=False, error=short(error))
    say("imports", modules=len(names), failed=failed, seconds=round(time.perf_counter() - started, 3))


def where(text: str) -> str:
    """The deepest place inside the repository that a traceback names."""
    found = ""
    for path, line in re.findall(r'File "([^"]+)", line (\d+)', text):
        path = path.replace("\\", "/")
        for folder in ("/boxscan/", "/tests/", "/harness/"):
            if folder in path:
                found = f"{folder[1:]}{path.rsplit(folder, 1)[1]}:{line}"
    return found


STAND_INS = {"fastapi": ["fastapi", "fastapi.responses", "fastapi.testclient"],
             "starlette": ["starlette", "starlette.concurrency", "starlette.staticfiles", "starlette.middleware",
                           "starlette.middleware.trustedhost", "starlette.middleware.gzip"],
             "uvicorn": ["uvicorn"]}
USED = None  # every call of a stand-in is noted here, so that a test that passed with one in use is told apart


def stand_ins() -> list[str]:
    """Empty stand-ins for the web packages this Python does not have, so that the program's web layer can at
    least be imported. Nothing in them works: asking for a test client skips the test. What then runs are the
    tests of the program itself that share a file with tests of its web pages."""
    import types
    from unittest import mock

    class HTTPException(Exception):
        def __init__(self, status_code=500, detail=None, **_):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

    def client(*_args, **_kwargs):
        raise unittest.SkipTest("needs the web packages, which this Python does not have")

    def empty(name: str):
        module = types.ModuleType(name)
        module.__path__ = []
        module.__getattr__ = lambda attr: getattr(USED, f"{name}.{attr}".replace(".", "_")) \
            if not attr.startswith("__") else (_ for _ in ()).throw(AttributeError(attr))
        return module

    global USED
    USED = mock.MagicMock(name="stand-in")
    stood_in = []
    for top, names in STAND_INS.items():
        try:
            importlib.import_module(top)
        except BaseException:
            for name in names:
                sys.modules[name] = empty(name)
            stood_in.append(top)
    if "fastapi" in stood_in:
        sys.modules["fastapi"].HTTPException = HTTPException
        sys.modules["fastapi.testclient"].TestClient = client
    return stood_in


class Watched(unittest.TestResult):
    """Notes the tests that passed while a stand-in was called."""

    def __init__(self):
        super().__init__()
        self.leaned = []

    def startTest(self, test):
        if USED is not None:
            USED.reset_mock()
        super().startTest(test)

    def addSuccess(self, test):
        if USED is not None and USED.mock_calls:
            self.leaned.append(test.id())
        super().addSuccess(test)


def run_file(name: str, turn: int) -> dict:
    """One test file. Its counts, or {"blocked": why} when the file cannot even be imported."""
    say("start", module=name, turn=turn)
    loader = unittest.TestLoader()
    started = time.perf_counter()
    try:
        suite = loader.loadTestsFromName(name)
        problem = loader.errors[-1].strip().splitlines()[-1][:150] if loader.errors else None
    except BaseException as error:
        suite, problem = None, short(error)
    if problem:
        say("module", module=name, turn=turn, blocked=problem)
        return {"blocked": problem}
    result = Watched()
    result.buffer = True
    try:
        suite.run(result)
    except BaseException as error:  # the run itself broke; what was counted so far is still reported
        say("broken", module=name, turn=turn, error=short(error))
    bad = len(result.failures) + len(result.errors) + len(result.unexpectedSuccesses)
    counts = {"ran": result.testsRun, "failed": bad, "skipped": len(result.skipped)}
    say("module", module=name, turn=turn, seconds=round(time.perf_counter() - started, 2), **counts)
    for what, items in (("failure", result.failures), ("error", result.errors)):
        for test, text in items:
            last = text.strip().splitlines()[-1] if text.strip() else ""
            say("failed", test=str(test.id() if hasattr(test, "id") else test)[-110:], what=what, turn=turn,
                last=last[:150], where=where(text))
    for test in result.leaned[:8]:  # passed, but a stand-in was called meanwhile: says nothing about a phone
        say("leaned", test=test[-110:], turn=turn)
    counts["leaned"] = len(result.leaned)
    reasons = Counter(reason.replace("\n", " ")[:70] for _test, reason in result.skipped)
    for reason, count in reasons.most_common(6):
        say("skipped", module=name, turn=turn, count=count, reason=reason)
    return counts


def total(results: dict, turn: int, began: float) -> None:
    sums = Counter()
    for counts in results.values():
        sums.update({key: value for key, value in counts.items() if key != "blocked"})
    say("tests", turn=turn, files=len(results), blocked=sorted(n for n, c in results.items() if "blocked" in c),
        ran=sums["ran"], failed=sums["failed"], skipped=sums["skipped"], leaned=sums["leaned"],
        passed=sums["ran"] - sums["failed"] - sums["skipped"], seconds=round(time.perf_counter() - began, 1))


def run_tests() -> None:
    """Turn 1: every test file as it is. Turn 2, only where web packages are missing: the files that could not be
    imported or had a failure, once more with empty stand-ins for those packages; its totals count every file."""
    sys.path.insert(0, str(ROOT / "tests"))
    faulthandler.dump_traceback_later(1500, repeat=True)  # a test that hangs shows where
    began = time.perf_counter()
    results = {path.stem: run_file(path.stem, 1) for path in sorted((ROOT / "tests").glob("test_*.py"))}
    total(results, 1, began)
    again = [name for name, counts in results.items() if "blocked" in counts or counts["failed"]]
    stood_in = stand_ins() if again else []
    if stood_in:
        began = time.perf_counter()
        say("stand-ins", packages=stood_in, files=len(again))
        for name in list(sys.modules):  # what was half imported without the packages is imported afresh
            if name.startswith("boxscan.server") or name in again:
                del sys.modules[name]
        results.update({name: run_file(name, 2) for name in again})
        total(results, 2, began)
    faulthandler.cancel_dump_traceback_later()


def made_up(species: int, box: int):
    """A reference and a box in the shape the raid engine reads, from a fixed seed. No game data."""
    from boxscan.gamedata.reference import BaseStats, Reference
    rng = random.Random(20261223)
    chart = {a: {d: rng.choice((0.625, 1.0, 1.0, 1.0, 1.6)) for d in TYPES} for a in TYPES}
    moves, names, fast_of, charged_of = {}, {}, {}, {}
    for kind in TYPES:
        fast_of[kind], charged_of[kind] = [], []
        for n in range(2):
            move = f"{kind}_{n}_FAST"
            length = rng.choice((500, 1000, 1500))
            moves[move] = {"type": kind, "power": float(length // 100 + rng.randrange(4)),
                           "energy": length // 100 + rng.randrange(3), "duration_ms": length,
                           "damage_start_ms": length - 250}
            fast_of[kind].append(move)
        for n, cost in enumerate((-33, -50, -100)):
            move = f"{kind}_{n}_CHARGED"
            length = rng.choice((2000, 2500, 3000, 3500))
            moves[move] = {"type": kind, "power": float(-cost + 20 + rng.randrange(40)), "energy": cost,
                           "duration_ms": length, "damage_start_ms": length - 600}
            charged_of[kind].append(move)
    for number, move in enumerate(moves):
        names[move] = f"기술{number}"
    stats, learnsets, types, korean = {}, {}, {}, {}
    for number in range(1, species + 2):  # the last one is the boss
        own = rng.sample(TYPES, rng.choice((1, 2)))
        stats[number] = [BaseStats(number, f"Made{number}", "Normal", rng.randrange(120, 300),
                                   rng.randrange(100, 250), rng.randrange(120, 300))]
        types[f"{number}|Normal"] = own
        other = rng.choice(TYPES)
        learnsets[f"{number}|Normal"] = {
            "fast": [rng.choice(fast_of[own[0]]), rng.choice(fast_of[other])],
            "charged": [rng.choice(charged_of[own[0]]), rng.choice(charged_of[own[-1]]), rng.choice(charged_of[other])]}
        korean[f"가상몬{number}"] = number
    cpm = {1 + i / 2: round(0.1 + 0.0137 * i, 6) for i in range(0, 99)}
    battle = {"sameTypeAttackBonusMultiplier": 1.2, "maximumEnergy": 100, "energyDeltaPerHealthLost": 0.5,
              "swapDurationMs": 1000, "enemyAttackInterval": 1.5, "bossEnergyRegenerationPerHealthLost": 0.5}
    reference = Reference("made-up", "", stats, cpm, korean, move_names=names,
                          move_power={k: v["power"] for k, v in moves.items()}, learnsets=learnsets, types=types,
                          move_stats=moves, type_chart=chart, weather={"CLEAR": ["FIRE", "GRASS"], "RAINY": ["WATER"]},
                          battle=battle)
    entries = []
    for number in range(box):
        kind = rng.randrange(1, species + 1)
        learnset = learnsets[f"{kind}|Normal"]
        charged = rng.sample(sorted(set(learnset["charged"])), 1)
        entries.append({
            "id": f"id{number}", "code": f"PK{number:04d}", "revision": 1, "species": f"가상몬{kind}",
            "iv": {"attack": rng.randrange(16), "defense": rng.randrange(16), "stamina": rng.randrange(16)},
            "level": {"value": rng.randrange(40, 101) / 2},
            "moves": {"fast": {"move_id": rng.choice(learnset["fast"])}, "charged": [{"move_id": c} for c in charged]}})
    return reference, entries, f"가상몬{species + 1}"


def bench() -> None:
    started, total, table = time.perf_counter(), 0.0, {}
    for i in range(3_000_000):  # plain arithmetic and a dictionary: how fast this Python itself is
        total += (i % 7) * 1.5 / (1 + (i & 15))
        if not i % 1000:
            table[i] = total
    say("bench", name="loop", seconds=round(time.perf_counter() - started, 3))
    try:
        from boxscan.battle import raid
        reference, entries, boss = made_up(species=150, box=300)
        runs = []
        for _ in range(3):
            raid.clear_memo()
            started = time.perf_counter()
            report = raid.recommend(reference, entries, boss, "5")
            runs.append(round(time.perf_counter() - started, 3))
        party = [member.get("code") for member in report.get("party") or []]
        say("bench", name="raid", seconds=runs, box=len(entries), party=party[:6], won=bool(report.get("result")))
    except BaseException as error:
        say("bench", name="raid", error=short(error))


def abilities() -> None:
    """What the program asks of the system besides Python itself. Last, because a phone may answer badly."""
    try:
        with tempfile.TemporaryDirectory() as folder:
            import sqlite3
            with sqlite3.connect(Path(folder) / "t.sqlite3") as db:
                db.execute("CREATE TABLE t (a INTEGER PRIMARY KEY, b TEXT)")
                db.executemany("INSERT INTO t (b) VALUES (?)", [("가",), ("나",)])
                rows = db.execute("SELECT count(*), max(b) FROM t").fetchone()
            db.close()
        say("can", what="database file", ok=rows == (2, "나"))
    except BaseException as error:
        say("can", what="database file", ok=False, error=short(error))
    try:
        seen = []
        worker = threading.Thread(target=lambda: seen.append(threading.get_ident()))
        worker.start()
        worker.join(30)
        say("can", what="thread", ok=bool(seen) and seen[0] != threading.get_ident())
    except BaseException as error:
        say("can", what="thread", ok=False, error=short(error))
    try:
        import subprocess
        done = subprocess.run([sys.executable, "-c", "print(6 * 7)"], capture_output=True, text=True, timeout=60)
        say("can", what="child process", ok=done.stdout.strip() == "42", error=done.stderr.strip()[-120:])
    except BaseException as error:
        say("can", what="child process", ok=False, error=short(error))
    pool = None
    try:
        from concurrent.futures import ProcessPoolExecutor
        pool = ProcessPoolExecutor(1)
        say("can", what="process pool", ok=pool.submit(pow, 2, 5).result(timeout=60) == 32)
    except BaseException as error:
        say("can", what="process pool", ok=False, error=short(error))
    finally:
        if pool:
            pool.shutdown(wait=False, cancel_futures=True)


def in_process_web() -> None:
    """A web layer with no socket: two requests answered inside this process, the way an app's screens would ask.
    Starlette is plain Python (FastAPI needs pydantic's compiled core, which has no builds for phones)."""
    try:
        import asyncio
        say("can", what="asyncio loop", ok=asyncio.run(asyncio.sleep(0, "ran")) == "ran")
    except BaseException as error:
        say("can", what="asyncio loop", ok=False, error=short(error))
        return
    try:
        from starlette.applications import Starlette
        from starlette.responses import JSONResponse
        from starlette.routing import Route

        async def twice(request):
            body = await request.json()
            return JSONResponse({"twice": body["number"] * 2, "id": str(request.path_params["id"])})

        def plain(request):  # not async: Starlette runs it in a worker thread, like most routes of this program
            return JSONResponse({"thread": threading.get_ident(), "q": request.query_params["q"]})

        app = Starlette(routes=[Route("/api/thing/{id:uuid}", twice, methods=["POST"]), Route("/api/plain", plain)])

        def ask(method: str, path: str, query: bytes = b"", body: bytes = b""):
            sent, parts = [body], []

            async def receive():
                return {"type": "http.request", "body": sent.pop() if sent else b"", "more_body": False}

            async def send(message):
                parts.append(message)

            scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                     "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": query,
                     "root_path": "", "headers": [(b"content-type", b"application/json")],
                     "client": ("app", 0), "server": ("app", 80)}
            asyncio.run(app(scope, receive, send))
            status = next(m["status"] for m in parts if m["type"] == "http.response.start")
            return status, json.loads(b"".join(m.get("body", b"") for m in parts if m["type"] == "http.response.body"))

        started = time.perf_counter()
        number = "12345678-1234-5678-1234-567812345678"
        first = ask("POST", f"/api/thing/{number}", body=json.dumps({"number": 21}).encode())
        second = ask("GET", "/api/plain", query=b"q=7")
        ok = first == (200, {"twice": 42, "id": number}) and second[0] == 200 and second[1]["q"] == "7" \
            and second[1]["thread"] != threading.get_ident()
        say("can", what="web layer in process", ok=ok, seconds=round(time.perf_counter() - started, 3))
    except BaseException as error:
        say("can", what="web layer in process", ok=False, error=short(error))


def main() -> None:
    began = time.perf_counter()
    left_out = os.environ.get("PYPROBE_BLOCK", "").replace(",", " ").split()
    if left_out:
        sys.meta_path.insert(0, Blocked(left_out))
    skip = set(os.environ.get("PYPROBE_SKIP", "").replace(",", " ").split())
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    info()
    first_import()
    modules()
    memory("after the imports")
    if "bench" not in skip:
        bench()
        memory("after the raid recommendations")
    if "tests" not in skip:
        run_tests()
    if "abilities" not in skip:
        abilities()
        in_process_web()
    memory("at the end")
    say("done", seconds=round(time.perf_counter() - began, 1))


if __name__ == "__main__":
    main()
