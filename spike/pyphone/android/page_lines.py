"""Prints what the app said while its own page asked Python (emulator-run.sh, the start called "page").

    python page_lines.py LOG [NAME]     exit 1 unless the page reached Python and got its answer back.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from read_log import read  # noqa: E402  (spike/pyphone/read_log.py)


def main() -> int:
    log = Path(sys.argv[1])
    print(f"== {sys.argv[2] if len(sys.argv) > 2 else log}")
    if not log.is_file():
        print("   no log")
        return 1
    reached = False
    for item in read(log.read_text(encoding="utf-8", errors="replace")):
        if item.get("kind") != "host":
            continue
        what = item.get("what")
        print(f"   {what}:", {key: value for key, value in item.items() if key not in ("kind", "what")})
        if what == "webview bridge":
            reached = item.get("ok") is True
    print("   the page reached Python and got its answer back:", "yes" if reached else "NO")
    return 0 if reached else 1


if __name__ == "__main__":
    sys.exit(main())
