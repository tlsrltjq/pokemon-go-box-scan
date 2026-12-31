"""What a press led to is seen on a phone too, and a part a page leaves out does not turn up as the word "null".

2026-12-28, iPhone simulators: a removal the server refused was written behind the open panel, and other reasons several
screens away from the button that was pressed.
"""
import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "boxscan" / "server" / "web"


def read(name: str) -> str:
    return (WEB / name).read_text(encoding="utf-8")


def function(name: str, head: str) -> str:
    """A function at the start of a line, up to the brace that closes it there."""
    text = read(name)
    start = text.index(f"\n{head}")
    return text[start:text.index("\n}", start)]


def closing(text: str, start: int) -> int:
    """Where the parenthesis that opens at start closes; one within a quoted text does not count."""
    depth, quoted = 0, False
    for at in range(start, len(text)):
        if text[at] == '"' and text[at - 1] != "\\":
            quoted = not quoted
        elif not quoted and text[at] in "()":
            depth += 1 if text[at] == "(" else -1
            if not depth:
                return at
    raise ValueError(f"no end: {text[start:start + 60]}")


def outside_elements(text: str) -> str:
    """The text without what is handed to element(), which leaves null out by itself."""
    while found := re.search(r"\belement\(", text):
        text = text[:found.start()] + text[closing(text, found.end() - 1) + 1:]
    return text


class EmptyPartTests(unittest.TestCase):
    def test_null_is_never_handed_to_the_page(self):
        # replaceChildren(null) and append(null) write "null" on the screen.
        calls = 0
        for path in sorted(WEB.glob("*.js")):
            text = path.read_text(encoding="utf-8")
            for found in re.finditer(r"\.(?:replaceChildren|append|prepend|after|before|replaceWith)\(", text):
                given = outside_elements(text[found.end():closing(text, found.end() - 1)])
                calls += 1
                if re.search(r": null\s*(?:[,\]]|$)", given):  # one of the parts, not a value within a function
                    self.assertTrue(".filter(" in given, f"{path.name}:{text.count(chr(10), 0, found.start()) + 1}")
        self.assertGreater(calls, 50)


class SheetTests(unittest.TestCase):
    def test_only_a_press_beside_a_sheet_closes_it(self):
        # In the iPhone app: below a short content it is the sheet itself that is pressed, and it closed.
        sheets = 0
        for path in sorted(WEB.glob("*.js")):
            text = path.read_text(encoding="utf-8")
            for name in sorted(set(re.findall(r"(\w+)\.showModal\(\)", text))):
                self.assertIn(f"if (pressedBeside({name}, event))", text, path.name)
                sheets += 1
        self.assertEqual(sheets, 4)


class ListTests(unittest.TestCase):
    """The lists from outside come by themselves, on a computer and in the phone apps (since 2026-12-29)."""

    def test_every_page_that_shows_a_list_changes_with_it(self):
        pages = 0
        for script in sorted(WEB.glob("*.js")):
            text = script.read_text(encoding="utf-8")
            shows = re.search(r'fetch\("api/(raids/current|events|research|rankings)"\)', text)
            if not shows or script.name == "calendar.js":  # its pages are the raid pages and the event page
                continue
            self.assertIn("watchLists({", text, script.name)
            for page in sorted(WEB.glob("*.html")):
                loaded = re.findall(r'src="/assets/([\w.]+)"', page.read_text(encoding="utf-8"))
                if script.name in loaded:
                    self.assertLess(loaded.index("lists.js"), loaded.index(script.name), page.name)
                    pages += 1
        self.assertEqual(pages, 5)

    def test_the_apps_have_the_button_too(self):
        self.assertNotRegex(read("style.css"), r"\.in-app[^{]*#refresh")
        for page in sorted(WEB.glob("*.html")):
            self.assertNotRegex(page.read_text(encoding="utf-8"), "인터넷에 접속하지 않", page.name)

    def test_a_boss_has_the_name_that_the_server_knows_it_by(self):
        # Its place in the list is another one in the next list, which may come while the page is open.
        from boxscan.server.routes.bosses import IDENTITY
        given = re.search(r"const identity = \(\{ ([^}]+) \}\) => \(\{ ([^}]+) \}\);", read("raids.js"))
        self.assertEqual([tuple(part.split(", ")) for part in given.groups()], [IDENTITY, IDENTITY])


class GrowthListTests(unittest.TestCase):
    """육성 목록 뽑기: what the server calls something by has words on the page."""

    def named(self, name: str) -> set[str]:
        text = read("growth-list.js")
        start = text.index(f"const {name} = {{")
        return set(re.findall(r"(?:^|[{,])\s*(\w+): ", text[start:text.index("};", start)].split("= ", 1)[1], re.M))

    def test_every_word_of_the_server_has_a_text(self):
        from boxscan import growth_list
        source = Path(growth_list.__file__).read_text(encoding="utf-8")
        self.assertEqual(self.named("STAGES"), set(re.findall(r'self\.tell\("(\w+)"', source)))
        self.assertEqual(self.named("GOAL_HINTS"), set(growth_list.GOALS))
        parts = source[source.index("def prints("):source.index("def _name(")]
        self.assertEqual(self.named("CHANGES"), set(re.findall(r'"(\w+)":', parts)) - {"items", "candies"})

    def test_nothing_can_be_typed_but_numbers(self):
        # The user's rule: one button, and no field for a question or any other text.
        page = read("growth.html")
        maker = page[page.index('<section id="maker"'):page.index("</section>")]
        self.assertNotRegex(maker, r"<input|<textarea|contenteditable")
        self.assertEqual(re.findall(r'inputmode: "(\w+)"', read("growth-list.js")), ["numeric"])

    def test_the_two_scripts_of_the_page_share_no_name(self):
        names = lambda script: set(re.findall(r"^(?:const|let|(?:async )?function) (\w+)", read(script), re.M))
        self.assertEqual(names("growth-list.js") & (names("growth.js") | names("common.js")), set())


class RefusalTests(unittest.TestCase):
    def has(self, source: str, pattern: str):
        self.assertTrue(re.search(pattern, source), f"not there: {pattern}")

    def test_the_reason_stands_next_to_the_button(self):
        # The page's own status line is behind an open panel, or at the top of a list that is many screens long.
        for name, head in (("box.js", "function editForm("), ("box.js", "function entryPanel("), ("box.js", "function showCandies("),
                           ("growth.js", "function goalCard("), ("scan.js", "async function cleanupAction(")):
            with self.subTest(function=head):
                source = function(name, head)
                self.has(source, r"\btell\((?!status|growthStatus|candyStatus|storageSummary)\w+[^;]*error\.message")
                self.assertEqual(re.findall(r'\w*(?:essage|tatus|ummary)\.textContent = (?:"[^"]*|error\.message)', source), [])
        source = read("growth.js")
        for button in ("#growth-save", "#growth-clear"):
            handler = source[source.index(f'"{button}"'):]
            self.has(handler[:handler.index("\n});")], r"tell\(editStatus, error\.message\)")
        self.assertLess(read("growth.html").index('id="growth-clear"'), read("growth.html").index('id="growth-edit-status"'))

    def test_an_answer_without_a_reason_is_not_shown_as_a_complaint_about_json(self):
        # 2026-12-29, on a full phone: "Unexpected token 'I', "Internal S"... is not valid JSON".
        self.has(function("common.js", "async function jsonResponse("),
                 r"response\.ok \? await response\.json\(\) : await response\.json\(\)\.catch\(\(\) => \(\{\}\)\)")
        for path in sorted(WEB.glob("*.js")):  # and every page asks through it
            self.assertEqual(path.read_text(encoding="utf-8").count(".json()"), 2 if path.name == "common.js" else 0, path.name)

    def test_the_page_shows_the_answer_of_a_calculation(self):
        for name in ("raid.js", "max.js"):
            with self.subTest(page=name):
                source = read(name)
                handler = source[source.index('form.addEventListener("submit"'):]
                handler = handler[:handler.index("\n});")]
                self.has(handler, r"tell\(status, error\.message\)")
                # Pressed by the user: go to the result.
                self.has(handler, r"const pressed = Boolean\(event\.submitter\)")
                self.has(handler, r'if \(pressed\) showFrom\(document\.querySelector\("#result-title"\)\)')
                # The search and links ask for the party, as if pressed. A boss's "직접 계산" is for changing the filled-in
                # form, which stays in view: without a button there is no submitter.
                self.has(source, r"form\.requestSubmit\(button\);")
                self.has(source, r'return prefill\(asked, form\.querySelector\("button"\)\);')
                self.has(source, r"optionsReady\.then\(\(\) => prefill\(params\)\)")

    def test_the_keyboard_is_closed_before_the_page_moves(self):
        source = function("common.js", "function bringIntoSight(")
        self.assertLess(source.index(".blur()"), source.index(".scrollIntoView("))
        self.has(function("common.js", "function tell("), r"bringIntoSight\(node\)")

    def test_a_card_opens_at_the_field_to_correct(self):
        self.has(function("scan.js", "function openCard("), r"\(first \?\? node\)\.scrollIntoView\(")  # the card can be taller

    def test_a_tap_leaves_no_focus_ring(self):
        # The pressed line is drawn anew and gets the focus back. Safari rings what a script focuses, unless told not to.
        given = re.findall(r"\.focus\(([^)]*)\)", read("raids.js"))
        self.assertEqual(len(given), 2)
        for options in given:
            self.assertIn("focusVisible: ring", options)

    def test_a_chosen_button_keeps_its_ground_after_the_tap(self):
        # A phone keeps :hover on what was tapped last, and a rule for a hovered button outweighs the one for a chosen button:
        # on 2026-12-31 the chosen 3성 stood there in white letters on a pale ground.
        grounds = {}
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", read("style.css"), flags=re.S)):
            if ground := re.search(r"background: ([^;]+);", body):
                grounds.update({one.strip(): ground[1] for one in selectors.split(",")})
        for chosen in ('.filter-chip[aria-pressed="true"]', "select.filter-chip.on", '.tier-tab[aria-pressed="true"]',
                       '.tier-tab[aria-selected="true"]', '.rank-filters button[aria-pressed="true"]',
                       '.rank-types .type-chip[aria-pressed="true"]'):
            self.assertEqual(grounds.get(f"{chosen}:hover:not(:disabled)"), grounds[chosen], chosen)

    def test_wide_fields_of_the_calculator_are_on_both_pages(self):
        rule = re.search(r"#manual-dialog \.fields > \.field:has\(([^)]*)\) \{ grid-column: 1 / -1; \}", read("style.css"))
        names = re.findall(r"\[name=(\w+)\]", rule[1])
        self.assertIn("tier", names)
        for name in names:
            self.assertIn(f'name="{name}"', read("raid.html"))
        for name in ("species", "tier"):
            self.assertIn(f'name="{name}"', read("max.html"))


if __name__ == "__main__":
    unittest.main()
