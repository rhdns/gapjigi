"""거래명세서 사진 → 품목표. 빌더의 값지기 에이전트가 사진을 읽고, 여기서는 형식 확인과 합계 검산만 한다.

에이전트 지시문의 [표만 읽기] 규칙과 짝을 이룬다: 첫 줄이 '[표만 읽기]'이면 판정하지 않고 JSON만 답한다.
"""
import json

from pydantic import BaseModel, Field, ValidationError

from . import agent

PROMPT = """[표만 읽기]
첨부한 거래명세서 사진의 표를 옮겨 적어 줘. 판정은 하지 말고 아래 모양의 JSON만 답해 줘.
{"supplier": "업체명", "date": "YYYY-MM-DD", "total": 합계금액,
 "lines": [{"name": "적힌 그대로의 품목명", "std_name": "브랜드·수식어를 뺀 일반 품목명", "spec": "규격", "unit": "단위",
            "qty": 수량, "unit_price": 단가, "amount": 금액, "trace_no": "이력번호", "origin": "원산지",
            "price_from_amount": false, "uncertain": false}]}
- 사진에 보이는 값만 옮기고, 안 보이는 칸은 글자면 "", 숫자면 null로 둬.
- 단가 칸이 없으면 금액÷수량으로 계산하고 price_from_amount를 true로 해.
- 합계·부가세 줄은 lines에 넣지 마. 글씨가 흐려 확신이 없는 줄은 uncertain을 true로 해."""

FAIL = "사진을 판독하지 못했습니다. 더 밝고 반듯하게 다시 찍어 주세요."


class OcrLine(BaseModel):
    name: str = Field(min_length=1)
    std_name: str | None = ""
    spec: str | None = ""
    unit: str | None = ""
    qty: float | None = 1
    unit_price: float | None = None
    amount: float | None = None
    trace_no: str | None = None
    origin: str | None = None
    price_from_amount: bool = False
    uncertain: bool = False


class OcrStatement(BaseModel):
    supplier: str | None = ""
    date: str | None = ""
    lines: list[OcrLine] = Field(min_length=1, max_length=200)
    total: float | None = None


def parse_statement(answer: str) -> dict:
    """에이전트 답에서 JSON을 꺼내 형식을 확인하고, 줄 금액의 합과 명세서 합계를 맞춰 본다."""
    i = answer.find("{")
    if i < 0:
        raise ValueError("JSON 없음")
    raw, _ = json.JSONDecoder().raw_decode(answer[i:])
    st = OcrStatement.model_validate(raw).model_dump()
    for ln in st["lines"]:
        for k in ("std_name", "spec", "unit"):
            ln[k] = ln[k] or ""
        ln["trace_no"], ln["origin"] = ln["trace_no"] or None, ln["origin"] or None
        ln["qty"] = ln["qty"] or 1
        if not ln["unit_price"]:  # 단가를 못 읽은 줄은 금액으로 계산하고, 그것도 없으면 사람이 채우게 한다
            ln["unit_price"] = round(ln["amount"] / ln["qty"]) if ln["amount"] else ""
            ln["price_from_amount"], ln["uncertain"] = bool(ln["amount"]), ln["uncertain"] or not ln["amount"]
    st["supplier"], st["date"] = st["supplier"] or "", st["date"] or ""
    calc = sum(ln["amount"] or (ln["unit_price"] or 0) * ln["qty"] for ln in st["lines"])
    st["check"] = {"lines_sum": round(calc), "total": st["total"],
                   "match": (abs(calc - st["total"]) <= max(10, st["total"] * 0.01)) if st["total"] else None,
                   "uncertain_lines": [i for i, ln in enumerate(st["lines"]) if ln["uncertain"]]}
    return st


def read_statement_image(image_bytes: bytes, media_type: str | None = None) -> dict:
    media_type = media_type or "image/jpeg"
    ext = {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(media_type, "jpg")
    try:
        answer = agent.run(PROMPT, [(f"statement.{ext}", media_type, image_bytes)])
    except agent.AgentError as e:
        return {"ok": False, "error": str(e)}
    try:
        return {"ok": True, "statement": parse_statement(answer)}
    except (ValueError, ValidationError):
        return {"ok": False, "error": FAIL}
