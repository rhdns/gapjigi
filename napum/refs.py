"""품목별 공공 시세 기준선 (기준단위당 가격)."""
from datetime import date, timedelta
from statistics import median

from . import sources
from .units import kamis_row_base_qty


def _wquant(pairs, qs):
    pairs = sorted(pairs)
    tot = sum(w for _, w in pairs)
    out = []
    for q in qs:
        acc = 0.0
        for v, w in pairs:
            acc += w
            if acc >= tot * q:
                out.append(v)
                break
    return out, tot


def wholesale_auction(item: dict, day: date, market: str):
    """aT 경락가: 거래량 가중 10/50/90% 지점 (원/kg)."""
    if "at" not in item:
        return None
    pairs, n, d = [], 0, None
    for i in range(7):  # 그 품목 거래가 있는 가장 가까운 날
        d = day - timedelta(days=i)
        rows = sources.at_trades_day(d, market)
        if rows:
            pairs, n = auction_pairs(rows, item)
            if pairs:
                break
    if not pairs:
        return None
    (p10, p50, p90), vol = _wquant(pairs, [0.1, 0.5, 0.9])
    return {"source": "aT 공영도매시장 정산정보(경락가)", "market": "서울 가락" if market == "110001" else market,
            "date": d.isoformat(), "trades": n, "volume_kg": round(vol), "p10": round(p10), "p50": round(p50),
            "p90": round(p90)}


def auction_pairs(rows, item: dict):
    """정산 행에서 이 품목의 (원/kg, 거래량kg) 쌍. 특·상 등급 우선, 없으면 전체 등급."""
    mcl, scls = item["at"]
    pairs, n = [], 0
    for prefer_grades in (("특", "상"), None):
        pairs, n = [], 0
        for r in rows:
            if r.get("gds_mclsf_nm") != mcl:
                continue
            if scls and r.get("gds_sclsf_nm") not in scls:
                continue
            if prefer_grades and r.get("grd_nm") not in prefer_grades:
                continue
            try:
                q, p, vol = float(r["unit_qty"]), float(r["avgprc"]), float(r["unit_tot_qty"])
            except (KeyError, TypeError, ValueError):
                continue
            u = r.get("unit_nm")
            if u == "g":
                q = q / 1000
            elif u != "kg":
                continue
            if q <= 0 or p <= 0 or vol <= 0:
                continue
            pairs.append((p / q, vol))
            n += 1
        if pairs:
            break
    return pairs, n


def kamis_values(rows, key, item: dict, region, grades=None):
    """KAMIS 행에서 이 품목의 기준단위당 가격 목록. 지역 우선, 없으면 전국."""
    iname, vname = key
    vnames = set(vname) if isinstance(vname, (list, tuple)) else {vname}  # 계절별 품종 묶음
    for scope in (region, None):
        vals = []
        for r in rows:
            if r.get("item_nm") != iname or r.get("vrty_nm") not in vnames:
                continue
            if scope and r.get("sgg_nm") != scope:
                continue
            if grades and r.get("grd_nm") not in grades:
                continue
            try:
                prc = float(r["exmn_dd_prc"])
            except (KeyError, TypeError, ValueError):
                continue
            q, est = kamis_row_base_qty(r, item)
            if not q or prc <= 0:
                continue
            vals.append((prc / q, est, r.get("mrkt_nm"), r.get("grd_nm")))
        if vals:
            return scope or "전국", vals
    return None, []


def _kamis_prices(svc: str, key, item: dict, day: date, region: str, grades=None, lookback: int = 7):
    """그 품목 값이 실제로 있는 가장 가까운 날 (주말·공휴일은 일부 품목만 조사됨)."""
    if not key:
        return None
    for i in range(lookback):
        d = day - timedelta(days=i)
        rows = sources.kamis_day(svc, d)
        if not rows:
            continue
        scope, vals = kamis_values(rows, key, item, region, grades)
        if vals:
            return d, scope, vals
    return None


def wholesale_mid(item: dict, day: date, region: str, grades=None):
    """KAMIS 중도매인 판매가 (상품 우선, 크기 등급이 지정되면 그 등급)."""
    res = _kamis_prices("periodWholesale", item.get("kw"), item, day, region, grades=grades or ("상품",))
    res = res or _kamis_prices("periodWholesale", item.get("kw"), item, day, region)
    if not res:
        return None
    d, scope, vals = res
    lo = _kamis_prices("periodWholesale", item.get("kw"), item, day, region, grades=("중품",))
    ps = [v[0] for v in vals]
    return {"source": "KAMIS 중도매인 판매가격", "region": scope, "date": d.isoformat(), "n": len(ps),
            "price": round(median(ps)), "low_grade_price": round(median([v[0] for v in lo[2]])) if lo else None,
            "estimated_unit": any(v[1] for v in vals)}


def retail(item: dict, day: date, region: str, key=None, grades=None):
    """KAMIS 소매가 (조사 시장들의 중앙·최소·최대)."""
    res = _kamis_prices("periodRetail", key or item.get("kr"), item, day, region, grades=grades)
    if not res:
        return None
    d, scope, vals = res
    ps = [v[0] for v in vals]
    return {"source": "KAMIS 소매가격", "region": scope, "date": d.isoformat(), "n": len(ps),
            "price": round(median(ps)), "min": round(min(ps)), "max": round(max(ps)),
            "estimated_unit": any(v[1] for v in vals)}
