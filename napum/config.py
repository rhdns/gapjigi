import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _writable_base() -> Path:
    """캐시·가게 기록을 쓸 폴더. APP_DATA_DIR > 프로그램 폴더 > 임시 폴더 순으로 쓸 수 있는 곳을 고른다.
    (컨테이너가 읽기 전용이거나 root가 아닌 사용자로 돌아도 서버가 뜨게 하기 위함)"""
    for base in [os.environ.get("APP_DATA_DIR"), ROOT, Path(tempfile.gettempdir()) / "gapjigi"]:
        if not base:
            continue
        base = Path(base)
        try:
            (base / "data").mkdir(parents=True, exist_ok=True)
            probe = base / "data" / ".write_test"
            probe.write_text("ok")
            probe.unlink()
            return base
        except OSError:
            continue
    return ROOT


_BASE = _writable_base()
CACHE_DIR = _BASE / "cache"
DATA_DIR = _BASE / "data"


def _load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_env()


def service_key() -> str:
    key = os.environ.get("DATA_GO_KR_KEY")
    if not key:
        raise RuntimeError("DATA_GO_KR_KEY 환경변수가 없습니다 (.env 확인)")
    return key


DEFAULT_REGION = "서울"
DEFAULT_MARKET = "110001"  # 서울 가락 도매시장

# 판정 기준 (화면에 그대로 공개하는 값)
RULES = {
    # 중도매가에 배송·소분 비용을 더해 '적정'으로 보는 상한 비율
    "delivery_margin": 0.25,
    # 중도매가가 없는 품목: 경락가 × 이 비율 = 중도매가 추정 (2025-12~2026-11 실측 중앙값 1.59, docs/기준검증.md)
    "auction_to_mid": 1.6,
    # 경락가 10% 지점보다 이만큼 더 싸면 규격·등급 확인 요청
    "too_cheap_ratio": 0.85,
    # 고기: 소매가 대비 비율 기준
    "meat_fair_ratio": 0.90,
    "meat_high_ratio": 1.05,
    # 가공품: 직전 구매 대비 이만큼 오르면 알림
    "history_alert": 0.05,
}
