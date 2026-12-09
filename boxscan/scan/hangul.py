"""Korean names compared letter by letter (자모), for OCR that misreads one stroke of a syllable.

Windows OCR read 뮤츠 as 유츠 and 샹델라 as 상텔라·상델라 on a real recording (2026-12-03,
docs/windows-scan.md). Compared syllable by syllable those are far apart (0.5 and 0.33), so the
existing `difflib` corrections missed them; split into 자모 they share 3 of 4 and 6 of 8 letters.
"""
import difflib
import functools

BASE, END = 0xAC00, 0xD7A3
INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
MEDIALS = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
FINALS = ["", *"ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"]
NAME_SIMILARITY = 0.75  # one letter in four: 유츠 → 뮤츠, 상텔라 → 샹델라 (two in eight)


@functools.lru_cache(maxsize=4096)
def jamo(text: str) -> str:
    """Each Hangul syllable split into its initial, medial and final letters; other characters kept."""
    letters = []
    for char in text:
        code = ord(char)
        if BASE <= code <= END:
            code -= BASE
            letters += [INITIALS[code // 588], MEDIALS[code % 588 // 28], FINALS[code % 28]]
        else:
            letters.append(char)
    return "".join(letters)


def similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, jamo(a), jamo(b)).ratio()


def closest(text: str, names, cutoff: float = NAME_SIMILARITY) -> str | None:
    """The one name closest to `text` in 자모, or None when none reaches `cutoff` or two tie."""
    if not text:
        return None
    if text in names:
        return text
    target = jamo(text)
    matcher = difflib.SequenceMatcher(None, "", target)
    scored = []
    for name in names:
        matcher.set_seq1(jamo(name))
        if matcher.real_quick_ratio() >= cutoff and matcher.quick_ratio() >= cutoff:
            ratio = matcher.ratio()
            if ratio >= cutoff:
                scored.append((ratio, name))
    if not scored:
        return None
    scored.sort(reverse=True)
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None
    return scored[0][1]
