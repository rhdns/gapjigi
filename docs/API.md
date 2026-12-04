# 웹 화면 개발용 API 명세

서버: `python -m uvicorn server:app --port 8000` → 자동 문서 `http://localhost:8000/docs` (요청을 바로 시험해 볼 수 있음)
에러는 모두 `{"detail": "사람이 읽을 수 있는 한국어 메시지"}` 형식이고 HTTP 상태코드(400/404/413/415/422/502)로 구분한다.
금액은 모두 **원**, 단가 비교는 모두 **기준단위(kg 또는 개)당 원**이다. 값이 없으면 `null`.

---

## 시작: 가게 등록과 가게 키
1. 처음 들어온 사장님 → `POST /api/stores {"name": "OO식당", "region": "서울"}` → `{"store": "st_xxxxxxxx…", "name", "region"}`
2. 받은 `store`(가게 키)를 브라우저 localStorage에 저장하고, 이후 모든 가게 관련 요청에 쓴다.
3. 가게 키는 비밀번호처럼 다룬다(추측 불가). 등록 안 된 키로 요청하면 404.
4. 다른 기기에서 쓰려면 가게 키를 QR/링크로 옮기면 된다.

## 화면 ↔ API 한눈에

| 화면 | 호출 |
|---|---|
| ① 홈: 이번 주 브리프 + 최근 판정 + 이번 달 요약 | `GET /api/brief`, `GET /api/stores/{store}/results`, `GET /api/stores/{store}/report?month=` |
| ② 명세서 올리기: 사진 업로드 → 표 확인·수정 | `POST /api/statements/read` |
| ③ 판정하기 | `POST /api/statements/judge` |
| ④ 판정 결과 (공유 링크) | 응답 그대로 사용 / `GET /api/results/{id}` / 서버가 그린 기본 카드 `GET /r/{id}` |
| ⑤ 품목 상세: 최근 추이 + 3년 추이 + 업체별 단가 + 내 구매 이력 | `GET /api/trends/{item}`, `GET /api/trends/{item}/long`, `GET /api/stores/{store}/compare?item=`, `GET /api/stores/{store}/history` |
| ⑥ 업체 성적표 | `GET /api/stores/{store}/suppliers?month=` |
| ⑦ 월간 리포트 | `GET /api/stores/{store}/report?month=YYYY-MM` |
| ⑧ 메뉴 원가 | `GET/PUT/DELETE /api/stores/{store}/menus[/{name}]` |
| ⑨ 이력번호 조회 | `GET /api/trace/{no}` |
| ⑩ 지원 품목 안내 | `GET /api/items` |

---

## ② `POST /api/statements/read` — 사진 → 품목표
`multipart/form-data`, 필드 `image` (jpg/png, 10MB 이하)

```json
{"ok": true, "statement": {
  "supplier": "B축산", "date": "2026-11-27", "total": 2023000,
  "lines": [{"name": "한우 등심 1++", "std_name": "한우 등심 1++", "spec": "1kg", "unit": "kg", "qty": 5, "unit_price": 112000,
             "amount": 560000, "trace_no": "002197595723", "origin": null,
             "price_from_amount": false, "uncertain": false}],
  "check": {"lines_sum": 2023000, "total": 2023000, "match": true, "uncertain_lines": []}
}}
```
- `check.match == false` 또는 `uncertain_lines`가 있으면 **해당 줄을 강조하고 사장님이 고치게** 한다.
- 이 단계는 수정 가능한 표 UI. 확인 버튼 → ③ 호출.

## ③ `POST /api/statements/judge?save_history=true` — 판정
요청 본문:
```json
{"store": "st_xxxxxxxx…", "supplier": "B축산", "date": "2026-11-27",
 "lines": [{"name": "한우 등심 1++", "std_name": "한우 등심 1++", "spec": "1kg", "unit": "kg", "qty": 5,
            "unit_price": 112000, "trace_no": "002197595723", "origin": null}]}
```
- `store`: 가게 키 (필수, 등록된 키만). 구매 이력·리포트가 이 값으로 묶인다.
- `region`: 생략하면 가게 등록 지역. 해당 지역 자료가 없으면 자동으로 전국
- `std_name`: ② 사진 판독 결과를 그대로 넘기면 시세 매칭이 정확해진다 (선택)
- 단가·수량은 0보다 커야 하고, 줄은 1~200개 (어기면 422)
- `statement_id`를 생략하면 서버가 만든다. 같은 명세서를 다시 보내도 이력은 한 번만 저장된다.

응답 (④ 화면 데이터 전부):
```json
{
 "id": "ha3PdtTYj-UE", "report_url": "/r/ha3PdtTYj-UE",
 "summary": {
   "store": "샘플 고깃집", "supplier": "B축산", "date": "2026-11-27", "region": "서울",
   "lines": 10, "total": 2023000,
   "counts": {"적정": 4, "조금 비쌈": 1, "비쌈": 0, "확인 필요": 3, "판정 불가": 2},
   "overpay_estimate": 1250,            // 적정 상한보다 더 낸 돈 (추정)
   "coverage_pct": 80.2,                // 판정한 금액 비율
   "coverage_by_method": {"공공 시세": 115000, "이력번호·부위 소매가": 1507000, "내 구매 이력": 0, "없음": 401000},
   "simultaneous_rises": 0,
   "pattern": "이 업체 명세서에서 5개 품목이 지난번보다 동시에 5% 이상 올랐어요"   // 있을 때만
 },
 "results": [ /* 줄별 판정, 아래 참고 */ ],
 "questions": ["한우 채끝 1++: 명세서 등급 1++ ↔ 이력 등급 1+ (낮음). 이력번호와 등급 확인서를 보내 주실 수 있을까요?"],
 "origin_board": {"rows": [{"item": "소고기", "from_line": "한우 등심 1++", "origin": "국내산(한우)", "source": "이력번호"}],
                  "missing": ["국내산 돼지 삼겹살"], "board_text": "[원산지 표시판]\n소고기: 국내산(한우)", "note": "..."},
 "recall": {"ok": true, "checked_recalls": 5, "matches": [], "note": "..."},
 "rules": {"delivery_margin": 0.25, "too_cheap_ratio": 0.85, "meat_fair_ratio": 0.9, "meat_high_ratio": 1.05, "history_alert": 0.05}
}
```

### 줄별 판정 `results[]`
공통 필드:

| 필드 | 뜻 |
|---|---|
| `verdict` | `적정` · `조금 비쌈` · `비쌈` · `확인 필요` · `판정 불가` (5종 고정) |
| `reason` | 판정 이유 한 줄 (그대로 표시) |
| `method` | `공공 시세` · `이력번호·부위 소매가` · `내 구매 이력` |
| `category` | 채소·과일·곡류·수산·계란·축산·가공·기타 |
| `line` | 사장님이 보낸 원래 줄 |
| `my_price` | 내 단가 (기준단위당) |
| `base_unit` | `kg` 또는 `개` |
| `unit_estimated` | true면 "개수→kg 환산 추정" 표시 |
| `fair_upper` | 적정 상한 (막대의 점선) |
| `fair_basis` | 적정 상한 계산 근거 문구 |
| `ceiling` | 소매가 (막대의 천장) |
| `overpay` | 이 줄에서 더 낸 돈 추정 |
| `vs_fair_pct` | 적정 상한 대비 % |
| `vs_last` | `{"date","unit_price","supplier","change_pct"}` **같은 업체** 지난번 구매 대비 (있을 때만) |
| `cheaper_elsewhere` | `{"date","supplier","unit_price","diff_pct"}` 최근 60일 안에 다른 업체가 더 싸게 판 기록 (있을 때만) |
| `long_term` | `{"yoy_pct","vs_normal_pct","normal_years","headline"}` 작년 이맘때·평년 대비 (공공 시세 줄, 있을 때만) |
| `confidence` | `높음` · `보통` · `낮음` · null(판정 불가). 기준 자료가 몇 겹인지·환산 추정 여부로 정함 |
| `warnings` | 고기 경고 문구 배열 (빨간 박스로 표시) |

`refs` (시세 구간 막대·근거 표시용, 없으면 null):
```json
{"auction": {"source": "aT 공영도매시장 정산정보(경락가)", "market": "서울 가락", "date": "2026-11-27",
             "trades": 21, "volume_kg": 15080, "p10": 2632, "p50": 3002, "p90": 3377},
 "mid":     {"source": "KAMIS 중도매인 판매가격", "region": "서울", "date": "2026-11-27", "n": 1, "price": 5075, "low_grade_price": 4000},
 "retail":  {"source": "KAMIS 소매가격", "region": "서울", "date": "2026-11-27", "n": 7, "price": 10600, "min": 6600, "max": 12400}}
```
- 막대 그리기: `auction.p10~p90` 띠(바닥) · `mid.price` 눈금 · `fair_upper` 점선 · `retail.price` 눈금(천장) · `my_price` 점(판정 색).
- 고기 줄의 `refs.auction`은 `{"source","period","grade","price","head"}` 형태의 **도체가(뼈 포함)** → 막대에 넣지 말고 근거 문구로만.

고기 줄 추가 필드: `claim {species, grade, part, origin}`, `trace {found, kind, sex, grade, butchery_date, butchery_place, pack_place, trace_no}`, `days_since_butchery`, `price_grade`, `part_note`
구매 이력 줄 추가 필드: `history [{date, supplier, unit_price}]`, `last_price`, `last_date`, `change_pct`, `change_from_first_pct`, `days`

### 판정 색 (상태색 + 아이콘 + 글자 함께, 색만으로 구분하지 않기)
| verdict | 색 | 아이콘 |
|---|---|---|
| 적정 | #0aac23 | ✓ |
| 조금 비쌈 | #fbb315 | ▲ |
| 비쌈 | #f18a59 | ▲▲ |
| 확인 필요 | #dc3c3d | ! |
| 판정 불가 | #c2c2c2 | – |

## ⑤ `GET /api/trends/{item}/long?day=2026-11-30&months=36`
```json
{"item": "양파", "available": true, "unit": "kg", "basis": "KAMIS 중도매인 판매가격 (매월 15일 무렵, 상품)",
 "series": [{"month": "2023-12", "date": "2023-12-15", "price": 1300}, "...", {"month": "2026-11", "date": "2026-11-27", "price": 1453}],
 "current": 1453, "last_year_same_month": 1200, "yoy_pct": 21.1, "normal_same_month": 1275, "vs_normal_pct": 14.0,
 "normal_years": 2, "headline": "양파 중도매가는 작년 이맘때보다 +21%, 평년보다 +14%"}
```
중도매가 조사 품목이 아니면 `{"available": false, "reason": "..."}`.

## ⑤ `GET /api/stores/{store}/compare?item=식용유`
`{"by_supplier": [{"supplier": "C마트", "date": "2026-11-20", "name": "식용유", "spec": "18L", "unit_price": 55000}, {"supplier": "A식자재", ...}], "cheapest": "C마트"}` (싼 순, 규격이 다 같을 때만 cheapest)

## ⑥ `GET /api/stores/{store}/suppliers?month=2026-11`
```json
{"suppliers": [{"supplier": "A식자재", "grade": "D", "statements": 1, "total": 610700, "overpay": 47078,
                "overpay_rate_pct": 7.7, "bad_line_pct": 71.4, "check_lines": 0, "rises": 5,
                "top_items": [{"item": "깐마늘", "overpay": 11250}]}],
 "grade_rule": "A: 더 낸 돈 1% 미만·비싼 줄 15% 미만 / B: 3%·30% 미만 / C: 6% 미만 / D: 그 이상"}
```

## ⑦ `GET /api/stores/{store}/report?month=2026-11`
```json
{"month": "2026-11", "statements": 2, "total": 767300, "overpay_estimate": 48578, "overpay_rate_pct": 6.3,
 "counts": {"적정": 7, "조금 비쌈": 6, "비쌈": 5, "확인 필요": 0, "판정 불가": 2},
 "spend_by_category": {"가공·기타": 350000, "채소": 150000, "...": 0},
 "top_overpaid": [{"date", "supplier", "item", "overpay", "verdict", "result_id"}],
 "warnings": [{"date", "supplier", "item", "warning"}],
 "rises": [{"date", "item", "change_pct"}],
 "suppliers": [/* ⑥과 같은 형태 */], "statement_ids": ["..."]}
```

## ⑧ 메뉴 원가
- `PUT /api/stores/{store}/menus/{메뉴명}` 본문 `{"price": 9000, "ingredients": [{"name": "대파", "qty": 30, "unit": "g"}, {"name": "식용유", "qty": 30, "unit": "ml"}, {"name": "계란", "qty": 2, "unit": "개"}]}`
- `GET /api/stores/{store}/menus` 저장된 메뉴 전부를 오늘 단가로 다시 계산 (원가율 높은 순)
- `DELETE /api/stores/{store}/menus/{메뉴명}`

응답(메뉴 하나):
```json
{"name": "계란볶음밥", "price": 9000, "cost": 1396, "cost_ratio_pct": 15.5, "status": "양호", "cost_change_pct": 8.8,
 "missing": [], "rule": "원가율 30% 이하 양호, 35% 이하 주의, 초과 높음",
 "ingredients": [{"name": "식용유", "qty": 30, "unit": "ml", "cost": 103.3, "source": "내 구매 단가 (2026-11-27)", "prev_cost": 86.7}]}
```
- 재료 단가: 내 최근 구매가(명세서에서 자동으로 쌓임) → 없으면 공공 시세(중도매가) → 둘 다 없으면 `missing`
- `cost_change_pct`: 직전 구매가로 계산했을 때보다 원가가 몇 % 변했는지 ("원가가 올랐어요" 알림용)
- `status`: 양호 · 주의 · 높음

## ① `GET /api/brief?day=2026-11-27&region=서울`
```json
{"date": "2026-11-27", "region": "서울", "items_checked": 60,
 "rising":  [{"item": "청경채", "category": "채소", "now": 3490, "week_ago": 1868, "change_pct": 86.8, "basis": "경락가", "unit": "kg"}],
 "falling": [{"item": "갓", "now": 1621, "week_ago": 2923, "change_pct": -44.6, "basis": "경락가", "unit": "kg"}],
 "tips": ["청경채 1주 새 +87% → 납품가 인상 요청이 올 수 있어요"]}
```
## ① `GET /api/stores/{store}/results?limit=50` (가게 키 필요)
`{"store": "...", "results": [{"id","created_at","date","supplier","total","overpay_estimate","counts"}]}` (최신순)

## ⑤ `GET /api/trends/{item}?day=2026-11-27&days=28&region=서울`
```json
{"item": "양파", "unit": "kg", "start": "2026-10-31", "end": "2026-11-27",
 "dates": ["2026-10-31", "2026-11-02", "..."],
 "series": {"auction": [1180, 1203, null], "mid": [1253, 1253, 1453], "retail": [1990, 1990, 1990]},
 "change_pct": {"auction": 8.8, "mid": 16.0, "retail": 0.0}}
```
- 세 선(경락·중도매·소매)을 한 축에 그린다(같은 단위). `null`은 그날 자료 없음 → 선을 끊는다.

## ⑤ `GET /api/stores/{store}/history?item=식용유&spec=18L`
`{"history": [{"date": "2026-08-28", "supplier": "A식자재", "unit_price": 52000}, ...]}`

## ⑨ `GET /api/trace/{no}`
`{"found": true, "kind": "한우", "sex": "암", "grade": "1+", "butchery_date": "20261028", "butchery_place": "농협 부천축산물공판장", "pack_place": "...", "trace_no": "002197002894"}` (없으면 404). 농장주 이름 등 개인정보는 주지 않는다.

## ⑩ `GET /api/items`
카테고리별 품목명 목록 `{"채소": ["대파", ...], "수산": [...], "축산": [...]}`

## 예시 (심사·시연)
- `GET /api/samples` 예시 명세서 2장 (사진 주소 + 내용)
- `POST /api/demo` 예시 가게 만들기 → `{"store", "name", "results": [판정 결과 ID 4개]}` (8월·11월 명세서 4장 판정 + 메뉴 3개)
- 웹 링크 `/#/store?key=가게키` 로 들어오면 그 가게가 브라우저에 연결된다

## 기타
- `GET /api/prices/{item}?day=&region=` 품목 하나의 3단 기준선 (`refs`와 같은 형태)
- `GET /r/{id}` 서버가 그린 판정 카드 HTML (디자인 전 임시 화면·공유 링크로 사용 가능)
- `POST /mcp` 에이전트 빌더가 연결하는 MCP 엔드포인트 (streamable HTTP)
