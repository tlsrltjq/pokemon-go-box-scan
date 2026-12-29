"""What the Android app is built from, held against what the project uses (android/app/)."""
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
# The app answers its own pages without a socket, so the web server that opens one stays out of it.
LEFT_OUT = {"uvicorn"}


class PackagesTests(unittest.TestCase):
    def test_the_app_gets_the_packages_that_the_lock_names(self):
        """The same versions, and the same files by their hashes, as on a computer: what the program needs without
        the web server. After a change of uv.lock the command in requirements.txt writes the list anew."""
        locked = {package["name"]: package
                  for package in tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))["package"]}
        needed, waiting = {}, ["pokemon-go-box-scan"]
        while waiting:
            for one in locked[waiting.pop()].get("dependencies", []):
                if one["name"] not in LEFT_OUT | needed.keys():
                    package = locked[one["name"]]
                    files = [package["sdist"], *package["wheels"]]
                    needed[one["name"]] = (package["version"], {file["hash"] for file in files})
                    waiting.append(one["name"])
        self.assertTrue(needed)

        listed = {}
        text = (ROOT / "android/app/requirements.txt").read_text(encoding="utf-8")
        for line in re.sub(r"^#.*\n", "", text, flags=re.M).replace("\\\n", " ").splitlines():
            name, version = re.match(r"([a-z0-9-]+)==([^\s;]+)", line).groups()
            listed[name] = (version, set(re.findall(r"--hash=(\S+)", line)))
        self.assertEqual(listed, needed)


if __name__ == "__main__":
    unittest.main()
