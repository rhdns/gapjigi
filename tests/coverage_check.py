"""카탈로그 전 품목이 실제 공공 시세에 연결되는지 점검한다. (네트워크/캐시 사용)
사용: python tests/coverage_check.py 2026-11-27
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from napum.catalog import ITEMS  # noqa: E402
from napum.config import DEFAULT_MARKET  # noqa: E402
from napum.refs import retail, wholesale_auction, wholesale_mid  # noqa: E402

day = date.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else "2026-11-27")
bad = []
for k, it in ITEMS.items():
    a = wholesale_auction(it, day, DEFAULT_MARKET) if "at" in it and it.get("base", "kg") == "kg" else None
    m = wholesale_mid(it, day, "서울") if "kw" in it else None
    r = retail(it, day, "서울") if "kr" in it else None
    miss = [n for n, want, got in (("경락", "at" in it, a), ("중도매", "kw" in it, m), ("소매", "kr" in it, r)) if want and not got]
    unit = "개" if it.get("base") == "ea" else "kg"
    line = (f"{k:10s} 경락 {a['p50'] if a else '-':>7} | 중도매 {m['price'] if m else '-':>7} | "
            f"소매 {r['price'] if r else '-':>7} 원/{unit}")
    # 순서 이상 감지: 경락 > 소매 ×1.2 이면 단위 환산 의심
    warn = ""
    lo = a["p50"] if a else (m["price"] if m else None)
    if lo and r and lo > r["price"] * 1.2:
        warn = "  ⚠ 바닥>천장: 단위 환산 확인"
    if m and r and m["price"] > r["price"] * 1.3:
        warn = "  ⚠ 중도매>소매: 단위 환산 확인"
    print(line + (f"  ✗ 없음: {','.join(miss)}" if miss else "") + warn)
    if miss or warn:
        bad.append(k)
print(f"\n점검 {len(ITEMS)}개 · 문제 {len(bad)}개: {bad}")
