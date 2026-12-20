"""
tools/ai_client.py
AI 호출 공통 처리: 하루 호출 한도, 같은 질문의 답 재사용, 입력 길이 제한, JSON 해석

AI를 쓰는 도구는 모두 @ai_tool 을 붙이고 ask_json() 으로만 호출한다.
서버 주소는 인증 없이 열려 있으므로, 이 파일을 거치지 않는 호출은 비용 한도가 적용되지 않는다.
"""
from __future__ import annotations
import copy
import functools
import json
import re
from datetime import date, datetime, timedelta, timezone

from anthropic import AsyncAnthropic, BadRequestError

from config.settings import key_problem, settings
from tools.pesticide_db import scrub

anthropic_client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

KST = timezone(timedelta(hours=9))
MAX_INPUT_CHARS = 500
MAX_URL_CHARS = 2000
_CACHE_SIZE = 1000


class AIError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류"""


class _Today:
    """오늘(한국 시간)의 호출 수와 답변. 메모리에만 있어 서버를 재시작하면 초기화된다."""
    day: date | None = None
    calls = 0
    answers: dict[str, object] = {}


def _today() -> type[_Today]:
    now = datetime.now(KST).date()
    if _Today.day != now:
        _Today.day, _Today.calls, _Today.answers = now, 0, {}
    return _Today


def usage() -> dict:
    return {"ai_calls_today": _today().calls, "ai_daily_limit": settings.AI_DAILY_LIMIT}


def _parse(raw: str):
    raw = re.sub(r"```json|```", "", raw).strip()
    for text in (raw, *(m.group() for m in [re.search(r"\{.*\}", raw, re.DOTALL)] if m)):
        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(result, dict) and result:
            return result
    raise AIError("AI 답변을 해석하지 못했습니다. 잠시 후 다시 시도해주세요.")


async def ask_json(prompt: str, image_url: str = "") -> dict:
    """AI에게 묻고 JSON 답변을 dict로 돌려준다. 약제명이 든 문장은 제거한다."""
    today = _today()
    key = f"{image_url}\n{prompt}"
    if key in today.answers:
        return copy.deepcopy(today.answers[key])
    if today.calls >= settings.AI_DAILY_LIMIT:
        raise AIError(
            "오늘 AI 사용량이 한도에 도달했습니다. 내일 다시 이용해주세요. "
            "등록 농약 검색과 나무병원 찾기는 계속 이용할 수 있습니다."
        )
    today.calls += 1  # 동시에 들어온 요청도 한도를 넘지 않도록 호출 전에 센다

    content: list = [{"type": "text", "text": prompt}]
    if image_url:
        content.insert(0, {"type": "image", "source": {"type": "url", "url": image_url}})
    try:
        response = await anthropic_client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=settings.AI_MAX_TOKENS,
            output_config={"effort": settings.VISION_EFFORT if image_url else settings.TEXT_EFFORT},
            messages=[{"role": "user", "content": content}],
        )
    except BadRequestError as e:
        if image_url and "download" in str(e):
            raise AIError("사진을 내려받을 수 없습니다. 다른 사이트의 사진 주소를 쓰거나 증상을 글로 설명해주세요.") from e
        raise AIError(f"AI 오류: {e}") from e
    except Exception as e:
        problem = key_problem("ANTHROPIC_API_KEY", settings.ANTHROPIC_API_KEY)
        raise AIError(f"AI 오류: {e}" + (f" ({problem})" if problem else "")) from e

    # 답변 앞에 thinking 블록이 올 수 있어 text 블록만 읽는다
    result = scrub(_parse("".join(b.text for b in response.content if b.type == "text")))
    if len(today.answers) < _CACHE_SIZE:
        today.answers[key] = copy.deepcopy(result)
    return result


def ai_tool(fn):
    """입력이 지나치게 길면 거절하고, AIError를 {"error": ...} 결과로 바꾼다."""
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        for name, value in [*zip(fn.__code__.co_varnames, args), *kwargs.items()]:
            limit = MAX_URL_CHARS if name == "image_url" else MAX_INPUT_CHARS
            if isinstance(value, str) and len(value) > limit:
                return {"error": f"입력이 너무 깁니다. {name}은(는) {limit}자 이내로 줄여주세요."}
        try:
            return await fn(*args, **kwargs)
        except AIError as e:
            return {"error": str(e)}
    return wrapper
