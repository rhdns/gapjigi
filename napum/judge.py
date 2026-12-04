"""명세서 한 줄 판정 (농산물·곡류·수산·계란)."""
from datetime import date

from .catalog import ITEMS
from .config import RULES
from .refs import retail, wholesale_auction, wholesale_mid
from .units import line_base_qty

VERDICT_ORDER = ["적정", "조금 비쌈", "비쌈", "확인 필요", "판정 불가"]


def judge_public(line: dict, key: str, day: date, region: str, market: str):
    item = ITEMS[key]
    base = item.get("base", "kg")
    base_label = "개" if base == "ea" else "kg"
    per_unit, est = line_base_qty(line.get("spec", ""), line.get("unit", ""), item)
    out = {"item_key": key, "category": item["cat"], "method": "공공 시세", "base_unit": base_label}
    if not per_unit:
        out.update(verdict="판정 불가", reason=f"규격을 {base_label}으로 바꿀 수 없음 (규격에 무게를 적어 주세요)")
        return out
    my = line["unit_price"] / per_unit
    out.update(my_price=round(my), unit_estimated=est, per_unit_base=per_unit)

    gw = [g for g in item.get("grade_words", []) if g in line["name"]]
    grades = tuple(gw) or None
    w = wholesale_auction(item, day, market) if base == "kg" else None
    m = wholesale_mid(item, day, region, grades=grades)
    r = retail(item, day, region, grades=grades)
    out["refs"] = {"auction": w, "mid": m, "retail": r}
    if not (w or m or r):
        out.update(verdict="판정 불가", reason="이 품목의 공공 시세가 해당 기간에 없음")
        return out

    # 적정 상한: 중도매가 + 배송·소분비. 중도매가가 없으면 경락 중앙값 기준, 둘 다 없으면 소매가 기준
    margin = RULES["delivery_margin"]
    if m:
        fair_hi, basis = m["price"] * (1 + margin), f"중도매가 {m['price']:,}원 + 배송·소분 {int(margin*100)}%"
    elif w:
        a2m = RULES["auction_to_mid"]
        fair_hi = w["p50"] * a2m * (1 + margin)
        basis = f"경락가 중앙 {w['p50']:,}원 × {a2m}(실측 중도매 비율) + 배송·소분 {int(margin*100)}%"
    else:
        fair_hi, basis = r["price"] * 0.95, f"소매가 {r['price']:,}원의 95%"
    ceiling = r["price"] if r else None
    floor = w["p10"] if w else (m["low_grade_price"] if m and m.get("low_grade_price") else None)

    if floor and my < floor * RULES["too_cheap_ratio"]:
        verdict, why = "확인 필요", "시세 바닥보다 많이 쌈 → 규격·등급·산지가 명세서와 같은지 확인"
    elif my <= fair_hi:
        verdict, why = "적정", "적정 상한 이내"
    elif ceiling and my < ceiling:
        verdict, why = "조금 비쌈", "적정 상한은 넘지만 소매가보다는 쌈"
    elif ceiling:
        verdict, why = "비쌈", "소매가 수준 이상"
    elif my <= fair_hi * 1.15:
        verdict, why = "조금 비쌈", "적정 상한을 15% 이내로 넘음 (소매가 자료 없음)"
    else:
        verdict, why = "비쌈", "적정 상한을 15% 넘게 초과 (소매가 자료 없음)"
    qty_base = per_unit * float(line.get("qty", 1))
    over = max(0.0, (my - fair_hi) * qty_base)
    out.update(verdict=verdict, reason=why, fair_upper=round(fair_hi), fair_basis=basis,
               ceiling=ceiling, floor=floor, overpay=round(over),
               vs_fair_pct=round((my / fair_hi - 1) * 100, 1))
    return out
