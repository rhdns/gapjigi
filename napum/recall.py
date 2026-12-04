"""식품안전나라 회수·판매중지 목록과 명세서 품목 대조 (가능성 알림).

명세서에는 바코드가 없어 제품명·업체명 글자 겹침으로만 비교한다 → '가능성'으로만 표시.
"""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timedelta

from .catalog import _norm
from .config import CACHE_DIR

URL = "http://openapi.foodsafetykorea.go.kr/api/{key}/I0490/json/{s}/{e}"


def _fetch(day: date, n: int = 300):
    key = os.environ.get("FOODSAFETY_KEY") or "sample"
    n = n if key != "sample" else 5
    p = CACHE_DIR / "recall" / f"{key[:6]}_{day:%Y%m%d}_{n}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    rows = []
    for s in range(1, n + 1, 1000):
        e = min(n, s + 999)
        with urllib.request.urlopen(URL.format(key=key, s=s, e=e), timeout=30) as r:
            j = json.loads(r.read().decode("utf-8"))
        rows += (j.get("I0490") or {}).get("row") or []
    p.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


def _tokens(s: str):
    s = re.sub(r"[\(\)\[\]/,.\-_·]", " ", s or "")
    return {t for t in (_norm(x) for x in s.split()) if len(t) >= 2}


def recent_recalls(day: date, days: int = 90):
    try:
        rows = _fetch(day)
    except Exception as e:
        return None, str(e)
    since = day - timedelta(days=days)
    out = []
    for r in rows:
        try:
            d = datetime.strptime((r.get("CRET_DTM") or "")[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if since <= d <= day + timedelta(days=1):
            out.append({"date": d.isoformat(), "product": r.get("PRDTNM"), "company": r.get("BSSHNM"),
                        "reason": r.get("RTRVLPRVNS"), "type": r.get("PRDLST_TYPE"), "grade": r.get("RTRVL_GRDCD_NM"),
                        "barcode": r.get("BRCDNO") or None, "expiry": r.get("DISTBTMLMT") or None})
    return out, None


def check_lines(lines: list, day: date):
    recalls, err = recent_recalls(day)
    if recalls is None:
        return {"ok": False, "error": f"회수 목록 조회 실패: {err}", "matches": []}
    matches = []
    for ln in lines:
        lt = _tokens(ln["name"]) | _tokens(ln.get("brand", ""))
        if not lt:
            continue
        for rc in recalls:
            rt = _tokens(rc["product"]) | _tokens(rc["company"])
            common = lt & rt
            # 2글자 이상 단어가 겹치고, 그 단어가 품목명 대부분을 차지할 때만
            if common and max(len(c) for c in common) >= 2 and sum(len(c) for c in common) >= 0.6 * sum(len(t) for t in lt):
                matches.append({"line": ln["name"], "recall": rc, "matched_words": sorted(common)})
    return {"ok": True, "checked_recalls": len(recalls), "matches": matches,
            "source": "식품의약품안전처 식품안전나라 회수·판매중지 정보(I0490)",
            "note": "명세서에 바코드가 없어 이름으로만 대조합니다. 일치하면 포장지의 제품명·소비기한·바코드를 직접 확인하세요."}
