"""시연·테스트용 가상 거래명세서 이미지를 만든다 (samples/*.json → HTML → Edge 스크린샷).
사용: python samples/make_statement_image.py samples/s1_hansik.json samples/s1_hansik.png
"""
import json
import subprocess
import sys
from pathlib import Path

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

src, out = Path(sys.argv[1]), Path(sys.argv[2])
st = json.loads(src.read_text(encoding="utf-8"))
rows = ""
total = 0
for i, ln in enumerate(st["lines"], 1):
    amt = int(ln["unit_price"] * ln["qty"])
    total += amt
    trace = ln.get("trace_no") or ""
    rows += (f"<tr><td>{i}</td><td class=l>{ln['name']}</td><td>{ln.get('spec','')}</td><td>{ln.get('unit','')}</td>"
             f"<td>{ln['qty']:g}</td><td class=r>{int(ln['unit_price']):,}</td><td class=r>{amt:,}</td><td>{trace}</td></tr>")
html = f"""<!doctype html><meta charset=utf-8><style>
body{{font-family:'Malgun Gothic';margin:20px;background:#fdfcf7}}h1{{text-align:center;letter-spacing:12px;font-size:26px}}
table{{border-collapse:collapse;width:100%;font-size:14px}}td,th{{border:1px solid #333;padding:5px 6px;text-align:center}}
th{{background:#eee}}.l{{text-align:left}}.r{{text-align:right}}.hd td{{border:none;text-align:left;font-size:14px}}
.mark{{color:#b00;font-size:12px}}</style>
<h1>거 래 명 세 서</h1><p class=mark>※ 시연용 가상 명세서 (실제 거래 아님)</p>
<table class=hd><tr><td>공급받는자: {st['store']} 귀하</td><td>공급자: {st['supplier']}</td></tr>
<tr><td>거래일자: {st['date']}</td><td>사업자번호: 000-00-00000</td></tr></table><br>
<table><tr><th>No</th><th>품목</th><th>규격</th><th>단위</th><th>수량</th><th>단가</th><th>금액</th><th>이력번호</th></tr>{rows}
<tr><td colspan=6>합 계</td><td class=r><b>{total:,}</b></td><td></td></tr></table>"""
tmp = out.with_suffix(".html")
tmp.write_text(html, encoding="utf-8")
h = 260 + 32 * len(st["lines"])
subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size=900,{h}",
                f"--screenshot={out.resolve()}", tmp.resolve().as_uri()], check=False, capture_output=True)
tmp.unlink(missing_ok=True)
print(out, out.exists())
