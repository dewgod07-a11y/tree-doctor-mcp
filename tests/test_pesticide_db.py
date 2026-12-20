"""등록 농약 검색과 약제명 제거 테스트 (실행: python -m pytest tests/test_pesticide_db.py)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import pesticide_db
from tools.pesticide_db import SCRUBBED, scrub, search


def test_cancelled_and_unsuitable_products_are_not_offered():
    for name in ("클로르피리포스", "트리클로피르", "방부제", "포스핀", "마그네슘포스파이드", "메탐"):
        assert search(ingredient=name)["total_count"] == 0, name
        assert search(pest=name)["total_count"] == 0, name


def test_fumigants_quarantine_and_high_toxicity_are_excluded():
    for p in search(limit=10_000)["pesticides"]:
        assert "훈증" not in p["formulation"]
        assert "검역" not in p["timing"] and "밀폐" not in p["timing"]
        assert "고독성" not in p["toxicity"]


def test_tree_filter_does_not_leak_other_trees():
    found = search(pest="진딧물", tree="느티나무", limit=1000)["pesticides"]
    assert found and all("느티나무" in p["registered_tree"] for p in found)
    # 너도밤나무, 꾸지뽕나무처럼 이름이 겹치는 다른 수종을 같은 나무로 보지 않는다
    assert all(p["registered_tree"] != "꾸지뽕나무" for p in search(tree="뽕나무", limit=1000)["pesticides"])
    assert search(pest="솔잎혹파리", tree="느티나무")["total_count"] == 0


def test_common_names_match():
    assert search(pest="소나무재선충병", tree="소나무")["total_count"] > 0
    assert search(pest="솔잎혹파리", tree="적송")["total_count"] > 0
    assert search(pest="벚나무 응애", tree="왕벚나무")["total_count"] > 0
    assert search(pest="스미치온")["total_count"] > 0


def test_brand_names_are_searchable_but_not_returned():
    found = search(pest="스미치온", limit=1000)["pesticides"]
    assert found and all("페니트로티온" in p["active_ingredient"] for p in found)
    products = {i["product"] for i in pesticide_db._ITEMS}
    for p in search(limit=10_000)["pesticides"]:
        assert not any("brand" in k or k == "product_name" for k in p)
        assert p["active_ingredient"] and p["formulation"]
        # 성분명과 제형은 등록 자료의 품목명 그대로여야 한다 (상표명이 섞이지 않음)
        assert f"{p['active_ingredient']} {p['formulation']}" in products, p


def test_vague_or_different_names():
    assert search(pest="천공성 해충")["total_count"] == 0
    mites = {p["registered_pest"] for p in search(pest="응애", limit=1000)["pesticides"]}
    assert {"응애류", "점박이응애"} <= mites
    assert "match_note" in search(pest="소나무좀", tree="소나무")  # 노랑소나무좀은 다른 종
    for same in ("솔잎혹파리", "소나무재선충병", "응애"):
        assert "match_note" not in search(pest=same), same


def test_scrub_removes_only_sentences_naming_chemicals():
    out = scrub({
        "a": "피해 가지를 제거하세요. 클로르피리포스를 살포하세요.",
        "b": ["가지치기", "상처에 목재 방부제 도포", "DDVP 주입"],
        "c": "발생 초기에 등록된 약제를 살포하고 토양 배수를 개선하세요.",
        "n": 3,
    })
    assert out["a"] == f"피해 가지를 제거하세요. {SCRUBBED}"
    assert out["b"] == ["가지치기", SCRUBBED]
    assert out["c"] == "발생 초기에 등록된 약제를 살포하고 토양 배수를 개선하세요."
    assert out["n"] == 3
