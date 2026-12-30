"""빌더에 호스팅하는 MCP 서버 전용 진입점 (Dockerfile이 이것을 띄운다).

웹 화면(server.py)은 Render에서 따로 돈다. 이 진입점은 MCP 도구(/mcp)와 상태 확인(/api/health)만 열고,
외부 모델 API나 플랫폼 밖 주소로 데이터를 보내지 않는다. (사진 판독·상담용 napum/agent.py, napum/ocr.py, napum/chat.py를 불러오지 않음)

실행: uvicorn mcp_app:app --host 0.0.0.0 --port 8000
"""
import contextlib
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from starlette.applications import Starlette  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402

import mcp_server  # noqa: E402
from napum.catalog import ITEMS, match_item  # noqa: E402
from napum.config import DEFAULT_MARKET, DEFAULT_REGION, RULES  # noqa: E402
from napum.refs import retail, wholesale_auction, wholesale_mid  # noqa: E402
from napum.trends import weekly_brief  # noqa: E402

mcp_app = mcp_server.mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True,
                                             json_response=True, host="0.0.0.0")


def _warmup():
    """켜질 때 자주 쓰는 공공 시세를 미리 불러 캐시를 채운다."""
    try:
        d = date.today()
        weekly_brief(d)
        for name in ["대파", "양파", "깐마늘", "계란"]:
            key = match_item(name)
            if key:
                it = ITEMS[key]
                wholesale_auction(it, d, DEFAULT_MARKET)
                wholesale_mid(it, d, DEFAULT_REGION)
                retail(it, d, DEFAULT_REGION)
    except Exception as e:  # 미리 불러오기는 실패해도 서버는 계속 뜬다
        print("warmup 실패:", e)


@contextlib.asynccontextmanager
async def lifespan(app):
    if os.environ.get("WARMUP", "1") == "1":
        import threading
        threading.Thread(target=_warmup, daemon=True).start()
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


async def health(request):
    return JSONResponse({"ok": True, "items": len(ITEMS), "rules": RULES,
                         "tools": len(await mcp_server.mcp.list_tools())})


app = Starlette(routes=[Route("/api/health", health), Mount("/", mcp_app)], lifespan=lifespan)
