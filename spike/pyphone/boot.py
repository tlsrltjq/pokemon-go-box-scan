"""Starts the probe inside an app: unpacks the copy of the repository that the app carries, and runs probe.py there.

An app calls main(path of repo.zip). The last line printed is the one that Briefcase's test mode waits for.
On a computer:  python spike/pyphone/boot.py repo.zip
"""
import os
import runpy
import sys
import tempfile
import traceback
import zipfile
from pathlib import Path

EXIT = ">>>>>>>>>> EXIT {} <<<<<<<<<<"


def main(archive=None) -> int:
    archive = Path(archive) if archive else Path(__file__).with_name("repo.zip")
    code = 1
    try:
        root = Path(tempfile.mkdtemp(prefix="pyprobe-"))
        with zipfile.ZipFile(archive) as packed:
            packed.extractall(root)
        os.chdir(root)
        sys.path.insert(0, str(root))
        runpy.run_path(str(root / "spike" / "pyphone" / "probe.py"), run_name="__main__")
        code = 0
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else 1
    except BaseException:
        traceback.print_exc()
    print(EXIT.format(code), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
