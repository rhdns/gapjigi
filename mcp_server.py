"""식당 납품 명세서 판정 MCP 서버.

실행:
  python mcp_server.py               # stdio
  python mcp_server.py --http 8000   # streamable HTTP (/mcp)
"""
import argparse
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import BaseModel, Field  # noqa: E402
from mcp.server import MCPServer  # noqa: E402

from napum import history, insights, stores  # noqa: E402
from napum.menu import menu_cost as _menu_cost  # noqa: E402
from napum.trends import long_term as _long  # noqa: E402
from napum.catalog import ITEMS, match_item  # noqa: E402
from napum.config import DEFAULT_MARKET, DEFAULT_REGION, RULES  # noqa: E402
from napum.meat import lookup_trace  # noqa: E402
from napum.refs import retail, wholesale_auction, wholesale_mid  # noqa: E402
from napum.statement import judge_statement as _judge  # noqa: E402
from napum.store import load_result, save_result  # noqa: E402
from napum.trends import price_trend as _trend, weekly_brief as _brief  # noqa: E402

INSTRUCTIONS = """식당 사장님의 식자재 납품 거래명세서를 공공 데이터로 검산하는 도구 모음입니다.
1) 대화는 한 번에 끝날 수 있으니, 명세서(사진이나 글)를 받으면 되묻지 말고 바로 judge_statement를 호출하세요.
   사진은 직접 읽거나 read_statement_photo로 품목명·규격·수량·단위·단가·이력번호를 읽으세요.
   가게 이름을 모르면 "내 가게", 업체를 모르면 빈칸, 날짜를 모르면 오늘로 두고, 흐린 줄은 결과 끝에 "다시 확인해 주세요"로 알리세요.
2) 판정·금액은 도구가 계산한 숫자를 바꾸지 말고 그대로 전달하세요. '판정 불가'는 '비교 기준 없음'이라고 말하세요.
3) 결과는 headline → 비싼 줄(받은 값·적정 상한·근거와 날짜) → 확인 필요 줄 → 업체에 물어볼 말(각 줄의 ask_supplier를 그대로) 순서로 보여 주세요.
4) 이력번호 문제는 단정하지 말고 '확인이 필요하다'고 안내하세요. 업체를 비난하는 표현은 쓰지 마세요.
5) report_url이 있을 때만 "판정 카드: (링크)"로 붙이세요. 없으면 링크 이야기를 하지 마세요.
6) "요즘 뭐가 올랐어?"는 weekly_brief, 특정 품목 추이는 price_trend(최근)·long_term_trend(3년)를 쓰세요.
7) "어느 업체가 비싸?"는 supplier_report·compare_suppliers, "이번 달 정리"는 monthly_report, 메뉴 원가는 menu_cost를 쓰세요.
8) 시세 도구의 day는 비워 두면 오늘로 계산합니다. 명세서 날짜가 있으면 그 날짜를 넣으세요."""

def _d(day: str | None) -> date:
    """YYYY-MM-DD 문자열 → 날짜. 비우면 오늘(서버 시간대 Asia/Seoul)."""
    return date.fromisoformat(day) if day else date.today()


mcp = MCPServer(name="napum-check", title="납품 명세서 판정", instructions=INSTRUCTIONS)


class Line(BaseModel):
    name: str = Field(description="품목명 (예: 대파, 한우 등심 1+, 식용유)")
    std_name: str | None = Field(None, description="표준 품목명 (사진 판독이 만든 값, 있으면 시세 매칭에 우선 사용)")
    spec: str = Field("", description="규격 (예: 1kg, 15kg, 18L, 30구)")
    unit: str = Field("", description="단위 (예: 단, 망, 박스, kg, 개, 통)")
    qty: float = Field(1, gt=0, le=100000, description="수량")
    unit_price: float = Field(gt=0, le=100_000_000, description="단가(원)")
    trace_no: str | None = Field(None, description="축산물 이력번호 또는 묶음번호")
    origin: str | None = Field(None, description="명세서에 적힌 원산지")


class Statement(BaseModel):
    store: str = Field(description="가게 이름 또는 ID (구매 이력 구분용)")
    supplier: str = Field("", description="납품 업체명")
    date: str = Field(description="명세서 날짜 YYYY-MM-DD")
    region: str | None = Field(None, description="시세 지역 (서울, 부산, 대구, 광주, 대전 등). 비우면 가게 지역 또는 서울")
    statement_id: str | None = Field(None, description="같은 명세서를 두 번 저장하지 않기 위한 ID")
    lines: list[Line] = Field(min_length=1, max_length=200)


class Ingredient(BaseModel):
    name: str = Field(description="재료명 (명세서 품목명과 같게 쓰면 내 구매 단가로 계산)")
    qty: float = Field(gt=0, description="1인분 사용량")
    unit: str = Field(description="g, kg, ml, L, 개 중 하나")


class Menu(BaseModel):
    price: float = Field(gt=0, description="판매가(원)")
    ingredients: list[Ingredient] = Field(min_length=1, max_length=50)


@mcp.tool()
def judge_statement(statement: Statement, save_history: bool = True, detail: bool = False) -> dict:
    """거래명세서 전체를 판정한다. headline(한 줄 요약), todo(할 일), questions_for_supplier(업체에 보낼 문구),
    lines(줄마다 판정·적정 상한·근거 시세와 날짜·ask_supplier·why)를 돌려준다.
    detail=true면 계산 과정 전체(원자료)를 돌려준다. 보통은 false로 두세요."""
    stmt = statement.model_dump()
    if not stmt.get("statement_id"):
        stmt["statement_id"] = f"{stmt['store']}|{stmt['supplier']}|{stmt['date']}|{len(stmt['lines'])}"
    res = _judge(stmt, save=save_history)
    res["rules"] = RULES
    rid = save_result(res)
    res["id"] = rid
    base = (os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
    if base:  # 밖에서 열 수 있는 주소가 있을 때만 링크를 준다
        res["report_url"] = f"{base}/#/r/{rid}"  # 웹 결과 화면 (줄별 근거·업체 문구·원산지 표시판)
    return res if detail else _compact(res)


def _ref_short(refs: dict) -> dict:
    out = {}
    for k, label in (("auction", "경락가"), ("mid", "중도매가"), ("retail", "소매가")):
        r = (refs or {}).get(k)
        if not r:
            continue
        price = r.get("price") or r.get("p50")
        if price:
            out[label] = {"price": price, "date": r.get("date") or r.get("period"), "source": r.get("source")}
    return out


def _compact(res: dict) -> dict:
    """에이전트에게 줄 요약본. 중요한 것(요약·할 일·업체 문구·링크)을 앞에 두고, 업체 문구는 줄마다 붙인다."""
    s = res["summary"]
    qs = res.get("questions") or []
    lines = []
    for i, r in enumerate(res["results"], 1):
        ln, v = r["line"], r["verdict"]
        item = {"no": i, "item": ln["name"], "spec": ln.get("spec"), "qty": ln.get("qty"), "unit_price": ln.get("unit_price"),
                "verdict": v, "reason": r.get("reason"), "method": r.get("method"), "confidence": r.get("confidence")}
        if r.get("fair_upper"):
            item.update(my_price_per_unit=r.get("my_price"), fair_upper=r["fair_upper"], unit=r.get("base_unit"),
                        over_pct=r.get("vs_fair_pct"), overpay=r.get("overpay"), basis=r.get("fair_basis"))
        refs = _ref_short(r.get("refs"))
        if refs:
            item["refs"] = refs
        if (r.get("long_term") or {}).get("headline"):
            item["long_term"] = r["long_term"]["headline"]
        if r.get("warnings"):
            item["warnings"] = r["warnings"]
        if (r.get("trace") or {}).get("found"):
            t = r["trace"]
            item["trace"] = {k: t.get(k) for k in ("trace_no", "kind", "sex", "grade", "butchery_date", "butchery_place")}
        asks = [q for q in qs if q.startswith(ln["name"])]
        if asks:
            item["ask_supplier"] = asks
        if v != "적정" and r.get("steps"):
            item["why"] = r["steps"]
        lines.append(item)
    c = s.get("counts", {})
    headline = (f"{s['lines']}줄 중 비쌈 {c.get('비쌈', 0)}줄, 조금 비쌈 {c.get('조금 비쌈', 0)}줄, 확인 필요 {c.get('확인 필요', 0)}줄, "
                f"적정 {c.get('적정', 0)}줄, 비교 기준 없음 {c.get('판정 불가', 0)}줄. "
                f"더 낸 돈 추정 {s.get('overpay_estimate', 0):,}원 (합계 {s.get('total', 0):,.0f}원 중 {s.get('coverage_pct', 0)}%를 시세로 확인)")
    out = {"headline": headline}
    if res.get("report_url"):
        out["report_url"] = res["report_url"]
    out.update(todo=res.get("todo"), questions_for_supplier=qs, lines=lines,
               summary={k: s.get(k) for k in ("store", "supplier", "date", "region", "total", "overpay_estimate",
                                              "coverage_pct", "counts", "simultaneous_rises", "pattern") if s.get(k) is not None})
    rc = res.get("recall") or {}
    out["recall"] = {"matches": rc.get("matches", []), "checked": rc.get("checked_recalls"), "source": rc.get("source")}
    out["note"] = "판정·금액은 그대로 전달하세요. '판정 불가'는 사장님께 '비교 기준 없음'이라고 말하세요."
    return out


@mcp.tool()
def market_price(item: str, day: str | None = None, region: str = DEFAULT_REGION) -> dict:
    """품목 하나의 공공 시세 3단 기준선(경락가·중도매가·소매가, 기준단위당 원)을 조회한다."""
    key = match_item(item)
    if not key:
        return {"found": False, "reason": "공공 시세가 있는 품목 목록에 없음", "item": item}
    d = _d(day)
    it = ITEMS[key]
    return {"found": True, "item_key": key, "base_unit": "개" if it.get("base") == "ea" else "kg",
            "auction": wholesale_auction(it, d, DEFAULT_MARKET) if it.get("base", "kg") == "kg" else None,
            "mid": wholesale_mid(it, d, region), "retail": retail(it, d, region)}


@mcp.tool()
def check_trace(trace_no: str) -> dict:
    """축산물 이력번호(소 12자리·돼지·묶음번호)로 품종·등급·도축일·도축장을 조회한다. 개인정보는 돌려주지 않는다."""
    return lookup_trace(trace_no) or {"found": False}


@mcp.tool()
def purchase_history(store: str, item: str, spec: str = "") -> dict:
    """가게의 과거 구매 단가 이력을 조회한다 (같은 품목명·규격 기준)."""
    rows = history.previous(store, item, spec, "9999-12-31")
    return {"store": store, "item": item, "spec": spec, "history": rows}


@mcp.tool()
def price_trend(item: str, day: str | None = None, days: int = 28, region: str = DEFAULT_REGION) -> dict:
    """품목의 최근 N일 시세 추이(경락 중앙값·중도매가·소매가, 일자별). 차트용."""
    key = match_item(item)
    if not key:
        return {"found": False, "reason": "공공 시세가 있는 품목 목록에 없음", "item": item}
    return {"found": True, **_trend(key, _d(day), days=min(max(days, 7), 90), region=region)}


@mcp.tool()
def weekly_brief(day: str | None = None, region: str = DEFAULT_REGION) -> dict:
    """이번 주 장보기 브리프: 1주 새 많이 오른/내린 식자재와 납품가 협상 팁."""
    return _brief(_d(day), region=region)


@mcp.tool()
def read_statement_photo(image_base64: str, media_type: str = "image/jpeg") -> dict:
    """거래명세서 사진(base64)을 품목표로 읽는다. 결과는 사장님 확인 후 judge_statement에 넘긴다.
    빌더 모델이 직접 사진을 읽을 수 있으면 이 도구 없이 표를 만들어도 된다."""
    import base64
    from napum import limits
    from napum.ocr import read_statement_image
    if not limits.take("ocr"):
        return {"ok": False, "error": "오늘 사진 읽기 횟수를 다 썼어요. 사진 속 품목을 직접 표로 만들어 judge_statement에 넘기세요."}
    return read_statement_image(base64.b64decode(image_base64), media_type)


@mcp.tool()
def long_term_trend(item: str, day: str | None = None, region: str = DEFAULT_REGION) -> dict:
    """품목의 3년 월별 중도매가 추이와 '작년 이맘때 대비', '평년 대비' 변화율."""
    key = match_item(item)
    if not key:
        return {"found": False, "reason": "공공 시세가 있는 품목 목록에 없음", "item": item}
    return _long(key, _d(day), region=region)


@mcp.tool()
def supplier_report(store: str, month: str | None = None) -> dict:
    """가게의 납품 업체 성적표(A~D): 업체별 더 낸 돈 비율, 비싼 줄 비율, 인상 횟수, 많이 더 낸 품목. month는 YYYY-MM."""
    return insights.supplier_scores(store, month)


@mcp.tool()
def monthly_report(store: str, month: str) -> dict:
    """월간 리포트: 이번 달 식자재 지출, 더 낸 돈 추정, 분류별 지출, 많이 더 낸 줄 Top10, 고기 경고, 인상 품목, 업체 성적."""
    return insights.monthly_report(store, month)


@mcp.tool()
def compare_suppliers(store: str, item: str) -> dict:
    """같은 품목을 업체별로 최근 얼마에 샀는지 비교."""
    return insights.item_by_supplier(store, item)


@mcp.tool()
def menu_cost(store: str, menu_name: str, menu: Menu, day: str | None = None, save: bool = True) -> dict:
    """메뉴 1인분 원가와 원가율(30% 이하 양호·35% 이하 주의·초과 높음). 재료 단가는 내 최근 구매가, 없으면 공공 시세."""
    ings = [i.model_dump() for i in menu.ingredients]
    if save:
        stores.save_menu(store, menu_name, menu.price, ings)
    return _menu_cost(store, {"name": menu_name, "price": menu.price, "ingredients": ings}, _d(day))


@mcp.tool()
def report_data(result_id: str) -> dict:
    """[웹 화면 전용] 판정 카드 웹 화면이 저장된 판정 결과를 가져갈 때 쓰는 도구. 사장님 질문에 답할 때는 쓰지 마세요."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,32}", result_id or ""):
        return {"found": False}
    r = load_result(result_id)
    return {"found": True, "result": r} if r else {"found": False}


@mcp.tool()
def supported_items() -> dict:
    """공공 시세로 판정할 수 있는 품목 목록 (나머지는 구매 이력으로 판정)."""
    out = {}
    for k, v in ITEMS.items():
        out.setdefault(v["cat"], []).append(k)
    out["축산"] = ["한우(부위·등급별)", "돼지(삼겹살·목심·앞다리·갈비)", "수입 소(갈비살·갈비)", "수입 돼지 삼겹살", "닭"]
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--http", type=int, help="streamable HTTP 포트")
    a = ap.parse_args()
    if a.http:
        mcp.run("streamable-http", host="0.0.0.0", port=a.http, stateless_http=True, json_response=True)
    else:
        mcp.run()
