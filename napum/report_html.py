"""판정 결과(JSON)를 한 장짜리 HTML 판정 카드로 그린다."""
import html

STATUS = {  # 상태색 + 아이콘 + 라벨 (색만으로 뜻을 전달하지 않음)
    "적정": ("good", "✓"), "조금 비쌈": ("warning", "▲"), "비쌈": ("serious", "▲▲"),
    "확인 필요": ("critical", "!"), "판정 불가": ("none", "–"),
}

CSS = """
.viz-root{color-scheme:light;--surface-1:#fff;--page:#f9f9f9;--ink:#191919;--ink-2:#666;--grid:#e7e7e7;--axis:#c2c2c2;
--band:#b6d5f8;--mid:#1b64be;--retail:#666;--me:#191919;--ring:rgba(11,11,11,.10);
--good:#0aac23;--warning:#fbb315;--serious:#f18a59;--critical:#dc3c3d;--none:#c2c2c2}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;--page:#0b0b0b;
--ink:#efefef;--ink-2:#9c9c9c;--grid:#303030;--axis:#474747;--band:#1757ac;--mid:#84b9f3;--retail:#9c9c9c;--me:#efefef;--ring:rgba(255,255,255,.10);--none:#474747}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-1:#191919;--page:#0b0b0b;--ink:#efefef;--ink-2:#9c9c9c;--grid:#303030;
--axis:#474747;--band:#1757ac;--mid:#84b9f3;--retail:#9c9c9c;--me:#efefef;--ring:rgba(255,255,255,.10);--none:#474747}
*{box-sizing:border-box}body{margin:0;background:var(--page)}
.viz-root{font-family:system-ui,-apple-system,"Segoe UI","Malgun Gothic",sans-serif;color:var(--ink);background:var(--page);
max-width:860px;margin:0 auto;padding:24px 16px 48px}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:28px 0 10px}.sub{color:var(--ink-2);font-size:13px}
.hero{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}
.tile{background:var(--surface-1);border:1px solid var(--ring);border-radius:12px;padding:14px 16px;flex:1 1 180px}
.tile .k{font-size:12px;color:var(--ink-2)}.tile .v{font-size:26px;font-weight:700;margin-top:4px}
.counts{display:flex;gap:8px;flex-wrap:wrap}
.badge{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600;padding:3px 10px;border-radius:999px;
background:var(--surface-1);border:1px solid var(--ring)}
.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.card{background:var(--surface-1);border:1px solid var(--ring);border-radius:12px;padding:14px 16px;margin:10px 0}
.row{display:flex;justify-content:space-between;gap:12px;align-items:baseline;flex-wrap:wrap}
.name{font-weight:700}.meta{color:var(--ink-2);font-size:13px}.reason{font-size:14px;margin-top:6px}
.src{color:var(--ink-2);font-size:12px;margin-top:6px;line-height:1.5}
svg text{font-size:11px;fill:var(--ink-2);font-family:inherit}
.warn{color:var(--ink);font-size:13px;margin-top:6px;padding:6px 10px;border-left:3px solid var(--critical);background:var(--page)}
ul.q{padding-left:18px}ul.q li{margin:6px 0;font-size:14px}
.board{white-space:pre-line;font-size:15px;line-height:1.8;background:var(--surface-1);border:1px solid var(--ring);border-radius:12px;padding:14px 16px}
table{border-collapse:collapse;width:100%;font-size:13px;background:var(--surface-1)}
th,td{border-bottom:1px solid var(--grid);padding:6px 8px;text-align:right;font-variant-numeric:tabular-nums}
th:first-child,td:first-child{text-align:left}
"""


def _w(n):
    return "-" if n is None else f"{int(round(n)):,}"


def _badge(verdict, count=None):
    role, icon = STATUS.get(verdict, ("none", "–"))
    c = f" {count}" if count is not None else ""
    return f'<span class="badge"><span class="dot" style="background:var(--{role})"></span>{icon} {html.escape(verdict)}{c}</span>'


def _range_svg(r):
    """시세 구간 막대: 경락 10~90% 띠, 중도매·소매 눈금, 적정 상한 점선, 내 단가 점."""
    refs = r.get("refs") or {}
    a, m, t = refs.get("auction"), refs.get("mid"), refs.get("retail")
    if a and "p50" not in a:
        a = None  # 도체 경락가(뼈·지방 포함)는 부위 단가와 같은 눈금에 두지 않는다 (근거 문구에만 표시)
    my, fair = r.get("my_price"), r.get("fair_upper")
    vals = [v for v in [my, fair, (a or {}).get("p10"), (a or {}).get("p90"), (a or {}).get("price"),
                        (m or {}).get("price"), (t or {}).get("price")] if v]
    if not vals or my is None:
        return ""
    lo, hi = min(vals) * 0.9, max(vals) * 1.08
    W, H, x0, x1 = 760, 64, 10, 750

    def X(v):
        return x0 + (v - lo) / (hi - lo) * (x1 - x0)

    unit = r.get("base_unit", "kg")
    s = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="시세 구간과 내 단가">',
         f'<line x1="{x0}" y1="30" x2="{x1}" y2="30" stroke="var(--axis)" stroke-width="2"/>']
    if a and a.get("p10"):
        s.append(f'<rect x="{X(a["p10"]):.1f}" y="24" width="{max(4, X(a["p90"]) - X(a["p10"])):.1f}" height="12" rx="4" '
                 f'fill="var(--band)"><title>경락가 10~90%: {_w(a["p10"])}~{_w(a["p90"])}원/{unit}</title></rect>')
        s.append(f'<text x="{X(a["p10"]):.1f}" y="16">경락</text>')
    elif a and a.get("price"):
        s.append(f'<line x1="{X(a["price"]):.1f}" y1="22" x2="{X(a["price"]):.1f}" y2="38" stroke="var(--band)" stroke-width="4">'
                 f'<title>도체 경락가 {_w(a["price"])}원/kg</title></line>')
        s.append(f'<text x="{X(a["price"]):.1f}" y="16" text-anchor="middle">도체 경락</text>')
    if m:
        s.append(f'<line x1="{X(m["price"]):.1f}" y1="20" x2="{X(m["price"]):.1f}" y2="40" stroke="var(--mid)" stroke-width="2">'
                 f'<title>중도매가 {_w(m["price"])}원/{unit}</title></line>')
        s.append(f'<text x="{X(m["price"]):.1f}" y="56" text-anchor="middle">중도매 {_w(m["price"])}</text>')
    if fair:
        s.append(f'<line x1="{X(fair):.1f}" y1="14" x2="{X(fair):.1f}" y2="46" stroke="var(--ink-2)" stroke-width="1.5" '
                 f'stroke-dasharray="3 3"><title>적정 상한 {_w(fair)}원/{unit}</title></line>')
    if t:
        s.append(f'<line x1="{X(t["price"]):.1f}" y1="20" x2="{X(t["price"]):.1f}" y2="40" stroke="var(--retail)" stroke-width="2">'
                 f'<title>소매가 {_w(t["price"])}원/{unit}</title></line>')
        s.append(f'<text x="{X(t["price"]):.1f}" y="16" text-anchor="middle">소매 {_w(t["price"])}</text>')
    role = STATUS.get(r["verdict"], ("none", ""))[0]
    s.append(f'<circle cx="{X(my):.1f}" cy="30" r="7" fill="var(--{role})" stroke="var(--surface-1)" stroke-width="2">'
             f'<title>내 단가 {_w(my)}원/{unit}</title></circle>')
    s.append(f'<text x="{X(my):.1f}" y="56" text-anchor="middle" style="fill:var(--ink);font-weight:700">내 단가 {_w(my)}</text>')
    s.append("</svg>")
    return "".join(s)


def _sources(r):
    refs = r.get("refs") or {}
    out = []
    a, m, t = refs.get("auction"), refs.get("mid"), refs.get("retail")
    if a and "p50" in a:
        out.append(f"{a['source']} · {a['market']} {a['date']} · {a['trades']}건 {a['volume_kg']:,}kg · 중앙 {_w(a['p50'])}원")
    elif a:
        out.append(f"{a['source']} · {a['period']} · {a['grade']} {a['head']:,}두 · {_w(a['price'])}원/kg")
    if m:
        out.append(f"{m['source']} · {m['region']} {m['date']} · {_w(m['price'])}원")
    if t:
        out.append(f"{t['source']} · {t['region']} {t['date']} · {t['n']}곳 {_w(t['min'])}~{_w(t['max'])}원 (중앙 {_w(t['price'])})")
    if r.get("fair_basis"):
        out.append(f"적정 상한 = {r['fair_basis']}")
    return "<br>".join(html.escape(x) for x in out)


def render_html(res: dict) -> str:
    s = res["summary"]
    e = html.escape
    parts = [f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
             f'<title>납품 명세서 판정 · {e(s.get("store_name") or s["store"])} {e(s["date"])}</title><style>{CSS}</style></head><body><main class="viz-root">',
             f'<h1>{e(s["supplier"] or "")} 명세서 판정</h1><div class="sub">{e(s.get("store_name") or s["store"])} · {e(s["date"])} · {s["lines"]}줄 · 시세 지역 {e(s["region"])}</div>',
             '<div class="hero">',
             f'<div class="tile"><div class="k">적정 상한보다 더 낸 돈 (추정)</div><div class="v">{_w(s["overpay_estimate"])}원</div></div>',
             f'<div class="tile"><div class="k">명세서 합계</div><div class="v">{_w(s["total"])}원</div></div>',
             f'<div class="tile"><div class="k">판정한 금액 비율</div><div class="v">{s["coverage_pct"]}%</div></div></div>',
             '<div class="counts">' + "".join(_badge(k, v) for k, v in s["counts"].items() if v) + "</div>"]
    if s.get("pattern"):
        parts.append(f'<div class="warn">{e(s["pattern"])}</div>')

    order = {"확인 필요": 0, "비쌈": 1, "조금 비쌈": 2, "적정": 3, "판정 불가": 4}
    parts.append("<h2>줄별 판정</h2>")
    parts.append('<div class="src" style="display:flex;gap:16px;flex-wrap:wrap;align-items:center">'
                 '<span><svg width="28" height="10"><rect y="1" width="28" height="8" rx="4" fill="var(--band)"/></svg> 경락가 10~90% (바닥)</span>'
                 '<span><svg width="10" height="14"><line x1="5" y1="0" x2="5" y2="14" stroke="var(--mid)" stroke-width="2"/></svg> 중도매가</span>'
                 '<span><svg width="10" height="14"><line x1="5" y1="0" x2="5" y2="14" stroke="var(--ink-2)" stroke-width="1.5" stroke-dasharray="3 3"/></svg> 적정 상한</span>'
                 '<span><svg width="10" height="14"><line x1="5" y1="0" x2="5" y2="14" stroke="var(--retail)" stroke-width="2"/></svg> 소매가 (천장)</span>'
                 '<span><svg width="14" height="14"><circle cx="7" cy="7" r="6" fill="var(--ink-2)"/></svg> 내 단가</span></div>')
    for r in sorted(res["results"], key=lambda x: order.get(x["verdict"], 9)):
        ln = r["line"]
        unit = r.get("base_unit", "kg")
        est = " · 개수→kg 환산 추정" if r.get("unit_estimated") else ""
        my = f"내 단가 {_w(r['my_price'])}원/{unit}{est}" if r.get("my_price") is not None else ""
        parts.append('<div class="card"><div class="row">'
                     f'<div><span class="name">{e(ln["name"])}</span> <span class="meta">{e(ln.get("spec", ""))} × {ln.get("qty", 1):g}{e(ln.get("unit", ""))} · 단가 {_w(ln["unit_price"])}원</span></div>'
                     f'{_badge(r["verdict"])}</div>')
        if my:
            parts.append(f'<div class="meta">{e(my)} · 판정 방법: {e(r.get("method", ""))}</div>')
        parts.append(_range_svg(r))
        for w in r.get("warnings", []):
            parts.append(f'<div class="warn">! {e(w)}</div>')
        tr = r.get("trace")
        if tr and tr.get("found"):
            parts.append(f'<div class="src">이력 {e(tr["trace_no"])} · {e(tr.get("kind") or "")} {e(tr.get("sex") or "")} · 등급 {e(tr.get("grade") or "-")} · 도축 {e(tr.get("butchery_date") or "-")} {e(tr.get("butchery_place") or "")}</div>')
        if r.get("method") == "내 구매 이력" and r.get("history"):
            hist = " → ".join(f"{h['date'][5:]} {h.get('supplier') or ''} {_w(h['unit_price'])}" for h in r["history"][-4:])
            parts.append(f'<div class="src">내 구매 이력: {e(hist)} → 이번 {_w(ln["unit_price"])}</div>')
        if r.get("vs_last"):
            v = r["vs_last"]
            parts.append(f'<div class="src">같은 업체 지난번({e(v["date"])}) {_w(v["unit_price"])}원 대비 {v["change_pct"]:+.1f}%</div>')
        if r.get("long_term") and r["long_term"].get("headline"):
            parts.append(f'<div class="src">장기: {e(r["long_term"]["headline"])}</div>')
        if r.get("cheaper_elsewhere"):
            c = r["cheaper_elsewhere"]
            parts.append(f'<div class="src">더 싼 곳: {e(c["date"])} {e(c["supplier"] or "")} {_w(c["unit_price"])}원 (이번이 {c["diff_pct"]:+.1f}%)</div>')
        conf = f' <span class="meta">· 신뢰도 {e(r["confidence"])}</span>' if r.get("confidence") else ""
        parts.append(f'<div class="reason">{e(r.get("reason", ""))}{conf}</div>')
        src = _sources(r)
        if src:
            parts.append(f'<div class="src">{src}</div>')
        parts.append("</div>")

    if res.get("questions"):
        parts.append("<h2>업체에 물어볼 것</h2><ul class=\"q\">" + "".join(f"<li>{e(q)}</li>" for q in res["questions"]) + "</ul>")
    rc = res.get("recall") or {}
    if rc.get("matches"):
        parts.append("<h2>회수·판매중지 제품 확인</h2>")
        for mt in rc["matches"]:
            r0 = mt["recall"]
            parts.append(f'<div class="warn">! {e(mt["line"])} ↔ 회수 제품 "{e(r0["product"] or "")}" ({e(r0["company"] or "")}, {e(r0["date"])}) · 사유: {e(r0["reason"] or "")}</div>')
        parts.append(f'<div class="src">{e(rc.get("note", ""))}</div>')
    ob = res.get("origin_board")
    if ob and ob["rows"]:
        parts.append(f'<h2>원산지 표시판 초안</h2><div class="board">{e(ob["board_text"])}</div><div class="src">{e(ob["note"])}</div>')

    # 표 보기 (색 없이도 읽을 수 있게)
    parts.append("<h2>표로 보기</h2><table><tr><th>품목</th><th>내 단가</th><th>적정 상한</th><th>소매가</th><th>판정</th></tr>")
    for r in res["results"]:
        parts.append(f'<tr><td>{e(r["line"]["name"])}</td><td>{_w(r.get("my_price"))}</td><td>{_w(r.get("fair_upper"))}</td>'
                     f'<td>{_w(r.get("ceiling"))}</td><td>{e(r["verdict"])}</td></tr>')
    parts.append("</table>")
    parts.append('<p class="src">데이터: 한국농수산식품유통공사(aT) 공영도매시장 정산정보, KAMIS 중도매·소매가격, 축산물품질평가원 이력·경락가격 (공공데이터포털). '
                 '판정은 공공 시세 기준의 참고 정보이며, 거래 조건(배송·품질·결제)에 따라 적정 가격은 달라질 수 있습니다.</p>')
    parts.append("</main></body></html>")
    return "".join(parts)
