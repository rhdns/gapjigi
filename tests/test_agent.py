"""웹의 사진 읽기·물어보기가 빌더 에이전트를 부르는 부분 (네트워크 불필요, 가짜 엔드포인트 사용).
실행: python -m pytest tests/test_agent.py -q
"""
import base64
import json
import sys
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from napum import agent, chat, ocr  # noqa: E402

TABLE = {"supplier": "싱싱청과", "date": "2026-12-05", "total": 53000, "lines": [
    {"name": "대파", "std_name": "대파", "spec": "1kg", "unit": "단", "qty": 10, "unit_price": 3200, "amount": 32000},
    {"name": "양파", "spec": "15kg", "unit": None, "qty": 1, "unit_price": None, "amount": 21000, "trace_no": ""}]}


@pytest.fixture
def fake(monkeypatch):
    """정해 둔 답을 돌려주고, 받은 요청을 기록하는 가짜 운영 엔드포인트."""
    box = {"answer": "", "status": 200, "got": None, "key": None}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            box["got"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            box["key"] = self.headers.get("x-api-key")
            body = json.dumps({"outputs": [{"outputs": [{"results": {"message": {"text": box["answer"]}}}]}]}).encode()
            self.send_response(box["status"]); self.end_headers(); self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("AGENT_RUN_URL", f"http://127.0.0.1:{srv.server_port}/agent/v1/run")
    monkeypatch.setenv("AGENTBUILDER_API_KEY", "k-test")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield box
    srv.shutdown()


def test_photo(fake):
    fake["answer"] = "표예요.\n```json\n" + json.dumps(TABLE, ensure_ascii=False) + "\n```"
    r = ocr.read_statement_image(b"\xff\xd8\xffphoto", "image/jpeg")
    assert r["ok"] and r["statement"]["check"] == {"lines_sum": 53000, "total": 53000.0, "match": True, "uncertain_lines": []}
    onion = r["statement"]["lines"][1]
    assert onion["unit_price"] == 21000 and onion["price_from_amount"] and onion["unit"] == "" and onion["trace_no"] is None
    f = fake["got"]["files"][0]
    assert base64.b64decode(f["data_base64"]) == b"\xff\xd8\xffphoto" and f["mime_type"] == "image/jpeg"
    assert fake["got"]["input_value"].startswith("[표만 읽기]") and fake["key"] == "k-test"


@pytest.mark.parametrize("answer", ["죄송해요, 읽을 수 없어요.", "{잘못된", '{"lines": []}', "해당 요청은 안전 정책에 따라 차단되었습니다."])
def test_photo_bad_answer(fake, answer):
    fake["answer"] = answer
    assert ocr.read_statement_image(b"x") == {"ok": False, "error": ocr.FAIL}


def test_errors(fake):
    fake["status"] = 429
    assert "몰려" in ocr.read_statement_image(b"x")["error"]
    fake["status"] = 401
    r = chat.ask([{"role": "user", "content": "대파 얼마야?"}])
    assert not r["ok"] and "401" in r["error"]


def test_chat(fake):
    fake["answer"] = "대파는 2,160원이에요."
    r = chat.ask([{"role": "user", "content": "대파 얼마야?"}])
    assert r == {"ok": True, "reply": "대파는 2,160원이에요.", "sources": []}
    assert fake["got"]["input_value"] == "대파 얼마야?" and "files" not in fake["got"]
    chat.ask([{"role": "user", "content": "대파 얼마야?"}, {"role": "assistant", "content": "2,160원"}, {"role": "user", "content": "작년은?"}])
    assert "[앞에서 나눈 대화]" in fake["got"]["input_value"] and fake["got"]["input_value"].endswith("[질문]\n작년은?")


def test_chat_uses_only_this_store(fake, monkeypatch):
    seen = []
    monkeypatch.setattr(chat.stores, "get_store", lambda k: {"store": k} if k == "st_mine" else None)
    monkeypatch.setattr(chat, "_record", lambda k, d: seen.append(k) or '{"내": "기록"}')
    assert "[우리 가게 기록]" in chat.build_message([{"role": "user", "content": "q"}], "st_mine", date(2026, 12, 30))
    assert chat.build_message([{"role": "user", "content": "q"}], "st_unknown", date(2026, 12, 30)) == "q"
    assert seen == ["st_mine"]


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv("AGENTBUILDER_API_KEY", raising=False)
    monkeypatch.delenv("AGENT_RUN_URL", raising=False)
    assert not agent.enabled()
    assert not chat.ask([{"role": "user", "content": "q"}])["ok"]


def test_no_direct_model_api():
    """이 저장소는 모델 회사 API를 직접 부르지 않는다."""
    for p in [*ROOT.glob("*.py"), *ROOT.glob("napum/*.py"), *ROOT.glob("requirements*.txt"), ROOT / "render.yaml"]:
        assert "anthropic" not in p.read_text(encoding="utf-8").lower(), p.name
