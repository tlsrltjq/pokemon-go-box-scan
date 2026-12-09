import unittest

from boxscan.scan.analysis import fill_from_names
from boxscan.scan.moves import annotate

from test_reference_level import synthetic_reference


def voted(name, power=None, votes=3):
    return {"value": name, "votes": votes, "observations": 3, "power": power, "boost": None}


class MoveDictionaryTests(unittest.TestCase):
    def setUp(self):
        self.data = synthetic_reference()

    def test_regular_elite_and_shadow_moves(self):
        moves = {"fast": voted("기술1번", 1), "charged": [voted("기술13번", 13), voted("기술15번", 15)]}
        annotate(moves, self.data, "테스트몬2")
        self.assertEqual(moves["dictionary"], "species")
        self.assertEqual((moves["fast"]["move_id"], moves["fast"]["marker"]), ("MOVE_1_FAST", ""))
        elite, shadow = moves["charged"]
        self.assertEqual((elite["move_id"], elite["marker"], elite["marker_kind"]),
                         ("MOVE_13", "*", "elite_charged"))
        self.assertIn("대단한 기술머신 스페셜어택", elite["reason"])
        self.assertEqual((shadow["marker"], shadow["reason"]), ("*", "그림자 포켓몬 전용 기술"))

    def test_elite_fast_and_purified_moves_use_game_terms(self):
        moves = {"fast": voted("기술2번", 2), "charged": [voted("기술14번", 14)]}
        annotate(moves, self.data, "테스트몬2")
        self.assertIn("대단한 기술머신 노말어택", moves["fast"]["reason"])
        self.assertEqual(moves["charged"][0]["reason"], "정화된 포켓몬 전용 기술")

    def test_mega_evolution_requirement_is_marked_as_locked(self):
        moves = {"fast": None, "charged": [voted("기술16번", 16), voted("기술11번", 11)]}
        annotate(moves, self.data, "테스트몬5")
        required, regular = moves["charged"]
        self.assertEqual((required["move_id"], required["marker"], required["marker_kind"]),
                         ("MOVE_16", "*", "mega_required"))
        self.assertIn("잠긴 채", required["reason"])
        self.assertEqual(regular["marker"], "")
        other = {"fast": None, "charged": [voted("기술16번", 16)]}
        annotate(other, self.data, "테스트몬2")  # not a requirement for another species
        self.assertEqual(other["charged"][0]["marker_kind"], "not_in_learnset")

    def test_close_ocr_text_is_corrected_within_the_learnset(self):
        moves = {"fast": None, "charged": [voted("기술12빈", 12)]}
        annotate(moves, self.data, "테스트몬2")
        (move,) = moves["charged"]
        self.assertEqual((move["name"], move["match"], move["ocr_text"]), ("기술12번", "corrected", "기술12빈"))

    def test_known_move_outside_learnset_and_unknown_text(self):
        moves = {"fast": voted("기술50번", 50), "charged": [voted("전혀없는기술")]}
        annotate(moves, self.data, "테스트몬2")
        self.assertEqual(moves["fast"]["marker"], "*")
        self.assertIn("목록에 없는", moves["fast"]["reason"])
        self.assertEqual((moves["charged"][0]["match"], moves["charged"][0]["marker"]), ("none", ""))

    def test_without_species_or_reference(self):
        moves = {"fast": voted("기술13번", 13), "charged": []}
        annotate(moves, self.data, None)
        self.assertEqual(moves["dictionary"], "all")
        self.assertEqual((moves["fast"]["move_id"], moves["fast"]["marker"]), ("MOVE_13", ""))
        untouched = {"fast": voted("기술1번"), "charged": []}
        annotate(untouched, None, "테스트몬2")
        self.assertEqual(untouched["dictionary"], "unavailable")
        self.assertNotIn("marker", untouched["fast"])


def option(name, votes, together=False):
    return {"value": name, "votes": votes, "observations": 4, "together": together}


class SlotTests(unittest.TestCase):
    """A normal attack read in the charged slot, or the other way round, is suspect (2026-12-08:
    레시라무's 불꽃엄니 read as a charged attack passed the auto-save rule)."""

    def test_move_of_the_other_slot_is_suspect(self):
        from boxscan.scan.analysis import suspect_move
        data = synthetic_reference()
        moves = {"fast": voted("기술11번", 11), "charged": [voted("기술1번", 1), voted("기술12번", 12)]}
        annotate(moves, data, "테스트몬2")
        self.assertEqual(moves["fast"]["marker_kind"], "other_slot")
        self.assertEqual([m["marker_kind"] for m in moves["charged"]], ["other_slot", None])
        self.assertIn("다른 칸", moves["charged"][0]["reason"])
        self.assertEqual([suspect_move(m) for m in [moves["fast"], *moves["charged"]]], [True, True, False])
        right = {"fast": voted("기술2번", 2), "charged": [voted("기술14번", 14)]}  # elite fast, purified
        annotate(right, data, "테스트몬2")
        self.assertEqual((right["fast"]["marker_kind"], right["charged"][0]["marker_kind"]),
                         ("elite_fast", "purified"))


class NameOnlyMoveTests(unittest.TestCase):
    """Names read without a power fill an empty slot only with a move the species can learn exactly."""

    def setUp(self):
        self.data = synthetic_reference()

    def test_only_exact_learnable_names_fill_empty_slots(self):
        moves = {"fast": None, "charged": [], "name_only": {
            "fast": [option("가가", 3), option("기술1번", 2)],  # junk read more often is passed over
            "charged": [option("기술99번", 4), option("기술12번", 3), option("기술11번", 1),
                        option("기술1번", 1)]}}
        self.assertEqual(fill_from_names(moves, self.data, "테스트몬2", None), ["fast", "charged"])
        self.assertNotIn("name_only", moves)
        self.assertEqual((moves["fast"]["value"], moves["fast"]["power"], moves["fast"]["read"]),
                         ("기술1번", None, "name_only"))
        # 기술99번 is not this species' move; 기술11번 read once next to 기술12번 three times is dropped.
        self.assertEqual([m["value"] for m in moves["charged"]], ["기술12번"])
        annotate(moves, self.data, "테스트몬2")
        self.assertEqual((moves["fast"]["match"], moves["charged"][0]["move_id"]), ("exact", "MOVE_12"))

    def test_slots_read_with_a_power_are_kept(self):
        fast = voted("기술2번", 2)
        moves = {"fast": fast, "charged": [], "name_only": {"charged": [option("기술11번", 1),
                                                                         option("기술14번", 1, together=True)]}}
        self.assertEqual(fill_from_names(moves, self.data, "테스트몬2", None), ["charged"])
        self.assertIs(moves["fast"], fast)
        self.assertEqual([m["value"] for m in moves["charged"]], ["기술11번", "기술14번"])  # purified counts

    def test_unknown_species_or_mega_requirement_fills_nothing(self):
        moves = {"fast": None, "charged": [], "name_only": {"fast": [option("기술1번", 2)]}}
        self.assertEqual(fill_from_names(moves, self.data, "모르는몬", None), [])
        self.assertIsNone(moves["fast"])
        locked = {"fast": None, "charged": [], "name_only": {"charged": [option("기술16번", 2)]}}
        self.assertEqual(fill_from_names(locked, self.data, "테스트몬5", None), [])
