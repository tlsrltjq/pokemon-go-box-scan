"""Line length (review checklist 4-2, 2026-12-10): app code at most 120 characters a line, tests at most 140
(their fixtures carry long literal rows). Characters, not bytes: a Korean syllable counts as one. Without a
formatter in the project, this test is the rule; break a long line inside brackets or between adjacent
string literals so the code stays the same."""
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIMITS = {"boxscan": 120, "tests": 140}


class LineLengthTests(unittest.TestCase):
    def test_lines_fit(self):
        for folder, limit in LIMITS.items():
            long = [f"{path.relative_to(ROOT).as_posix()}:{number} ({len(line)})"
                    for path in sorted((ROOT / folder).rglob("*.py"))
                    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                    if len(line) > limit]
            with self.subTest(folder=folder):
                self.assertEqual(long, [], f"lines over {limit} characters")


if __name__ == "__main__":
    unittest.main()
