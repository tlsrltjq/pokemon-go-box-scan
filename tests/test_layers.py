"""The packages depend one way (checklist 1-1, 3-1; 2026-12-09): game data at the bottom, reading the screen
on it, the box on what was read, battles on game data only, and the web server and command line on top.
store (the scan jobs) and platforms (OCR and capture per operating system) are used from below. files (replacing a
file that is being read, 2026-12-28) is under all of them: every package may use it, and it uses none."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "boxscan"
ALLOWED = {
    "gamedata": set(),
    "scan": {"gamedata", "platforms", "(top)"},
    "box": {"gamedata", "scan", "(top)"},
    "battle": {"gamedata"},
    "server": {"gamedata", "scan", "box", "battle", "(top)"},
}
UNDER_ALL = {"files"}
GROUPS = set(ALLOWED) | {"platforms"} | UNDER_ALL


def imported_groups(path: Path) -> set[str]:
    parts = path.relative_to(ROOT).parts
    package = ["boxscan"] + list(parts[:-1])
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level:
            base = package[:len(package) - (node.level - 1)]
            target = base + (node.module.split(".") if node.module else [])
            for alias in node.names:
                name = (target + [alias.name])[1]
                found.add(name if name in GROUPS else "(top)")
    return found


class LayerTests(unittest.TestCase):
    def test_packages_depend_one_way(self):
        for group, allowed in ALLOWED.items():
            for path in sorted((ROOT / group).rglob("*.py")):
                with self.subTest(path=str(path.relative_to(ROOT))):
                    self.assertLessEqual(imported_groups(path) - {group} - UNDER_ALL, allowed)

    def test_what_is_under_all_uses_no_package(self):
        for name in UNDER_ALL:
            self.assertEqual(imported_groups(ROOT / f"{name}.py"), set())


if __name__ == "__main__":
    unittest.main()
