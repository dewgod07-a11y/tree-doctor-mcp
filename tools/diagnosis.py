"""
tools/diagnosis.py
카테고리 1: 병해충 진단 Tools (4개)

  - diagnose_tree_disease          : 증상 텍스트 → 병해충 진단
  - diagnose_tree_disease_by_image : 사진 URL  → AI 비전 진단
  - get_pest_detail                : 병해충 상세 정보 조회
  - get_seasonal_pest_alert        : 계절별 주의 병해충 알림
"""

from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from anthropic import AsyncAnthropic
from config.settings import settings, key_problem
from tools import pesticide_db
from tools.pesticide_db import NO_PESTICIDE_RULE, scrub

anthropic_client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


def _ai_error(e: Exception) -> str:
    """AI 호출 예외 메시지에 키 설정 문제(있으면)를 덧붙인다."""
    problem = key_problem("ANTHROPIC_API_KEY", settings.ANTHROPIC_API_KEY)
    return f"{e} ({problem})" if problem else str(e)


def _loads(raw: str):
    """AI의 JSON 응답을 읽고 약제명이 든 문장을 제거한다."""
    return scrub(json.loads(raw))


def _to_list(val) -> list:
    """공공 API가 단일 항목일 때 dict로 반환하는 케이스 처리"""
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        return [val]
    return []


# ── Tool 1: diagnose_tree_disease ────────────────────────────────────────────
async def diagnose_tree_disease(
    tree_species: str,
    symptoms: str,
    location: str = "전체",
    affected_area: str = "일부",
) -> dict:
    """
    수목의 증상을 텍스트로 입력받아 병해충을 진단하고 초기 대응 방법을 반환합니다.

    Args:
        tree_species:  수종명 (예: 소나무, 느티나무, 벚나무)
        symptoms:      증상 설명 (예: 잎이 노랗게 변하고 갈색 점이 생김)
        location:      발생 부위 (잎/줄기/뿌리/전체)
        affected_area: 피해 범위 (예: 일부 가지, 전체)
    """
    prompt = f"""
당신은 대한민국 산림청 공인 나무의사 전문가입니다.
아래 수목 증상을 분석하여 JSON 형식으로 진단 결과를 반환하세요.

수종: {tree_species}
증상: {symptoms}
발생 부위: {location}
피해 범위: {affected_area}

{NO_PESTICIDE_RULE}

반드시 아래 JSON 형식으로만 답변하세요 (다른 설명 없이):
{{
  "diagnoses": [
    {{
      "pest_name": "병해충명",
      "probability": "높음/보통/낮음",
      "description": "병해충 설명 (2~3문장)",
      "symptoms_match": "증상 일치 이유",
      "immediate_action": "즉시 취해야 할 조치",
      "treatment": "처치 방법",
      "severity": "경미/보통/심각"
    }}
  ],
  "general_advice": "전반적인 관리 조언",
  "need_expert": true
}}
"""
    import re
    try:
        response = await anthropic_client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        raw = re.sub(r"```json|```", "", raw).strip()
        try:
            result = _loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                try:
                    result = _loads(m.group())
                except json.JSONDecodeError:
                    result = {"diagnoses": [], "general_advice": "AI 응답 파싱 실패", "need_expert": True}
            else:
                result = {"diagnoses": [], "general_advice": "AI 응답 파싱 실패", "need_expert": True}
    except Exception as e:
        result = {"diagnoses": [], "general_advice": f"AI 진단 오류: {_ai_error(e)}", "need_expert": True}
    result["input"] = {
        "tree_species": tree_species,
        "symptoms": symptoms,
        "location": location,
        "affected_area": affected_area,
    }
    return result


# ── Tool 2: diagnose_tree_disease_by_image ───────────────────────────────────
_RETAKE = (
    "사진만으로는 병해충을 판단할 수 없습니다. 밝은 곳에서 이상 부위를 가까이 초점을 맞춰 찍은 사진과 "
    "나무 전체 사진을 다시 보내 주시거나, 증상을 글로 설명해 주세요."
)


def _check_photo_result(result: dict) -> dict:
    """사진이 부적합하거나 확신이 낮으면 AI가 쓴 병해충명을 내보내지 않는다."""
    diagnoses = [
        d for d in result.get("diagnoses") or []
        if isinstance(d, dict) and d.get("confidence") in ("높음", "보통")
    ]
    if result.get("subject") not in ("나무", "식물", "해충"):
        status, advice = "나무 사진 아님", "나무나 잎이 확인되지 않습니다. 이상이 있는 나무의 사진을 보내 주세요."
    elif result.get("image_quality") != "충분함":
        status, advice = "재촬영 필요", _RETAKE
    elif not result.get("visible_symptoms"):
        status, advice = "뚜렷한 이상 없음", (
            "사진에서는 뚜렷한 병해충 피해가 보이지 않습니다. 걱정되는 증상이 있으면 그 부위를 가까이 찍어 보내 주세요."
        )
    elif not diagnoses:
        status, advice = "판단 보류", _RETAKE
    else:
        status, advice = "의심 병해충 있음", (
            "사진만으로 추정한 결과이며 확진이 아닙니다. 처치하기 전에 나무병원에서 확인받으세요."
        )
    result["status"] = status
    result["diagnoses"] = diagnoses if status == "의심 병해충 있음" else []
    result["recommendation"] = advice
    return result


async def diagnose_tree_disease_by_image(
    image_url: str,
    tree_species: str = "모름",
    location: str = "",
) -> dict:
    """
    사용자가 실제 사진 URL을 직접 제공한 경우에만 사용합니다.
    증상을 텍스트로 설명하는 경우는 diagnose_tree_disease를 사용하세요.
    image_url은 절대 임의로 생성하거나 예시 URL을 사용하지 마세요.
    status가 '의심 병해충 있음'이 아니면 병해충명을 추측하지 말고 recommendation을 안내하세요.

    Args:
        image_url:    사용자가 제공한 수목 사진 URL (반드시 실제 URL이어야 함)
        tree_species: 수종명 (모를 경우 '모름' 입력)
        location:     촬영 위치 (예: 서울 여의도)
    """
    prompt = f"""
당신은 신중한 나무의사입니다. 첨부된 사진에 실제로 보이는 것만 근거로 판단하세요.

알려진 수종: {tree_species}
촬영 위치: {location if location else '미입력'}

판단 규칙:
- 벌레나 벌레집을 가까이 찍은 사진의 subject는 "해충"이고, 보이는 벌레를 visible_symptoms에 쓰세요.
- 사진이 작거나 흐리거나 멀어서 세부가 구분되지 않으면 image_quality는 "불충분함"입니다.
- 단풍, 낙엽, 눈, 그림자, 오래된 나무껍질 같은 자연스러운 모습은 증상이 아닙니다.
- 이상이 보이지 않으면 visible_symptoms와 diagnoses를 빈 배열로 두세요.
- confidence "높음"은 벌레, 벌레집, 곰팡이, 갱도처럼 원인의 특징이 직접 보일 때만 쓰세요.
- 증상은 보이지만 원인이 여러 가지일 수 있으면 "보통", 추측이면 "낮음"입니다.
- 종까지 확실하지 않으면 "나무좀류", "진딧물류"처럼 넓은 이름을 쓰세요.
- diagnoses는 가능성이 높은 순서로 최대 2개만 쓰세요.
- {NO_PESTICIDE_RULE}

반드시 아래 JSON 형식으로만 답변하세요. 각 설명은 1~2문장으로 쓰세요:
{{
  "subject": "나무/식물/해충/기타 중 하나",
  "image_quality": "충분함/불충분함 중 하나",
  "detected_species": "사진에서 식별된 수종 (불확실하면 '불확실')",
  "visible_symptoms": ["사진에 실제로 보이는 증상"],
  "diagnoses": [
    {{
      "pest_name": "병해충명",
      "confidence": "높음/보통/낮음 중 하나",
      "evidence": "사진에서 보이는 근거",
      "treatment": "처치 방법"
    }}
  ]
}}
"""
    import re
    try:
        response = await anthropic_client.messages.create(
            model=settings.VISION_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            output_config={"effort": "medium"},
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "url", "url": image_url}},
                    {"type": "text", "text": prompt},
                ],
            }],
        )
        # 이 모델은 답변 앞에 thinking 블록이 올 수 있어 text 블록만 읽는다
        raw = "".join(b.text for b in response.content if b.type == "text").strip()
        raw = re.sub(r"```json|```", "", raw).strip()
        try:
            return _check_photo_result(_loads(raw))
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                try:
                    return _check_photo_result(_loads(m.group()))
                except json.JSONDecodeError:
                    pass
        return {"error": "AI 응답 파싱 실패", "image_url": image_url}
    except Exception as e:
        return {"error": f"AI 비전 진단 오류: {_ai_error(e)}", "image_url": image_url}


# ── Tool 3: get_pest_detail ──────────────────────────────────────────────────
async def get_pest_detail(
    pest_name: str,
    include_pesticide: bool = False,
) -> dict:
    """
    병해충 이름으로 상세 정보를 조회합니다. (생태, 피해 양상, 방제 방법, 발생 시기)

    Args:
        pest_name:         병해충 이름 (예: 솔잎혹파리, 밤나무혹벌, 미국흰불나방)
        include_pesticide: 수목용 등록 농약 목록 포함 여부
    """
    import re

    def _with_pesticides(result: dict) -> dict:
        if include_pesticide:
            result.update(pesticide_db.search(pest=pest_name))
            result["pesticide_note"] = pesticide_db.DISCLAIMER if result["pesticides"] else pesticide_db.NOT_FOUND
        return result

    prompt = f"""
한국의 수목 병해충 '{pest_name}'에 대해 아래 JSON 형식으로 정보를 제공하세요.
{NO_PESTICIDE_RULE}
(다른 설명 없이 JSON만 반환)

{{
  "pest_name": "{pest_name}",
  "category": "병 또는 해충",
  "host_trees": ["기주 수종1", "수종2"],
  "occurrence_months": [4, 5, 6],
  "damage_symptoms": "피해 증상 설명",
  "ecology": "생태 및 생활사",
  "control_method": "방제 방법",
  "prevention": "예방 방법"
}}
"""
    try:
        response = await anthropic_client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        raw = re.sub(r"```json|```", "", raw).strip()
        try:
            return _with_pesticides(_loads(raw))
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                try:
                    return _with_pesticides(_loads(m.group()))
                except json.JSONDecodeError:
                    pass
    except Exception:
        pass
    return {"pest_name": pest_name, "error": f"'{pest_name}' 정보를 가져오지 못했습니다."}


# ── Tool 4: get_seasonal_pest_alert ─────────────────────────────────────────
_KST = timezone(timedelta(hours=9))
_alert_cache: dict[tuple, dict] = {}  # (날짜, 월, 지역) → 결과. 같은 질문은 그날 결과를 재사용한다


async def get_seasonal_pest_alert(
    month: int = 0,
    region: str = "전국",
) -> dict:
    """
    현재 월/지역 기반으로 주의 병해충 목록과 예방 조치를 반환합니다.

    Args:
        month:  조회 월 (1~12, 0이면 현재 월 자동 적용)
        region: 지역명 (예: 서울, 경기, 전남)
    """
    now = datetime.now(_KST)
    if month == 0:
        month = now.month

    today, region = now.date(), region.strip() or "전국"
    key = (today, month, region)
    if key in _alert_cache:
        return _alert_cache[key]

    def _remember(result: dict) -> dict:
        for old in [k for k in _alert_cache if k[0] != today]:
            del _alert_cache[old]
        if len(_alert_cache) < 500:
            _alert_cache[key] = result
        return result

    prompt = f"""
한국의 수목 병해충 전문가로서 {month}월 {region} 지역에서
가장 주의해야 할 수목 병해충 3종을 JSON 형식으로 알려주세요.
각 항목은 한 문장, 예방 조치는 병해충마다 2개, 각각 20자 이내로 쓰세요.
{NO_PESTICIDE_RULE}
(다른 설명 없이 JSON만 반환)

{{
  "month": {month},
  "region": "{region}",
  "alert_level": "주의/경보/관심",
  "pests": [
    {{
      "pest_name": "병해충명",
      "target_trees": ["피해 수종"],
      "risk_level": "높음/보통/낮음",
      "description": "이달 발생 특성",
      "prevention_checklist": ["예방 조치1", "예방 조치2"]
    }}
  ],
  "monthly_tip": "이달의 수목 관리 핵심 포인트"
}}
"""
    import re
    try:
        response = await anthropic_client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text.strip()
        raw = re.sub(r"```json|```", "", raw).strip()
        try:
            return _remember(_loads(raw))
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                try:
                    return _remember(_loads(m.group()))
                except json.JSONDecodeError:
                    pass
        return {"error": "파싱 실패", "month": month, "region": region}
    except Exception as e:
        return {"error": f"AI 오류: {_ai_error(e)}", "month": month, "region": region}
