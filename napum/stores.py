"""가게 등록: 추측할 수 없는 가게 키를 발급한다. 가게 키를 아는 사람만 그 가게 자료를 볼 수 있다."""
import json
import secrets
import sqlite3
from datetime import datetime

from .config import DATA_DIR

SCHEMA = """
create table if not exists stores (key text primary key, name text, region text, created text);
create table if not exists menus (store text, name text, price real, ingredients text, updated text,
  primary key (store, name));
"""


def _db(path=None):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path or DATA_DIR / "history.db")
    con.executescript(SCHEMA)
    return con


def create_store(name: str, region: str = "서울", path=None) -> dict:
    key = "st_" + secrets.token_urlsafe(16)
    with _db(path) as con:
        con.execute("insert into stores values(?,?,?,?)", (key, name, region, datetime.now().isoformat(timespec="seconds")))
    return {"store": key, "name": name, "region": region}


def get_store(key: str, path=None):
    if not key:
        return None
    with _db(path) as con:
        r = con.execute("select key,name,region,created from stores where key=?", (key,)).fetchone()
    return {"store": r[0], "name": r[1], "region": r[2], "created": r[3]} if r else None


def store_name(key: str, path=None) -> str:
    s = get_store(key, path)
    return s["name"] if s else key


# ---------- 메뉴 ----------
def save_menu(store: str, name: str, price: float, ingredients: list, path=None):
    with _db(path) as con:
        con.execute("insert or replace into menus values(?,?,?,?,?)",
                    (store, name, price, json.dumps(ingredients, ensure_ascii=False),
                     datetime.now().isoformat(timespec="seconds")))


def list_menus(store: str, path=None):
    with _db(path) as con:
        rows = con.execute("select name,price,ingredients,updated from menus where store=? order by name", (store,)).fetchall()
    return [{"name": n, "price": p, "ingredients": json.loads(i), "updated": u} for n, p, i, u in rows]


def delete_menu(store: str, name: str, path=None) -> bool:
    with _db(path) as con:
        return con.execute("delete from menus where store=? and name=?", (store, name)).rowcount > 0
