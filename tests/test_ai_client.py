"""호출 한도·답변 재사용·입력 제한 테스트. 실제 AI는 호출하지 않는다. (실행: python -m pytest tests/test_ai_client.py)"""
import asyncio
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from tools import ai_client, diagnosis, prescription


def _with_fake_ai(run, limit=3, text='{"a": 1}'):
    """가짜 AI와 작은 한도로 run(calls)을 실행하고 원래대로 되돌린다."""
    calls = []

    async def create(**kwargs):
        calls.append(kwargs)
        await asyncio.sleep(0)
        return SimpleNamespace(content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=text)])

    saved = ai_client.anthropic_client, settings.AI_DAILY_LIMIT
    ai_client.anthropic_client = SimpleNamespace(messages=SimpleNamespace(create=create))
    settings.AI_DAILY_LIMIT = limit
    ai_client._Today.day = None
    try:
        asyncio.run(run(calls))
    finally:
        ai_client.anthropic_client, settings.AI_DAILY_LIMIT = saved
        ai_client._Today.day = None


def test_limit_holds_for_simultaneous_requests():
    async def run(calls):
        results = await asyncio.gather(*[prescription.get_tree_species_info(f"나무{i}") for i in range(10)])
        assert len(calls) == 3
        assert sum("한도" in r.get("error", "") for r in results) == 7
    _with_fake_ai(run)


def test_every_ai_tool_is_limited_and_free_tools_still_work():
    async def run(calls):
        for r in await asyncio.gather(
            diagnosis.diagnose_tree_disease("소나무", "잎이 마름"),
            diagnosis.diagnose_tree_disease_by_image("https://example.com/a.jpg"),
            diagnosis.get_pest_detail("응애"),
            diagnosis.get_seasonal_pest_alert(5),
            prescription.get_treatment_prescription("응애", "소나무"),
            prescription.get_tree_species_info("소나무"),
        ):
            assert "한도" in r["error"]
        assert calls == []
        assert (await prescription.search_approved_pesticide("솔잎혹파리"))["total_count"] > 0
    _with_fake_ai(run, limit=0)


def test_repeated_question_is_answered_without_a_new_call():
    async def run(calls):
        first = await prescription.get_tree_species_info("소나무")
        first["a"] = "changed by caller"
        assert (await prescription.get_tree_species_info("소나무"))["a"] == 1
        assert len(calls) == 1
    _with_fake_ai(run)


def test_count_resets_on_a_new_day():
    async def run(calls):
        await prescription.get_tree_species_info("소나무")
        assert "한도" in (await prescription.get_tree_species_info("잣나무"))["error"]
        ai_client._Today.day = date(2000, 1, 1)
        assert "error" not in await prescription.get_tree_species_info("잣나무")
    _with_fake_ai(run, limit=1)


def test_long_input_is_rejected_before_calling():
    async def run(calls):
        assert "너무 깁니다" in (await diagnosis.diagnose_tree_disease("소나무", "가" * 501))["error"]
        assert "너무 깁니다" in (await diagnosis.diagnose_tree_disease(tree_species="소나무", symptoms="가" * 501))["error"]
        assert calls == []
    _with_fake_ai(run)


def test_unreadable_answer_is_an_error_and_not_reused():
    async def run(calls):
        for _ in range(2):
            assert "error" in await prescription.get_tree_species_info("소나무")
        assert len(calls) == 2
    _with_fake_ai(run, text="죄송합니다")
