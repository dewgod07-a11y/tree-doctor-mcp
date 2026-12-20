"""
Tree Doctor MCP Server for Kakao PlayMCP
"""

import os
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from tools.ai_client import usage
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

# 배포 확인용 버전 문자열 (코드 변경 시 갱신 → /health 로 반영 여부 확인)
APP_VERSION = "2026-12-20-usage-limit"

# ── MCP 서버 인스턴스 ─────────────────────────────────────────────
mcp = FastMCP(
    name="tree-doctor-mcp",
    instructions=(
        "수목 병해충 진단, 계절별 주의 병해충, 처치 방법과 수목용 등록 농약, "
        "수종 정보, 나무병원 찾기 기능을 제공합니다."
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
    return JSONResponse({"status": "ok", "version": APP_VERSION, **usage()})


# ── Tool 등록 ─────────────────────────────────────────────────────
mcp.tool()(diagnose_tree_disease)
mcp.tool()(diagnose_tree_disease_by_image)
mcp.tool()(get_pest_detail)
mcp.tool()(get_seasonal_pest_alert)

mcp.tool()(find_tree_hospital_nearby)

mcp.tool()(get_treatment_prescription)
mcp.tool()(search_approved_pesticide)
mcp.tool()(get_tree_species_info)

# 일정·이력·카카오톡 알림(tools/schedule.py)은 미완성이라 등록하지 않는다.
# 공개 전 필요: 영구 저장소, 사용자별 기록 구분, 카카오 OAuth 토큰

# ── ASGI app (uvicorn main:app 으로 실행) ─────────────────────────
app = mcp.streamable_http_app()

if __name__ == "__main__":
    mcp.run(transport="streamable-http")

