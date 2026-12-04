"""물어보기: Claude가 값지기 도구(시세·추이·업체 성적·이력 조회 등)를 직접 불러 답한다.

판정 숫자는 도구가 계산한 값만 쓰게 하고, 모델은 질문 이해·도구 선택·설명만 맡는다.
"""
import json
from datetime import date

from . import config  # noqa: F401  (.env의 ANTHROPIC_API_KEY 로드)
from . import insights, stores
from .catalog import ITEMS, match_item
from .config import DEFAULT_MARKET, DEFAULT_REGION
from .meat import lookup_trace
from .menu import menu_cost
from .refs import retail, wholesale_auction, wholesale_mid
from .store import list_results, load_result
from .trends import long_term, price_trend, weekly_brief

MODEL = "claude-opus-5-5"

SYSTEM = """당신은 식당 사장님을 돕는 '값지기' 상담원입니다. 식자재 납품가·시세·업체·메뉴 원가 질문에 답합니다.

규칙:
- 가격·변동률·등급 같은 숫자는 반드시 도구로 조회한 값만 쓰세요. 추측하거나 기억으로 답하지 마세요.
- 답에는 근거 자료와 날짜를 짧게 붙이세요 (예: "KAMIS 중도매가, 11월 27일 서울").
- 사장님이 바로 할 일이 있으면 마지막 줄에 한 문장으로 알려 주세요.
- 3~6줄로 짧고 쉬운 말로 답하세요. 경락가·중도매가 같은 말은 처음 나올 때 괄호로 쉽게 풀어 주세요.
- 업체를 비난하거나 단정하지 마세요. 이력번호 문제는 '확인이 필요하다'고 안내하세요.
- 식자재·납품·시세·메뉴 원가와 관계없는 질문은 정중히 범위 밖이라고 말하세요.
- 마크다운 표나 제목은 쓰지 말고, 필요하면 '·'로 시작하는 짧은 목록만 쓰세요."""


def _j(x, limit=6000):
    s = json.dumps(x, ensure_ascii=False, default=str)
    return s if len(s) <= limit else s[:limit] + "…(생략)"


def _tools(store: str | None, today: date):
    from anthropic import beta_tool

    @beta_tool
    def market_price(item: str) -> str:
        """식자재 한 품목의 오늘(최근) 공공 시세 3단 기준선: 경락가(도매시장 경매값, 가장 쌈)·중도매가(도매상이 식당에 파는 값)·소매가(마트 값), 기준단위당 원.

        Args:
            item: 품목명 (예: 대파, 양파, 깐마늘, 고등어, 계란)
        """
        key = match_item(item)
        if not key:
            return _j({"found": False, "reason": "공공 시세가 있는 품목이 아님"})
        it = ITEMS[key]
        return _j({"item": key, "unit": "개" if it.get("base") == "ea" else "kg",
                   "auction": wholesale_auction(it, today, DEFAULT_MARKET) if it.get("base", "kg") == "kg" else None,
                   "mid": wholesale_mid(it, today, DEFAULT_REGION), "retail": retail(it, today, DEFAULT_REGION)})

    @beta_tool
    def recent_trend(item: str, days: int = 28) -> str:
        """품목의 최근 N일(7~90) 시세 흐름 요약: 시작·끝 값과 변화율.

        Args:
            item: 품목명
            days: 기간(일), 기본 28
        """
        key = match_item(item)
        if not key:
            return _j({"found": False})
        t = price_trend(key, today, days=min(max(days, 7), 90))
        out = {"item": key, "unit": t["unit"], "start": t["start"], "end": t["end"], "change_pct": t["change_pct"]}
        for k, vs in t["series"].items():
            xs = [(d, v) for d, v in zip(t["dates"], vs) if v]
            if xs:
                out[k] = {"first": xs[0], "last": xs[-1], "min": min(v for _, v in xs), "max": max(v for _, v in xs)}
        return _j(out)

    @beta_tool
    def three_year_trend(item: str) -> str:
        """품목의 3년 월별 중도매가 흐름과 '작년 이맘때 대비', '평년 대비' 변화율.

        Args:
            item: 품목명
        """
        key = match_item(item)
        if not key:
            return _j({"found": False})
        r = long_term(key, today)
        if r.get("series"):
            r["series"] = r["series"][-13:]
        return _j(r)

    @beta_tool
    def this_week_brief() -> str:
        """이번 주 1주 사이 많이 오른·내린 식자재 목록과 납품가 협상 팁."""
        return _j(weekly_brief(today))

    @beta_tool
    def check_trace(trace_no: str) -> str:
        """축산물 이력번호(12자리) 또는 묶음번호(L로 시작)로 품종·등급·도축일·도축장을 조회.

        Args:
            trace_no: 이력번호
        """
        return _j(lookup_trace(trace_no) or {"found": False})

    tools = [market_price, recent_trend, three_year_trend, this_week_brief, check_trace]
    if not store or not stores.get_store(store):
        return tools

    @beta_tool
    def my_recent_statements() -> str:
        """우리 가게가 최근 판정한 명세서 목록 (업체·날짜·합계·더 낸 돈·판정 개수, 결과 ID)."""
        return _j(list_results(store, 15))

    @beta_tool
    def statement_detail(result_id: str) -> str:
        """판정한 명세서 하나의 자세한 결과: 줄별 판정·이유·더 낸 돈·업체에 물어볼 것.

        Args:
            result_id: my_recent_statements에서 받은 결과 ID
        """
        r = load_result(result_id)
        if not r or r.get("summary", {}).get("store") != store:
            return _j({"found": False})
        lines = [{"item": x["line"]["name"], "unit_price": x["line"]["unit_price"], "verdict": x["verdict"],
                  "reason": x.get("reason"), "overpay": x.get("overpay"), "warnings": x.get("warnings")} for x in r["results"]]
        return _j({"summary": r["summary"], "lines": lines, "questions": r.get("questions")})

    @beta_tool
    def supplier_scores(month: str = "") -> str:
        """우리 가게 납품 업체 성적표(A~D): 더 낸 돈 비율, 비싼 줄 비율, 인상 횟수, 많이 더 낸 품목.

        Args:
            month: YYYY-MM (비우면 전체 기간)
        """
        return _j(insights.supplier_scores(store, month or None))

    @beta_tool
    def month_report(month: str) -> str:
        """우리 가게 월간 리포트: 지출, 더 낸 돈, 분류별 지출, 많이 더 낸 줄, 고기 경고, 인상 품목.

        Args:
            month: YYYY-MM
        """
        r = insights.monthly_report(store, month)
        r.pop("statement_ids", None)
        return _j(r)

    @beta_tool
    def item_by_supplier(item: str) -> str:
        """같은 품목을 업체별로 최근 얼마에 샀는지 비교.

        Args:
            item: 품목명 (명세서에 적힌 이름 일부)
        """
        return _j(insights.item_by_supplier(store, item))

    @beta_tool
    def menu_costs() -> str:
        """우리 가게 메뉴들의 원가와 원가율(30% 이하 양호·35% 이하 주의·초과 높음), 원가 변화."""
        out = []
        for m in stores.list_menus(store):
            c = menu_cost(store, m, today)
            out.append({k: c[k] for k in ("name", "price", "cost", "cost_ratio_pct", "status", "cost_change_pct", "missing")})
        return _j(out)

    return tools + [my_recent_statements, statement_detail, supplier_scores, month_report, item_by_supplier, menu_costs]


TOOL_LABELS = {"market_price": "오늘 시세", "recent_trend": "최근 시세 흐름", "three_year_trend": "3년 흐름",
               "this_week_brief": "이번 주 변동", "check_trace": "축산물 이력", "my_recent_statements": "최근 명세서",
               "statement_detail": "명세서 판정 결과", "supplier_scores": "업체 성적표", "month_report": "월간 리포트",
               "item_by_supplier": "업체별 단가", "menu_costs": "메뉴 원가"}


def ask(messages: list, store: str | None = None, today: date | None = None) -> dict:
    """messages: [{"role": "user"|"assistant", "content": str}] (마지막은 user)."""
    import anthropic

    today = today or date.today()
    client = anthropic.Anthropic()
    hist = [{"role": m["role"], "content": str(m["content"])[:2000]} for m in messages[-10:] if m.get("content")]
    if not hist or hist[-1]["role"] != "user":
        return {"ok": False, "error": "질문이 비어 있어요"}
    sys_prompt = SYSTEM + f"\n\n오늘 날짜: {today.isoformat()} (시세는 서울 기준, 주말·공휴일은 직전 조사일 값)"
    if store and stores.get_store(store):
        sys_prompt += f"\n가게 이름: {stores.store_name(store)} (가게 자료 도구 사용 가능)"
    else:
        sys_prompt += "\n아직 가게 자료가 없습니다. 가게 자료가 필요한 질문이면 명세서를 먼저 판정해 달라고 안내하세요."
    used = []
    try:
        runner = client.beta.messages.tool_runner(
            model=MODEL, max_tokens=4000, system=sys_prompt, tools=_tools(store, today), messages=hist,
            output_config={"effort": "low"}, max_iterations=8)
        final = None
        for msg in runner:
            final = msg
            for b in msg.content:
                if b.type == "tool_use":
                    used.append(TOOL_LABELS.get(b.name, b.name))
    except anthropic.AuthenticationError:
        return {"ok": False, "error": "AI 인증에 실패했어요 (API 키 확인)"}
    except anthropic.RateLimitError:
        return {"ok": False, "error": "질문이 몰려 있어요. 잠시 후 다시 물어봐 주세요"}
    except anthropic.APIStatusError as e:
        return {"ok": False, "error": f"AI 서버 오류 ({e.status_code})"}
    except anthropic.APIConnectionError:
        return {"ok": False, "error": "AI 서버에 연결하지 못했어요"}
    if final is None or final.stop_reason == "refusal":
        return {"ok": False, "error": "이 질문에는 답하기 어려워요"}
    text = "".join(b.text for b in final.content if b.type == "text").strip()
    return {"ok": True, "reply": text, "sources": list(dict.fromkeys(used))}
