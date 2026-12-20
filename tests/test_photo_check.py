"""사진 진단 결과 거르기 테스트 (실행: python -m pytest tests/test_photo_check.py)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.diagnosis import _check_photo_result


def _result(subject="나무", quality="충분함", symptoms=("구멍",), confidence="높음"):
    return _check_photo_result({
        "subject": subject, "image_quality": quality, "visible_symptoms": list(symptoms),
        "diagnoses": [{"pest_name": "나무좀류", "confidence": confidence}],
    })


def test_names_a_pest_only_when_photo_and_confidence_are_good():
    assert _result()["status"] == "의심 병해충 있음" and _result()["diagnoses"]
    assert _result(confidence="보통")["diagnoses"]


def test_withholds_the_pest_name_otherwise():
    for kwargs, status in (
        ({"subject": "기타"}, "나무 사진 아님"),
        ({"quality": "불충분함"}, "재촬영 필요"),
        ({"symptoms": ()}, "뚜렷한 이상 없음"),
        ({"confidence": "낮음"}, "판단 보류"),
    ):
        result = _result(**kwargs)
        assert result["status"] == status and result["diagnoses"] == [], kwargs


def test_missing_or_malformed_fields_do_not_name_a_pest():
    assert _check_photo_result({})["diagnoses"] == []
    assert _check_photo_result({"subject": "나무", "image_quality": "충분함", "visible_symptoms": ["x"], "diagnoses": ["나무좀"]})["diagnoses"] == []
