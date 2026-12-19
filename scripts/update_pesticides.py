"""
수목용 등록 농약 자료 갱신 스크립트

농촌진흥청 농약안전정보시스템(psis.rda.go.kr)의 공개 "농약검색"에서
수목 관련 작물의 등록 농약을 받아 data/tree_pesticides.json 으로 저장한다.
서버는 이 파일만 읽으므로, 주기적으로 실행한 뒤 커밋·재배포하면 된다.

사용법: python scripts/update_pesticides.py
"""
from __future__ import annotations
import html
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

URL = "https://psis.rda.go.kr/psis/agc/res/agchmRegistStusLst.ps?menuId=PS00263"
OUT = Path(__file__).resolve().parent.parent / "data" / "tree_pesticides.json"
PAGE_SIZE = 100
WORKERS = 3  # 공공 사이트에 부담을 주지 않도록 낮게 유지
# 작물명에 아래 글자가 포함된 등록 건을 모두 받는다
CROP_TERMS = [
    "나무", "수목", "묘포", "산림", "조경", "관상수", "가로수", "철쭉", "영산홍", "진달래",
    "회양목", "무궁화", "개나리", "목련", "동백", "주목", "측백", "편백", "단풍", "잣",
    "곰솔", "해송", "배롱", "라일락", "명자", "남천", "쥐똥", "사철", "플라타너스", "메타세쿼이아",
]
COLUMNS = [
    "use", "crop", "pest", "product", "content", "brand", "moa", "_guide", "dilution",
    "amount", "timing", "max_uses", "_company", "_type", "toxicity", "fish_toxicity",
]
KEY = ["use", "crop", "pest", "product", "content", "dilution", "amount", "timing", "max_uses", "toxicity", "fish_toxicity"]


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _fetch(client: httpx.Client, term: str, page: int) -> tuple[int, list[dict]]:
    resp = client.post(URL, data={
        "pageIndex": str(page), "pageUnit": str(PAGE_SIZE), "reSrchFlag": "Y", "sType": "A",
        "sSigIngYn": "Y", "sMultiIngYn": "Y", "sAgCropsYn1": "N", "sAgCropsNm1": term,
    })
    resp.raise_for_status()
    total = int(re.search(r"([\d,]+)\s*건", _text(resp.text)).group(1).replace(",", ""))
    table = re.search(r"<table.*?</table>", resp.text, re.S).group()
    rows = []
    for tr in re.findall(r"<tr.*?</tr>", table, re.S)[1:]:
        cells = [_text(td) for td in re.findall(r"<td.*?</td>", tr, re.S)]
        if len(cells) == len(COLUMNS):
            rows.append(dict(zip(COLUMNS, cells)))
        elif total:
            raise RuntimeError(f"표 형식이 바뀌었습니다: {term} p{page} {cells}")
    return total, rows


def main() -> None:
    rows: list[dict] = []
    with httpx.Client(timeout=60, follow_redirects=True) as client, ThreadPoolExecutor(WORKERS) as pool:
        first = list(pool.map(lambda t: _fetch(client, t, 1), CROP_TERMS))
        jobs = []
        for term, (total, got) in zip(CROP_TERMS, first):
            rows += got
            jobs += [(term, p) for p in range(2, math.ceil(total / PAGE_SIZE) + 1)]
        for (term, page), (_, got) in zip(jobs, pool.map(lambda j: _fetch(client, *j), jobs)):
            if not got:
                raise RuntimeError(f"빈 페이지: {term} p{page}")
            rows += got
        expected = {t: n for t, (n, _) in zip(CROP_TERMS, first)}

    for term, total in expected.items():
        got = sum(term in r["crop"] for r in rows)
        if got < total:
            raise RuntimeError(f"{term}: {total}건 중 {got}건만 받았습니다.")

    # 사용 조건이 같은 등록 건은 상표명만 묶는다
    merged: dict[tuple, dict] = {}
    for r in rows:
        item = merged.setdefault(tuple(r[k] for k in KEY), {**{k: r[k] for k in KEY}, "brands": set()})
        item["brands"].add(r["brand"])
    items = [{**v, "brands": sorted(v["brands"])} for _, v in sorted(merged.items())]

    OUT.write_text(json.dumps({
        "source": "농촌진흥청 농약안전정보시스템(psis.rda.go.kr)",
        "retrieved": date.today().isoformat(),
        "items": items,
    }, ensure_ascii=False, separators=(",", ":")).replace('{"use"', '\n{"use"'), encoding="utf-8")
    print(f"{len(rows)}건 수신 → {len(items)}건 저장: {OUT}")


if __name__ == "__main__":
    main()
