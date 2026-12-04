"""4주 시세 추이 + 주간 장보기 브리프."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from . import sources
from .catalog import ITEMS
from .config import DEFAULT_MARKET, DEFAULT_REGION
from .refs import _wquant, auction_pairs, kamis_values


def _at_codes(item, day, market):
    if "at" not in item:
        return None
    _, rows = sources.at_trades_latest(day, market)
    for r in rows:
        if r.get("gds_mclsf_nm") == item["at"][0]:
            return r.get("gds_lclsf_cd"), r.get("gds_mclsf_cd")
    return None


def _kamis_codes(svc, key, day, lookback: int = 10):
    """이 품목(계절 품종 포함)의 KAMIS 코드 목록. 주말엔 일부 품목만 조사되므로 값이 있는 날까지 거슬러 찾는다."""
    if not key:
        return []
    vnames = set(key[1]) if isinstance(key[1], (list, tuple)) else {key[1]}
    for i in range(lookback):
        rows = sources.kamis_day(svc, day - timedelta(days=i))
        codes = sorted({(r.get("item_cd"), r.get("vrty_cd")) for r in rows
                        if r.get("item_nm") == key[0] and r.get("vrty_nm") in vnames})
        if codes:
            return codes
    return []


def price_trend(item_key: str, day: date, days: int = 28, region: str = DEFAULT_REGION, market: str = DEFAULT_MARKET):
    """일자별 경락 중앙값 · 중도매가 · 소매가 (기준단위당 원). 차트에 바로 쓸 수 있는 형태."""
    item = ITEMS[item_key]
    start = day - timedelta(days=days - 1)
    series = {"auction": {}, "mid": {}, "retail": {}}

    codes = _at_codes(item, day, market) if item.get("base", "kg") == "kg" else None
    if codes:
        rows = sources.at_trades_range(market, codes[0], codes[1], start, day)
        by_day = defaultdict(list)
        for r in rows:
            by_day[r.get("trd_clcln_ymd")].append(r)
        for d, rs in by_day.items():
            pairs, _ = auction_pairs(rs, item)
            if pairs:
                (p50,), _ = _wquant(pairs, [0.5])
                series["auction"][d] = round(p50)

    for name, svc, key, grades in (("mid", "periodWholesale", item.get("kw"), ("상품",)),
                                   ("retail", "periodRetail", item.get("kr"), None)):
        codes = _kamis_codes(svc, key, day)
        if not codes:
            continue
        rows = [r for c in codes for r in sources.kamis_range(svc, c[0], c[1], start, day)]
        by_day = defaultdict(list)
        for r in rows:
            by_day[r.get("exmn_ymd")].append(r)
        for d, rs in by_day.items():
            _, vals = kamis_values(rs, key, item, region, grades)
            if not vals and grades:
                _, vals = kamis_values(rs, key, item, region)
            if vals:
                iso = f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 else d
                series[name][iso] = round(median(v[0] for v in vals))

    dates = sorted(set().union(*[s.keys() for s in series.values()]))
    out = {"item": item_key, "unit": "개" if item.get("base") == "ea" else "kg", "region": region,
           "start": start.isoformat(), "end": day.isoformat(), "dates": dates,
           "series": {k: [v.get(d) for d in dates] for k, v in series.items()}}

    def chg(vals):
        xs = [x for x in vals if x]
        return round((xs[-1] / xs[0] - 1) * 100, 1) if len(xs) >= 2 else None
    out["change_pct"] = {k: chg(v) for k, v in out["series"].items()}
    return out


def _month_anchor(y: int, m: int):
    return date(y, m, 15)


_SNAP_MEMO = {}


def monthly_snapshots(day: date, months: int = 36):
    """매월 15일 무렵(그 전 7일 안에서 자료가 있는 날) 중도매 전체 자료. 지난 달은 영구 캐시.
    한 번 읽은 묶음은 메모리에 두어, 명세서 여러 줄이 같은 자료를 다시 읽지 않게 한다."""
    import time
    k = (day, months)
    hit = _SNAP_MEMO.get(k)
    if hit and time.time() - hit[0] < 3 * 3600:  # 당일 자료 갱신을 반영하도록 3시간마다 다시 읽음
        return hit[1]
    if len(_SNAP_MEMO) > 8:
        _SNAP_MEMO.clear()
    val = _monthly_snapshots(day, months)
    _SNAP_MEMO[k] = (time.time(), val)
    return val


def _monthly_snapshots(day: date, months: int = 36):
    out = []
    y, m = day.year, day.month
    for i in range(months):
        mm = m - i
        yy = y + (mm - 1) // 12
        mm = (mm - 1) % 12 + 1
        anchor = day if i == 0 else _month_anchor(yy, mm)  # 이번 달은 최신 자료
        d, rows = sources.kamis_latest("periodWholesale", anchor)
        if rows:
            out.append((f"{yy:04d}-{mm:02d}", d, rows))
    return list(reversed(out))


def long_term(item_key: str, day: date, months: int = 36, region: str = DEFAULT_REGION):
    """월별 중도매가(상품) 추이 + 작년 같은 달 대비 + 평년(지난 해들 같은 달 평균) 대비."""
    item = ITEMS[item_key]
    if not item.get("kw"):
        return {"item": item_key, "available": False, "reason": "중도매가 조사 품목이 아니라 장기 추이를 제공하지 않음"}
    snaps = monthly_snapshots(day, months)
    series = []
    for ym, d, rows in snaps:
        _, vals = kamis_values(rows, item["kw"], item, region, ("상품",))
        if not vals:
            _, vals = kamis_values(rows, item["kw"], item, region)
        series.append({"month": ym, "date": d.isoformat(), "price": round(median(v[0] for v in vals)) if vals else None})
    cur = series[-1]["price"] if series else None
    this_m = day.strftime("%m")
    same = [s for s in series[:-1] if s["month"].endswith("-" + this_m) and s["price"]]
    last_year = next((s for s in reversed(same) if s["month"].startswith(str(day.year - 1))), None)
    normal = round(sum(s["price"] for s in same) / len(same)) if same else None
    pct = lambda a, b: round((a / b - 1) * 100, 1) if a and b else None  # noqa: E731
    out = {"item": item_key, "available": True, "unit": "개" if item.get("base") == "ea" else "kg", "region": region,
           "basis": "KAMIS 중도매인 판매가격 (매월 15일 무렵, 상품)", "series": series, "current": cur,
           "last_year_same_month": last_year and last_year["price"], "yoy_pct": pct(cur, last_year and last_year["price"]),
           "normal_same_month": normal, "vs_normal_pct": pct(cur, normal), "normal_years": len(same)}
    if out["yoy_pct"] is not None:
        out["headline"] = f"{item_key} 중도매가는 작년 이맘때보다 {out['yoy_pct']:+.0f}%" + (
            f", 평년보다 {out['vs_normal_pct']:+.0f}%" if out["vs_normal_pct"] is not None and out["normal_years"] >= 2 else "")
    return out


BOARD_ITEMS = ["대파", "양파", "깐마늘", "배추", "무", "청상추", "애호박", "청양고추", "감자", "쌀"]


def board(day: date, region: str = DEFAULT_REGION, items=None, days: int = 21):
    """첫 화면 '오늘 시세' 목록: 품목마다 최근 중도매가와 2~3주 미니 흐름. 하루치 전체 자료를 공유해 호출이 적다."""
    items = items or BOARD_ITEMS
    series = {k: [] for k in items}
    last_day = None
    for i in range(days - 1, -1, -1):
        d = day - timedelta(days=i)
        rows = sources.kamis_day("periodWholesale", d)
        if not rows:
            continue
        for k in items:
            it = ITEMS[k]
            _, vals = kamis_values(rows, it["kw"], it, region, ("상품",))
            if vals:
                series[k].append((d, median(v[0] for v in vals)))
                last_day = d if not last_day or d > last_day else last_day
    out = []
    for k in items:
        s = series[k]
        if not s:
            continue
        now_d, now = s[-1]
        week = [v for d, v in s if (now_d - d).days >= 7]
        prev = week[-1] if week else s[0][1]
        out.append({"item": k, "unit": "개" if ITEMS[k].get("base") == "ea" else "kg", "now": round(now),
                    "date": now_d.isoformat(), "week_ago": round(prev),
                    "change_pct": round((now / prev - 1) * 100, 1) if prev else None,
                    "spark": [round(v) for _, v in s]})
    return {"date": last_day.isoformat() if last_day else None, "region": region,
            "basis": "KAMIS 중도매인 판매가격(상품)", "items": out}


def weekly_brief(day: date, region: str = DEFAULT_REGION, market: str = DEFAULT_MARKET, top: int = 6):
    """최근 1주 중도매가(없으면 경락가) 변동 상위 품목. 하루치 전체 데이터 2번만 조회한다."""
    d1, now_rows = sources.kamis_latest("periodWholesale", day)
    d0, prev_rows = sources.kamis_latest("periodWholesale", day - timedelta(days=7))
    a1, at_now = sources.at_trades_latest(day, market)
    a0, at_prev = sources.at_trades_latest(day - timedelta(days=7), market)
    moves = []
    for k, it in ITEMS.items():
        cur = prev = None
        src = None
        if it.get("kw") and now_rows and prev_rows:
            _, v1 = kamis_values(now_rows, it["kw"], it, region, ("상품",))
            _, v0 = kamis_values(prev_rows, it["kw"], it, region, ("상품",))
            if v1 and v0:
                cur, prev, src = median(v[0] for v in v1), median(v[0] for v in v0), "중도매가"
        if cur is None and "at" in it and at_now and at_prev and it.get("base", "kg") == "kg":
            p1, _ = auction_pairs(at_now, it)
            p0, _ = auction_pairs(at_prev, it)
            vol = lambda ps: sum(w for _, w in ps)  # noqa: E731
            # 거래량이 적은 품목은 하루 경락가가 크게 튀므로 제외 (양쪽 모두 10톤 이상)
            if p1 and p0 and vol(p1) >= 10000 and vol(p0) >= 10000:
                (cur,), _ = _wquant(p1, [0.5])
                (prev,), _ = _wquant(p0, [0.5])
                src = "경락가"
        if cur and prev:
            moves.append({"item": k, "category": it["cat"], "now": round(cur), "week_ago": round(prev),
                          "change_pct": round((cur / prev - 1) * 100, 1), "basis": src,
                          "unit": "개" if it.get("base") == "ea" else "kg"})
    moves.sort(key=lambda m: m["change_pct"])
    falling = [m for m in moves if m["change_pct"] <= -5][:top]
    rising = [m for m in reversed(moves) if m["change_pct"] >= 5][:top]
    return {"date": day.isoformat(), "region": region,
            "compared": {"mid": [d0 and d0.isoformat(), d1 and d1.isoformat()],
                         "auction": [a0 and a0.isoformat(), a1 and a1.isoformat()]},
            "rising": rising, "falling": falling, "items_checked": len(moves),
            "tips": [f"{m['item']} 1주 새 {m['change_pct']:+.0f}% → 납품가 인상 요청이 올 수 있어요" for m in rising[:3]] +
                    [f"{m['item']} 1주 새 {m['change_pct']:+.0f}% → 납품가 인하를 요청해 볼 만해요" for m in falling[:3]]}
