"""규격·단위 문자열을 기준 단위(kg 또는 개)로 바꾼다."""
import re

_NUM_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|g|개|구|장|포기|마리|단|ℓ|l|ml|L)", re.IGNORECASE)


def parse_amount(text: str):
    """'15kg', '4kg 박스', '20개입', '30구' -> (수, 단위). 여러 개면 kg/g 우선."""
    if not text:
        return None
    found = [(float(m.group(1)), m.group(2).lower()) for m in _NUM_UNIT.finditer(text)]
    if not found:
        return None
    for v, u in found:
        if u in ("kg", "g"):
            return v, u
    return found[0]


def to_base(amount, unit: str, item: dict):
    """(수, 단위) -> (기준단위 수량, 추정 여부). 바꿀 수 없으면 (None, False)."""
    base = item.get("base", "kg")
    u = (unit or "").lower()
    if base == "ea":
        if u in ("개", "구", "장", "ea"):
            return amount, False
        return None, False
    if u == "kg":
        return amount, False
    if u == "g":
        return amount / 1000, False
    if u in ("개", "포기", "ea") and item.get("ea"):
        return amount * item["ea"], True
    if u == "단" and item.get("bunch"):
        return amount * item["bunch"], True
    return None, False


def line_base_qty(spec: str, unit: str, item: dict):
    """명세서 한 줄의 '1 단위'가 기준단위로 얼마인지. 규격(spec)을 먼저 본다."""
    a = parse_amount(spec)
    if a:
        q, est = to_base(a[0], a[1], item)
        if q:
            return q, est
    # 규격이 없으면 단위 자체 (kg, 개, 단, 포기)
    a = parse_amount(f"1{unit}") if unit else None
    if a:
        return to_base(a[0], a[1], item)
    return None, False


def kamis_row_base_qty(row: dict, item: dict):
    """KAMIS 행의 가격 1개가 기준단위로 얼마인지. unit_sz 예: '20', '10kg(그물망 3포기)'."""
    sz, unit = (row.get("unit_sz") or "").strip(), (row.get("unit") or "").strip()
    a = parse_amount(sz + unit) or parse_amount(sz)
    if a:
        return to_base(a[0], a[1], item)
    return None, False
