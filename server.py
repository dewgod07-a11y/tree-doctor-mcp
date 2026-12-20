"""
🌳 나무의사 MCP 서버 (Tree Doctor MCP Server)
카카오 PlayMCP 등록용 메인 서버 파일

실행 방법:
  pip install -r requirements.txt
  python server.py
"""

from mcp.server.fastmcp import FastMCP
from tools.diagnosis import (
    diagnose_tree_disease,
    diagnose_tree_disease_by_image,
    get_pest_detail,
    get_seasonal_pest_alert,
)
from tools.hospital import (
    find_tree_hospital_nearby,
)
from tools.prescription import (
    get_treatment_prescription,
    search_approved_pesticide,
    get_tree_species_info,
)

# ── MCP 서버 인스턴스 생성 ─────────────────────────────────────
mcp = FastMCP(
    name="나무의사 MCP",
    instructions=(
        "수목 병해충 진단, 계절별 주의 병해충, 처치 방법과 수목용 등록 농약, "
        "수종 정보, 나무병원 찾기 기능을 제공합니다."
    ),
)

# ── 카테고리별 Tool 등록 ───────────────────────────────────────
# 🔬 병해충 진단 (4개)
mcp.tool()(diagnose_tree_disease)
mcp.tool()(diagnose_tree_disease_by_image)
mcp.tool()(get_pest_detail)
mcp.tool()(get_seasonal_pest_alert)

# 🏥 나무병원 찾기 (1개)
mcp.tool()(find_tree_hospital_nearby)

# 💊 수목 처방 DB (3개)
mcp.tool()(get_treatment_prescription)
mcp.tool()(search_approved_pesticide)
mcp.tool()(get_tree_species_info)

# 일정·이력·카카오톡 알림(tools/schedule.py)은 미완성이라 등록하지 않는다.
# 공개 전 필요: 영구 저장소, 사용자별 기록 구분, 카카오 OAuth 토큰


# ── 실행 ──────────────────────────────────────────────────────
if __name__ == "__main__":
    # 로컬 테스트: stdio 모드
    # 클라우드 배포: transport="sse" 로 변경
    mcp.run(transport="stdio")
