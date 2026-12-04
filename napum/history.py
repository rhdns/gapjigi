"""가게별 구매 이력 저장 + 공공 시세가 없는 품목(가공품 등)의 인상 감지."""
import sqlite3
from datetime import date

from .catalog import _norm
from .config import DATA_DIR, RULES

SCHEMA = """
create table if not exists purchases (
  id integer primary key autoincrement,
  store text not null, supplier text, day text not null,
  item_key text not null, name text, spec text, unit text,
  qty real, unit_price real, statement_id text
);
create index if not exists ix_p on purchases(store, item_key, day);
"""


def _db(path=None):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path or DATA_DIR / "history.db")
    con.executescript(SCHEMA)
    return con


def item_key(name: str, spec: str) -> str:
    return _norm(name) + "|" + _norm(spec)


def already_saved(store: str, statement_id: str, path=None) -> bool:
    if not statement_id:
        return False
    with _db(path) as con:
        return con.execute("select 1 from purchases where store=? and statement_id=? limit 1",
                           (store, statement_id)).fetchone() is not None


def save_statement(stmt: dict, path=None):
    """같은 명세서(statement_id)는 두 번 저장하지 않는다 → 재실행해도 결과 동일."""
    store, sid = stmt["store"], stmt.get("statement_id")
    if already_saved(store, sid, path):
        return False
    with _db(path) as con:
        for ln in stmt["lines"]:
            con.execute(
                "insert into purchases(store,supplier,day,item_key,name,spec,unit,qty,unit_price,statement_id)"
                " values(?,?,?,?,?,?,?,?,?,?)",
                (store, stmt.get("supplier"), stmt["date"], item_key(ln["name"], ln.get("spec", "")), ln["name"],
                 ln.get("spec", ""), ln.get("unit", ""), ln.get("qty", 1), ln["unit_price"], sid))
    return True


def previous(store: str, name: str, spec: str, before: str, exclude_sid=None, path=None):
    with _db(path) as con:
        rows = con.execute(
            "select day, supplier, unit_price from purchases where store=? and item_key=? and day<?"
            " and coalesce(statement_id,'')<>coalesce(?,'') order by day", (store, item_key(name, spec), before,
                                                                          exclude_sid)).fetchall()
    return [{"date": d, "supplier": s, "unit_price": p} for d, s, p in rows]


def cheaper_elsewhere(prev: list, supplier: str, price: float, day: str, within_days: int = 60):
    """최근 다른 업체가 더 싸게 판 기록."""
    best = None
    for p in prev:
        if p["supplier"] == supplier or p["unit_price"] >= price:
            continue
        if (date.fromisoformat(day) - date.fromisoformat(p["date"])).days > within_days:
            continue
        if not best or p["unit_price"] < best["unit_price"]:
            best = p
    if not best:
        return None
    return dict(best, diff_pct=round((price / best["unit_price"] - 1) * 100, 1))


def judge_history(line: dict, stmt: dict, path=None):
    prev = previous(stmt["store"], line["name"], line.get("spec", ""), stmt["date"], stmt.get("statement_id"), path)
    out = {"category": "가공·기타", "method": "내 구매 이력", "history": prev}
    if not prev:
        out.update(verdict="판정 불가", reason="공공 시세가 없고, 이전 구매 기록도 없음 → 이번 단가를 기준으로 저장")
        return out
    sup = stmt.get("supplier")
    alt = cheaper_elsewhere(prev, sup, line["unit_price"], stmt["date"])
    if alt:
        out["cheaper_elsewhere"] = alt
    same = [p for p in prev if p["supplier"] == sup]
    if not same:
        # 이 업체에서는 처음 사는 품목: 다른 업체 가격과만 비교
        if alt and alt["diff_pct"] >= RULES["history_alert"] * 100:
            out.update(verdict="조금 비쌈" if alt["diff_pct"] < 15 else "비쌈",
                       reason=f"{alt['date']} {alt['supplier']}에서는 {int(alt['unit_price']):,}원 (이번이 {alt['diff_pct']:+.1f}%)",
                       overpay=round((line["unit_price"] - alt["unit_price"]) * float(line.get("qty", 1))),
                       last_price=alt["unit_price"], last_date=alt["date"], change_pct=alt["diff_pct"],
                       change_from_first_pct=alt["diff_pct"], first_date=alt["date"], days=0)
        else:
            out.update(verdict="판정 불가", reason="이 업체에서는 처음 사는 품목 → 이번 단가를 기준으로 저장")
        return out
    out["history"] = prev  # 화면에는 업체 이름과 함께 전체 이력을 보여 준다
    prev = same
    last = prev[-1]
    first = prev[0]
    chg = line["unit_price"] / last["unit_price"] - 1
    chg_first = line["unit_price"] / first["unit_price"] - 1
    days = (date.fromisoformat(stmt["date"]) - date.fromisoformat(last["date"])).days
    out.update(last_price=last["unit_price"], last_date=last["date"], change_pct=round(chg * 100, 1),
               change_from_first_pct=round(chg_first * 100, 1), first_date=first["date"], days=days)
    if chg >= RULES["history_alert"]:
        out.update(verdict="조금 비쌈" if chg < 0.15 else "비쌈",
                   reason=f"{last['date']} {int(last['unit_price']):,}원 → {int(line['unit_price']):,}원 ({chg*100:+.1f}%, {days}일 사이)",
                   overpay=round((line["unit_price"] - last["unit_price"]) * float(line.get("qty", 1))))
    else:
        out.update(verdict="적정", reason=f"직전 구매({last['date']}) 대비 {chg*100:+.1f}%", overpay=0)
    return out
