"""공개 배포용 하루 사용 횟수 제한 (AI 키 비용 보호).

DAILY_CHAT_LIMIT, DAILY_OCR_LIMIT 환경 변수로 정한다. 0이거나 비어 있으면 제한하지 않는다.
횟수는 메모리에만 두므로 서버가 다시 켜지면 처음부터 센다.
"""
import os
import threading
from datetime import date

_lock = threading.Lock()
_counts: dict[tuple[str, str], int] = {}


def _limit(kind: str) -> int:
    try:
        return int(os.environ.get(f"DAILY_{kind.upper()}_LIMIT", "0") or 0)
    except ValueError:
        return 0


def take(kind: str) -> bool:
    """한 번 쓸 수 있으면 True를 돌려주고 횟수를 1 올린다."""
    lim = _limit(kind)
    if lim <= 0:
        return True
    key = (kind, date.today().isoformat())
    with _lock:
        n = _counts.get(key, 0)
        if n >= lim:
            return False
        _counts[key] = n + 1
        return True
