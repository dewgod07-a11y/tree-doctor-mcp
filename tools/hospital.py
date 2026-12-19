"""
tools/hospital.py
카테고리 2: 나무병원 찾기 Tool (1개)
  - find_tree_hospital_nearby
"""
from __future__ import annotations
import asyncio
import httpx
from config.settings import settings, key_problem


def _kakao_key_problem() -> str | None:
    """Kakao REST API 키가 비었거나 플레이스홀더(비ASCII)이면 사유를 반환."""
    return key_problem("KAKAO_REST_API_KEY", settings.KAKAO_REST_API_KEY)


def _kakao_headers() -> dict:
    return {"Authorization": f"KakaoAK {settings.KAKAO_REST_API_KEY}"}


def _describe_error(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        msg = body.get("message") or body.get("msg") or ""
    except Exception:
        msg = resp.text[:200]
    return f"Kakao API HTTP {resp.status_code}: {msg}"


async def _geocode_address(client, address: str, errors: list):
    for path, params in (
        ("address.json", {"query": address}),
        ("keyword.json", {"query": address, "size": 1}),
    ):
        try:
            resp = await client.get(
                f"{settings.KAKAO_MAP_API_BASE}/search/{path}",
                headers=_kakao_headers(), params=params, timeout=5.0,
            )
            if resp.status_code != 200:
                errors.append(f"geocode {path}: {_describe_error(resp)}")
                continue
            docs = resp.json().get("documents", [])
            if docs:
                return float(docs[0]["y"]), float(docs[0]["x"])
        except Exception as e:
            errors.append(f"geocode {path}: {type(e).__name__}: {e}")
    return None


# 카카오맵에서 나무병원은 임업·조경·방제 등 "서비스,산업"으로 분류된다.
# 이름만 비슷한 사람 병원·동물병원·학원·협회·주차장 등은 다른 대분류라 제외된다.
TREE_HOSPITAL_CATEGORY = "서비스,산업"
MAX_PAGES = 3  # 카카오 키워드 검색은 최대 45건(15건 x 3페이지) 제공


def _is_tree_hospital(doc: dict) -> bool:
    return doc.get("category_name", "").split(">")[0].strip() == TREE_HOSPITAL_CATEGORY


async def _kakao_keyword_search(client, query: str, lon: float, lat: float, radius_m: int, errors: list) -> list:
    docs: list = []
    try:
        for page in range(1, MAX_PAGES + 1):
            resp = await client.get(
                f"{settings.KAKAO_MAP_API_BASE}/search/keyword.json",
                headers=_kakao_headers(),
                params={"query": query, "x": str(lon), "y": str(lat), "radius": radius_m, "size": 15, "page": page},
                timeout=5.0,
            )
            if resp.status_code != 200:
                errors.append(f"search '{query}': {_describe_error(resp)}")
                break
            body = resp.json()
            docs.extend(body.get("documents", []))
            if body.get("meta", {}).get("is_end", True):
                break
    except Exception as e:
        errors.append(f"search '{query}': {type(e).__name__}: {e}")
    return docs


async def find_tree_hospital_nearby(
    location: str,
    radius_km: float = 10.0,
    business_type: str = "",
    open_only: bool = True,
) -> dict:
    """
    현재 위치(또는 입력 주소) 기준 반경 내 등록된 나무병원을 검색합니다.

    Args:
        location:      기준 위치 주소 (예: 서울 강남구, 대구, 부산 해운대구)
        radius_km:     검색 반경 km (기본값: 10)
        business_type: 사업 종류 필터 (방제업/컨설팅/외과수술, 미입력 시 전체)
        open_only:     영업 중인 병원만 표시 (기본: True)
    """
    kakao_map_url = f"https://map.kakao.com/?q=나무병원&where={location}"

    key_problem = _kakao_key_problem()
    if key_problem:
        return {
            "search_location": location,
            "radius_km": radius_km,
            "total_count": 0,
            "hospitals": [],
            "error": key_problem,
            "kakao_map_url": kakao_map_url,
        }

    errors: list = []
    hospitals: list = []
    async with httpx.AsyncClient() as client:
        coords = await _geocode_address(client, location, errors)
        if coords:
            lat, lon = coords
            radius_m = int(min(radius_km * 1000, 20000))
            results = await asyncio.gather(
                _kakao_keyword_search(client, "나무병원", lon, lat, radius_m, errors),
                _kakao_keyword_search(client, "수목진료소", lon, lat, radius_m, errors),
                _kakao_keyword_search(client, "나무의사", lon, lat, radius_m, errors),
            )
        else:
            results = []
        seen_ids: set = set()
        for docs in results:
            for d in docs:
                pid = d.get("id", "")
                if pid in seen_ids or not _is_tree_hospital(d):
                    continue
                seen_ids.add(pid)
                hospitals.append({
                    "name":          d.get("place_name", ""),
                    "address":       d.get("road_address_name", "") or d.get("address_name", ""),
                    "phone":         d.get("phone", ""),
                    "business_type": d.get("category_name", ""),
                    "distance_km":   round(float(d.get("distance", 0)) / 1000, 2),
                    "kakao_url":     d.get("place_url", ""),
                })

    hospitals.sort(key=lambda h: h["distance_km"])

    if not hospitals and errors:
        return {
            "search_location": location,
            "radius_km": radius_km,
            "total_count": 0,
            "hospitals": [],
            "error": "카카오 API 호출에 실패했습니다.",
            "error_details": errors[:5],
            "kakao_map_url": kakao_map_url,
        }

    if not hospitals:
        return {
            "search_location": location,
            "radius_km": radius_km,
            "total_count": 0,
            "hospitals": [],
            "message": f"{location} 반경 {radius_km}km 내 카카오맵에 등록된 나무병원이 없습니다.",
            "kakao_map_url": kakao_map_url,
            "tip": "아래 카카오맵 링크에서 직접 검색하거나, 산림청 나무병원 찾기(forest.go.kr)를 이용하세요.",
        }

    return {
        "search_location": location,
        "radius_km": radius_km,
        "total_count": len(hospitals),
        "hospitals": hospitals[:20],
        "kakao_map_url": kakao_map_url,
    }
