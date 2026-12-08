"""
Tree Doctor MCP Server for Kakao PlayMCP
"""

import os
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from tools.diagnosis import (
    diagnose_tree_disease,
    diagnose_tree_disease_by_image,
    get_pest_detail,
    get_seasonal_pest_alert,
)
from tools.hospital import find_tree_hospital_nearby
from tools.prescription import (
    get_treatment_prescription,
    search_approved_pesticide,
    get_tree_species_info,
)
from tools.schedule import (
    create_tree_care_schedule,
    get_tree_care_history,
    send_care_reminder_to_kakao,
)

# 배포 확인용 버전 문자열 (코드 변경 시 갱신 → /health 로 반영 여부 확인)
APP_VERSION = "2026-12-08-env-check"

# 키 전달 진단용 (임시): 값은 절대 노출하지 않고 이름/존재 여부만 표시
_ENV_HINTS = ("KAKAO", "ANTHROPIC", "API", "KEY", "SECRET", "TOKEN")
_SECRET_DIRS = ("/run/secrets", "/var/run/secrets", "/etc/secrets", "/secrets", "/app/secrets")


def _env_diagnostics() -> dict:
    names = sorted(n for n in os.environ if any(h in n.upper() for h in _ENV_HINTS))
    files = {}
    for d in _SECRET_DIRS:
        try:
            files[d] = sorted(os.listdir(d))[:30]
        except OSError:
            pass
    return {
        "key_env_names": names,
        "KAKAO_REST_API_KEY_set": bool(os.environ.get("KAKAO_REST_API_KEY", "").strip()),
        "ANTHROPIC_API_KEY_set": bool(os.environ.get("ANTHROPIC_API_KEY", "").strip()),
        "dotenv_file_exists": os.path.exists(".env"),
        "secret_dirs": files,
    }

# ── MCP 서버 인스턴스 ─────────────────────────────────────────────
mcp = FastMCP(
    name="tree-doctor-mcp",
    instructions=(
        "수목 병해충 진단, 나무병원 찾기, 수목 처방 조회, "
        "수목 관리 일정 기록 기능을 제공합니다."
    ),
    host="0.0.0.0",
    port=int(os.environ.get("PORT", 8000)),
    stateless_http=True,
)

# ── Health check (Railway / PlayMCP 연결 확인용) ──────────────────
@mcp.custom_route("/", methods=["GET"])
async def root(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "service": "tree-doctor-mcp", "version": APP_VERSION})


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok", "version": APP_VERSION, "env": _env_diagnostics()})


# ── Tool 등록 ─────────────────────────────────────────────────────
mcp.tool()(diagnose_tree_disease)
mcp.tool()(diagnose_tree_disease_by_image)
mcp.tool()(get_pest_detail)
mcp.tool()(get_seasonal_pest_alert)

mcp.tool()(find_tree_hospital_nearby)

mcp.tool()(get_treatment_prescription)
mcp.tool()(search_approved_pesticide)
mcp.tool()(get_tree_species_info)

mcp.tool()(create_tree_care_schedule)
mcp.tool()(get_tree_care_history)
mcp.tool()(send_care_reminder_to_kakao)

# ── ASGI app (uvicorn main:app 으로 실행) ─────────────────────────
app = mcp.streamable_http_app()

if __name__ == "__main__":
    mcp.run(transport="streamable-http")

