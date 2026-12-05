"""MCP 서버를 stdio로 띄워 도구 목록 확인 + 판정 도구 호출."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


async def main():
    params = StdioServerParameters(command=sys.executable, args=["-X", "utf8", str(ROOT / "mcp_server.py")],
                                   cwd=str(ROOT))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("tools:", [t.name for t in tools.tools])
            stmt = json.loads((ROOT / "samples" / "s2_gogi.json").read_text(encoding="utf-8"))
            res = await s.call_tool("judge_statement", {"statement": stmt, "save_history": False})
            c = res.structured_content or json.loads(res.content[0].text)
            if "result" in c and "headline" not in c:
                c = c["result"]
            print("compact headline:", c["headline"])
            assert all("ask_supplier" in ln for ln in c["lines"] if ln["verdict"] in ("비쌈", "조금 비쌈") and ln.get("over_pct", 0) >= 5)
            res = await s.call_tool("judge_statement", {"statement": stmt, "save_history": False, "detail": True})
            data = res.structured_content or json.loads(res.content[0].text)
            if "result" in data and "summary" not in data:
                data = data["result"]
            print("summary:", json.dumps(data["summary"], ensure_ascii=False))
            print("origin board:\n" + data["origin_board"]["board_text"])
            res = await s.call_tool("market_price", {"item": "대파", "day": "2026-11-27"})
            d = res.structured_content or json.loads(res.content[0].text)
            print("market_price 대파:", json.dumps(d, ensure_ascii=False)[:400])


asyncio.run(main())
