"""쌓인 판정 결과로 만드는 분석: 업체 성적표, 월간 리포트, 업체별 같은 품목 단가 비교."""
import json
import sqlite3
from collections import defaultdict

from .catalog import _norm
from .config import DATA_DIR
from .store import RES_DIR

BAD = ("조금 비쌈", "비쌈")


def _store_results(store: str, month: str | None = None):
    if not RES_DIR.exists():
        return []
    out = []
    for p in RES_DIR.glob("*.json"):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        s = r.get("summary", {})
        if s.get("store") != store:
            continue
        if month and not (s.get("date") or "").startswith(month):
            continue
        out.append(r)
    # 같은 명세서를 여러 번 판정했으면 마지막 것만
    latest = {}
    for r in sorted(out, key=lambda x: x.get("created_at", "")):
        s = r["summary"]
        latest[(s.get("supplier"), s.get("date"), s.get("lines"), s.get("total"))] = r
    return sorted(latest.values(), key=lambda x: x["summary"].get("date", ""))


def supplier_scores(store: str, month: str | None = None):
    agg = defaultdict(lambda: {"statements": 0, "total": 0.0, "overpay": 0.0, "lines": 0, "bad_lines": 0,
                               "warn_lines": 0, "rises": 0, "items_over": defaultdict(float)})
    for r in _store_results(store, month):
        sup = r["summary"].get("supplier") or "(업체명 없음)"
        a = agg[sup]
        a["statements"] += 1
        a["total"] += r["summary"]["total"]
        a["overpay"] += r["summary"].get("overpay_estimate") or 0
        for x in r["results"]:
            if x["verdict"] == "판정 불가":
                continue
            a["lines"] += 1
            if x["verdict"] in BAD:
                a["bad_lines"] += 1
            if x["verdict"] == "확인 필요":
                a["warn_lines"] += 1
            if (x.get("change_pct") or (x.get("vs_last") or {}).get("change_pct") or 0) >= 5:
                a["rises"] += 1
            if x.get("overpay"):
                a["items_over"][x["line"]["name"]] += x["overpay"]
    out = []
    for sup, a in agg.items():
        rate = a["overpay"] / a["total"] * 100 if a["total"] else 0
        bad = a["bad_lines"] / a["lines"] * 100 if a["lines"] else 0
        grade = "A" if rate < 1 and bad < 15 else "B" if rate < 3 and bad < 30 else "C" if rate < 6 else "D"
        if a["warn_lines"] and grade in ("A", "B"):
            grade = "C"  # 이력·등급 확인이 필요한 줄이 있으면 C 이하
        out.append({"supplier": sup, "grade": grade, "statements": a["statements"], "total": round(a["total"]),
                    "overpay": round(a["overpay"]), "overpay_rate_pct": round(rate, 1),
                    "bad_line_pct": round(bad, 1), "check_lines": a["warn_lines"], "rises": a["rises"],
                    "top_items": [{"item": k, "overpay": round(v)} for k, v in
                                  sorted(a["items_over"].items(), key=lambda kv: -kv[1])[:5]]})
    out.sort(key=lambda x: (x["grade"], -x["total"]))
    return {"store": store, "month": month, "suppliers": out,
            "grade_rule": "A: 더 낸 돈 1% 미만·비싼 줄 15% 미만 / B: 3%·30% 미만 / C: 6% 미만 / D: 그 이상. "
                          "이력·등급 확인이 필요한 줄이 있으면 C 이하"}


def monthly_report(store: str, month: str):
    rs = _store_results(store, month)
    total = sum(r["summary"]["total"] for r in rs)
    over = sum(r["summary"].get("overpay_estimate") or 0 for r in rs)
    counts = defaultdict(int)
    lines, warns, rises, by_cat = [], [], [], defaultdict(float)
    for r in rs:
        for k, v in r["summary"]["counts"].items():
            counts[k] += v
        for x in r["results"]:
            ln = x["line"]
            amt = ln["unit_price"] * float(ln.get("qty", 1))
            by_cat[x.get("category") or "기타"] += amt
            if x.get("overpay"):
                lines.append({"date": r["summary"]["date"], "supplier": r["summary"].get("supplier"),
                              "item": ln["name"], "overpay": x["overpay"], "verdict": x["verdict"], "result_id": r.get("id")})
            for w in x.get("warnings", []):
                warns.append({"date": r["summary"]["date"], "supplier": r["summary"].get("supplier"), "item": ln["name"], "warning": w})
            ch = x.get("change_pct") if x.get("method") == "내 구매 이력" else (x.get("vs_last") or {}).get("change_pct")
            if ch and ch >= 5:
                rises.append({"date": r["summary"]["date"], "item": ln["name"], "change_pct": ch})
    lines.sort(key=lambda z: -z["overpay"])
    return {"store": store, "month": month, "statements": len(rs), "total": round(total),
            "overpay_estimate": round(over), "overpay_rate_pct": round(over / total * 100, 1) if total else 0,
            "counts": dict(counts), "spend_by_category": {k: round(v) for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])},
            "top_overpaid": lines[:10], "warnings": warns, "rises": sorted(rises, key=lambda z: -z["change_pct"])[:10],
            "suppliers": supplier_scores(store, month)["suppliers"],
            "statement_ids": [r.get("id") for r in rs]}


def item_by_supplier(store: str, item: str, path=None):
    """같은 품목을 업체별로 얼마에 샀는지 (최근 단가 기준)."""
    con = sqlite3.connect(path or DATA_DIR / "history.db")
    try:
        rows = con.execute("select supplier, day, name, spec, unit_price from purchases where store=? order by day",
                           (store,)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        con.close()
    key = _norm(item)
    last = {}
    for sup, day, name, spec, price in rows:
        if key and key in _norm(name):
            last[(sup, _norm(spec))] = {"supplier": sup, "date": day, "name": name, "spec": spec, "unit_price": price}
    out = sorted(last.values(), key=lambda x: x["unit_price"])
    return {"store": store, "item": item, "by_supplier": out,
            "cheapest": out[0]["supplier"] if len({(o["spec"]) for o in out}) == 1 and len(out) > 1 else None}
