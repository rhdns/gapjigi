"""공공 API 호출 + 디스크 캐시. 같은 요청은 다시 부르지 않아 결과가 재현된다."""
import hashlib
import json
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .config import CACHE_DIR, service_key


def _cache_path(ns: str, key: str, ext: str):
    d = CACHE_DIR / ns
    d.mkdir(parents=True, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
    if len(safe) > 80:
        safe = safe[:60] + hashlib.md5(key.encode()).hexdigest()[:12]
    return d / f"{safe}.{ext}"


def _get(url: str, params: dict, retries: int = 2) -> bytes:
    q = dict(params)
    q["serviceKey"] = service_key()
    full = url + "?" + urllib.parse.urlencode(q)
    last = None
    for i in range(retries + 1):
        try:
            with urllib.request.urlopen(full, timeout=30) as r:
                return r.read()
        except Exception as e:  # 네트워크 오류는 재시도
            last = e
            time.sleep(1 + i)
    raise RuntimeError(f"API 호출 실패: {url} ({last})")


def _fresh(p, ttl):
    return p.exists() and (ttl is None or time.time() - p.stat().st_mtime < ttl)


def get_json(ns: str, key: str, url: str, params: dict, use_cache: bool = True, ttl: float | None = None):
    """ttl=None이면 영구 캐시(지난 날짜). 최근 날짜는 ttl(초)로 다시 받는다. 빈 응답은 저장하지 않는다."""
    p = _cache_path(ns, key, "json")
    if use_cache and _fresh(p, ttl):
        return json.loads(p.read_text(encoding="utf-8"))
    data = json.loads(_get(url, params).decode("utf-8"))
    body = (data.get("response") or {}).get("body") or {}
    if int(body.get("totalCount") or 0) > 0:
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def get_xml_items(ns: str, key: str, url: str, params: dict, use_cache: bool = True, ttl: float | None = None):
    """ekape XML 응답을 dict 목록으로. 빈 결과는 저장하지 않는다."""
    p = _cache_path(ns, key, "json")
    if use_cache and _fresh(p, ttl):
        return json.loads(p.read_text(encoding="utf-8"))
    raw = _get(url, params)
    root = ET.fromstring(raw)
    code = root.findtext("./header/resultCode")
    if code not in (None, "00"):
        raise RuntimeError(f"API 오류 {code}: {root.findtext('./header/resultMsg')}")
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    if items:
        p.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return items
