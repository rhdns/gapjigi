"""판정 기준 검증: 지난 12개월(매월 15일 무렵) 실데이터로 경락가·중도매가·소매가 관계를 재고,
'적정 상한 = 중도매가 × 1.25'가 어디에 놓이는지 확인한다. 결과는 docs/기준검증.md.
사용: python tests/calibrate.py 2026-11-30
"""
import sys
from datetime import date
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from napum.catalog import ITEMS  # noqa: E402
from napum.config import RULES  # noqa: E402
from napum.refs import auction_pairs, _wquant, kamis_values  # noqa: E402
from napum import sources  # noqa: E402

end = date.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else "2026-11-30")
days = []
for i in range(12):
    m = end.month - i
    y = end.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    days.append(date(y, m, 15) if i else end)

margin = RULES["delivery_margin"]
recs = []
for d in days:
    dm, mid_rows = sources.kamis_latest("periodWholesale", d)
    dr, ret_rows = sources.kamis_latest("periodRetail", d)
    da, at_rows = sources.at_trades_latest(d, "110001")
    for k, it in ITEMS.items():
        if not it.get("kw") or not it.get("kr") or it.get("base") == "ea":
            continue
        _, mv = kamis_values(mid_rows, it["kw"], it, "서울", ("상품",))
        _, rv = kamis_values(ret_rows, it["kr"], it, "서울")
        if not mv or not rv:
            continue
        M, R = median(v[0] for v in mv), median(v[0] for v in rv)
        W = None
        if "at" in it and at_rows:
            pairs, _ = auction_pairs(at_rows, it)
            if pairs:
                (W,), _ = _wquant(pairs, [0.5])
        est = any(v[1] for v in mv) or any(v[1] for v in rv)
        recs.append(dict(day=d.isoformat(), item=k, cat=it["cat"], W=W, M=M, R=R, est=est))

ok = [r for r in recs if not r["est"]]
fair_lt_R = [r for r in ok if r["M"] * (1 + margin) < r["R"]]
pos = [((r["M"] * (1 + margin)) - r["M"]) / (r["R"] - r["M"]) for r in ok if r["R"] > r["M"]]
mw = [r["M"] / r["W"] for r in ok if r["W"]]
rm = [r["R"] / r["M"] for r in ok]
M_over_R = [r for r in ok if r["M"] >= r["R"]]

by_cat = {}
for r in ok:
    by_cat.setdefault(r["cat"], []).append(r)

lines = [
    "# 판정 기준 검증 보고서",
    "",
    f"- 기간: {days[-1].isoformat()} ~ {days[0].isoformat()} (매월 15일 무렵 + 최근일, 12개 시점)",
    f"- 대상: 중도매가·소매가가 모두 조사되는 품목 × 시점 = **{len(ok)}건** (개수→kg 환산 추정 건 {len(recs) - len(ok)}건 제외)",
    "- 데이터: KAMIS 중도매인 판매가(서울, 상품) · KAMIS 소매가(서울, 조사처 중앙값) · aT 가락시장 경락가(거래량 가중 중앙값)",
    "",
    "## 핵심 결과",
    "",
    "| 지표 | 값 | 뜻 |",
    "|---|---|---|",
    f"| 중도매가 ÷ 경락가 (중앙값) | **{median(mw):.2f}배** | 경매 뒤 중도매 단계에서 붙는 값 |",
    f"| 소매가 ÷ 중도매가 (중앙값) | **{median(rm):.2f}배** | 식당이 사는 값의 위쪽 끝(소매)과 아래쪽 끝(중도매)의 간격 |",
    f"| 적정 상한(중도매가×{1 + margin:.2f})이 소매가보다 낮은 비율 | **{len(fair_lt_R) / len(ok) * 100:.0f}%** | 이 비율만큼은 '조금 비쌈' 구간(상한~소매가)이 실제로 존재 |",
    f"| 중도매~소매 구간에서 적정 상한의 위치 (중앙값) | **{median(pos) * 100:.0f}% 지점** | 0%=중도매가, 100%=소매가 |",
    f"| 중도매가가 소매가 이상인 경우 | {len(M_over_R)}건 ({len(M_over_R) / len(ok) * 100:.0f}%) | 김장철 대형마트 할인 등. 이때는 소매가 이상이면 '비쌈' |",
    "",
    "## 분류별",
    "",
    "| 분류 | 건수 | 소매가÷중도매가 | 상한<소매가 비율 |",
    "|---|---|---|---|",
]
for cat, rs in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
    lt = sum(1 for r in rs if r["M"] * (1 + margin) < r["R"])
    lines.append(f"| {cat} | {len(rs)} | {median(r['R'] / r['M'] for r in rs):.2f}배 | {lt / len(rs) * 100:.0f}% |")

lines += ["", "## 품목별 (소매가÷중도매가 중앙값, 높은 순 상위 15)", "", "| 품목 | 시점 수 | 소매÷중도매 | 중도매÷경락 |", "|---|---|---|---|"]
per = {}
for r in ok:
    per.setdefault(r["item"], []).append(r)
rows = sorted(per.items(), key=lambda kv: -median(x["R"] / x["M"] for x in kv[1]))
for k, rs in rows[:15]:
    w = [x["M"] / x["W"] for x in rs if x["W"]]
    lines.append(f"| {k} | {len(rs)} | {median(x['R'] / x['M'] for x in rs):.2f}배 | {median(w):.2f}배 |" if w else
                 f"| {k} | {len(rs)} | {median(x['R'] / x['M'] for x in rs):.2f}배 | - |")

lines += ["", "## 해석", "",
          f"- 식당 납품가는 보통 중도매가(아래)와 소매가(위) 사이에 있다. 소매가는 중도매가의 약 {median(rm):.1f}배라서, "
          f"중도매가에 배송·소분 {int(margin * 100)}%를 더한 적정 상한은 그 구간의 **아래쪽 약 {median(pos) * 100:.0f}% 지점**에 놓인다.",
          "- 즉 '적정'은 도매 수준에 가까운 값으로 보수적으로 잡고, 상한~소매가는 '조금 비쌈', 소매가 이상은 '비쌈'으로 나눈다.",
          f"- 중도매가가 조사되지 않는 품목(나물·쌈채소 등)은 실측 중도매가÷경락가({median(mw):.2f}배)를 반올림한 "
          f"{RULES['auction_to_mid']}배로 중도매가를 추정하고, 같은 배송·소분 {int(margin * 100)}%를 더한다 "
          f"(경락가의 {RULES['auction_to_mid'] * (1 + margin):.2f}배). 두 기준이 같은 위치에 놓이도록 맞춘 값이다.",
          "- 상한을 더 느슨하게 잡을수록 비싼 납품을 놓치고, 더 빡빡하게 잡을수록 정상 배송비까지 '비쌈'으로 본다. "
          "이 값은 `napum/config.py`의 `RULES[\"delivery_margin\"]`으로 바꿀 수 있고, 판정 화면에 근거 문구로 항상 표시된다.",
          "- 한계: 실제 식당 납품가 공개 통계가 없어 '정답'과 비교한 검증은 아니다. 공공 가격 사이의 상대 위치를 보여 주는 검증이다."]
out = ROOT / "docs" / "기준검증.md"
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines[:20]))
