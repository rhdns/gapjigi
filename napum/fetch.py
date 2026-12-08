"""공공 API 호출 + 디스크 캐시. 같은 요청은 다시 부르지 않아 결과가 재현된다."""
import hashlib
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

from .config import CACHE_DIR, service_key

# 미리 받아 둔 공공 API 응답 (서버가 응답하지 않을 때만 씀, 개인정보 필드는 뺀 것)
SEED_DIR = Path(__file__).resolve().parent / "seed"
# 응답이 느린 서버: 짧게 기다리고, 실패하면 잠시 건너뛴다 (판정 전체가 시간 초과되지 않게)
SLOW_HOSTS = {"data.ekape.or.kr": (6, 1)}  # host: (timeout초, 재시도 횟수)
DOWN_SECONDS = 300
_down_until: dict[str, float] = {}


def _cache_path(ns: str, key: str, ext: str):
    d = CACHE_DIR / ns
    d.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
    if len(safe) > 80:
        safe = safe[:60] + hashlib.md5(key.encode()).hexdigest()[:12]
    return d / f"{safe}.{ext}"


def _get(url: str, params: dict, retries: int = 2) -> bytes:
    host = urllib.parse.urlparse(url).netloc
    if _down_until.get(host, 0) > time.time():
        raise RuntimeError(f"API 서버 응답 없음(잠시 건너뜀): {host}")
    timeout, retries = SLOW_HOSTS.get(host, (30, retries))
    q = dict(params)
    q["serviceKey"] = service_key()
    full = url + "?" + urllib.parse.urlencode(q)
    last = None
    for i in range(retries + 1):
        try:
            with urllib.request.urlopen(full, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # 네트워크 오류는 재시도
            last = e
            if i < retries:
                time.sleep(1 + i)
    if host in SLOW_HOSTS:
        _down_until[host] = time.time() + DOWN_SECONDS
    raise RuntimeError(f"API 호출 실패: {url} ({last})")


def _fallback(ns: str, p: Path):
    """새로 받기에 실패했을 때: 예전에 받아 둔 캐시, 없으면 미리 넣어 둔 응답. 둘 다 없으면 None.
    돌려줄 때 언제 받은 값인지(_cached_at)를 붙인다."""
    for f in (p, SEED_DIR / ns / p.name):
        if f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
            when = date.fromtimestamp(f.stat().st_mtime).isoformat()
            if isinstance(data, dict) and "items" in data and "saved_at" in data:  # seed 형식
                data, when = data["items"], data["saved_at"]
            if isinstance(data, list):
                data = [dict(it, _cached_at=when) for it in data]
            return data
    return None


def _fresh(p, ttl):
    return p.exists() and (ttl is None or time.time() - p.stat().st_mtime < ttl)


def get_json(ns: str, key: str, url: str, params: dict, use_cache: bool = True, ttl: float | None = None):
    """ttl=None이면 영구 캐시(지난 날짜). 최근 날짜는 ttl(초)로 다시 받는다. 빈 응답은 저장하지 않는다."""
    p = _cache_path(ns, key, "json")
    if use_cache and _fresh(p, ttl):
        return json.loads(p.read_text(encoding="utf-8"))
    try:
        data = json.loads(_get(url, params).decode("utf-8"))
    except Exception:
        old = _fallback(ns, p)
        if old is None:
            raise
        return old
    body = (data.get("response") or {}).get("body") or {}
    if int(body.get("totalCount") or 0) > 0:
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def get_xml_items(ns: str, key: str, url: str, params: dict, use_cache: bool = True, ttl: float | None = None):
    """ekape XML 응답을 dict 목록으로. 빈 결과는 저장하지 않는다."""
    p = _cache_path(ns, key, "json")
    if use_cache and _fresh(p, ttl):
        return json.loads(p.read_text(encoding="utf-8"))
    try:
        raw = _get(url, params)
    except Exception:
        old = _fallback(ns, p)
        if old is None:
            raise
        return old
    root = ET.fromstring(raw)
    code = root.findtext("./header/resultCode")
    if code not in (None, "00"):
        raise RuntimeError(f"API 오류 {code}: {root.findtext('./header/resultMsg')}")
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    if items:
        p.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return items
