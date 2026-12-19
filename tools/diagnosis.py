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
async def diagnose_tree_disease_by_image(
    image_url: str,
    tree_species: str = "모름",
    location: str = "",
) -> dict:
    """
    사용자가 실제 사진 URL을 직접 제공한 경우에만 사용합니다.
    증상을 텍스트로 설명하는 경우는 diagnose_tree_disease를 사용하세요.
    image_url은 절대 임의로 생성하거나 예시 URL을 사용하지 마세요.

    Args:
        image_url:    사용자가 제공한 수목 사진 URL (반드시 실제 URL이어야 함)
        tree_species: 수종명 (모를 경우 '모름' 입력)
        location:     촬영 위치 (예: 서울 여의도)
    """
    prompt = f"""
당신은 대한민국 산림청 공인 나무의사입니다.
첨부된 수목 사진을 보고 병해충 여부를 진단하세요.

알려진 수종: {tree_species}
촬영 위치: {location if location else '미입력'}

{NO_PESTICIDE_RULE}

반드시 아래 JSON 형식으로만 답변하세요:
{{
  "detected_species": "사진에서 식별된 수종",
  "visible_symptoms": ["관찰된 증상1", "관찰된 증상2"],
  "diagnoses": [
    {{
      "pest_name": "병해충명",
      "confidence": "높음/보통/낮음",
      "description": "설명",
      "treatment": "처치 방법"
    }}
  ],
  "image_quality": "진단에 충분함/불충분함",
  "recommendation": "전문가 방문 권고 여부 및 이유"
}}
"""
    import re
    try:
        response = await anthropic_client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "url", "url": image_url}},
                    {"type": "text", "text": prompt},
                ],
            }],
        )
        raw = response.content[0].text.strip()
        raw = re.sub(r"```json|```", "", raw).strip()
        try:
            return _loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                try:
                    return _loads(m.group())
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
    from datetime import datetime
    if month == 0:
        month = datetime.now().month

    prompt = f"""
한국의 수목 병해충 전문가로서 {month}월 {region} 지역에서
주의해야 할 수목 병해충을 JSON 형식으로 알려주세요.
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
      "prevention_checklist": ["예방 조치1", "예방 조치2", "예방 조치3"]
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
            return _loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.DOTALL)
            if m:
                try:
                    return _loads(m.group())
                except json.JSONDecodeError:
                    pass
        return {"error": "파싱 실패", "month": month, "region": region}
    except Exception as e:
        return {"error": f"AI 오류: {_ai_error(e)}", "month": month, "region": region}
