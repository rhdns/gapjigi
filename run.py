"""명세서 JSON을 판정해 사람이 읽는 결과를 출력하고 JSON으로 저장한다.

사용: python run.py samples/s1_hansik.json [--no-save] [--out result.json]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from napum.statement import judge_statement  # noqa: E402

BADGE = {"적정": "🟢 적정", "조금 비쌈": "🟡 조금 비쌈", "비쌈": "🔴 비쌈", "확인 필요": "🟣 확인 필요", "판정 불가": "⚪ 판정 불가"}


def fmt(n):
    return "-" if n is None else f"{int(round(n)):,}"


def render(res):
    s = res["summary"]
    lines = [f"■ {s['store']} · {s['supplier']} · {s['date']} 명세서 ({s['lines']}줄, 합계 {fmt(s['total'])}원)"]
    c = s["counts"]
    lines.append("  " + " · ".join(f"{k} {v}" for k, v in c.items() if v))
    lines.append(f"  판정 가능 비율(금액 기준) {s['coverage_pct']}% · 적정 상한 대비 더 낸 돈 추정 {fmt(s['overpay_estimate'])}원")
    if s["total"]:
        lines.append("  판정 방법별 금액 비중: " + " · ".join(
            f"{k} {v / s['total'] * 100:.0f}%" for k, v in s["coverage_by_method"].items() if v))
    if s.get("pattern"):
        lines.append(f"  ⚠ {s['pattern']}")
    lines.append("")
    for r in res["results"]:
        ln = r["line"]
        head = f"{BADGE[r['verdict']]}  {ln['name']} {ln.get('spec','')} × {ln.get('qty',1)}{ln.get('unit','')} @ {fmt(ln['unit_price'])}원"
        lines.append(head)
        if r.get("my_price") is not None:
            unit = r.get("base_unit", "kg")
            est = " (개수→kg 환산 추정)" if r.get("unit_estimated") else ""
            fair = f" · 적정 상한 {fmt(r['fair_upper'])}원 ({r.get('fair_basis','')})" if r.get("fair_upper") else ""
            lines.append(f"     내 단가 {fmt(r['my_price'])}원/{unit}{est}{fair}")
            refs = r.get("refs") or {}
            parts = []
            if refs.get("auction"):
                a = refs["auction"]
                if "p50" in a:
                    parts.append(f"경락 {fmt(a['p10'])}~{fmt(a['p90'])} (중앙 {fmt(a['p50'])}, {a['date']} {a['market']} {a['trades']}건)")
                else:
                    parts.append(f"도체 경락 {fmt(a['price'])} ({a['grade']}, {a['period']}, {a['head']}두)")
            if refs.get("mid"):
                m = refs["mid"]
                parts.append(f"중도매 {fmt(m['price'])} ({m['region']} {m['date']})")
            if refs.get("retail"):
                t = refs["retail"]
                parts.append(f"소매 {fmt(t['price'])} ({fmt(t['min'])}~{fmt(t['max'])}, {t['region']} {t['n']}곳)")
            if parts:
                lines.append("     근거: " + " | ".join(parts))
        if r.get("trace"):
            t = r["trace"]
            if t.get("found"):
                lines.append(f"     이력 {t['trace_no']}: {t.get('kind') or ''} {t.get('sex') or ''} · 등급 {t.get('grade') or '-'} · 도축 {t.get('butchery_date') or '-'} {t.get('butchery_place') or ''}")
            else:
                lines.append(f"     이력 {t.get('trace_no')}: 조회 안 됨")
        if r.get("vs_last"):
            v = r["vs_last"]
            lines.append(f"     지난번({v['date']}) {fmt(v['unit_price'])}원 대비 {v['change_pct']:+.1f}%")
        lines.append(f"     → {r.get('reason','')}")
        if r.get("note"):
            lines.append(f"       (공공 시세: {r['note']})")
    if res["questions"]:
        lines.append("\n■ 업체에 물어볼 것")
        for q in res["questions"]:
            lines.append(f"  - {q}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("statement")
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--html", help="판정 카드 HTML 저장 경로")
    a = ap.parse_args()
    stmt = json.loads(Path(a.statement).read_text(encoding="utf-8"))
    res = judge_statement(stmt, save=not a.no_save)
    print(render(res))
    if a.out:
        Path(a.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.html:
        from napum.report_html import render_html
        Path(a.html).write_text(render_html(res), encoding="utf-8")


if __name__ == "__main__":
    main()
