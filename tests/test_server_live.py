"""떠 있는 서버(기본 http://127.0.0.1:8765)에 REST·MCP 요청을 보내 전체 흐름을 확인한다.
가게를 새로 등록하고 8월 → 11월(A식자재) + 11월(C마트) 명세서를 판정한 뒤 분석 기능을 호출한다.
"""
import asyncio
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
ROOT = Path(__file__).resolve().parent.parent
FAIL = []


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + urllib.parse.quote(path, safe="/?=&-"), data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if r.headers.get_content_type() == "application/json" else raw)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def check(name, cond, info=""):
    print(("OK  " if cond else "FAIL"), name, info)
    if not cond:
        FAIL.append(name)


s, b = call("GET", "/api/health"); check("health", s == 200, b.get("items"))
s, b = call("GET", "/"); check("web index", s == 200 and b"app.js" in b)
s, b = call("GET", "/assets/app.js"); check("web assets", s == 200)
s, b = call("GET", "/api/samples"); check("samples", s == 200 and len(b["samples"]) == 2)
s, b = call("POST", "/api/demo"); check("demo store", s == 200 and len(b["results"]) == 4, b.get("store", "")[:8] + "…")
s, b = call("POST", "/api/stores", {"name": "샘플 한식당", "region": "서울"}); key = b["store"]
check("store create", s == 200 and key.startswith("st_"), key[:8] + "…")
s, b = call("GET", "/api/stores/없는가게/results"); check("unknown store 404", s == 404)

ids = []
for f in ["s0_hansik_august.json", "s3_hansik_other.json", "s1_hansik.json"]:
    stmt = json.loads((ROOT / "samples" / f).read_text(encoding="utf-8"))
    stmt["store"] = key
    stmt.pop("statement_id", None)
    s, res = call("POST", "/api/statements/judge", stmt)
    check(f"judge {f}", s == 200, f"{res['summary']['counts']} 더낸돈 {res['summary']['overpay_estimate']:,}")
    ids.append(res["id"])
s, b = call("GET", f"/r/{ids[-1]}"); check("report html", s == 200 and len(b) > 10000)
conf = [x.get("confidence") for x in res["results"]]
check("confidence", any(conf), conf)
s, b = call("GET", f"/api/stores/{key}/results"); check("store results", s == 200 and len(b["results"]) == 3)
s, b = call("GET", f"/api/stores/{key}/suppliers?month=2026-11")
check("supplier scores", s == 200, [(x["supplier"], x["grade"], x["overpay_rate_pct"]) for x in b["suppliers"]])
s, b = call("GET", f"/api/stores/{key}/report?month=2026-11")
check("monthly report", s == 200, f"{b['statements']}장 {b['total']:,}원 더낸돈 {b['overpay_estimate']:,} top={b['top_overpaid'][0]['item'] if b['top_overpaid'] else None}")
s, b = call("GET", f"/api/stores/{key}/compare?item=식용유")
check("compare suppliers", s == 200 and len(b["by_supplier"]) >= 2, [(x["supplier"], x["unit_price"]) for x in b["by_supplier"]])
s, b = call("GET", f"/api/stores/{key}/history?item=식용유&spec=18L"); check("history", s == 200 and len(b["history"]) >= 3)

menu = {"price": 9000, "ingredients": [{"name": "대파", "qty": 30, "unit": "g"}, {"name": "양파", "qty": 80, "unit": "g"},
                                       {"name": "식용유", "qty": 30, "unit": "ml"}, {"name": "계란", "qty": 2, "unit": "개"},
                                       {"name": "쌀", "qty": 120, "unit": "g"}, {"name": "깐마늘", "qty": 10, "unit": "g"}]}
s, b = call("PUT", f"/api/stores/{key}/menus/계란볶음밥?day=2026-11-27", menu)
check("menu cost", s == 200 and b["cost"] > 0, f"원가 {b['cost']}원 원가율 {b['cost_ratio_pct']}% {b['status']} 누락 {b['missing']} 변화 {b['cost_change_pct']}%")
s, b = call("GET", f"/api/stores/{key}/menus?day=2026-11-27"); check("menu list", s == 200 and len(b["menus"]) == 1)
s, b = call("GET", "/api/trends/양파/long?day=2026-11-30"); check("long trend", s == 200 and b.get("available"), b.get("headline"))
s, b = call("GET", "/api/trends/대파?day=2026-11-27&days=28"); check("trend", s == 200 and len(b["dates"]) > 10)
s, b = call("GET", "/api/brief?day=2026-11-27"); check("brief", s == 200 and b["tips"], b["tips"][:1])
s, b = call("GET", "/api/trace/002197595723"); check("trace", s == 200 and b["grade"] == "1++")
s, b = call("GET", "/api/trace/abc"); check("trace bad format 400", s == 400)
s, b = call("POST", "/api/statements/judge", {"store": key, "date": "2026-11-27", "lines": [{"name": "대파", "unit_price": 0}]})
check("validation 422", s == 422)


async def mcp_check():
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    async with streamable_http_client(BASE + "/mcp") as streams:
        async with ClientSession(streams[0], streams[1]) as sess:
            await sess.initialize()
            tools = [t.name for t in (await sess.list_tools()).tools]
            check("mcp tools", len(tools) == 8 and "purchase_history" not in tools, tools)
            out = await sess.call_tool("long_term_trend", {"item": "쌀", "day": "2026-11-30"})
            d = out.structured_content or json.loads(out.content[0].text)
            check("mcp long_term_trend", d.get("available"), d.get("headline"))

asyncio.run(mcp_check())
print("\n결과:", "전부 통과" if not FAIL else f"실패 {FAIL}")
