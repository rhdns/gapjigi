"""MCP 도구가 손님 자료를 남기거나 섞지 않는지 확인 (네트워크 불필요).
마켓플레이스에서는 여러 식당이 같은 서버를 쓰므로, 구매 기록을 저장하거나 불러오면 안 된다.
실행: python -m pytest tests/test_no_history.py -q
"""
import asyncio
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mcp_server  # noqa: E402
from napum import history, judge, menu, recall, statement, store  # noqa: E402

HISTORY_TOOLS = {"purchase_history", "supplier_report", "monthly_report", "compare_suppliers"}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """공공 API 대신 고정 시세를 쓰고, 저장 폴더를 임시 폴더로 바꾼다."""
    for m in (history, menu, store):
        if hasattr(m, "DATA_DIR"):
            monkeypatch.setattr(m, "DATA_DIR", tmp_path)
    monkeypatch.setattr(store, "RES_DIR", tmp_path / "results")
    ref = {"price": 2000, "date": "2026-11-27", "region": "서울", "n": 1, "low_grade_price": None, "source": "t"}
    monkeypatch.setattr(judge, "wholesale_auction", lambda *a, **k: None)
    monkeypatch.setattr(judge, "wholesale_mid", lambda *a, **k: ref)
    monkeypatch.setattr(judge, "retail", lambda *a, **k: dict(ref, price=3000, min=2500, max=3500))
    monkeypatch.setattr(menu, "wholesale_mid", lambda *a, **k: ref)
    monkeypatch.setattr(statement, "long_term", lambda *a, **k: {"available": False})
    monkeypatch.setattr(statement, "check_lines", lambda lines, day: {"ok": True, "matches": [], "checked_recalls": 0})
    return tmp_path


def call(name, args):
    out = asyncio.run(mcp_server.mcp.call_tool(name, args))
    sc = getattr(out, "structured_content", None)
    if sc is None:
        content = out.content if hasattr(out, "content") else out[0]
        sc = json.loads(content[0].text)
    return sc.get("result", sc) if isinstance(sc, dict) else sc


def stmt(supplier, day, price, **kw):
    return dict({"supplier": supplier, "date": day, "lines": [
        {"name": "식용유", "spec": "18L", "unit": "통", "qty": 1, "unit_price": price},
        {"name": "대파", "spec": "1kg", "unit": "단", "qty": 10, "unit_price": price / 10}]}, **kw)


def test_history_tools_are_gone():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert not names & HISTORY_TOOLS
    assert names == {"judge_statement", "market_price", "check_trace", "price_trend", "long_term_trend",
                     "weekly_brief", "menu_cost", "supported_items"}


@pytest.mark.parametrize("name", ["내 가게", "한솥밥상"])
def test_other_customer_never_leaks(name):
    """앞 손님(비밀상회, 41,234원)의 기록이 같은 가게 이름을 쓴 다음 손님의 답에 나오면 안 된다."""
    call("judge_statement", {"statement": stmt("비밀상회", "2026-11-20", 41234, store=name)})
    out = call("judge_statement", {"statement": stmt("다른업체", "2026-11-27", 62000, store=name)})
    text = json.dumps(out, ensure_ascii=False)
    assert "비밀상회" not in text and "41234" not in text and "41,234" not in text and "11월 20일" not in text
    full = json.dumps(call("judge_statement", {"statement": stmt("다른업체", "2026-11-27", 62000, store=name), "detail": True}),
                      ensure_ascii=False)
    assert "비밀상회" not in full and "41,234" not in full and "4,123" not in full


def test_nothing_written(offline):
    call("judge_statement", {"statement": stmt("비밀상회", "2026-11-20", 41234)})
    call("menu_cost", {"menu_name": "파전", "menu": {"price": 9000, "ingredients": [{"name": "대파", "qty": 100, "unit": "g"}]}})
    assert not [p for p in offline.rglob("*") if p.is_file()]


def test_no_promise_to_remember():
    """저장하지 않으므로 '저장했다', '다음부터 비교한다'고 말하면 안 된다."""
    text = json.dumps(call("judge_statement", {"statement": stmt("업체", "2026-11-27", 62000)}), ensure_ascii=False)
    for w in ("저장", "다음 명세서부터", "지난 구매가와 비교했어요"):
        assert w not in text, w
    m = call("menu_cost", {"menu_name": "김치전", "menu": {"price": 9000, "ingredients": [
        {"name": "대파", "qty": 100, "unit": "g"}, {"name": "식용유", "qty": 30, "unit": "ml"}]}})
    assert m["missing"] == ["식용유"] and m["cost"] == 200
    text = json.dumps(m, ensure_ascii=False)
    assert "구매 기록" not in text and "명세서를 한 번" not in text


def test_verdicts_unchanged():
    out = call("judge_statement", {"statement": stmt("업체", "2026-11-27", 40000)})
    oil, leek = out["lines"]
    assert oil["verdict"] == "판정 불가"
    assert leek["verdict"] == "비쌈" and leek["fair_upper"] == 2500 and leek["overpay"] == 15000
    assert out["summary"]["overpay_estimate"] == 15000
