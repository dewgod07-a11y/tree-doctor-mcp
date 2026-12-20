"""
tools/pesticide_db.py
수목용 등록 농약 자료 검색 + AI 응답의 약제명 제거

농약은 AI가 지어내지 않도록 data/tree_pesticides.json (농약안전정보시스템 사본,
scripts/update_pesticides.py 로 갱신)에 있는 것만 안내한다.
"""
from __future__ import annotations
import json
import re
from pathlib import Path

_DATA = json.loads(
    (Path(__file__).resolve().parent.parent / "data" / "tree_pesticides.json").read_text(encoding="utf-8")
)
RETRIEVED = _DATA["retrieved"]

DISCLAIMER = (
    f"농약안전정보시스템(psis.rda.go.kr) {RETRIEVED} 기준 등록 자료입니다. 이후 등록이 취소되었을 수 있으니 "
    "사용 전 등록 여부와 제품 라벨을 확인하고, 표시된 수목과 병해충에만 사용하세요. "
    "나무주사 등 전문 작업은 나무병원에 맡기세요."
)
NOT_FOUND = (
    "조건에 맞는 수목용 등록 농약을 찾지 못했습니다. 다른 농약을 임의로 사용하지 말고 "
    "나무병원이나 농약안전정보시스템(psis.rda.go.kr)에서 확인하세요."
)

SIMILAR_NAME = (
    "입력한 이름과 정확히 같은 등록 병해충은 없어 비슷한 이름으로 찾은 결과입니다. "
    "registered_pest가 실제 병해충과 같은지 확인한 뒤에만 사용하세요."
)

# AI 프롬프트에 넣는 규칙. 지키지 않은 문장은 scrub()이 제거한다.
NO_PESTICIDE_RULE = (
    "농약·약제의 성분명이나 제품명은 절대 쓰지 마세요. 약제가 필요하면 '등록된 약제'라고만 쓰세요. "
    "목재 방부제, 페인트, 폐유처럼 살아 있는 나무에 맞지 않는 물질이나 "
    "님오일, 목초액, 난황유, 세제 같은 자가 제조·민간 자재도 권하지 마세요."
)
SCRUBBED = "약제는 등록 농약 검색 결과를 확인하세요."


def _usable(item: dict) -> bool:
    """베어낸 나무의 훈증·검역용과 고독성 농약, 수목이 아닌 작물은 안내하지 않는다."""
    return not (
        "훈증" in item["product"]
        or "검역" in item["timing"]
        or "밀폐" in item["timing"]
        or re.match(r"Ⅰ|Ⅱ", item["toxicity"])
        or item["crop"].startswith(("결명자", "들깨"))
    )


_ITEMS = [i for i in _DATA["items"] if _usable(i)]


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def _crops(crop: str) -> set[str]:
    """'소나무(소나무류)' → {'소나무'}, '묘포(소나무, 철쭉)' → {'묘포', '소나무', '철쭉'}"""
    return {re.sub(r"류$", "", _norm(p)) for p in re.split(r"[(),]", crop) if p.strip()}


# 등록 자료의 '소나무류', '벚나무류' 등에 해당하는 흔한 수종 이름
_TREE_ALIASES = {
    **dict.fromkeys(("적송", "곰솔", "해송", "흑송", "반송", "금강송", "금강소나무", "리기다소나무"), "소나무"),
    **dict.fromkeys(("왕벚나무", "산벚나무", "벚꽃나무", "벚꽃", "벚나무류"), "벚나무"),
    **dict.fromkeys(("상수리나무", "신갈나무", "굴참나무", "졸참나무", "떡갈나무", "갈참나무"), "참나무"),
    **dict.fromkeys(("플라타너스", "양버즘나무"), "버즘나무"),
    "편백": "편백나무", "잣": "잣나무", "배롱": "배롱나무", "목백일홍": "배롱나무", "아까시나무": "아카시나무",
}
_KNOWN_CROPS = set().union(*(_crops(i["crop"]) for i in _ITEMS))
_ANY_TREE = {"", "모름", "미입력", "전체", "수목", "나무"}


_GENERIC_WORDS = {"해충", "병해충", "벌레", "곤충", "병", "천공성", "나무"}  # 단독으로는 검색어가 되지 않는 말


def _pest_core(name: str) -> str:
    """'진딧물류' → '진딧물', '소나무재선충병' → '소나무재선충' (표기 차이를 없앤 이름)"""
    return re.sub(r"재선충병$", "재선충", re.sub(r"류$", "", _norm(name)))


def _match_pest(items: list[dict], query: str) -> list[dict]:
    """이름이 같은 병해충을 먼저 찾고, 없으면 이름을 포함하는 것(진딧물 → 복숭아혹진딧물)을 찾는다."""
    words = [_pest_core(w) for w in query.split() if _norm(w) not in _KNOWN_CROPS]
    for term in dict.fromkeys([_pest_core(query), *words]):
        if len(term) < 2 or term in _GENERIC_WORDS:
            continue
        exact = [i for i in items if _pest_core(i["pest"]) == term]
        if exact and not any(i["pest"].endswith("류") for i in exact):
            return exact
        partial = [i for i in items if term in _pest_core(i["pest"])]  # '응애류'처럼 묶음 이름이면 하위 종도 포함
        if partial:
            return partial
        # 등록 자료의 이름이 더 넓은 경우 (예: '매실나무 깍지벌레류' 등록 → '○○깍지벌레' 검색)
        broader = [i for i in items if i["pest"].endswith("류") and _pest_core(i["pest"]) in term]
        if broader:
            return broader
    return []


def _match_product(items: list[dict], query: str) -> list[dict]:
    q = _norm(query)
    return [i for i in items if len(q) >= 2 and (q in _norm(i["product"]) or any(q in _norm(b) for b in i["brands"]))]


def search(pest: str = "", tree: str = "", ingredient: str = "", limit: int = 10) -> dict:
    """등록 농약을 검색해 {"total_count", "pesticides"}를 반환한다. 저독성 농약을 먼저 보여준다."""
    items = _ITEMS
    if _norm(tree) not in _ANY_TREE:
        t = re.sub(r"류$", "", _norm(tree))
        wanted = {t, _TREE_ALIASES.get(t, t)}
        items = [i for i in items if _crops(i["crop"]) & wanted]
    if ingredient:
        items = _match_product(items, ingredient)
    if pest:
        items = _match_pest(items, pest) or _match_product(items, pest)

    items = sorted(items, key=lambda i: not i["toxicity"].startswith("Ⅳ"))
    similar = bool(pest and items) and all(_pest_core(i["pest"]) != _pest_core(pest) for i in items)
    return {
        "total_count": len(items),
        **({"match_note": SIMILAR_NAME} if similar else {}),
        "pesticides": [{
            # 상표명은 특정 제품 홍보가 되지 않도록 검색에만 쓰고 결과에는 넣지 않는다
            "active_ingredient": i["product"].rpartition(" ")[0] or i["product"],
            "formulation": i["product"].rpartition(" ")[2],
            "content": i["content"],
            "type": i["use"],
            "registered_tree": i["crop"],
            "registered_pest": i["pest"],
            "dilution_ratio": i["dilution"],
            "amount": i["amount"],
            "timing": i["timing"],
            "max_uses": i["max_uses"],
            "toxicity": i["toxicity"],
        } for i in items[:limit]],
    }


# ── AI 응답에서 약제명이 든 문장 제거 ─────────────────────────────────────────
_INGREDIENTS = {
    name for i in _DATA["items"] for name in re.split(r"[.·\s]+", i["product"].rsplit(" ", 1)[0]) if len(name) >= 4
}
_EXTRA = [
    "방부제", "방부액", "님오일", "님 오일", "목초액", "난황유", "주방세제", "비눗물", "크레오소트", "페인트", "폐유", "엔진오일", "경유", "휘발유", "니코틴", "담배", "디디브이피", "벤레이트",
    "베노밀", "카바릴", "디노캅", "스미치온", "파라티온", "글리포세이트", "트리클로피르", "그라목손", "파라콰트",
    "ddvp", "chlorpyrifos", "dichlorvos", "carbofuran", "benomyl", "triclopyr", "glyphosate", "paraquat",
]
# 성분명에 흔한 어미 (자료에 없는 성분이나 다른 표기도 걸러내기 위함)
_SUFFIX = (
    r"[가-힣]{2,}(?:포스|보스|메트린|메타스린|할로트린|프리드|코나졸|멕틴|티온|설판|퓨란|푸란|스트로빈|티아니딘|톡삼|벤주론|페녹수론|클로라즈)"
)
_CHEMICAL = re.compile(
    "|".join([_SUFFIX, *map(re.escape, sorted(_INGREDIENTS | set(_EXTRA), key=len, reverse=True))]), re.I
)


def scrub(value):
    """dict/list/str을 재귀적으로 훑어 약제명이 든 문장을 안내 문구로 바꾼다."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return list(dict.fromkeys(map(scrub, value))) if all(isinstance(v, str) for v in value) else [scrub(v) for v in value]
    if isinstance(value, str) and _CHEMICAL.search(value):
        kept = [s for s in re.split(r"(?<=[.!?])\s+|\n+", value) if not _CHEMICAL.search(s)]
        return " ".join([*kept, SCRUBBED])
    return value
