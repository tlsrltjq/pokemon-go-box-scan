"""What the app says about its own surroundings before the probe starts: lines of kind "host", as the launcher's
"python start" line. read_log.py prints them as "app: ...". Nothing here may stop the probe."""
import json
import platform
import sys
from pathlib import Path


def say(what: str, **values) -> None:
    line = json.dumps({"kind": "host", "what": what, **values}, ensure_ascii=True, separators=(",", ":"))
    print("PYPROBE " + line, flush=True)


def main() -> None:
    try:
        reader = getattr(platform, "ios_ver", None)
        say("system", ios_ver=repr(reader())[:200] if reader else "no platform.ios_ver",
            multiarch=str(getattr(sys.implementation, "_multiarch", "")),
            executable="/".join(Path(sys.executable).parts[-2:]))
    except Exception as error:
        say("system", error=f"{type(error).__name__}: {error}"[:150])
    try:  # the way out of Python into the system's own libraries
        import ctypes
        say("ctypes", ok=True, void_pointer_bytes=ctypes.sizeof(ctypes.c_void_p))
    except Exception as error:
        say("ctypes", ok=False, error=f"{type(error).__name__}: {error}"[:150])
