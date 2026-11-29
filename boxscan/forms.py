"""Korean display names for game master form codes, following the Korean Pokémon GO client.

Only forms whose Korean names are well established are mapped. Other codes are shown as they
appear in the game data so nothing is renamed by guess.
"""

REGIONAL = {
    "Alola": "알로라의 모습",
    "Galarian": "가라르의 모습",
    "Hisuian": "히스이의 모습",
    "Paldea": "팔데아의 모습",
}
# Forms of several species with the same Korean name (토네로스·볼트로스·랜드로스·러브로스, 기라티나,
# 디아루가·펄기아, 쉐이미, 테오키스).
COMMON = {
    "Incarnate": "화신폼", "Therian": "영물폼", "Origin": "오리진폼", "Altered": "어나더폼",
    "Land": "랜드폼", "Sky": "스카이폼", "Attack": "어택폼", "Defense": "디펜스폼", "Speed": "스피드폼",
}
SPECIAL = {
    (150, "A"): "아머드",  # 아머드 뮤츠
    (646, "Black"): "블랙큐레무",  # names from the Korean client's fusion text
    (646, "White"): "화이트큐레무",
    (888, "Crowned_Sword"): "검왕의 모습",  # 자시안
    (888, "Hero"): "역전의 용사",
    (889, "Crowned_Shield"): "방패왕의 모습",  # 자마젠타
    (889, "Hero"): "역전의 용사",
    (890, "Eternamax"): "무한다이맥스",  # 무한다이노
    (351, "Sunny"): "태양의 모습",  # 캐스퐁: fire, water and ice forms with the regular stats
    (351, "Rainy"): "빗방울의 모습",
    (351, "Snowy"): "설운의 모습",
    (555, "Galarian_Standard"): "가라르의 모습",  # 불비달마 (달마모드는 Galarian_Zen)
    (741, "Baile"): "이글이글스타일",  # 춤추새: four styles with the same stats and their own types
    (741, "Pompom"): "파칙파칙스타일",
    (741, "Pau"): "훌라훌라스타일",
    (741, "Sensu"): "하늘하늘스타일",
}


def display_name(pokemon_id: int | None, form: str | None) -> str | None:
    """None for the regular form, a Korean name when known, otherwise the game data code."""
    if not form or form == "Normal":
        return None
    if (pokemon_id, form) in SPECIAL:
        return SPECIAL[(pokemon_id, form)]
    if form in COMMON:
        return COMMON[form]
    for prefix, name in REGIONAL.items():
        if form == prefix or form.startswith(prefix + "_"):
            rest = form[len(prefix):].strip("_")
            return f"{name} ({rest})" if rest else name
    return form
