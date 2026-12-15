"""The five-section menu (2026-12-15): every page has the menu bar and belongs to one section of common.js."""
import re
import unittest
from pathlib import Path

from boxscan.server.app import PAGES

WEB = Path(__file__).resolve().parents[1] / "boxscan" / "server" / "web"


class MenuTests(unittest.TestCase):
    def test_every_page_is_in_a_section(self):
        script = (WEB / "common.js").read_text(encoding="utf-8")
        sections = script[script.index("const NAV_SECTIONS"):script.index("function navIcon")]
        in_menu = set(re.findall(r'\["([a-z]*)", "', sections))
        pages = {page.strip("/") for page in PAGES} - {"raids"}  # /raids only forwards to /raid
        self.assertEqual(in_menu, pages)
        self.assertEqual(len(re.findall(r'\{ id: "', sections)), 5)

    def test_every_page_has_the_menu_bar(self):
        for page in WEB.glob("*.html"):
            text = page.read_text(encoding="utf-8")
            self.assertEqual(text.count('<nav aria-label="주요 화면">'), 1, page.name)
            self.assertIn('src="/assets/common.js"', text, page.name)


if __name__ == "__main__":
    unittest.main()
