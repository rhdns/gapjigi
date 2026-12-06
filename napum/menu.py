"""메뉴 원가 계산: 재료 사용량 × (내 최근 구매 단가, 없으면 공공 시세) → 원가율.

재료 예: {"name": "대파", "qty": 30, "unit": "g"} / {"name": "식용유", "qty": 50, "unit": "ml"} / {"name": "계란", "qty": 1, "unit": "개"}
"""
import re
import sqlite3
from datetime import date

from .catalog import ITEMS, _norm, looks_like_meat, match_item
from .config import DATA_DIR, DEFAULT_REGION, RULES
from .refs import wholesale_mid, retail

# 업계에서 흔히 쓰는 식재료 원가율 기준 (조정 가능)
COST_RULES = {"good": 0.30, "warn": 0.35}

_DIM = {"g": ("mass", 1), "kg": ("mass", 1000), "ml": ("vol", 1), "l": ("vol", 1000), "ℓ": ("vol", 1000),
        "개": ("cnt", 1), "구": ("cnt", 1), "장": ("cnt", 1), "알": ("cnt", 1), "마리": ("cnt", 1)}
_AMT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|ml|l|ℓ|개|구|장|알|마리)", re.IGNORECASE)


def _amount(text: str):
    m = _AMT.search(text or "")
    if not m:
        return None
    dim, mul = _DIM[m.group(2).lower()]
    return dim, float(m.group(1)) * mul


def _purchase_price(store: str, name: str, path=None):
    """내 구매 기록에서 이 재료의 최근 단가 → (차원, 작은단위당 원, 날짜, 직전 작은단위당 원)."""
    con = sqlite3.connect(path or DATA_DIR / "history.db")
    try:
        rows = con.execute("select day, name, spec, unit, unit_price from purchases where store=? order by day",
                           (store,)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        con.close()
    key = _norm(name)
    hits = []
    for day, nm, spec, unit, price in rows:
        if key and (key == _norm(nm) or key in _norm(nm)):
            a = _amount(spec) or _amount(f"1{unit}")
            if a:
                hits.append((a[0], price / a[1], day))
    if not hits:
        return None
    dim, per, day = hits[-1]
    prev = next((h[1] for h in reversed(hits[:-1]) if h[0] == dim), None)
    return dim, per, day, prev


def ingredient_cost(store: str, ing: dict, day: date, region: str = DEFAULT_REGION, path=None):
    need = _amount(f"{ing['qty']}{ing['unit']}")
    out = {"name": ing["name"], "qty": ing["qty"], "unit": ing["unit"], "cost": None}
    if not need:
        out["error"] = "사용량 단위를 알 수 없음 (g, kg, ml, L, 개 중 하나)"
        return out
    pp = _purchase_price(store, ing["name"], path)
    if pp and pp[0] == need[0]:
        dim, per, pday, prev = pp
        out.update(cost=round(need[1] * per, 1), source=f"내 구매 단가 ({pday})",
                   prev_cost=round(need[1] * prev, 1) if prev else None)
        return out
    if need[0] == "mass" and looks_like_meat(ing["name"]):
        from .meat import _retail_ref, parse_claim
        claim = parse_claim(ing["name"])
        ref = None
        for reg in (region, "전국"):
            ref, _g = _retail_ref(claim, claim["grade"], day, reg)
            if ref:
                break
        if ref:
            per_kg = ref["price"] * RULES["meat_fair_ratio"]
            out.update(cost=round(need[1] / 1000 * per_kg, 1), estimated=True,
                       source=f"{ref['source']} {ref['date']} 부위 소매가 {ref['price']:,}원의 {int(RULES['meat_fair_ratio']*100)}% (구매 기록 없음, 추정)")
            return out
    key = match_item(ing["name"])
    if key and need[0] == "mass" and ITEMS[key].get("base", "kg") == "kg":
        ref = wholesale_mid(ITEMS[key], day, region) or retail(ITEMS[key], day, region)
        if ref:
            out.update(cost=round(need[1] / 1000 * ref["price"], 1), source=f"{ref['source']} {ref['date']} (구매 기록 없음)")
            return out
    if key and need[0] == "cnt" and ITEMS[key].get("base") == "ea":
        ref = retail(ITEMS[key], day, region)
        if ref:
            out.update(cost=round(need[1] * ref["price"], 1), source=f"{ref['source']} {ref['date']} (구매 기록 없음)")
            return out
    out["error"] = "구매 기록도 공공 시세도 없음 → 명세서를 한 번 판정하면 자동으로 채워져요"
    return out


def menu_cost(store: str, menu: dict, day: date, region: str = DEFAULT_REGION, path=None):
    ings = [ingredient_cost(store, i, day, region, path) for i in menu["ingredients"]]
    cost = sum(i["cost"] or 0 for i in ings)
    prev = sum((i.get("prev_cost") if i.get("prev_cost") is not None else (i["cost"] or 0)) for i in ings)
    price = float(menu["price"])
    missing = [i["name"] for i in ings if i["cost"] is None]
    ratio = cost / price if price else None
    status = None
    if ratio is not None and not missing:
        status = "양호" if ratio <= COST_RULES["good"] else "주의" if ratio <= COST_RULES["warn"] else "높음"
    out_ratio = round(ratio * 100, 1) if ratio and not missing else None
    return {"name": menu["name"], "price": price, "cost": round(cost), "cost_ratio_pct": out_ratio,
            "complete": not missing,
            "partial_note": (f"단가를 모르는 재료({', '.join(missing)})를 뺀 원가 {round(cost):,}원(원가율 {ratio*100:.1f}%)이에요. "
                             "실제 원가율은 이보다 높아요. 그 재료의 단가를 알려 주거나 명세서를 한 번 판정하면 채워져요.") if missing and ratio else None,
            "status": status, "missing": missing,
            "cost_change_pct": round((cost / prev - 1) * 100, 1) if prev and cost != prev else 0.0,
            "ingredients": ings, "rule": f"원가율 {int(COST_RULES['good']*100)}% 이하 양호, {int(COST_RULES['warn']*100)}% 이하 주의, 초과 높음"}
