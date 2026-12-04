"""네트워크 없이 도는 단위 테스트: python -m pytest tests/test_engine.py -q"""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from napum import history, judge, meat  # noqa: E402
from napum.catalog import ITEMS, match_item  # noqa: E402
from napum.units import kamis_row_base_qty, line_base_qty, parse_amount  # noqa: E402

D = date(2026, 11, 27)


# ---------- 규격 해석 ----------
@pytest.mark.parametrize("text,expect", [
    ("15kg", (15.0, "kg")), ("4kg 박스", (4.0, "kg")), ("500g", (500.0, "g")),
    ("30구", (30.0, "구")), ("20개입", (20.0, "개")), ("10kg(그물망 3포기)", (10.0, "kg")), ("", None),
])
def test_parse_amount(text, expect):
    assert parse_amount(text) == expect


def test_line_base_qty():
    assert line_base_qty("15kg", "망", ITEMS["양파"]) == (15.0, False)
    assert line_base_qty("", "kg", ITEMS["양파"]) == (1.0, False)
    q, est = line_base_qty("", "개", ITEMS["애호박"])
    assert q == pytest.approx(0.3) and est is True
    assert line_base_qty("", "단", ITEMS["대파"]) == (1.0, True)
    assert line_base_qty("", "봉", ITEMS["양파"]) == (None, False)  # 무게를 알 수 없음
    assert line_base_qty("30구", "판", ITEMS["계란"]) == (30.0, False)


def test_kamis_row_units():
    assert kamis_row_base_qty({"unit_sz": "100", "unit": "g"}, ITEMS["시금치"]) == (0.1, False)
    assert kamis_row_base_qty({"unit_sz": "10", "unit": "kg(그물망 3포기)"}, ITEMS["배추"]) == (10.0, False)
    q, est = kamis_row_base_qty({"unit_sz": "20", "unit": "개"}, ITEMS["애호박"])
    assert q == pytest.approx(6.0) and est


# ---------- 품목 매칭 ----------
@pytest.mark.parametrize("name,key", [
    ("대파", "대파"), ("대파(국내산)", "대파"), ("열무", "열무"), ("무", "무"), ("가을무", "무"),
    ("청양고추", "청양고추"), ("오이고추", "오이고추"), ("오이", "오이"), ("깐마늘", "깐마늘"),
    ("마른멸치 대멸", "마른멸치"), ("생굴", "굴"), ("쌀(국내산)", "쌀"), ("계란 특란", "계란"),
    ("단무지", None), ("굴소스", None), ("쌀국수", None), ("다진마늘", None), ("식용유", None),
])
def test_match_item(name, key):
    assert match_item(name) == key


# ---------- 판정 경계값 (기준선 가짜로 고정) ----------
@pytest.fixture
def fake_refs(monkeypatch):
    monkeypatch.setattr(judge, "wholesale_auction", lambda it, d, m: {"p10": 1800, "p50": 2000, "p90": 2100, "date": "2026-11-27", "market": "서울 가락", "trades": 10, "volume_kg": 1000, "source": "t"})
    monkeypatch.setattr(judge, "wholesale_mid", lambda it, d, r, grades=None: {"price": 2000, "date": "2026-11-27", "region": "서울", "n": 1, "low_grade_price": 1700, "source": "t"})
    monkeypatch.setattr(judge, "retail", lambda it, d, r, grades=None: {"price": 3000, "min": 2500, "max": 3500, "date": "2026-11-27", "region": "서울", "n": 5, "source": "t"})


@pytest.mark.parametrize("price,verdict", [
    (2500, "적정"),        # 적정 상한 = 2000 × 1.25 = 2500
    (2501, "조금 비쌈"),
    (2999, "조금 비쌈"),
    (3000, "비쌈"),        # 소매가 이상
    (1529, "확인 필요"),   # 경락 10% 1800 × 0.85 = 1530 미만
    (1530, "적정"),
])
def test_verdict_bounds(fake_refs, price, verdict):
    r = judge.judge_public({"name": "대파", "spec": "1kg", "unit": "kg", "qty": 2, "unit_price": price}, "대파", D, "서울", "110001")
    assert r["verdict"] == verdict


def test_overpay(fake_refs):
    r = judge.judge_public({"name": "대파", "spec": "1kg", "unit": "단", "qty": 10, "unit_price": 3000}, "대파", D, "서울", "110001")
    assert r["overpay"] == (3000 - 2500) * 10


def test_unconvertible_unit(fake_refs):
    r = judge.judge_public({"name": "양파", "spec": "", "unit": "봉", "qty": 1, "unit_price": 3000}, "양파", D, "서울", "110001")
    assert r["verdict"] == "판정 불가"


# ---------- 고기 ----------
@pytest.mark.parametrize("name,species,grade,part", [
    ("한우 등심 1++", "한우", "1++", "등심"), ("한우 채끝 1+등급", "한우", "1+", "채끝"),
    ("국내산 돼지 삼겹살", "돼지", None, "삼겹살"), ("미국산 소 갈비살", "수입소", None, "갈비살"),
    ("한우 차돌박이 1++", "한우", "1++", "차돌"), ("목살", "돼지", None, "목살"),
])
def test_parse_claim(name, species, grade, part):
    c = meat.parse_claim(name)
    assert (c["species"], c["grade"], c["part"]) == (species, grade, part)


def _fake_trace(kind, grade, bdate, ttype="CATTLE|CATTLE_NO"):
    return [{"infoType": "1", "lsTypeNm": kind, "sexNm": "거세", "traceNoType": ttype},
            {"infoType": "3", "gradeNm": grade, "butcheryYmd": bdate, "butcheryPlaceNm": "도축장", "traceNoType": ttype}]


@pytest.fixture
def fake_meat(monkeypatch):
    monkeypatch.setattr(meat, "retail", lambda it, d, r, key=None, grades=None: {"price": 150000, "min": 140000, "max": 160000, "date": "2026-11-27", "region": "전국", "n": 18, "source": "t"})
    monkeypatch.setattr(meat, "_auction_ref", lambda sp, g, d: None)


def test_meat_grade_mismatch(fake_meat, monkeypatch):
    monkeypatch.setattr(meat.sources, "trace", lambda no: _fake_trace("한우", "1+", "20261028"))
    r = meat.judge_meat({"name": "한우 등심 1++", "spec": "1kg", "unit": "kg", "qty": 1, "unit_price": 100000, "trace_no": "002000000001"}, D, "서울")
    assert r["verdict"] == "확인 필요" and any("1+" in w for w in r["warnings"])


def test_meat_old_trace(fake_meat, monkeypatch):
    monkeypatch.setattr(meat.sources, "trace", lambda no: _fake_trace("한우", "1++", "20260311"))
    r = meat.judge_meat({"name": "한우 등심 1++", "spec": "1kg", "unit": "kg", "qty": 1, "unit_price": 100000, "trace_no": "002000000002"}, D, "서울")
    assert any("도축일" in w for w in r["warnings"])


def test_meat_ok(fake_meat, monkeypatch):
    monkeypatch.setattr(meat.sources, "trace", lambda no: _fake_trace("한우", "1++", "20261118"))
    r = meat.judge_meat({"name": "한우 등심 1++", "spec": "1kg", "unit": "kg", "qty": 1, "unit_price": 120000, "trace_no": "002000000003"}, D, "서울")
    assert r["verdict"] == "적정" and not r["warnings"]


def test_meat_species_mismatch(fake_meat, monkeypatch):
    monkeypatch.setattr(meat.sources, "trace", lambda no: _fake_trace("육우", "2", "20261118"))
    r = meat.judge_meat({"name": "한우 등심 1++", "spec": "1kg", "unit": "kg", "qty": 1, "unit_price": 120000, "trace_no": "002000000004"}, D, "서울")
    assert r["verdict"] == "확인 필요" and any("육우" in w for w in r["warnings"])


def test_meat_missing_trace(fake_meat):
    r = meat.judge_meat({"name": "돼지 삼겹살", "spec": "1kg", "unit": "kg", "qty": 1, "unit_price": 20000}, D, "서울")
    assert any("이력번호가 명세서에 없음" in w for w in r["warnings"])


def test_meat_part_without_public_price(monkeypatch):
    monkeypatch.setattr(meat.sources, "trace", lambda no: _fake_trace("한우", "1++", "20261118"))
    monkeypatch.setattr(meat, "_auction_ref", lambda sp, g, d: None)
    r = meat.judge_meat({"name": "한우 부채살 1++", "spec": "1kg", "unit": "kg", "qty": 1, "unit_price": 90000, "trace_no": "002000000005"}, D, "서울")
    assert r["verdict"] == "판정 불가" and "가격은 판정하지 않음" in r["reason"]


# ---------- 구매 이력 ----------
def test_history(tmp_path):
    db = tmp_path / "h.db"
    s0 = {"store": "S", "supplier": "A", "date": "2026-08-01", "statement_id": "x0",
          "lines": [{"name": "식용유", "spec": "18L", "unit": "통", "qty": 1, "unit_price": 50000}]}
    assert history.save_statement(s0, db) is True
    assert history.save_statement(s0, db) is False  # 같은 명세서 중복 저장 안 함
    s1 = dict(s0, date="2026-11-01", statement_id="x1")
    ln = {"name": "식용유", "spec": "18L", "unit": "통", "qty": 2, "unit_price": 60000}
    r = history.judge_history(ln, s1, db)
    assert r["verdict"] == "비쌈" and r["change_pct"] == 20.0 and r["overpay"] == 20000
    r = history.judge_history(dict(ln, unit_price=51000), s1, db)
    assert r["verdict"] == "적정"
    r = history.judge_history(dict(ln, name="참기름"), s1, db)
    assert r["verdict"] == "판정 불가"


def test_history_other_supplier(tmp_path):
    db = tmp_path / "h.db"
    base = {"store": "S", "lines": [{"name": "식용유", "spec": "18L", "unit": "통", "qty": 1, "unit_price": 50000}]}
    history.save_statement(dict(base, supplier="A", date="2026-08-01", statement_id="a1"), db)
    history.save_statement(dict(base, supplier="C", date="2026-11-20", statement_id="c1",
                                lines=[dict(base["lines"][0], unit_price=55000)]), db)
    ln = {"name": "식용유", "spec": "18L", "unit": "통", "qty": 1, "unit_price": 62000}
    # A업체 비교는 A의 지난 가격(50,000) 기준, C마트가 더 싸다는 참고 정보가 붙어야 한다
    r = history.judge_history(ln, {"store": "S", "supplier": "A", "date": "2026-11-27", "statement_id": "a2"}, db)
    assert r["last_price"] == 50000 and r["change_pct"] == 24.0
    assert r["cheaper_elsewhere"]["supplier"] == "C"
    # 처음 거래하는 D업체: 다른 업체 최근가(55,000)와 비교
    r = history.judge_history(ln, {"store": "S", "supplier": "D", "date": "2026-11-27", "statement_id": "d1"}, db)
    assert r["verdict"] == "조금 비쌈" and r["last_price"] == 55000
