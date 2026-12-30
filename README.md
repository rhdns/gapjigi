# 납품 명세서 판정 에이전트 (가칭) — 백엔드 완성본

식당이 받은 식자재 거래명세서를 줄마다 공공 데이터로 검산한다. **웹 화면만 붙이면 되는 상태**이며, 화면 개발용 명세는 [docs/API.md](docs/API.md).

| 품목 | 판정 방법 | 데이터 |
|---|---|---|
| 채소·과일·곡류·수산·계란 (96종) | 3단 기준선: 경락가(바닥) · 중도매가+배송·소분 25%(적정 상한) · 소매가(천장) | aT 공영도매시장 정산정보, KAMIS 중도매·소매가격 |
| 한우(부위·등급)·돼지·수입육·닭 | 이력번호로 품종·등급·도축일 검증 + 부위별 소매가 대비 비율 + 도체 경락가 참고 | 축산물품질평가원 통합이력·등급별 경락가, KAMIS 소매가격 |
| 가공품 등 공공 시세 없는 품목 | 이 가게의 과거 구매 단가 대비 인상률, 동시 인상 패턴, 회수 제품 이름 대조 | 가게별 구매 이력(SQLite), 식품안전나라 회수정보 |

부가 기능: 명세서 사진 판독(빌더의 값지기 에이전트, 표준 품목명 추출), 업체에 물어볼 질문, 원산지 표시판 초안, 판정 신뢰도,
최근 추이(7~90일)·장기 추이(3년, 작년·평년 대비), 주간 장보기 브리프, 업체 성적표(A~D), 업체별 같은 품목 단가 비교,
월간 리포트, 메뉴 원가율(내 구매가 기준, 원가 상승 알림), 판정 카드 공유 링크, 가게 키 기반 접근 제어.

판정 기준의 근거는 [docs/기준검증.md](docs/기준검증.md) (12개월 실데이터 264건으로 검증).

## 웹 화면 (`web/`, 빌드 없음)
서버를 띄우고 `http://localhost:8000/` 접속. 제값과 같은 디자인 원칙(흰 바탕·가는 선·큰 숫자·강조색 한두 곳, 모바일 하단 탭).
- 처음: 이번 주 장보기, 최근 판정 / 명세서 확인: 사진 올리기·예시 명세서 → 표 확인·수정 → 판정
- 판정 결과: 더 낸 돈, 판정 분포, 줄마다 시세 구간 막대·근거·이력·장기 흐름, 업체에 물어볼 것(복사), 원산지 표시판(인쇄)
- 시세: 품목 찾기, 최근 4주 3선 차트(마우스 올리면 값), 3년 흐름 / 내 가게: 월간 리포트·업체 성적표·메뉴 원가율
- 심사·시연용: `POST /api/demo`로 예시 가게(명세서 4장 + 메뉴 3개)를 만들고, `/#/store?key=가게키` 링크로 바로 열 수 있다.

## 실행
```
pip install -r requirements.txt
cp .env.example .env        # 키 입력
python -m uvicorn server:app --port 8000      # REST API + MCP(/mcp), 문서는 /docs
python mcp_server.py                          # MCP만 (stdio)
python run.py samples/s1_hansik.json --html out.html   # 명령줄 판정 + 판정 카드
```

## 테스트
```
python -m pytest tests/test_engine.py -q      # 단위 테스트 49개 (네트워크 불필요)
python -m pytest tests/test_no_history.py -q  # MCP가 손님 자료를 남기거나 섞지 않는지 (네트워크 불필요)
python tests/coverage_check.py 2026-11-27     # 카탈로그 96종 실데이터 연결 점검
python tests/calibrate.py 2026-11-30          # 판정 기준 검증 보고서 생성 → docs/기준검증.md
python tests/test_mcp.py                      # MCP stdio 도구 호출
python tests/test_server_live.py              # 떠 있는 서버에 REST·MCP 전체 흐름 23항목
```

## 시연 자료
- `samples/s0_hansik_august.json` → `s1_hansik.json`: 8월 이력을 쌓은 뒤 11월 명세서 판정 (가공품 동시 인상 감지)
- `samples/s2_gogi.json`: 실제 유통 중인 2026년 한우 이력번호(공개 판매 페이지 게시분)로 등급 불일치·오래된 번호 검증
- `samples/*.png`: 사진 판독 시연용 가상 명세서 이미지 (`make_statement_image.py`로 생성)

## MCP 도구 (8개)
`judge_statement`, `market_price`, `price_trend`, `long_term_trend`, `weekly_brief`, `check_trace`, `menu_cost`, `supported_items`

여러 식당이 같은 MCP 서버를 함께 쓰므로, MCP 도구는 명세서·구매 단가·메뉴를 저장하거나 불러오지 않는다.
구매 이력·업체 성적표·월간 리포트는 가게 키로 구분하는 웹 화면에서만 쓴다 (`tests/test_no_history.py`로 확인).

## 신뢰성 설계
- 판정 숫자는 코드가 계산, LLM은 사진 판독·설명만 (MCP 서버는 외부 모델 API를 부르지 않음 — 사진은 빌더 에이전트 모델이 직접 읽음) → 재실행해도 같은 결과
- API 응답 캐시: 지난 날짜는 영구, 최근 2일은 3시간 뒤 갱신, 빈 응답은 저장 안 함
- 품목별로 값이 있는 가장 가까운 날을 찾음 (주말·공휴일 대응)
- 같은 명세서는 이력에 한 번만 저장
- 판정 기준값은 `napum/config.py`의 `RULES`로 공개, 화면에도 근거 문구로 표시
- 이력 조회 결과에서 농장주 이름 등 개인정보 제외
- 입력 검증(단가·수량 범위, 줄 수 200 이하, 사진 10MB·이미지 형식)

## 구조
```
server.py             웹 REST API + MCP 마운트 (FastAPI)
mcp_server.py         MCP 도구 정의 (stdio 단독 실행 가능)
run.py                명령줄 판정
napum/fetch.py        API 호출 + 디스크 캐시(TTL)
napum/sources.py      aT·KAMIS·축평원 조회 (일자·기간·품목코드)
napum/catalog.py      품목 ↔ 데이터 이름 연결, 개수·단 → kg 환산, 가공품 제외어
napum/units.py        규격 문자열 해석
napum/refs.py         3단 기준선 계산 (거래량 가중 분위)
napum/judge.py        농수산 줄 판정
napum/meat.py         고기 줄 판정 (이력 검증)
napum/history.py      구매 이력 저장·인상 감지
napum/trends.py       시세 추이(일별·월별 3년)·주간 브리프
napum/insights.py     업체 성적표·월간 리포트·업체별 단가 비교
napum/menu.py         메뉴 원가율
napum/stores.py       가게 키 발급·메뉴 저장
napum/recall.py       회수 제품 대조
napum/origin.py       원산지 표시판 초안
napum/ocr.py          명세서 사진 판독 (빌더 에이전트 답의 형식 확인·합계 검산)
napum/chat.py         물어보기 (가게 기록 요약을 붙여 빌더 에이전트에 질문)
napum/agent.py        빌더 에이전트 호출. 이 저장소는 모델 API를 직접 부르지 않는다
napum/statement.py    명세서 전체 판정·요약·질문
napum/store.py        결과 저장·공유 링크
napum/report_html.py  판정 카드 HTML
```
