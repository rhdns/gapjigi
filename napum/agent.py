"""빌더(Be My Agent)에 배포한 값지기 에이전트를 부른다. 웹 화면의 사진 읽기와 물어보기가 이 모듈만 쓴다.

모델은 빌더가 제공하므로 이 서버에는 모델 API 키가 필요 없다. 필요한 환경 변수:
  AGENT_RUN_URL         운영 엔드포인트 (…/agent/v1/run)
  AGENTBUILDER_API_KEY  빌더에서 만든 API 키 (호출 대상: 값지기, 권한: files 포함)
둘 중 하나라도 없으면 enabled()가 False이고, 화면은 사진 읽기와 물어보기를 숨긴다.
"""
import base64
import json
import os
import urllib.error
import urllib.request

from . import config  # noqa: F401  (.env 로드)


class AgentError(Exception):
    """화면에 그대로 보여 줄 수 있는 오류 문구."""


def _settings():
    return os.environ.get("AGENT_RUN_URL", "").strip(), os.environ.get("AGENTBUILDER_API_KEY", "").strip()


def enabled() -> bool:
    return all(_settings())


def run(text: str, files: list[tuple[str, str, bytes]] | None = None, timeout: int = 120) -> str:
    """에이전트에 한 번 묻고 답 글자를 돌려준다. files: [(파일 이름, 형식, 내용)]"""
    url, key = _settings()
    if not (url and key):
        raise AgentError("지금은 이 기능을 쓸 수 없어요")
    body = {"input_value": text, "input_type": "chat", "output_type": "chat"}
    if files:
        body["files"] = [{"filename": n, "mime_type": m, "data_base64": base64.b64encode(b).decode()} for n, m, b in files]
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "x-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        answer = data["outputs"][0]["outputs"][0]["results"]["message"]["text"]
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise AgentError("요청이 몰려 있어요. 잠시 후 다시 해 주세요") from e
        raise AgentError(f"값지기 에이전트가 응답하지 못했어요 ({e.code})") from e
    except OSError as e:  # 연결 실패·시간 초과
        raise AgentError("값지기 에이전트에 연결하지 못했어요") from e
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise AgentError("값지기 에이전트의 답을 읽지 못했어요") from e
    if not (answer or "").strip():
        raise AgentError("값지기 에이전트가 빈 답을 보냈어요")
    return answer.strip()
