"""휴대폰으로 찍은 것 같은 '손글씨 거래명세표' 사진을 만든다 (시연·OCR 시험용, 가상 업체).

식자재 가게에서 흔히 쓰는 먹지 거래명세표(빨간 인쇄 양식)에 볼펜으로 적고 도장을 찍은 뒤,
종이 질감 · 기울어진 촬영 각도 · 그림자 · 흐림 · JPEG 압축을 넣는다.

사용: python samples/make_photo_invoice.py samples/p1_hansik.json samples/p1_hansik_photo.jpg [seed]
글꼴: samples/fonts/NanumPenScript-Regular.ttf (SIL OFL, 네이버 나눔손글씨 펜), 인쇄 글자는 Windows 나눔고딕.
"""
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
PEN = str(HERE / "fonts" / "NanumPenScript-Regular.ttf")
GOTHIC = r"C:\Windows\Fonts\NanumGothic.ttf"
GOTHIC_B = r"C:\Windows\Fonts\NanumGothicBold.ttf"

RED = (196, 58, 52)      # 먹지 양식 인쇄색
INK = (28, 40, 110)      # 파란 볼펜
S = 2                    # 2배로 그린 뒤 줄인다


def font(path, size):
    return ImageFont.truetype(path, int(size * S))


def hand(layer: Image.Image, xy, text, size=34, rnd=random, anchor="l"):
    """손글씨 한 덩어리: 크기·기울기·위치·진하기를 조금씩 흔든다."""
    f = font(PEN, size * rnd.uniform(0.93, 1.08))
    tmp = Image.new("RGBA", (int(len(text) * size * S * 0.9) + 60, int(size * S * 1.8)), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    alpha = rnd.randint(200, 245)
    d.text((20, 10), text, font=f, fill=INK + (alpha,))
    tmp = tmp.rotate(rnd.uniform(-2.5, 2.5), resample=Image.BICUBIC, expand=True)
    bbox = tmp.getbbox() or (0, 0, 1, 1)
    tmp = tmp.crop(bbox)
    x, y = xy[0] * S + rnd.uniform(-4, 4) * S, xy[1] * S + rnd.uniform(-3, 3) * S - tmp.height / 2
    if anchor == "r":
        x -= tmp.width
    elif anchor == "c":
        x -= tmp.width / 2
    layer.alpha_composite(tmp, (int(x), int(y)))


def printed(d: ImageDraw.ImageDraw, xy, text, size=17, bold=False, anchor="lm", fill=RED):
    d.text((xy[0] * S, xy[1] * S), text, font=font(GOTHIC_B if bold else GOTHIC, size), fill=fill, anchor=anchor)


def draw_form(st: dict, rnd: random.Random) -> Image.Image:
    W, H = 1000, 1380
    paper = Image.new("RGBA", (W * S, H * S), (250, 247, 238, 255))
    d = ImageDraw.Draw(paper)
    lw = 2 * S

    def line(x1, y1, x2, y2, w=1):
        d.line((x1 * S, y1 * S, x2 * S, y2 * S), fill=RED, width=w * S)

    def box(x1, y1, x2, y2, w=1):
        d.rectangle((x1 * S, y1 * S, x2 * S, y2 * S), outline=RED, width=w * S)

    # 제목
    printed(d, (500, 70), "거  래  명  세  표", 40, True, "mm")
    printed(d, (500, 112), "(공급받는자 보관용)", 17, False, "mm")
    printed(d, (60, 70), "No.", 18, True)

    # 왼쪽: 날짜 · 받는 곳
    box(40, 140, 440, 330, 2)
    for x, ch in ((165, "년"), (270, "월"), (375, "일")):
        printed(d, (x, 180), ch, 19)
    line(40, 215, 440, 215)
    printed(d, (410, 262), "귀하", 20, True, "rm")
    line(60, 285, 360, 285)
    printed(d, (60, 312), "아래와 같이 계산합니다.", 16)

    # 오른쪽: 공급자
    box(460, 140, 960, 330, 2)
    line(500, 140, 500, 330)
    for i, ch in enumerate("공급자"):
        printed(d, (480, 185 + i * 50), ch, 19, True, "mm")
    rows_y = [140, 188, 236, 284, 330]
    for y in rows_y[1:-1]:
        line(500, y, 960, y)
    line(580, 140, 580, 330)
    line(760, 188, 760, 236)
    line(820, 188, 820, 236)
    line(760, 284, 760, 330)
    line(820, 284, 820, 330)
    printed(d, (540, 164), "등록번호", 15, False, "mm")
    printed(d, (540, 212), "상    호", 15, False, "mm")
    printed(d, (790, 212), "성명", 15, False, "mm")
    printed(d, (540, 260), "주    소", 15, False, "mm")
    printed(d, (540, 307), "업    태", 15, False, "mm")
    printed(d, (790, 307), "종목", 15, False, "mm")

    # 품목 표
    top, rh, nrows = 360, 52, 15
    cols = [40, 110, 330, 440, 510, 640, 800, 960]
    heads = ["월/일", "품    목", "규 격", "수량", "단  가", "공 급 가 액", "비  고"]
    box(40, top, 960, top + rh * (nrows + 1), 2)
    for x in cols[1:-1]:
        line(x, top, x, top + rh * (nrows + 1))
    for i in range(1, nrows + 1):
        line(40, top + rh * i, 960, top + rh * i, 2 if i == 1 else 1)
    for (a, b), h in zip(zip(cols, cols[1:]), heads):
        printed(d, ((a + b) / 2, top + rh / 2), h, 16, True, "mm")
    # 합계 줄
    yb = top + rh * (nrows + 1)
    box(40, yb, 960, yb + 60, 2)
    line(220, yb, 220, yb + 60)
    line(640, yb, 640, yb + 60)
    line(760, yb, 760, yb + 60)
    printed(d, (130, yb + 30), "합 계 금 액", 18, True, "mm")
    printed(d, (700, yb + 30), "인수자", 17, True, "mm")
    printed(d, (60, yb + 95), "※ 위 금액을 정히 영수(청구)함.            가상 업체 · 시연용 명세서", 14)

    ink = Image.new("RGBA", paper.size, (0, 0, 0, 0))
    y0, m0, d0 = st["date"].split("-")
    hand(ink, (125, 70), str(rnd.randint(1200, 1999)), 34, rnd)
    hand(ink, (155, 178), y0, 34, rnd, "r")
    hand(ink, (258, 178), str(int(m0)), 34, rnd, "r")
    hand(ink, (363, 178), str(int(d0)), 34, rnd, "r")
    hand(ink, (90, 260), st["store"], 42, rnd)
    hand(ink, (600, 164), st.get("biz_no", "123-45-67890"), 30, rnd)
    hand(ink, (600, 212), st["supplier"], 34, rnd)
    hand(ink, (840, 212), st.get("owner", "김OO"), 32, rnd)
    hand(ink, (600, 260), st.get("address", "서울 송파구 가락동"), 28, rnd)
    hand(ink, (600, 307), "도소매", 30, rnd)
    hand(ink, (840, 307), st.get("kind", "농산물"), 30, rnd)

    total = 0
    for i, ln in enumerate(st["lines"]):
        cy = top + rh * (i + 1) + rh / 2
        amt = int(ln["unit_price"] * ln["qty"])
        total += amt
        if i == 0:
            hand(ink, (75, cy), f"{int(m0)}/{int(d0)}", 30, rnd, "c")
        else:
            hand(ink, (75, cy), "〃", 28, rnd, "c")
        hand(ink, (122, cy), ln["name"], 36, rnd)
        hand(ink, (385, cy), ln.get("spec_hand") or ln.get("spec", ""), 30, rnd, "c")
        hand(ink, (475, cy), f"{ln['qty']:g}", 34, rnd, "c")
        hand(ink, (630, cy), f"{int(ln['unit_price']):,}", 34, rnd, "r")
        hand(ink, (790, cy), f"{amt:,}", 34, rnd, "r")
        if ln.get("note"):
            hand(ink, (812, cy), ln["note"], 26, rnd)
    hand(ink, (620, yb + 30), f"{total:,}", 40, rnd, "r")
    hand(ink, (300, yb + 30), "₩", 34, rnd)
    # 인수자 서명 (구불구불한 선)
    pts = [(790 + k * 9 + rnd.uniform(-2, 2), yb + 32 + 10 * np.sin(k * 1.3) + rnd.uniform(-3, 3)) for k in range(16)]
    ImageDraw.Draw(ink).line([(x * S, y * S) for x, y in pts], fill=INK + (220,), width=3 * S, joint="curve")

    # 공급자 도장 (빨간 원형 도장, 조금 번진 느낌)
    seal = Image.new("RGBA", (130 * S, 130 * S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(seal)
    sd.ellipse((6 * S, 6 * S, 124 * S, 124 * S), outline=(205, 30, 40, 200), width=6 * S)
    name = st["supplier"][:4]
    sd.text((65 * S, 50 * S), name[:2], font=font(GOTHIC_B, 30), fill=(205, 30, 40, 200), anchor="mm")
    sd.text((65 * S, 86 * S), name[2:4] or "인", font=font(GOTHIC_B, 30), fill=(205, 30, 40, 200), anchor="mm")
    seal = seal.rotate(rnd.uniform(-20, 20), resample=Image.BICUBIC)
    seal = seal.filter(ImageFilter.GaussianBlur(0.8 * S))
    ink.alpha_composite(seal, (int(812 * S), int(160 * S)))

    paper.alpha_composite(ink)
    return paper.resize((W, H), Image.LANCZOS).convert("RGB")


def _perspective_coeffs(src, dst):
    """dst 네 점 → src 네 점으로 보내는 PIL PERSPECTIVE 계수."""
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        B += [u, v]
    return np.linalg.solve(np.array(A, float), np.array(B, float)).tolist()


def photograph(paper: Image.Image, rnd: random.Random) -> Image.Image:
    w, h = paper.size
    # 종이 결 · 접힌 자국
    arr = np.asarray(paper).astype(np.float32)
    noise = np.random.default_rng(rnd.randint(0, 9999)).normal(0, 4.0, arr.shape[:2])[..., None]
    arr = arr + noise
    fold = int(h * rnd.uniform(0.45, 0.55))
    arr[fold - 2:fold + 2] *= 0.94
    paper = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    # 주방 스테인리스 작업대 같은 배경
    BW, BH = int(w * 1.28), int(h * 1.18)
    bg = np.zeros((BH, BW, 3), np.float32)
    grad = np.linspace(0, 1, BW)[None, :, None]
    bg += np.array([150, 152, 150]) * (0.85 + 0.25 * grad)
    streak = np.random.default_rng(1).normal(0, 6, (1, BW, 1))
    bg += streak
    bg += np.random.default_rng(2).normal(0, 3, (BH, BW, 1))
    bg = Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8))

    # 기울어진 각도로 찍은 것처럼 (원근 변환)
    j = lambda a: rnd.uniform(-a, a)
    ox, oy = (BW - w) / 2, (BH - h) / 2
    dst = [(ox + 40 + j(25), oy + 30 + j(20)), (ox + w - 10 + j(25), oy + 55 + j(20)),
           (ox + w + 25 + j(20), oy + h - 25 + j(20)), (ox - 5 + j(20), oy + h - 45 + j(20))]
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    coeffs = _perspective_coeffs(src, dst)
    mask = Image.new("L", (w, h), 255)
    warped = paper.transform((BW, BH), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    wmask = mask.transform((BW, BH), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    # 종이 그림자
    shadow = wmask.filter(ImageFilter.GaussianBlur(18))
    bg = Image.composite(Image.new("RGB", bg.size, (95, 97, 96)), bg, shadow.point(lambda v: int(v * 0.55)))
    bg.paste(warped, (0, 0), wmask)

    # 조명: 한쪽이 어둡고, 휴대폰 그림자가 살짝 드리움
    arr = np.asarray(bg).astype(np.float32)
    yy, xx = np.mgrid[0:BH, 0:BW]
    light = 1.06 - 0.22 * (xx / BW) * (yy / BH) - 0.10 * ((xx - BW / 2) ** 2 + (yy - BH / 2) ** 2) / (BW * BH / 2)
    cx, cy = BW * rnd.uniform(0.7, 0.85), BH * rnd.uniform(0.82, 0.95)
    phone = np.exp(-(((xx - cx) / (BW * 0.22)) ** 2 + ((yy - cy) / (BH * 0.12)) ** 2))
    light -= 0.16 * phone
    arr *= light[..., None]
    arr[..., 2] *= 0.97  # 형광등 아래 약간 따뜻한 색
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    # 약간 흔들림 · 초점
    img = img.filter(ImageFilter.GaussianBlur(rnd.uniform(0.6, 0.9)))
    img = img.resize((int(BW * 0.9), int(BH * 0.9)), Image.LANCZOS)
    return img


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 7
    rnd = random.Random(seed)
    st = json.loads(src.read_text(encoding="utf-8"))
    img = photograph(draw_form(st, rnd), rnd)
    img.save(out, "JPEG", quality=82)
    print(out, img.size)


if __name__ == "__main__":
    main()
