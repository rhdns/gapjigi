"""고기 줄 판정: 이력번호 검증 + 부위별 소매가 기준 + 도체 경락가 참고."""
import re
from datetime import date, datetime

from . import sources
from .catalog import MEAT_PARTS, _norm
from .config import RULES
from .refs import retail
from .units import line_base_qty

_KG_ITEM = {"base": "kg"}


def parse_claim(name: str):
    n = _norm(name)
    imported = any(w in n for w in ["미국", "호주", "캐나다", "스페인", "칠레", "멕시코", "수입"])
    if any(w in n for w in ["닭", "육계"]):
        species = "닭"
    elif any(w in n for w in ["돼지", "돈육", "한돈", "삼겹", "목살", "앞다리", "전지", "항정", "등갈비"]):
        species = "수입돼지" if imported else "돼지"
    elif imported:
        species = "수입소"
    elif "육우" in n:
        species = "육우"
    else:
        species = "한우"
    grade = None
    m = re.search(r"1\+\+|1\+|[123](?=등급)|(?<![\d.])[123](?![\d.kg+])", n)
    if m and species in ("한우", "육우"):
        grade = m.group(0)
    part = None
    table = MEAT_PARTS.get("돼지" if species in ("돼지", "수입돼지") else "수입소" if species == "수입소" else "한우", {})
    for k in sorted(table, key=len, reverse=True):  # 값이 None인 부위도 '부위'로는 인식
        if k in n:
            part = k
            break
    origin = "호주산" if "호주" in n else "미국산" if "미국" in n else None
    return {"species": species, "grade": grade, "part": part, "origin": origin}


def _summarize_trace(items):
    info = {"found": bool(items)}
    for it in items:
        t = it.get("infoType")
        info.setdefault("trace_type", it.get("traceNoType"))
        if t == "1":
            info["kind"] = it.get("lsTypeNm") or info.get("kind")
            info["sex"] = it.get("sexNm")
            info["birth"] = it.get("birthYmd")
        elif t == "3":
            info["grade"] = it.get("gradeNm") or None
            info["butchery_date"] = it.get("butcheryYmd")
            info["butchery_place"] = it.get("butcheryPlaceNm")
            info["inspect"] = it.get("inspectPassNm")
        elif t == "4":
            info["pack_place"] = it.get("processPlaceNm")
    # 농장주 이름 등 개인정보는 담지 않는다
    return info


def lookup_trace(no: str):
    no = (no or "").strip().replace("-", "").replace(" ", "")
    if not no:
        return None
    try:
        items = sources.trace(no)
    except Exception as e:
        return {"found": False, "error": str(e), "trace_no": no}
    info = _summarize_trace(items)
    info["trace_no"] = no
    cached = next((it["_cached_at"] for it in items if it.get("_cached_at")), None)
    if cached:  # 이력제 서버가 응답하지 않아 예전에 조회해 둔 결과를 썼다
        info["note"] = f"이력제 서버가 응답하지 않아 {cached}에 조회해 둔 결과를 썼어요"
    if no.upper().startswith("L") and items:
        try:
            comp = sources.trace_option(no, 9)
            members = [c.get("cattleNo") or c.get("pigNo") for c in comp if c.get("cattleNo") or c.get("pigNo")]
            info["lot_members"] = members[:20]
            info["lot_member_grades"] = []
            for mno in members[:5]:
                s = _summarize_trace(sources.trace(mno))
                info["lot_member_grades"].append({"no": mno, "kind": s.get("kind"), "grade": s.get("grade")})
        except Exception:
            pass
    return info


GRADE_RANK = {"1++": 5, "1+": 4, "1": 3, "2": 2, "3": 1, "등외": 0}


def _grade_of(g):
    if not g:
        return None
    g = g.replace("등급", "").strip()
    for k in ("1++", "1+", "1", "2", "3"):
        if g.startswith(k):
            return k
    return g


def _auction_ref(species, grade, day):
    try:
        if species == "한우":
            start, tbl = sources.cattle_auction(day)
            keys = [k for k in tbl if k and _grade_of(k) == grade and k[len(grade):] in ("A", "B", "C")] if grade else ["평균"]
        elif species == "돼지":
            start, tbl = sources.pig_auction(day)
            keys = ["평균"]
        else:
            return None
    except Exception:
        return None
    pairs = [tbl[k] for k in keys if k in tbl and tbl[k][0]]
    if not pairs:
        return None
    cnt = sum(c or 0 for _, c in pairs) or 1
    avg = sum(a * (c or 0) for a, c in pairs) / cnt
    return {"source": "축산물품질평가원 등급별 경락가(도체, 뼈·지방 포함)", "period": f"{start.isoformat()}~{day.isoformat()}",
            "grade": grade or "전체 평균", "price": round(avg), "head": int(cnt)}


def _retail_ref(claim, grade, day, region):
    sp, part = claim["species"], claim["part"]
    if sp == "한우" and part and MEAT_PARTS["한우"].get(part):
        g = grade if grade in ("1++", "1+", "1") else "1"
        return retail(_KG_ITEM, day, region, key=("소", MEAT_PARTS["한우"][part]), grades=(f"{g}등급",)), g
    if sp == "돼지" and part:
        p = MEAT_PARTS["돼지"][part]
        return retail(_KG_ITEM, day, region, key=("돼지", p)), None
    if sp == "수입돼지" and part in ("삼겹살", "삼겹"):
        return retail(_KG_ITEM, day, region, key=("수입 돼지고기", "삼겹살")), None
    if sp == "수입소" and part:
        org = claim["origin"] or "미국산"
        return retail(_KG_ITEM, day, region, key=("수입 소고기", MEAT_PARTS["수입소"][part]), grades=(org,)), None
    if sp == "닭":
        return retail(_KG_ITEM, day, region, key=("닭", "육계(kg)")), None
    return None, None


def judge_meat(line: dict, day: date, region: str):
    claim = parse_claim(line["name"])
    out = {"category": "축산", "method": "이력번호·부위 소매가", "claim": claim, "base_unit": "kg", "warnings": []}
    tr = lookup_trace(line.get("trace_no"))
    out["trace"] = tr
    actual_grade = None
    if tr is not None:
        if not tr.get("found"):
            out["warnings"].append("이력번호가 조회되지 않음 → 번호가 맞는지 업체에 확인")
        else:
            kind = tr.get("kind")
            if claim["species"] == "한우" and kind and kind != "한우":
                out["warnings"].append(f"명세서는 '한우'인데 이력 기록은 '{kind}'")
            ttype = tr.get("trace_type") or ""
            if claim["species"] in ("돼지",) and ttype.startswith("CATTLE"):
                out["warnings"].append("돼지고기로 적혀 있는데 이력번호는 소")
            if claim["species"] in ("한우", "육우") and ttype.startswith("PIG"):
                out["warnings"].append("소고기로 적혀 있는데 이력번호는 돼지")
            actual_grade = _grade_of(tr.get("grade"))
            if claim["grade"] and actual_grade and actual_grade in GRADE_RANK and claim["grade"] in GRADE_RANK:
                if GRADE_RANK[actual_grade] < GRADE_RANK[claim["grade"]]:
                    out["warnings"].append(f"명세서 등급 {claim['grade']} ↔ 이력 등급 {actual_grade} (낮음)")
            for mem in tr.get("lot_member_grades") or []:
                g = _grade_of(mem.get("grade"))
                if claim["grade"] and g in GRADE_RANK and GRADE_RANK[g] < GRADE_RANK.get(claim["grade"], 0):
                    out["warnings"].append(f"묶음 안 개체 {mem['no']} 등급 {g} (명세서 {claim['grade']}보다 낮음)")
                    break
            bd = tr.get("butchery_date")
            if bd:
                try:
                    bdd = datetime.strptime(bd.replace("-", "")[:8], "%Y%m%d").date()
                    out["days_since_butchery"] = (day - bdd).days
                    if out["days_since_butchery"] > 120:
                        out["warnings"].append(
                            f"도축일이 {bdd.isoformat()} ({out['days_since_butchery']}일 전) → 이 고기의 이력번호가 맞는지 확인")
                except ValueError:
                    pass
    elif claim["species"] in ("한우", "육우", "돼지"):
        out["warnings"].append("국내산 소·돼지인데 이력번호가 명세서에 없음 (음식점 납품 명세서 기재 의무)")

    grade_for_price = actual_grade if actual_grade in ("1++", "1+", "1", "2", "3") else claim["grade"]
    per_unit, est = line_base_qty(line.get("spec", ""), line.get("unit", ""), _KG_ITEM)
    if not per_unit:
        out.update(verdict="판정 불가", reason="규격을 kg으로 바꿀 수 없음")
        return out
    my = line["unit_price"] / per_unit
    # 고기 소매가는 지역별 조사처가 1곳뿐이라 전국 조사값의 중앙값을 쓴다
    r, used_grade = _retail_ref(claim, grade_for_price, day, None)
    a = _auction_ref(claim["species"], grade_for_price, day)
    out.update(my_price=round(my), per_unit_base=per_unit, refs={"retail": r, "auction": a},
               price_grade=used_grade or grade_for_price)
    if not r:
        if out["warnings"]:
            out.update(verdict="확인 필요", reason=f"{out['warnings'][0]} · 이 부위는 공공 소매가가 없어 가격은 판정하지 않음")
        elif tr and tr.get("found"):
            out.update(verdict="판정 불가", reason="이력·등급은 명세서와 일치 · 이 부위는 공공 소매가가 없어 가격은 판정하지 않음")
        else:
            out.update(verdict="판정 불가", reason="이 부위·등급의 공공 소매가가 없음")
        return out
    if claim["species"] == "한우" and claim["part"] and MEAT_PARTS["한우"].get(claim["part"]) != claim["part"]:
        out["part_note"] = f"'{claim['part']}' 공공 소매가가 없어 유사 부위 '{MEAT_PARTS['한우'][claim['part']]}' 가격과 비교"
    ratio = my / r["price"]
    fair_hi = r["price"] * RULES["meat_fair_ratio"]
    if ratio <= RULES["meat_fair_ratio"]:
        verdict, why = "적정", f"소매가의 {ratio*100:.0f}% (기준 {int(RULES['meat_fair_ratio']*100)}% 이하)"
    elif ratio <= RULES["meat_high_ratio"]:
        verdict, why = "조금 비쌈", f"소매가의 {ratio*100:.0f}% — 납품가가 소매가와 비슷함"
    else:
        verdict, why = "비쌈", f"소매가의 {ratio*100:.0f}% — 소매가보다 비쌈"
    if out["warnings"]:
        verdict, why = "확인 필요", f"{out['warnings'][0]} · 가격은 소매가의 {ratio*100:.0f}%"
    if out.get("part_note"):
        why += f" · {out['part_note']}"
    qty_base = per_unit * float(line.get("qty", 1))
    out.update(verdict=verdict, reason=why, fair_upper=round(fair_hi),
               fair_basis=f"부위 소매가 {r['price']:,}원의 {int(RULES['meat_fair_ratio']*100)}%",
               ceiling=r["price"], overpay=round(max(0.0, (my - fair_hi) * qty_base)),
               vs_fair_pct=round((my / fair_hi - 1) * 100, 1))
    return out
