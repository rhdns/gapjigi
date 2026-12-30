"""웹 화면용 REST API + MCP(/mcp)를 한 서버로 띄운다.

실행: python -m uvicorn server:app --host 0.0.0.0 --port 8000
문서: http://localhost:8000/docs  (자동 생성 API 문서)

가게 자료(판정 목록·구매 이력·리포트·메뉴)는 가게 키(st_로 시작, 추측 불가)를 아는 사람만 볼 수 있다.
판정 결과 하나는 결과 ID(추측 불가) 링크로 공유한다.
"""
import contextlib
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from fastapi.staticfiles import StaticFiles  # noqa: E402

from fastapi import FastAPI, File, HTTPException, Query, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import HTMLResponse, StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import mcp_server  # noqa: E402
from mcp_server import Ingredient, Menu, Statement  # noqa: E402
from napum import agent, history, insights, limits, stores  # noqa: E402
from napum.catalog import ITEMS, match_item  # noqa: E402
from napum.config import DEFAULT_MARKET, DEFAULT_REGION, RULES  # noqa: E402
from napum.meat import lookup_trace  # noqa: E402
from napum.menu import COST_RULES, menu_cost  # noqa: E402
from napum.refs import retail, wholesale_auction, wholesale_mid  # noqa: E402
from napum.report_html import render_html  # noqa: E402
from napum.statement import judge_statement, judge_statement_iter  # noqa: E402
from napum.store import list_results, load_result, save_result  # noqa: E402
from napum.trends import board, long_term, price_trend, weekly_brief  # noqa: E402

MAX_IMAGE = 10 * 1024 * 1024
mcp_app = mcp_server.mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True,
                                             json_response=True, host="0.0.0.0")


def _warmup():
    """서버가 켜지면 자주 쓰는 시세를 미리 불러 캐시를 채운다 (무료 서버는 잠들면 캐시가 지워진다)."""
    try:
        d = date.today()
        board(d)
        weekly_brief(d)
        for name in ["깐마늘", "계란", "생물고등어", "청양고추", "쌀"]:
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


app = FastAPI(title="납품 명세서 판정 API", version="1.1", lifespan=lifespan,
              description="식당 식자재 거래명세서를 공공 데이터로 검산한다. 웹 화면은 이 API만 호출하면 된다.")
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])


def _day(s: str | None) -> date:
    try:
        return date.fromisoformat(s) if s else date.today()
    except ValueError:
        raise HTTPException(400, "날짜는 YYYY-MM-DD 형식이어야 합니다")


def _store(key: str) -> dict:
    s = stores.get_store(key)
    if not s:
        raise HTTPException(404, "등록되지 않은 가게 키입니다. POST /api/stores 로 먼저 등록하세요")
    return s


def _item_key(item: str) -> str:
    key = match_item(item)
    if not key:
        raise HTTPException(404, "공공 시세가 있는 품목이 아닙니다")
    return key


# ---------------- 기본 ----------------
@app.get("/api/health")
def health():
    return {"ok": True, "items": len(ITEMS), "rules": RULES, "menu_rules": COST_RULES,
            "ai": agent.enabled()}  # False면 화면이 사진 읽기·물어보기를 숨긴다


class NewStore(BaseModel):
    name: str = Field(min_length=1, max_length=50, description="가게 이름 (화면 표시용)")
    region: str = Field(DEFAULT_REGION, description="시세 지역")


@app.post("/api/stores", summary="가게 등록 → 가게 키 발급 (브라우저에 저장해 두고 모든 요청에 사용)")
def create_store(body: NewStore):
    return stores.create_store(body.name, body.region)


@app.get("/api/stores/{store}", summary="가게 정보")
def get_store(store: str):
    return _store(store)


# ---------------- 명세서 ----------------
def _sniff_image(data: bytes) -> str | None:
    """파일 앞부분으로 실제 형식을 본다 (브라우저가 붙인 형식이 틀려도 판독되게)."""
    if data[:3] == bytes.fromhex("ffd8ff"):
        return "image/jpeg"
    if data[:8] == bytes.fromhex("89504e470d0a1a0a"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


@app.post("/api/statements/read", summary="명세서 사진 → 품목표 (확인 화면용)")
def read_photo(image: UploadFile = File(...)):
    data = image.file.read()
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "사진은 10MB 이하로 올려 주세요")
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(415, "이미지 파일만 올릴 수 있어요")
    if not agent.enabled():
        raise HTTPException(503, "지금은 사진 읽기를 쓸 수 없어요. 직접 입력해 주세요")
    if not limits.take("ocr"):
        raise HTTPException(429, "오늘 사진 읽기 횟수를 다 썼어요. 예시 명세서로 확인해 보세요")
    from napum.ocr import read_statement_image
    res = read_statement_image(data, _sniff_image(data) or image.content_type)
    if not res["ok"]:
        raise HTTPException(502, res["error"])
    return res


@app.post("/api/statements/judge", summary="확인된 품목표 판정 → 결과 + 공유 링크")
def judge(statement: Statement, save_history: bool = True):
    s = _store(statement.store)
    stmt = statement.model_dump()
    stmt["store_name"] = s["name"]
    stmt["region"] = statement.region or s["region"]
    stmt["date"] = _day(stmt.get("date")).isoformat()
    if not stmt.get("statement_id"):
        stmt["statement_id"] = f"{stmt['supplier']}|{stmt['date']}|{len(stmt['lines'])}|{sum(l['unit_price'] * l['qty'] for l in stmt['lines']):.0f}"
    _day(stmt["date"])
    res = judge_statement(stmt, save=save_history)
    res["rules"] = RULES
    rid = save_result(res)
    res.update(id=rid, report_url=f"/r/{rid}")
    return res


@app.post("/api/statements/judge/stream", summary="판정을 줄마다 실시간으로 (NDJSON: line… → done)")
def judge_stream(statement: Statement, save_history: bool = True):
    s = _store(statement.store)
    stmt = statement.model_dump()
    stmt["store_name"] = s["name"]
    stmt["region"] = statement.region or s["region"]
    stmt["date"] = _day(stmt.get("date")).isoformat()
    if not stmt.get("statement_id"):
        stmt["statement_id"] = f"{stmt['supplier']}|{stmt['date']}|{len(stmt['lines'])}|{sum(l['unit_price'] * l['qty'] for l in stmt['lines']):.0f}"
    _day(stmt["date"])

    def gen():
        try:
            for kind, *p in judge_statement_iter(stmt, save=save_history):
                if kind == "line":
                    i, r = p
                    yield json.dumps({"type": "line", "i": i, "total": len(stmt["lines"]), "name": r["line"]["name"],
                                      "verdict": r["verdict"], "reason": r.get("reason"), "steps": r.get("steps")},
                                     ensure_ascii=False) + "\n"
                else:
                    res = p[0]
                    res["rules"] = RULES
                    rid = save_result(res)
                    yield json.dumps({"type": "done", "id": rid, "summary": res["summary"]}, ensure_ascii=False) + "\n"
        except Exception as e:  # 스트림 중간 오류도 화면에 알린다
            yield json.dumps({"type": "error", "detail": f"판정 중 오류: {e}"}, ensure_ascii=False) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson")


class ChatMsg(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=4000)


class ChatReq(BaseModel):
    store: str | None = None
    messages: list[ChatMsg] = Field(min_length=1, max_length=20)


@app.post("/api/chat", summary="물어보기: 빌더의 값지기 에이전트가 답한다")
def chat(req: ChatReq):
    if not agent.enabled():
        raise HTTPException(503, "지금은 물어보기를 쓸 수 없어요")
    if not limits.take("chat"):
        raise HTTPException(429, "오늘 물어보기 횟수를 다 썼어요. 내일 다시 물어봐 주세요")
    from napum.chat import ask
    r = ask([m.model_dump() for m in req.messages], req.store)
    if not r["ok"]:
        raise HTTPException(502, r["error"])
    return r


_REMOTE_CACHE: dict[str, dict] = {}


def _mcp_post(url: str, payload: dict, headers: dict, timeout=40):
    """MCP Streamable HTTP로 JSON-RPC 한 건을 보낸다 → (응답 JSON 또는 None, 응답 헤더)."""
    import urllib.request
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers}
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        txt = resp.read().decode("utf-8")
        rh = {k.lower(): v for k, v in resp.headers.items()}
    if not txt.strip():
        return None, rh
    if not txt.lstrip().startswith("{"):  # SSE로 오면 data: 줄만 꺼낸다
        txt = next(l[5:].strip() for l in txt.splitlines() if l.startswith("data:"))
    return json.loads(txt), rh


def _remote_result(rid: str):
    """빌더에서 돌아가는 값지기 서버가 판정한 결과를 그 서버의 MCP 도구(report_data)로 받아 온다.
    REMOTE_MCP_URL(…/mcp)이 있을 때만 쓰고, REMOTE_MCP_KEY가 있으면 x-api-key 헤더로 보낸다.
    바로 부르기가 실패하면 initialize → notifications/initialized → tools/call 순서로 다시 시도한다."""
    url = os.environ.get("REMOTE_MCP_URL", "").strip()
    if not url or not re.fullmatch(r"[A-Za-z0-9_-]{6,32}", rid):
        return None
    if rid in _REMOTE_CACHE:
        return _REMOTE_CACHE[rid]
    key = os.environ.get("REMOTE_MCP_KEY", "").strip()
    base = {"x-api-key": key} if key else {}
    call = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "report_data", "arguments": {"result_id": rid}}}

    def parse(d):
        if not d or "result" not in d:
            return None
        res = d["result"]
        data = res.get("structuredContent") or json.loads(res["content"][0]["text"])
        if "found" not in data and isinstance(data.get("result"), dict):
            data = data["result"]
        return data

    data = None
    try:
        data = parse(_mcp_post(url, call, base)[0])
    except Exception as e:
        print("remote result 바로 부르기 실패, 연결 절차로 재시도:", e)
    if data is None:
        try:
            init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "gapjigi-web", "version": "1.0"}}}
            _, rh = _mcp_post(url, init, base)
            h = dict(base)
            if rh.get("mcp-session-id"):
                h["mcp-session-id"] = rh["mcp-session-id"]
            if rh.get("mcp-protocol-version"):
                h["mcp-protocol-version"] = rh["mcp-protocol-version"]
            try:
                _mcp_post(url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, h)
            except Exception:
                pass  # 알림은 202·빈 응답일 수 있다
            data = parse(_mcp_post(url, call, h)[0])
        except Exception as e:
            print("remote result 실패:", rid, e)
            return None
    if not data or not data.get("found"):
        return None
    _REMOTE_CACHE[rid] = data["result"]
    return data["result"]


def _find_result(rid: str):
    return load_result(rid) or _remote_result(rid)


@app.get("/api/results/{rid}", summary="저장된 판정 결과(JSON)")
def get_result(rid: str):
    r = _find_result(rid)
    if not r:
        raise HTTPException(404, "결과를 찾을 수 없습니다")
    return r


@app.get("/r/{rid}", response_class=HTMLResponse, summary="판정 카드(HTML, 공유용)")
def report(rid: str):
    r = _find_result(rid)
    if not r:
        raise HTTPException(404, "결과를 찾을 수 없습니다")
    return render_html(r)


# ---------------- 가게 분석 ----------------
@app.get("/api/stores/{store}/results", summary="지난 판정 목록 (최신순)")
def store_results(store: str, limit: int = Query(50, le=200)):
    _store(store)
    return {"store": store, "results": list_results(store, limit)}


@app.get("/api/stores/{store}/suppliers", summary="업체 성적표 (A~D)")
def suppliers(store: str, month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$")):
    _store(store)
    return insights.supplier_scores(store, month)


@app.get("/api/stores/{store}/report", summary="월간 리포트")
def monthly(store: str, month: str = Query(..., pattern=r"^\d{4}-\d{2}$")):
    _store(store)
    return insights.monthly_report(store, month)


@app.get("/api/stores/{store}/history", summary="품목별 과거 구매 단가")
def purchase_history(store: str, item: str, spec: str = ""):
    _store(store)
    return {"store": store, "item": item, "spec": spec, "history": history.previous(store, item, spec, "9999-12-31")}


@app.get("/api/stores/{store}/compare", summary="같은 품목 업체별 최근 단가")
def compare(store: str, item: str):
    _store(store)
    return insights.item_by_supplier(store, item)


# ---------------- 메뉴 원가 ----------------
@app.get("/api/stores/{store}/menus", summary="메뉴 원가율 목록 (오늘 기준 재계산)")
def menus(store: str, day: str | None = None):
    s = _store(store)
    d = _day(day)
    out = [menu_cost(store, m, d, s["region"]) for m in stores.list_menus(store)]
    return {"store": store, "menus": sorted(out, key=lambda m: -(m["cost_ratio_pct"] or 0)), "rule": COST_RULES}


@app.put("/api/stores/{store}/menus/{name}", summary="메뉴 저장(추가·수정) + 원가 계산")
def put_menu(store: str, name: str, menu: Menu, day: str | None = None):
    s = _store(store)
    ings = [i.model_dump() for i in menu.ingredients]
    stores.save_menu(store, name, menu.price, ings)
    return menu_cost(store, {"name": name, "price": menu.price, "ingredients": ings}, _day(day), s["region"])


@app.delete("/api/stores/{store}/menus/{name}", summary="메뉴 삭제")
def del_menu(store: str, name: str):
    _store(store)
    if not stores.delete_menu(store, name):
        raise HTTPException(404, "메뉴가 없습니다")
    return {"deleted": name}


# ---------------- 시세 ----------------
@app.get("/api/prices/{item}", summary="품목 하나의 3단 기준선")
def prices(item: str, day: str | None = None, region: str = DEFAULT_REGION):
    key = _item_key(item)
    d, it = _day(day), ITEMS[key]
    return {"item_key": key, "base_unit": "개" if it.get("base") == "ea" else "kg",
            "auction": wholesale_auction(it, d, DEFAULT_MARKET) if it.get("base", "kg") == "kg" else None,
            "mid": wholesale_mid(it, d, region), "retail": retail(it, d, region)}


@app.get("/api/trends/{item}", summary="품목 시세 추이 (일별, 차트용)")
def trends(item: str, day: str | None = None, days: int = Query(28, ge=7, le=90), region: str = DEFAULT_REGION):
    return price_trend(_item_key(item), _day(day), days=days, region=region)


@app.get("/api/trends/{item}/long", summary="품목 장기 추이 (월별 3년, 작년·평년 대비)")
def trends_long(item: str, day: str | None = None, months: int = Query(36, ge=12, le=60), region: str = DEFAULT_REGION):
    return long_term(_item_key(item), _day(day), months=months, region=region)


@app.get("/api/board", summary="첫 화면 오늘 시세: 주요 품목 중도매가 + 3주 미니 흐름")
def home_board(day: str | None = None, region: str = DEFAULT_REGION):
    return board(_day(day), region=region)


@app.get("/api/brief", summary="이번 주 장보기 브리프")
def brief(day: str | None = None, region: str = DEFAULT_REGION):
    return weekly_brief(_day(day), region=region)


@app.get("/api/trace/{trace_no}", summary="축산물 이력번호 조회")
def trace(trace_no: str):
    if not re.fullmatch(r"[0-9Ll]{12,16}", trace_no.replace("-", "")):
        raise HTTPException(400, "이력번호는 12자리 숫자 또는 L로 시작하는 묶음번호입니다")
    r = lookup_trace(trace_no)
    if not r or not r.get("found"):
        raise HTTPException(404, "이력번호가 조회되지 않습니다")
    return r


@app.get("/api/items", summary="공공 시세 판정 가능 품목")
def items():
    return mcp_server.supported_items()


# ---------------- 예시 (심사·시연용) ----------------
SAMPLES = ROOT / "samples"
SAMPLE_LIST = [
    {"id": "p1_hansik", "title": "한식당 · 싱싱청과 (손글씨)", "desc": "휴대폰으로 찍은 손글씨 거래명세표 9줄", "image": "/samples/p1_hansik_photo.jpg"},
    {"id": "p2_gogi", "title": "고깃집 · 우리축산 (손글씨)", "desc": "한우 이력번호 3개 · 등급 불일치 포함 8줄", "image": "/samples/p2_gogi_photo.jpg"},
    {"id": "s1_hansik", "title": "한식당 · A식자재", "desc": "채소·쌀·고등어·계란·가공품 14줄", "image": "/samples/s1_hansik.png"},
    {"id": "s2_gogi", "title": "고깃집 · B축산", "desc": "한우 이력번호 4개 포함 10줄", "image": "/samples/s2_gogi.png"},
]
DEMO_MENUS = [
    ("계란볶음밥", 9000, [("대파", 30, "g"), ("양파", 80, "g"), ("식용유", 30, "ml"), ("계란", 2, "개"), ("쌀", 120, "g"), ("깐마늘", 10, "g")]),
    ("고등어구이 정식", 12000, [("생물고등어", 300, "g"), ("식용유", 20, "ml"), ("쌀", 150, "g"), ("청상추", 30, "g")]),
    ("한우 등심 구이(150g)", 45000, [("한우 등심 1++", 150, "g"), ("깻잎", 20, "g"), ("깐마늘", 20, "g"), ("쌈장", 30, "g")]),
]


@app.get("/api/samples", summary="예시 명세서 목록 (사진 + 내용)")
def samples():
    out = []
    for s in SAMPLE_LIST:
        stmt = json.loads((SAMPLES / f"{s['id']}.json").read_text(encoding="utf-8"))
        keep = ("name", "spec", "unit", "qty", "unit_price", "trace_no", "origin")
        clean = {k: v for k, v in stmt.items() if k in ("supplier", "date", "region")}
        clean["lines"] = [{k: v for k, v in ln.items() if k in keep} for ln in stmt["lines"]]
        out.append(dict(s, statement=clean))
    return {"samples": out}


@app.post("/api/demo", summary="예시 가게 만들기: 8월·11월 명세서 4장 판정 + 메뉴 3개가 채워진 가게 키를 돌려준다")
def demo():
    s = stores.create_store("예시 한식당", "서울")
    key, ids = s["store"], []
    for f in ["s0_hansik_august", "s3_hansik_other", "s1_hansik", "s2_gogi"]:
        stmt = json.loads((SAMPLES / f"{f}.json").read_text(encoding="utf-8"))
        stmt = {k: v for k, v in stmt.items() if not k.startswith("_")}
        stmt.update(store=key, store_name=s["name"], statement_id=f)
        res = judge_statement(stmt, save=True)
        res["rules"] = RULES
        ids.append(save_result(res))
    for name, price, ings in DEMO_MENUS:
        stores.save_menu(key, name, price, [{"name": n, "qty": q, "unit": u} for n, q, u in ings])
    return dict(s, results=ids)


# ---------------- 웹 화면 ----------------
WEB = ROOT / "web"
app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")
app.mount("/samples", StaticFiles(directory=SAMPLES), name="samples")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index():
    return (WEB / "index.html").read_text(encoding="utf-8")


app.mount("/", mcp_app)  # MCP 엔드포인트: POST /mcp
