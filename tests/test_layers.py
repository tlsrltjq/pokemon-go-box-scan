"""The packages depend one way (checklist 1-1, 3-1; 2026-12-09): game data at the bottom, reading the screen
on it, the box on what was read, battles on game data only, and the web server and command line on top.
store (the scan jobs) and platforms (OCR and capture per operating system) are used from below."""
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
GROUPS = set(ALLOWED) | {"platforms"}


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
                    self.assertLessEqual(imported_groups(path) - {group}, allowed)


if __name__ == "__main__":
    unittest.main()
