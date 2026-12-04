"""명세서로 음식점 원산지 표시판 초안 만들기.

표시 대상(농수산물의 원산지 표시 등에 관한 법률 시행령 기준):
축산 6종(소·돼지·닭·오리·양·염소), 쌀, 배추김치(배추·고춧가루), 콩, 수산 20종.
"""
from .catalog import _norm

LIVESTOCK = {"소고기": ["한우", "육우", "소고기", "쇠고기", "등심", "갈비살", "안심", "양지", "차돌", "채끝", "부채", "우둔", "설도"],
             "돼지고기": ["돼지", "돈육", "한돈", "삼겹", "목살", "목심", "앞다리", "전지", "항정", "등갈비"],
             "닭고기": ["닭", "육계"], "오리고기": ["오리"], "양고기": ["양고기", "램"], "염소고기": ["염소", "흑염소"]}
OTHERS = {"쌀": ["쌀", "백미"], "배추김치의 배추": ["배추김치", "김치"], "배추김치의 고춧가루": ["고춧가루", "고추가루"],
          "콩": ["콩", "두부", "대두"]}
SEAFOOD = ["넙치", "광어", "조피볼락", "우럭", "참돔", "미꾸라지", "뱀장어", "장어", "낙지", "명태", "동태", "고등어", "갈치",
           "오징어", "꽃게", "참조기", "조기", "다랑어", "참치", "아귀", "주꾸미", "쭈꾸미", "가리비", "우렁쉥이", "멍게", "전복",
           "방어", "부세"]


def _origin_of(res: dict):
    ln = res["line"]
    if ln.get("origin"):
        return ln["origin"], "명세서"
    t = res.get("trace") or {}
    if t.get("found"):
        kind = t.get("kind")
        return f"국내산({kind})" if kind else "국내산", "이력번호"
    n = _norm(ln["name"])
    for w in ["미국", "호주", "캐나다", "스페인", "칠레", "멕시코", "중국", "베트남", "노르웨이", "러시아"]:
        if w in n:
            return w + "산", "품목명"
    if "국내산" in n or "국산" in n:
        return "국내산", "품목명"
    return None, None


def origin_board(results: list):
    rows, missing = [], []
    for res in results:
        n = _norm(res["line"]["name"])
        label = None
        for k, ws in LIVESTOCK.items():
            if any(w in n for w in ws):
                label = k
                break
        if not label and not any(x in n for x in ["콩나물", "쌀국수", "쌀떡", "김치찌개"]):
            for k, ws in OTHERS.items():
                if any(n == w or n.startswith(w) or w in n for w in ws):
                    label = k
                    break
        if not label:
            for w in SEAFOOD:
                if w in n:
                    label = w
                    break
        if not label:
            continue
        org, src = _origin_of(res)
        entry = {"item": label, "from_line": res["line"]["name"], "origin": org or "확인 필요", "source": src}
        rows.append(entry)
        if not org:
            missing.append(res["line"]["name"])
    text = ["[원산지 표시판]"] + [f"{r['item']}: {r['origin']}" for r in rows]
    return {"rows": rows, "missing": missing, "board_text": "\n".join(text),
            "note": "표시판은 메뉴별로 실제 사용 재료에 맞춰 최종 확인하세요. '확인 필요' 품목은 거래명세서·포장 표시로 원산지를 확인해야 합니다."}
