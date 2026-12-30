"""물어보기: 빌더의 값지기 에이전트가 답한다. 시세·이력·메뉴 원가는 에이전트가 자기 도구로 직접 조회한다.

에이전트는 가게 기록을 갖고 있지 않으므로, 가게 키로 찾은 이 가게의 기록 요약을 질문에 붙여 보낸다.
"""
import json
from datetime import date

from . import agent, insights, stores
from .menu import menu_cost
from .store import list_results

MAX_RECORD = 6000


def _record(store: str, today: date) -> str:
    """이 가게의 최근 명세서·업체 성적·월간 정리·메뉴 원가 요약 (다른 가게 자료는 들어가지 않는다)."""
    recent = [{k: r[k] for k in ("date", "supplier", "total", "overpay_estimate", "counts")} for r in list_results(store, 10)]
    if not recent:
        return ""
    month = max(r["date"] for r in recent if r["date"])[:7]
    rep = insights.monthly_report(store, month)
    rec = {"최근 명세서": recent, "월간 정리": {k: rep[k] for k in ("month", "statements", "total", "overpay_estimate", "spend_by_category",
                                                         "top_overpaid", "warnings", "rises")},
           "업체 성적표": insights.supplier_scores(store)["suppliers"]}
    for x in rec["월간 정리"]["top_overpaid"]:
        x.pop("result_id", None)
    menus = [menu_cost(store, m, today) for m in stores.list_menus(store)[:10]]
    if menus:
        rec["메뉴 원가"] = [{k: c[k] for k in ("name", "price", "cost", "cost_ratio_pct", "status", "missing")} for c in menus]
    return json.dumps(rec, ensure_ascii=False, default=str)[:MAX_RECORD]


def build_message(messages: list, store: str | None, today: date) -> str:
    q = str(messages[-1]["content"])[:2000]
    parts = []
    if store and stores.get_store(store):
        rec = _record(store, today)
        if rec:
            parts.append(f"[우리 가게 기록]\n{rec}")
    before = [m for m in messages[-7:-1] if m.get("content")]
    if before:
        parts.append("[앞에서 나눈 대화]\n" + "\n".join(
            f"{'나' if m['role'] == 'user' else '값지기'}: {str(m['content'])[:500]}" for m in before))
    return "\n\n".join(parts + [f"[질문]\n{q}"]) if parts else q


def ask(messages: list, store: str | None = None, today: date | None = None) -> dict:
    """messages: [{"role": "user"|"assistant", "content": str}] (마지막은 user)."""
    if not messages or messages[-1]["role"] != "user" or not str(messages[-1].get("content") or "").strip():
        return {"ok": False, "error": "질문이 비어 있어요"}
    try:
        reply = agent.run(build_message(messages, store, today or date.today()))
    except agent.AgentError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "reply": reply, "sources": []}
