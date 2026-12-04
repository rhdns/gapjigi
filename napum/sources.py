"""데이터 출처별 조회 함수.

- aT 전국 공영도매시장 정산정보 (경락가, 거래량 포함)
- KAMIS 기간별 중도매인 가격 / 소매가격 (공공데이터포털 B552845)
- 축산물품질평가원: 통합이력, 소·돼지 등급별 경락가

캐시: 지난 날짜는 영구, 최근 2일 안의 날짜는 3시간 뒤 다시 받는다(당일 자료가 늦게 올라오므로).
"""
from datetime import date, timedelta

from .fetch import get_json, get_xml_items

DG = "https://apis.data.go.kr/B552845"
EKAPE = "http://data.ekape.or.kr/openapi-data/service/user"
RECENT_TTL = 3 * 3600


def _ttl(d: date):
    return RECENT_TTL if (date.today() - d).days <= 2 else None


def _days_back(d: date, n: int):
    for i in range(n):
        yield d - timedelta(days=i)


def _paged(ns, key_prefix, url, params, ttl=None, max_pages=30):
    rows, page = [], 1
    while True:
        j = get_json(ns, f"{key_prefix}_p{page}", url,
                     dict(params, returnType="JSON", pageNo=page, numOfRows=1000), ttl=ttl)
        body = j.get("response", {}).get("body", {})
        items = (body.get("items") or {}).get("item") or []
        if isinstance(items, dict):
            items = [items]
        rows += items
        total = int(body.get("totalCount") or 0)
        if not items or len(rows) >= total or page >= max_pages:
            break
        page += 1
    return rows


# ---------- aT 공영도매시장 정산 ----------
def at_trades_day(day: date, market: str):
    return _paged("at", f"{market}_{day:%Y%m%d}", f"{DG}/katSale/trades",
                  {"cond[whsl_mrkt_cd::EQ]": market, "cond[trd_clcln_ymd::EQ]": day.isoformat()}, ttl=_ttl(day))


def at_trades_latest(day: date, market: str, lookback: int = 7):
    """명세서 날짜 이전에서 거래가 있는 가장 가까운 날."""
    for d in _days_back(day, lookback):
        rows = at_trades_day(d, market)
        if rows:
            return d, rows
    return None, []


def at_trades_range(market: str, lcd: str, mcd: str, start: date, end: date):
    """기간·품목(대·중분류 코드)으로 정산 내역 조회 (추이 차트용)."""
    return _paged("at_range", f"{market}_{lcd}{mcd}_{start:%Y%m%d}_{end:%Y%m%d}", f"{DG}/katSale/trades",
                  {"cond[whsl_mrkt_cd::EQ]": market, "cond[gds_lclsf_cd::EQ]": lcd, "cond[gds_mclsf_cd::EQ]": mcd,
                   "cond[trd_clcln_ymd::GTE]": start.isoformat(), "cond[trd_clcln_ymd::LTE]": end.isoformat()},
                  ttl=_ttl(end))


# ---------- KAMIS (중도매 / 소매) ----------
def kamis_day(svc: str, day: date):
    ymd = day.strftime("%Y%m%d")
    return _paged("kamis", f"{svc}_{ymd}", f"{DG}/{svc}/price",
                  {"cond[exmn_ymd::GTE]": ymd, "cond[exmn_ymd::LTE]": ymd}, ttl=_ttl(day))


def kamis_latest(svc: str, day: date, lookback: int = 7):
    for d in _days_back(day, lookback):
        rows = kamis_day(svc, d)
        if rows:
            return d, rows
    return None, []


def kamis_range(svc: str, item_cd: str, vrty_cd: str, start: date, end: date):
    return _paged("kamis_range", f"{svc}_{item_cd}_{vrty_cd}_{start:%Y%m%d}_{end:%Y%m%d}", f"{DG}/{svc}/price",
                  {"cond[item_cd::EQ]": item_cd, "cond[vrty_cd::EQ]": vrty_cd,
                   "cond[exmn_ymd::GTE]": f"{start:%Y%m%d}", "cond[exmn_ymd::LTE]": f"{end:%Y%m%d}"},
                  ttl=_ttl(end))


# ---------- 축산물품질평가원 ----------
def trace(trace_no: str):
    """소·돼지 이력번호 또는 묶음번호 통합 조회 (전체 옵션). 하루 지나면 다시 받음(유통 단계 갱신)."""
    return get_xml_items("ekape_trace", trace_no, f"{EKAPE}/animalTrace/traceNoSearch",
                         {"traceNo": trace_no}, ttl=24 * 3600)


def trace_option(trace_no: str, option: int):
    return get_xml_items("ekape_trace", f"{trace_no}_o{option}",
                         f"{EKAPE}/animalTrace/traceNoSearch",
                         {"traceNo": trace_no, "optionNo": option}, ttl=24 * 3600)


def cattle_auction(end: date, days: int = 7, breed: str = "024001"):
    """한우(024001) 등급별 전국 도체 경락가 (원/kg)."""
    start = end - timedelta(days=days - 1)
    items = get_xml_items(
        "ekape_auct", f"cattle_{breed}_{start:%Y%m%d}_{end:%Y%m%d}",
        f"{EKAPE}/grade/auct/cattle",
        {"startYmd": f"{start:%Y%m%d}", "endYmd": f"{end:%Y%m%d}", "breedCd": breed,
         "qgradeYn": "N", "defectIncludeYn": "Y"}, ttl=_ttl(end))
    return start, {it.get("gradeNm"): (_num(it.get("CTotAmt")), _num(it.get("CTotCnt"))) for it in items}


def pig_auction(end: date, days: int = 7):
    start = end - timedelta(days=days - 1)
    items = get_xml_items(
        "ekape_auct", f"pig_{start:%Y%m%d}_{end:%Y%m%d}", f"{EKAPE}/grade/auct/pigGrade",
        {"startYmd": f"{start:%Y%m%d}", "endYmd": f"{end:%Y%m%d}"}, ttl=_ttl(end))
    return start, {it.get("gradeNm"): (_num(it.get("CTotAmt")), _num(it.get("CTotCnt"))) for it in items}


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None
