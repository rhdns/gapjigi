"""거래명세서 사진 → 품목표 (Claude 비전 + 구조화 출력).

빌더가 자체 모델로 사진을 읽는다면 이 모듈 없이 judge_statement에 표를 바로 넘겨도 된다.
ANTHROPIC_API_KEY(또는 ant auth 프로필)가 있어야 동작한다.
"""
import base64
import mimetypes

from pydantic import BaseModel, Field

from . import config  # noqa: F401  (.env의 ANTHROPIC_API_KEY 로드)

MODEL = "claude-opus-5-5"

PROMPT = """이 사진은 한국 식당이 식자재 업체에게서 받은 거래명세서(납품 명세서)입니다.
표의 각 줄을 빠짐없이 읽어 구조화해 주세요.

규칙:
- 사진에 실제로 적힌 값만 옮기고, 보이지 않거나 읽을 수 없는 칸은 비워 두세요(추측 금지).
- 단가(unit_price)는 1단위 가격입니다. 단가 칸이 없고 금액만 있으면 금액÷수량으로 계산하고 price_from_amount를 true로 하세요.
- 규격(spec)에는 무게·용량·개수(예: 1kg, 15kg, 18L, 30구, 20개입)를 그대로 적으세요.
- 축산물 이력번호(12자리 숫자) 또는 묶음번호(L로 시작)가 보이면 trace_no에 적으세요.
- 원산지가 적혀 있으면 origin에 적으세요.
- std_name에는 시세 비교용 일반 품목명을 적으세요. 고기는 축종·부위·등급을 남기고, 가공품은 브랜드를 뺀 제품 종류만 적으세요.
- 합계·부가세·공급가액 줄은 품목이 아니므로 넣지 마세요.
- 글씨가 흐려 확신이 없는 줄은 uncertain을 true로 하세요."""


class OcrLine(BaseModel):
    name: str = Field(description="품목명 (명세서에 적힌 그대로)")
    std_name: str = Field("", description="표준 품목명: 브랜드·수식어를 뺀 일반 이름 (예: '국내산 깐마늘(대)'→'깐마늘', '파채'→'대파', '백설 식용유'→'식용유', '한우 등심 1++'→'한우 등심 1++')")
    spec: str = Field("", description="규격")
    unit: str = Field("", description="단위")
    qty: float = Field(1, description="수량")
    unit_price: float = Field(description="단가(원)")
    amount: float | None = Field(None, description="금액(원)")
    trace_no: str | None = None
    origin: str | None = None
    price_from_amount: bool = False
    uncertain: bool = False


class OcrStatement(BaseModel):
    supplier: str = Field("", description="공급자(업체)명")
    date: str = Field("", description="거래일자 YYYY-MM-DD, 없으면 빈 문자열")
    lines: list[OcrLine]
    total: float | None = Field(None, description="명세서 합계 금액")


def read_statement_image(image_bytes: bytes, media_type: str | None = None) -> dict:
    import anthropic

    media_type = media_type or "image/jpeg"
    client = anthropic.Anthropic()
    data = base64.standard_b64encode(image_bytes).decode("utf-8")
    try:
        resp = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # 안전 분류기 거절 시 서버가 대체 모델로 재시도
            output_config={"effort": "medium"},
            output_format=OcrStatement,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}},
                {"type": "text", "text": PROMPT},
            ]}],
        )
    except anthropic.AuthenticationError:
        return {"ok": False, "error": "Claude API 인증 실패 (ANTHROPIC_API_KEY 확인)"}
    except anthropic.RateLimitError:
        return {"ok": False, "error": "요청이 많아 잠시 후 다시 시도해 주세요"}
    except anthropic.APIStatusError as e:
        return {"ok": False, "error": f"사진 판독 API 오류 ({e.status_code})"}
    except anthropic.APIConnectionError:
        return {"ok": False, "error": "사진 판독 서버에 연결하지 못했습니다"}
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return {"ok": False, "error": "사진을 판독하지 못했습니다. 더 밝고 반듯하게 다시 찍어 주세요."}
    st = resp.parsed_output.model_dump()
    # 합계 검산: 줄 금액 합과 명세서 합계가 크게 다르면 알려 준다
    calc = sum((ln["amount"] if ln.get("amount") else ln["unit_price"] * ln["qty"]) for ln in st["lines"])
    st["check"] = {"lines_sum": round(calc), "total": st.get("total"),
                   "match": (abs(calc - st["total"]) <= max(10, st["total"] * 0.01)) if st.get("total") else None,
                   "uncertain_lines": [i for i, ln in enumerate(st["lines"]) if ln["uncertain"]]}
    return {"ok": True, "statement": st}


def read_statement_file(path: str) -> dict:
    mt = mimetypes.guess_type(path)[0] or "image/jpeg"
    with open(path, "rb") as f:
        return read_statement_image(f.read(), mt)
