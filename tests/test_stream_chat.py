"""실시간 판정 스트림과 물어보기 API를 떠 있는 서버로 확인한다 (물어보기는 Claude 호출 비용이 든다)."""
import json
import sys
import time
import urllib.request
from pathlib import Path

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765"
ROOT = Path(__file__).resolve().parent.parent


def post(path, body):
    return urllib.request.urlopen(urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                                         headers={"Content-Type": "application/json"}), timeout=300)


store = json.loads(post("/api/stores", {"name": "스트림 테스트", "region": "서울"}).read())["store"]
stmt = json.loads((ROOT / "samples" / "s2_gogi.json").read_text(encoding="utf-8"))
stmt.update(store=store)
stmt.pop("statement_id", None)
stmt.pop("_note", None)
t0 = time.time()
with post("/api/statements/judge/stream", stmt) as r:
    for raw in r:
        ev = json.loads(raw)
        if ev["type"] == "line":
            print(f"  +{time.time() - t0:4.1f}s {ev['i'] + 1}/{ev['total']} {ev['name']} → {ev['verdict']} | {ev['steps'][-1][:60]}")
        else:
            print(ev["type"], ev.get("id"), ev.get("detail", ""))
t0 = time.time()
r = json.loads(post("/api/chat", {"store": store, "messages": [{"role": "user", "content": "방금 B축산 명세서에서 뭘 확인해야 해?"}]}).read())
print(f"chat {time.time() - t0:.1f}s sources={r['sources']}\n{r['reply']}")
