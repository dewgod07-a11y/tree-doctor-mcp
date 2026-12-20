from __future__ import annotations
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _env_key(name: str) -> str:
    """API 키 환경변수를 읽고 흔한 입력 실수(앞뒤 공백·줄바꿈, 감싼 따옴표, 중간 공백)를 정리."""
    value = (os.getenv(name) or "").strip()
    while len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'`":
        value = value[1:-1].strip()
    return "".join(value.split())


def key_problem(name: str, value: str) -> str | None:
    """키가 비었거나 플레이스홀더(비ASCII)이면 사유를 반환."""
    if not value:
        return f"{name} 환경변수가 설정되지 않았습니다."
    if not value.isascii() or value.startswith("여기에"):
        return f"{name} 가 플레이스홀더 값입니다. 실제 API 키로 교체하세요."
    return None


@dataclass
class Settings:
    DATA_GO_KR_API_KEY: str = os.getenv("DATA_GO_KR_API_KEY", "")
    TREE_HOSPITAL_API_KEY: str = os.getenv("TREE_HOSPITAL_API_KEY", "")
    FORESTRY_API_BASE: str = "https://openapi.forest.go.kr/openapi/service"
    TREE_HOSPITAL_API_BASE: str = "https://apis.data.go.kr/1400000/treeHospitalInfoService"
    KNA_API_BASE: str = "https://openapi.kna.go.kr/openapi/service"
    KAKAO_REST_API_KEY: str = _env_key("KAKAO_REST_API_KEY")
    KAKAO_MAP_API_KEY: str = _env_key("KAKAO_MAP_API_KEY")
    KAKAO_MAP_API_BASE: str = "https://dapi.kakao.com/v2/local"
    ANTHROPIC_API_KEY: str = _env_key("ANTHROPIC_API_KEY")
    CLAUDE_MODEL: str = "claude-haiku-5-5"
    TEXT_EFFORT: str = "low"
    VISION_EFFORT: str = "medium"
    AI_MAX_TOKENS: int = 8000  # 짧으면 JSON 응답이 중간에 잘려 해석에 실패함
    AI_DAILY_LIMIT: int = int(os.getenv("AI_DAILY_LIMIT", "200"))  # 하루 AI 호출 한도 (비용 보호)
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))
    DEBUG: bool = False
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./tree_doctor.db")


settings = Settings()
