"""명세서 전체 판정 + 요약 + 업체에 물어볼 질문."""
from datetime import date

from . import history
from .catalog import PROCESSED_WORDS, _norm, looks_like_meat, match_item
from .config import DEFAULT_MARKET, DEFAULT_REGION, RULES
from .judge import VERDICT_ORDER, judge_public
from .meat import judge_meat
from .origin import origin_board
from .recall import check_lines
from .trends import long_term


def judge_line(line: dict, stmt: dict, day: date, region: str, market: str, db=None):
    name = line["name"]
    std = line.get("std_name") or ""
    if line.get("trace_no") or looks_like_meat(name) or (std and looks_like_meat(std)):
        res = judge_meat(line, day, region)
    else:
        # 원래 이름에 가공 표시(채썬·다진·소스 등)가 있으면 표준명이 원물이어도 공공 시세로 비교하지 않는다
        processed = any(w in _norm(name) for w in PROCESSED_WORDS)
        key = None if processed else (match_item(name) or (match_item(std) if std else None))
        res = judge_public(line, key, day, region, market) if key else history.judge_history(line, stmt, db)
        if key and res["verdict"] == "판정 불가":
            # 공공 시세로 못 하면 내 이력으로라도
            h = history.judge_history(line, stmt, db)
            if h["verdict"] != "판정 불가":
                h["note"] = res.get("reason")
                res = h
    # 모든 줄에 '지난번 대비' 정보를 덧붙인다
    if res.get("method") != "내 구매 이력":
        prev_all = history.previous(stmt["store"], name, line.get("spec", ""), stmt["date"], stmt.get("statement_id"), db)
        prev = [p for p in prev_all if p["supplier"] == stmt.get("supplier")]  # 같은 업체의 지난 가격
        if prev:
            last = prev[-1]
            res["vs_last"] = {"date": last["date"], "unit_price": last["unit_price"], "supplier": last["supplier"],
                              "change_pct": round((line["unit_price"] / last["unit_price"] - 1) * 100, 1)}
        alt = history.cheaper_elsewhere(prev_all, stmt.get("supplier"), line["unit_price"], stmt["date"])
        if alt:
            res["cheaper_elsewhere"] = alt
    if res.get("method") == "공공 시세" and res.get("item_key"):
        try:
            lt = long_term(res["item_key"], day, region=region)
            if lt.get("available") and lt.get("yoy_pct") is not None:
                res["long_term"] = {k: lt.get(k) for k in ("yoy_pct", "vs_normal_pct", "normal_years", "headline")}
        except Exception:  # 장기 추이는 부가 정보라 실패해도 판정은 그대로
            pass
    res["line"] = line
    res["confidence"] = _confidence(res)
    res["steps"] = explain(res)
    return res


def _w(n):
    return f"{int(round(n)):,}"


def _md(d):
    """2026-11-27 / 20261127 → 11월 27일"""
    d = str(d or "").replace("-", "")
    return f"{int(d[4:6])}월 {int(d[6:8])}일" if len(d) >= 8 else ""


def explain(res: dict) -> list:
    """판정 과정을 사장님이 읽을 수 있는 순서대로 적는다 (화면의 '이렇게 따졌어요')."""
    ln, v, m = res["line"], res["verdict"], res.get("method")
    unit = res.get("base_unit", "kg")
    steps = []
    if m == "공공 시세":
        steps.append(f"'{ln['name']}'을(를) 공공 시세 품목 '{res.get('item_key')}'으로 찾았어요")
        if res.get("my_price") is not None:
            conv = " (개수를 무게로 바꾼 추정값)" if res.get("unit_estimated") else ""
            steps.append(f"규격을 {unit} 단위로 맞추면 내 단가는 {unit}당 {_w(res['my_price'])}원{conv}")
        refs = res.get("refs") or {}
        a, mid, rt = refs.get("auction"), refs.get("mid"), refs.get("retail")
        if a:
            steps.append(f"도매시장 경매값(경락가): {_md(a['date'])} 가락시장 {a['trades']}건, 중간값 {_w(a['p50'])}원")
        if mid:
            steps.append(f"도매상이 파는 값(중도매가): {_md(mid['date'])} {mid['region']} {_w(mid['price'])}원")
        if rt:
            steps.append(f"마트 값(소매가): {_md(rt['date'])} {rt['region']} {rt['n']}곳 중간값 {_w(rt['price'])}원")
        if res.get("fair_upper"):
            steps.append(f"적정 상한 = {res['fair_basis']} → {unit}당 {_w(res['fair_upper'])}원")
    elif m and m.startswith("이력번호"):
        c = res.get("claim") or {}
        steps.append(f"명세서 표기: {c.get('species') or ''} {c.get('part') or ''} {c.get('grade') or ''}".strip())
        t = res.get("trace")
        if t and t.get("found"):
            steps.append(f"이력번호 {t['trace_no']} 조회: {t.get('kind') or ''} {t.get('sex') or ''} · {t.get('grade') or '-'}등급 · {_md(t.get('butchery_date'))} 도축")
        elif t:
            steps.append(f"이력번호 {t.get('trace_no')}: 조회되지 않았어요")
        else:
            steps.append("명세서에 이력번호가 없어 품종·등급을 확인할 수 없었어요")
        for w in res.get("warnings", []):
            steps.append(f"대조 결과: {w}")
        rt = (res.get("refs") or {}).get("retail")
        if rt:
            note = f" ({res['part_note']})" if res.get("part_note") else ""
            steps.append(f"같은 부위·등급 소매가: {_md(rt['date'])} 전국 {rt['n']}곳 중간값 kg당 {_w(rt['price'])}원{note}")
            steps.append(f"적정 상한 = {res['fair_basis']} → kg당 {_w(res['fair_upper'])}원, 내 단가 kg당 {_w(res['my_price'])}원")
    elif m == "내 구매 이력":
        steps.append("공공 시세가 없는 품목이라 우리 가게의 지난 구매가와 비교했어요")
        if res.get("last_price") is not None:
            steps.append(f"비교 대상: {_md(res['last_date'])} {_w(res['last_price'])}원")
            steps.append(f"이번 {_w(ln['unit_price'])}원 → {res['change_pct']:+.1f}%")
    alt = res.get("cheaper_elsewhere")
    if alt:
        steps.append(f"참고: {_md(alt['date'])} {alt['supplier']}에서는 {_w(alt['unit_price'])}원 (이번이 {alt['diff_pct']:+.1f}%)")
    # 결론
    if v == "판정 불가" and m and m.startswith("이력번호"):
        steps.append(f"결론: {res.get('reason', '')}")
    elif v == "판정 불가":
        steps.append("결론: 비교할 기준이 아직 없어요. 이번 값을 저장해 두고 다음 명세서부터 비교해요")
    else:
        tail = f", 이 줄에서 약 {_w(res['overpay'])}원 더 냈어요" if res.get("overpay") else ""
        steps.append(f"결론: {v} — {res.get('reason', '')}{tail}")
    return steps


def _confidence(res):
    """판정 신뢰도: 기준 자료가 몇 겹인지, 환산을 추정했는지로 정한다 (높음/보통/낮음)."""
    v = res.get("verdict")
    if v == "판정 불가":
        return None
    m = res.get("method")
    if m == "내 구매 이력":
        n = len(res.get("history") or [])
        return "높음" if n >= 3 else "보통"
    refs = res.get("refs") or {}
    layers = sum(1 for k in ("auction", "mid", "retail") if refs.get(k))
    if m and m.startswith("이력번호"):
        layers = 2 if refs.get("retail") else 0
        if (res.get("trace") or {}).get("found"):
            layers += 1
    est = res.get("unit_estimated") or res.get("part_note")
    if layers >= 3 and not est:
        return "높음"
    if layers >= 2:
        return "보통"
    return "낮음"


def _questions(results, supplier):
    qs = []
    for r in results:
        ln, v = r["line"], r["verdict"]
        nm = ln["name"]
        for w in r.get("warnings", []):
            qs.append(f"{nm}: {w}. 이력번호와 등급 확인서를 보내 주실 수 있을까요?")
        if v in ("비쌈", "조금 비쌈") and r.get("method") == "공공 시세":
            if (r.get("vs_fair_pct") or 0) < 5:
                continue  # 5% 미만 초과는 굳이 묻지 않는다
            ref = r["refs"].get("mid") or r["refs"].get("auction") or r["refs"].get("retail")
            src_day = (ref or {}).get("date", "")
            qs.append(f"{nm} 단가가 {src_day} 공공 시세 기준 적정 상한({r['fair_upper']:,}원/{r['base_unit']})보다 "
                      f"{r['vs_fair_pct']:+.0f}% 높습니다. 산지나 규격이 달라졌는지 알려 주실 수 있을까요?")
        elif v in ("비쌈", "조금 비쌈") and r.get("method") == "내 구매 이력":
            qs.append(f"{nm} 단가가 {r['last_date']} {int(r['last_price']):,}원에서 {int(ln['unit_price']):,}원으로 "
                      f"{r['change_pct']:+.1f}% 올랐습니다. 인상 사유를 알려 주실 수 있을까요?")
        elif v in ("비쌈", "조금 비쌈") and r.get("method", "").startswith("이력번호"):
            qs.append(f"{nm} 단가가 같은 부위 소매가의 {r['my_price']/r['ceiling']*100:.0f}% 수준입니다. 납품 단가 조정이 가능할까요?")
        elif v == "확인 필요" and r.get("method") == "공공 시세":
            qs.append(f"{nm} 단가가 시세보다 많이 낮습니다. 규격·등급이 명세서와 같은지 확인 부탁드립니다.")
        alt = r.get("cheaper_elsewhere")
        if alt and alt["diff_pct"] >= 5 and r.get("method") != "내 구매 이력":
            # 업체에게는 다른 업체 이름을 밝히지 않는다
            qs.append(f"{nm}: 최근 다른 곳에서 같은 규격을 {int(alt['unit_price']):,}원에 받았습니다. 단가 조정이 가능할까요?")
    return qs


def judge_statement(stmt: dict, save: bool = True, db=None):
    out = None
    for kind, *payload in judge_statement_iter(stmt, save, db):
        if kind == "done":
            out = payload[0]
    return out


def _todo(results, recall):
    """사장님이 지금 할 일 (화면 맨 위에 보여 줌)."""
    todo = []
    over = [r for r in results if r["verdict"] in ("비쌈", "조금 비쌈") and (r.get("overpay") or 0) > 0]
    if over:
        over.sort(key=lambda r: -r["overpay"])
        todo.append({"kind": "price", "title": "단가 조정을 요청하세요",
                     "items": [r["line"]["name"] for r in over], "amount": round(sum(r["overpay"] for r in over)),
                     "desc": f"{len(over)}개 품목이 적정가보다 비싸요"})
    warn = [r for r in results if r.get("warnings")]
    if warn:
        todo.append({"kind": "check", "title": "고기 등급·이력을 확인하세요",
                     "items": [r["line"]["name"] for r in warn],
                     "desc": "명세서 내용과 축산물 이력 기록이 다르거나 이력번호가 없어요"})
    if recall and recall.get("matches"):
        todo.append({"kind": "recall", "title": "회수 제품인지 확인하세요",
                     "items": list(dict.fromkeys(m["line"] for m in recall["matches"])),
                     "desc": "최근 회수·판매중지 제품과 이름이 겹쳐요"})
    first = [r for r in results if r["verdict"] == "판정 불가" and not (r.get("method") or "").startswith("이력번호")]
    if first:
        todo.append({"kind": "saved", "title": "처음 산 품목은 기준값으로 저장했어요",
                     "items": [r["line"]["name"] for r in first],
                     "desc": "공공 시세가 없는 품목이에요. 다음 명세서부터 이번 값과 비교해 오르면 알려 드려요"})
    if not over and not warn:
        todo.insert(0, {"kind": "ok", "title": "지금은 따로 할 일이 없어요", "items": [], "desc": "비싼 줄과 확인할 줄이 없어요"})
    return todo


def judge_statement_iter(stmt: dict, save: bool = True, db=None):
    """줄을 하나 판정할 때마다 ('line', 순번, 결과)를, 끝나면 ('done', 전체 결과)를 내보낸다 (화면에 실시간 표시용)."""
    day = date.fromisoformat(stmt["date"])
    region = stmt.get("region") or DEFAULT_REGION
    market = stmt.get("market") or DEFAULT_MARKET
    results = []
    for i, ln in enumerate(stmt["lines"]):
        r = judge_line(ln, stmt, day, region, market, db)
        results.append(r)
        yield "line", i, r

    total =sum(ln["unit_price"] * float(ln.get("qty", 1)) for ln in stmt["lines"])
    counts = {v: 0 for v in VERDICT_ORDER}
    judged_amt = {"공공 시세": 0.0, "이력번호·부위 소매가": 0.0, "내 구매 이력": 0.0, "없음": 0.0}
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
        amt = r["line"]["unit_price"] * float(r["line"].get("qty", 1))
        judged_amt[r["method"] if r["verdict"] != "판정 불가" else "없음"] += amt
    rises = [r for r in results if r.get("method") == "내 구매 이력" and (r.get("change_pct") or 0) >= RULES["history_alert"] * 100]
    rises += [r for r in results if r.get("vs_last") and r["vs_last"]["change_pct"] >= RULES["history_alert"] * 100]
    summary = {
        "store": stmt["store"], "store_name": stmt.get("store_name") or stmt["store"],
        "supplier": stmt.get("supplier"), "date": stmt["date"], "region": region,
        "lines": len(results), "total": round(total), "counts": counts,
        "overpay_estimate": round(sum(r.get("overpay") or 0 for r in results)),
        "coverage_pct": round((total - judged_amt["없음"]) / total * 100, 1) if total else 0,
        "coverage_by_method": {k: round(v) for k, v in judged_amt.items()},
        "simultaneous_rises": len(rises),
    }
    if len(rises) >= 3:
        summary["pattern"] = f"이 업체 명세서에서 {len(rises)}개 품목이 지난번보다 동시에 5% 이상 올랐어요"
    out = {"summary": summary, "results": results, "questions": _questions(results, stmt.get("supplier")),
           "origin_board": origin_board(results)}
    # 회수 대조는 공공 시세가 없는 가공품 줄만 (원물은 제품 단위 회수가 드묾)
    processed = [r["line"] for r in results if r.get("method") == "내 구매 이력" or r.get("category") == "가공·기타"]
    out["recall"] = check_lines(processed, day) if processed else {"ok": True, "matches": [], "checked_recalls": 0}
    out["todo"] = _todo(results, out["recall"])
    if save:
        out["saved"] = history.save_statement(stmt, db)
    yield "done", out
