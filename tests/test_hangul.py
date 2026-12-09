import unittest

from boxscan.scan import hangul
from boxscan.box.accuracy import gate
from boxscan.scan.analysis import assemble, species_name
from boxscan.scan.fields import nickname_code, parse_frame
from boxscan.scan.moves import annotate

from test_reference_level import synthetic_reference


def frame(number, *texts):
    lines = [{"text": text, "confidence": 1.0, "box": [0, i * 10, 10, 10]} for i, text in enumerate(texts)]
    return {"frame": number, "seconds": number - 1, "duration": 1, **parse_frame(lines)}


def caption(name):
    return f"이 {name}(을)를 잡은 날과 장소는 2026-11-03, 서울"


class JamoTests(unittest.TestCase):
    def test_syllables_split_into_letters(self):
        self.assertEqual(hangul.jamo("샹델라01"), "ㅅㅑㅇㄷㅔㄹㄹㅏ01")
        self.assertEqual(hangul.jamo("CP"), "CP")

    def test_closest_name_by_letters(self):
        names = ["뮤츠", "뮤", "샹델라", "램프라", "망나뇽"]
        self.assertEqual(hangul.closest("유츠", names), "뮤츠")
        self.assertEqual(hangul.closest("상텔라", names), "샹델라")
        self.assertEqual(hangul.closest("망나능", names), "망나뇽")
        self.assertEqual(hangul.closest("뮤", names), "뮤")  # an exact name is kept
        self.assertIsNone(hangul.closest("사용한다", names))
        self.assertIsNone(hangul.closest("가나", ["가다", "가라"]))  # two names equally close
        self.assertIsNone(hangul.closest("", names))


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        self.data = synthetic_reference()

    def test_species_name_keeps_known_and_unknown_names(self):
        self.assertEqual(species_name("테스트문2", self.data), "테스트몬2")
        self.assertEqual(species_name("테스트몬2", self.data), "테스트몬2")
        self.assertEqual(species_name("전혀다른이름", self.data), "전혀다른이름")
        self.assertEqual(species_name("테스트문2", None), "테스트문2")

    def test_misread_species_is_corrected_before_grouping_and_held_for_a_check(self):
        frames = [frame(1, "CP2000", "테스트몬201", "150 / 150 HP", caption("테스트문2")),
                  frame(2, "CP2000", "태스트몬201", "150 / 150 HP", caption("태스트몬2"))]
        own = {"start_seconds": 0.5, "end_seconds": 1.5, "evidence_seconds": 1.0,
               "iv": {"attack": 15, "defense": 15, "stamina": 15},
               "evidence_reading": {"max_hp": 150, "species": "테스트문2"}}
        other = {**own, "evidence_reading": {"max_hp": 150, "species": "전혀다른이름"}}
        result = assemble("s", frames, [own, other], self.data, "x")
        (individual,) = result["individuals"]  # one Pokémon, not split by the two readings
        self.assertEqual(individual["species"]["value"], "테스트몬2")
        self.assertEqual(individual["species"]["read_as"], ["태스트몬2", "테스트문2"])
        self.assertEqual(individual["code"]["value"], "01")
        self.assertEqual(len(individual["appraisals"]), 1)  # the misread evidence name still matches
        self.assertEqual(result["unassigned_appraisals"], [other])
        self.assertTrue(any("종 이름을 비슷한 이름으로 고침" in reason for reason in gate(individual)))
        self.assertEqual(frames[0]["species_read_as"], "테스트문2")

    def test_species_read_right_somewhere_is_not_marked(self):
        frames = [frame(1, "CP2000", "150 / 150 HP", caption("테스트몬2")),
                  frame(2, "CP2000", "150 / 150 HP", caption("테스트문2"))]
        (individual,) = assemble("s", frames, [], self.data, "x")["individuals"]
        self.assertEqual(individual["species"]["value"], "테스트몬2")
        self.assertNotIn("read_as", individual["species"])

    def test_nickname_number_after_a_misread_species_name(self):
        self.assertEqual(nickname_code("상델라01", "샹델라"), 1)
        self.assertIsNone(nickname_code("마기01", "마기라스"))
        self.assertIsNone(nickname_code("폴리곤2", "폴리곤2"))

    def test_move_a_letter_off_inside_a_syllable(self):
        moves = {"fast": None, "charged": [{"value": "기숟12빈", "votes": 3, "observations": 3,
                                            "power": 12, "boost": None}]}
        annotate(moves, self.data, "테스트몬2")
        (move,) = moves["charged"]
        self.assertEqual((move["name"], move["match"], move["ocr_text"]), ("기술12번", "corrected", "기숟12빈"))


if __name__ == "__main__":
    unittest.main()
