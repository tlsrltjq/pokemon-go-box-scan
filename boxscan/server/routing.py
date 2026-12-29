"""The small part of a web framework that the route modules use, on Starlette alone: `@routes.get("/path")` on a
plain function. FastAPI did this until 2026-12-24. One of its parts (pydantic-core) cannot be installed inside a
phone app, and the same web layer has to run there (docs/phone-apps.md 8.3), so what the routes used of it is
kept here and answers as FastAPI did.

A handler names what it takes: the Request, the values in its path ("/api/scans/{scan_id}") and the values
after the question mark. The annotation says how a value is read (str, int, bool, UUID; `str | None` reads a
str), a default makes a value optional, and a value that is missing or cannot be read is answered with 422. A
plain function runs in a worker thread and an async one on the event loop. What a handler returns is sent as
JSON unless it is a response already."""
import inspect
import json
import re
import types
import typing
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time
from enum import Enum
from pathlib import PurePath
from uuid import UUID

from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ..files import storage_full

IN_PATH = re.compile(r"{(\w+)}")
NO_BODY = {204, 205, 304}
FULL = "저장 공간이 모자라 저장하지 못했습니다. 저장 공간을 비운 뒤 다시 해 주세요."
# The same texts are read and refused as before (compared with FastAPI 0.162.4 on 2026-12-24): Python's own
# int() and UUID() take more (other scripts' digits, hyphens anywhere), and a number may end in ".0".
WHOLE = re.compile(r"\s*([+-]?[0-9]+(?:_[0-9]+)*)(?:\.0+)?\s*")
HEX = "[0-9a-fA-F]"
HYPHENATED = f"{HEX}{{8}}-{HEX}{{4}}-{HEX}{{4}}-{HEX}{{4}}-{HEX}{{12}}"
IDENTIFIER = re.compile(rf"{HEX}{{32}}|(?:urn:uuid:)?{HYPHENATED}|\{{{HYPHENATED}\}}")
TRUE, FALSE = {"1", "true", "t", "yes", "y", "on"}, {"0", "false", "f", "no", "n", "off"}


def whole(text: str) -> int:
    if not (match := WHOLE.fullmatch(text)):
        raise ValueError(text)
    return int(match[1])


def truth(text: str) -> bool:
    word = text.lower()
    if word not in TRUE | FALSE:
        raise ValueError(text)
    return word in TRUE


def identifier(text: str) -> UUID:
    if not IDENTIFIER.fullmatch(text):
        raise ValueError(text)
    return UUID(text)


# How a value in the path or after the question mark is read, and what is said of one that cannot be read: the
# words FastAPI used (for an id it also said which character was wrong; no screen shows these texts).
READERS = {str: (str, "string", "Input should be a valid string"),
           int: (whole, "int", "Input should be a valid integer, unable to parse string as an integer"),
           bool: (truth, "bool", "Input should be a valid boolean, unable to interpret input"),
           UUID: (identifier, "uuid", "Input should be a valid UUID")}


def plain(value):
    """The values that JSON has no form for, as FastAPI wrote them."""
    if isinstance(value, (PurePath, UUID)):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (set, frozenset)):
        return list(value)
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError(f"{type(value).__name__} cannot be sent as JSON")


class Json(JSONResponse):
    def render(self, content) -> bytes:
        return json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
                          default=plain).encode("utf-8")


async def http_error(_request: Request, error: HTTPException) -> Response:
    """Every refusal is JSON with the reason in "detail" (common.js shows it), also the framework's own 404
    and 405."""
    if error.status_code in NO_BODY:
        return Response(status_code=error.status_code, headers=error.headers)
    return JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=error.headers)


async def write_error(_request: Request, error: Exception) -> Response:
    """A full disk or phone is said, as the user can do something about it. Any other error is the program's own: it
    goes to the log, and the answer is a 500."""
    if not storage_full(error):
        raise error
    return JSONResponse({"detail": FULL}, status_code=507)


def reader(annotation):
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):  # str | None
        annotation = next(one for one in typing.get_args(annotation) if one is not type(None))
    return READERS[annotation]  # a KeyError here is a handler that asks for a kind this file does not read


def endpoint(function, path: str, status_code: int):
    """The function Starlette calls for a request: reads what the handler takes, calls it, makes the answer."""
    in_path = set(IN_PATH.findall(path))
    takes = []  # (name, "request" | "path" | "query", how to read it and what to say when it cannot be, default)
    for name, parameter in inspect.signature(function, eval_str=True).parameters.items():
        if parameter.annotation is Request:
            takes.append((name, "request", None, None))
        else:
            takes.append((name, "path" if name in in_path else "query", reader(parameter.annotation),
                          parameter.default))
    if missing := in_path - {name for name, where, _, _ in takes if where == "path"}:
        raise TypeError(f"{function.__name__} does not take {sorted(missing)} of {path}")
    on_loop = inspect.iscoroutinefunction(function)

    async def answer(request: Request) -> Response:
        values, wrong = {}, []
        for name, where, read, default in takes:
            if where == "request":
                values[name] = request
                continue
            raw = (request.path_params if where == "path" else request.query_params).get(name)
            if raw is None:
                if default is inspect.Parameter.empty:
                    wrong.append({"type": "missing", "loc": [where, name], "msg": "Field required", "input": None})
                else:
                    values[name] = default
                continue
            convert, kind, message = read
            try:
                values[name] = convert(raw)
            except ValueError:
                wrong.append({"type": f"{kind}_parsing", "loc": [where, name], "msg": message, "input": raw})
        if wrong:
            raise HTTPException(422, wrong)
        result = await function(**values) if on_loop else await run_in_threadpool(function, **values)
        if isinstance(result, Response):
            return result
        if status_code in NO_BODY:
            return Response(status_code=status_code, media_type=Json.media_type)  # the header FastAPI sent too
        return Json(result, status_code=status_code)

    return answer


class Routes:
    """The routes of one module, in the order they are written."""

    def __init__(self):
        self.routes: list[Route] = []

    def add(self, method: str, path: str, status_code: int):
        def register(function):
            route = Route(path, endpoint(function, path, status_code), methods=[method], name=function.__name__)
            route.methods = {method}  # Starlette adds HEAD to a GET route; FastAPI answered HEAD with 405
            self.routes.append(route)
            return function
        return register

    def get(self, path: str, status_code: int = 200):
        return self.add("GET", path, status_code)

    def post(self, path: str, status_code: int = 200):
        return self.add("POST", path, status_code)

    def put(self, path: str, status_code: int = 200):
        return self.add("PUT", path, status_code)

    def patch(self, path: str, status_code: int = 200):
        return self.add("PATCH", path, status_code)

    def delete(self, path: str, status_code: int = 200):
        return self.add("DELETE", path, status_code)
