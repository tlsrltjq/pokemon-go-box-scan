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
    (647, "Resolute"): "각오의 모습",  # 케르디오 with 신비의칼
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
    (649, "Douse"): "아쿠아카세트",  # 게노세크트: the drive it holds
    (649, "Shock"): "번개카세트",
    (649, "Burn"): "블레이즈카세트",
    (649, "Chill"): "프리즈카세트",
    (800, "Dusk_Mane"): "황혼의 갈기",  # 네크로즈마 fused with 솔가레오 / 루나아라
    (800, "Dawn_Wings"): "새벽의 날개",
    (892, "Single_Strike"): "일격의 태세",  # 우라오스
    (892, "Rapid_Strike"): "연격의 태세",
    (720, "Unbound"): "굴레를 벗어난 모습",  # 후파
    (720, "Confined"): "굴레에 빠진 모습",
    (648, "Aria"): "보이스폼",  # 메로엣타
    (648, "Pirouette"): "스텝폼",
    (849, "Amped"): "하이한 모습",  # 스트린더
    (849, "Low_Key"): "로우한 모습",
    (877, "Full_Belly"): "배부른 모양",  # 모르페코
    (877, "Hangry"): "배고픈 모양",
    (421, "Overcast"): "네거폼",  # 체리꼬
    (421, "Sunny"): "포지폼",
    (678, "Female"): "암컷의 모습",  # 냐오닉스
    (128, "Paldea_Combat"): "팔데아의 모습 (컴뱃종)",  # 켄타로스
    (128, "Paldea_Blaze"): "팔데아의 모습 (블레이즈종)",
    (128, "Paldea_Aqua"): "팔데아의 모습 (워터종)",
    (916, "Female"): "암컷의 모습",  # 퍼퓨돈
    (479, "Heat"): "히트로토무",  # 로토무: the appliance forms
    (479, "Wash"): "워시로토무",
    (479, "Frost"): "프로스트로토무",
    (479, "Fan"): "스핀로토무",
    (479, "Mow"): "커트로토무",
    (745, "Midday"): "한낮의 모습",  # 루가루암
    (745, "Midnight"): "한밤중의 모습",
    (745, "Dusk"): "황혼의 모습",
    (718, "Complete"): "퍼펙트폼",  # 지가르데; the game data calls the 10% form Complete_Ten_Percent
    (718, "Complete_Ten_Percent"): "10%폼",
    (718, "Ten_Percent"): "10%폼",
    (718, "Fifty_Percent"): "50%폼",
    **{(pokemon_id, size): name for pokemon_id in (710, 711)  # 호바귀·펌킨인 (Normal is the small size)
       for size, name in (("Small", "작은 사이즈"), ("Average", "보통 사이즈"), ("Large", "큰 사이즈"),
                          ("Super", "특대 사이즈"))},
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
