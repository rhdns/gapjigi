"""판정 결과 저장 (공유 링크용). 결과 ID는 추측하기 어려운 랜덤 문자열."""
import json
import secrets
from datetime import datetime

from .config import DATA_DIR

RES_DIR = DATA_DIR / "results"


def save_result(res: dict) -> str:
    RES_DIR.mkdir(parents=True, exist_ok=True)
    rid = secrets.token_urlsafe(9)
    res = dict(res, id=rid, created_at=datetime.now().isoformat(timespec="seconds"))
    (RES_DIR / f"{rid}.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    return rid


def load_result(rid: str):
    if not rid or not all(c.isalnum() or c in "-_" for c in rid):
        return None
    p = RES_DIR / f"{rid}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def list_results(store: str, limit: int = 50):
    if not RES_DIR.exists():
        return []
    out = []
    for p in sorted(RES_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        s = r.get("summary", {})
        if s.get("store") == store:
            out.append({"id": r["id"], "created_at": r.get("created_at"), "date": s.get("date"),
                        "supplier": s.get("supplier"), "total": s.get("total"),
                        "overpay_estimate": s.get("overpay_estimate"), "counts": s.get("counts")})
        if len(out) >= limit:
            break
    return out
