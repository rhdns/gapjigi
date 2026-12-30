/* 값지기 — 화면 동작 (빌드 없이 도는 순수 JS, 해시 라우팅) */
(() => {
"use strict";

// ---------- 공통 ----------
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const page = $("#page");
const overlay = $("#overlay");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const won = (n) => (n === null || n === undefined || isNaN(n)) ? "-" : Math.round(n).toLocaleString("ko-KR");
const man = (n) => n >= 10000 ? `${(n / 10000).toFixed(n >= 1e6 ? 0 : 1).replace(/\.0$/, "")}만` : won(n);
const sign = (p) => p === null || p === undefined ? "" : (p > 0 ? "+" : "") + p.toFixed(Math.abs(p) < 10 ? 1 : 0) + "%";
const arrow = (p) => p > 0.5 ? `<span class="up">▲ ${Math.abs(p).toFixed(0)}%</span>` : p < -0.5 ? `<span class="down">▼ ${Math.abs(p).toFixed(0)}%</span>` : `<span class="flat">-</span>`;
const today = () => new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
const prettyDates = (s) => String(s).replace(/(\d{4})-(\d{2})-(\d{2})/g, (_, y, m, d) => `${+m}월 ${+d}일`);
const fmtDate = (d) => { if (!d) return ""; d = String(d).replace(/^(\d{4})(\d{2})(\d{2})$/, "$1-$2-$3"); const [y, m, dd] = d.split("-"); return `${+m}월 ${+dd}일`; };

const TONE = { "적정": "t-ok", "조금 비쌈": "t-warn", "비쌈": "t-bad", "확인 필요": "t-check", "판정 불가": "t-none" };
const ICON = { "적정": "✓", "조금 비쌈": "▲", "비쌈": "▲▲", "확인 필요": "!", "판정 불가": "–" };
const ORDER = ["확인 필요", "비쌈", "조금 비쌈", "적정", "판정 불가"];
// 화면에 보이는 이름: '판정 불가'는 고장처럼 보여서 '비교 기준 없음'으로 보여 준다
const LABEL = { "판정 불가": "비교 기준 없음" };
const lab = (v) => LABEL[v] || v;
const chip = (v, extra = "") => `<span class="chip ${TONE[v] || "t-none"}"><i aria-hidden="true">${ICON[v] || ""}</i>${esc(lab(v))}${extra}</span>`;
const SERIES = { auction: { name: "경락가", color: "#00a888" }, mid: { name: "중도매가", color: "#257de0" }, retail: { name: "소매가", color: "#f47230" } };

const state = { store: localStorage.getItem("gj.store") || "", storeName: localStorage.getItem("gj.storeName") || "", draft: null, results: {}, cache: {}, ai: false };

async function api(path, opts = {}) {
  const o = { ...opts, headers: { ...(opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) } };
  if (o.body && typeof o.body === "object" && !(o.body instanceof FormData)) o.body = JSON.stringify(o.body);
  const r = await fetch(path, o);
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    let msg = (data && data.detail) || "요청을 처리하지 못했어요";
    if (Array.isArray(msg)) msg = "입력값을 확인해 주세요 (단가·수량은 0보다 커야 해요)";
    const e = new Error(msg); e.status = r.status; throw e;
  }
  return data;
}
const cached = async (key, fn) => state.cache[key] ?? (state.cache[key] = await fn());

function setStore(s) {
  state.store = s.store; state.storeName = s.name;
  localStorage.setItem("gj.store", s.store); localStorage.setItem("gj.storeName", s.name);
}
async function ensureStore() {
  if (state.store) {
    try { await api(`/api/stores/${state.store}`); return state.store; } catch (e) { if (e.status !== 404) throw e; }
  }
  setStore(await api("/api/stores", { method: "POST", body: { name: "내 가게", region: "서울" } }));
  return state.store;
}
async function startDemo(btn) {
  if (btn) { btn.disabled = true; btn.textContent = "예시 가게 준비 중…"; }
  const w = working("예시 가게를 준비하고 있어요", [["8월 명세서 판정", "지난 구매 단가를 쌓아요"], ["11월 명세서 3장 판정", "공공 시세·이력번호와 대조해요"], ["메뉴 원가 계산", "계란볶음밥 등 3개 메뉴"]]);
  try { const s = await api("/api/demo", { method: "POST" }); setStore(s); w.finish(); location.hash = "#/store"; }
  catch (e) { w.close(); toast(e.message); if (btn) { btn.disabled = false; btn.textContent = "예시 가게 둘러보기"; } }
}

function toast(msg) {
  const t = document.createElement("div");
  t.className = "error"; t.style.cssText = "position:fixed;left:50%;bottom:90px;transform:translateX(-50%);z-index:40;max-width:90vw;box-shadow:0 8px 24px rgba(0,0,0,.15)";
  t.textContent = msg; document.body.appendChild(t); setTimeout(() => t.remove(), 3800);
}

// 진행 표시: 단계가 시간에 맞춰 넘어가고, 끝나면 모두 완료로
function working(title, steps) {
  overlay.innerHTML = `<div class="working" role="dialog" aria-modal="true" aria-live="polite"><div class="working__card">
    <p class="h2">${esc(title)}</p><ol class="steps">${steps.map(([b, s]) => `<li><div><b>${esc(b)}</b><span>${esc(s)}</span></div></li>`).join("")}</ol></div></div>`;
  const lis = $$(".steps li", overlay); let i = 0;
  const tick = () => { lis.forEach((li, k) => { li.className = k < i ? "is-done" : k === i ? "is-doing" : ""; }); };
  tick(); const timer = setInterval(() => { if (i < lis.length - 1) { i++; tick(); } }, 2200);
  return { finish() { clearInterval(timer); i = lis.length; tick(); setTimeout(() => (overlay.innerHTML = ""), 350); }, close() { clearInterval(timer); overlay.innerHTML = ""; } };
}

// ---------- 라우터 ----------
const routes = [
  [/^#?\/?$/, viewHome, "home"],
  [/^#\/check$/, viewCheck, "check"],
  [/^#\/check\/edit$/, viewEdit, "check"],
  [/^#\/r\/([\w-]+)$/, viewResult, "check"],
  [/^#\/r\/([\w-]+)\/asks$/, viewAsks, "check"],
  [/^#\/r\/([\w-]+)\/origin$/, viewOrigin, "check"],
  [/^#\/r\/([\w-]+)\/(\d+)$/, viewLine, "check"],
  [/^#\/market$/, viewMarket, "market"],
  [/^#\/item\/(.+)$/, viewItem, "market"],
  [/^#\/store$/, viewStore, "store"],
  [/^#\/suppliers$/, viewSuppliers, "store"],
  [/^#\/menus$/, viewMenus, "store"],
  [/^#\/ask$/, viewAsk, "ask"],
];
async function route() {
  let h = location.hash || "#/";
  // 공유 링크: #/store?key=st_… 로 들어오면 그 가게를 이 기기에 연결한다
  const qi = h.indexOf("?");
  if (qi > -1) {
    const key = new URLSearchParams(h.slice(qi + 1)).get("key");
    h = h.slice(0, qi);
    if (key) { try { setStore(await api(`/api/stores/${encodeURIComponent(key)}`)); } catch { toast("가게 키를 찾을 수 없어요"); } }
    history.replaceState(null, "", h);
  }
  for (const [re, fn, nav] of routes) {
    const m = h.match(re);
    if (m) {
      $$(".topnav a").forEach((a) => a.dataset.nav === nav ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
      page.innerHTML = `<div class="view"><p class="meta">불러오는 중…</p></div>`;
      try { await fn(...m.slice(1).map(decodeURIComponent)); }
      catch (e) { page.innerHTML = `<div class="view"><a class="back" href="#/">처음으로</a><p class="error" style="margin-top:16px">${esc(e.message)}</p></div>`; }
      window.scrollTo(0, 0);
      return;
    }
  }
  location.hash = "#/";
}
window.addEventListener("hashchange", route);
$("#btn-big").addEventListener("click", (e) => {
  const on = document.documentElement.classList.toggle("big");
  e.currentTarget.setAttribute("aria-pressed", on); localStorage.setItem("gj.big", on ? "1" : "");
});
if (localStorage.getItem("gj.big")) { document.documentElement.classList.add("big"); $("#btn-big").setAttribute("aria-pressed", "true"); }

// ---------- 처음 ----------
async function viewHome() {
  const [bd, recent] = await Promise.all([
    cached("board", () => api("/api/board").catch(() => null)),
    state.store ? api(`/api/stores/${state.store}/results?limit=1`).then((r) => r.results).catch(() => []) : Promise.resolve([]),
  ]);
  const items = (bd && bd.items) || [];
  const mover = items.slice().sort((a, b) => Math.abs(b.change_pct || 0) - Math.abs(a.change_pct || 0))[0];
  const last = recent[0];
  const changeTxt = (p) => p == null ? "" : Math.abs(p) < 1 ? "1주 전과 비슷해요" : `1주 전보다 <span class="${p > 0 ? "up" : "down"}">${p > 0 ? "▲" : "▼"} ${Math.abs(p).toFixed(0)}%</span>`;
  page.innerHTML = `<div class="view">
    <section class="hero">
      <div>
        ${mover ? `<a class="live" href="#/item/${encodeURIComponent(mover.item)}"><i></i>오늘 서울 <b>${esc(mover.item)}</b> ${mover.unit}당 ${won(mover.now)}원 ${mover.change_pct ? `<span class="${mover.change_pct > 0 ? "up" : "down"}">${mover.change_pct > 0 ? "▲" : "▼"}${Math.abs(mover.change_pct).toFixed(0)}%</span>` : ""}</a>` : ""}
        <h1 class="hero__title">받은 거래명세서,<br><em>적정가</em>인지<br>${state.ai ? "사진 한 장으로" : "줄마다"} 확인하세요</h1>
        <p class="hero__lead">${state.ai ? "명세서를 찍기만 하면" : "명세서 내용을 넣으면"} 도매시장 시세와 축산물 이력으로 줄마다 따져 드려요. 비싼 줄은 업체에 보낼 문자까지 만들어 드려요.</p>
        <div class="hero__actions">
          <a class="btn btn--primary hero__cta" href="#/check">명세서 확인하기</a>
          <button type="button" class="hero__sub" id="demo-btn">예시 가게 둘러보기</button>
        </div>
      </div>
      <div class="stage" aria-hidden="true">
        ${mover ? `<div class="peek"><span class="peek__label">오늘 서울 중도매가</span><span class="peek__value">${esc(mover.item)} ${mover.unit}당 ${won(mover.now)}원</span><span class="peek__delta">${changeTxt(mover.change_pct)}</span></div>` : ""}
        <div class="preview">
          <div class="preview__head"><span class="preview__icon">${itemIcon("대파")}</span><span class="preview__ask">A식자재 명세서 · 10단<br><b>대파 1kg 3,200원</b></span></div>
          <p class="preview__badge">비쌈</p>
          <p class="preview__title">적정가보다 비싸게 받았어요</p>
          <div class="preview__bar"><i class="ok"></i><i class="warn"></i><i class="bad"></i><em></em></div>
          <div class="preview__scale"><span>2,700원</span><span>3,024원</span></div>
          <div class="preview__goal"><span>이 줄에서 더 낸 돈</span><b>약 5,000원</b></div>
        </div>
      </div>
    </section>

    ${last ? `<div class="recent"><p class="recent__text">지난번에 확인한 명세서<b>${esc(last.supplier || "업체명 없음")} · ${fmtDate(last.date)} · ${last.overpay_estimate > 0 ? `더 낸 돈 ${won(last.overpay_estimate)}원` : "적정"}</b></p>
      <a class="btn-chip" href="#/r/${last.id}">다시 보기</a></div>` : ""}

    ${items.length ? `<section class="section">
      <div class="section__head"><h2 class="section-title">오늘 서울 시세</h2><a class="more" href="#/market">${fmtDate(bd.date)} · 전체</a></div>
      <ul class="rows">${items.slice(0, 6).map((x) => `<li><a class="row row--link" href="#/item/${encodeURIComponent(x.item)}">
        <span class="row__icon">${itemIcon(x.item)}</span>
        <span class="row__main"><b>${esc(x.item)}</b><small>중도매가 · ${changeTxt(x.change_pct)}</small></span>
        ${spark(x.spark)}
        <span class="row__value"><b>${won(x.now)}원</b><small class="muted">${x.unit}당</small></span></a></li>`).join("")}</ul>
    </section>` : ""}

    <section class="section">
      <div class="section__head"><h2 class="section-title">이렇게 따져요</h2><a class="more" href="#/market">시세 보기</a></div>
      <div class="merge">
        <ul class="merge__in">
          <li><span class="merge__icon"><svg viewBox="0 0 24 24"><path d="M4 19h16M6 15l4-4 3 3 5-6"/></svg></span><span><b>공공 시세</b><small>가락시장 경락가 · KAMIS 중도매·소매가</small></span></li>
          <li><span class="merge__icon"><svg viewBox="0 0 24 24"><path d="M4 8l8-4 8 4v8l-8 4-8-4z"/><path d="M9 12h6M12 9v6"/></svg></span><span><b>축산물 이력</b><small>축산물품질평가원 등급·도축일</small></span></li>
          <li><span class="merge__icon"><svg viewBox="0 0 24 24"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/></svg></span><span><b>우리 가게 기록</b><small>같은 업체 지난 구매가</small></span></li>
        </ul>
        <svg class="merge__lines merge__lines--h" viewBox="0 0 100 300" preserveAspectRatio="none" aria-hidden="true">
          <path class="base" d="M0 50 C55 50 45 150 100 150"/><path class="base" d="M0 150 L100 150"/><path class="base" d="M0 250 C55 250 45 150 100 150"/>
          <path class="pulse" d="M0 50 C55 50 45 150 100 150"/><path class="pulse" d="M0 150 L100 150"/><path class="pulse" d="M0 250 C55 250 45 150 100 150"/>
        </svg>
        <svg class="merge__lines merge__lines--v" viewBox="0 0 300 60" preserveAspectRatio="none" aria-hidden="true">
          <path class="base" d="M50 0 C50 34 150 26 150 60"/><path class="base" d="M150 0 L150 60"/><path class="base" d="M250 0 C250 34 150 26 150 60"/>
          <path class="pulse" d="M50 0 C50 34 150 26 150 60"/><path class="pulse" d="M150 0 L150 60"/><path class="pulse" d="M250 0 C250 34 150 26 150 60"/>
        </svg>
        <div class="merge__out">
          <span class="merge__check" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg></span>
          <b>줄마다 적정한 값</b>
          <small>비싼 줄은 근거를 붙여<br>업체에 보낼 문자까지</small>
        </div>
      </div>
    </section>

    ${state.ai ? `<section class="section">
      <div class="section__head"><h2 class="section-title">말로 물어봐도 돼요</h2><a class="more" href="#/ask">물어보기</a></div>
      <a class="chat-demo" href="#/ask" aria-label="물어보기로 가기">
        <span class="msg-row msg-row--me"><span class="msg msg--me">이번 달 어느 업체가 제일 비쌌어?</span></span>
        <span class="msg-row msg-row--bot"><span class="avatar" aria-hidden="true">값</span><span class="msg msg--bot">A식자재가 D등급이에요. 지출의 7.7%인 47,078원을 적정가보다 더 냈고, 깐마늘·식용유·대파가 특히 비쌌어요.<span class="msg__src">찾아본 자료 · 업체 성적표 · 월간 리포트</span></span></span>
        <span class="chat-demo__input">물어볼 내용을 써 보세요<i></i></span>
      </a>
    </section>` : ""}

    <p class="foot">자료 aT 공영도매시장 정산정보 · KAMIS 가격정보 · 축산물품질평가원 이력·등급정보 · 식품의약품안전처 회수정보 (공공데이터포털)</p>
  </div>`;
  $("#demo-btn").addEventListener("click", (e) => startDemo(e.currentTarget));
}

function spark(vals) {
  if (!vals || vals.length < 2) return "";
  const w = 64, h = 28, lo = Math.min(...vals), hi = Math.max(...vals), r = hi - lo || 1;
  const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * w},${h - 3 - ((v - lo) / r) * (h - 6)}`).join(" ");
  return `<svg class="tile__spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" stroke="#8a949e" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>`;
}


function briefSection(b) {
  const row = (m) => `<li><a class="row row--link" href="#/item/${encodeURIComponent(m.item)}">
      <span class="row__icon">${itemIcon(m.item)}</span>
      <span class="row__main"><b>${esc(m.item)}</b><small>${esc(m.basis)} · 1주 전 ${won(m.week_ago)}원</small></span>
      <span class="row__value"><b>${won(m.now)}원</b><small>${arrow(m.change_pct)}</small></span></a></li>`;
  return `<section class="section"><div class="section__head"><h2 class="h2">이번 주 장보기</h2><a class="more" href="#/market">시세 더 보기</a></div>
    <p class="lead">1주 사이 많이 움직인 식자재예요. 오른 품목은 인상 요청이, 내린 품목은 인하 요청이 근거가 있어요.</p>
    ${b.rising.length ? `<p class="meta" style="margin-top:16px">많이 오른 것</p><ul class="rows">${b.rising.slice(0, 4).map(row).join("")}</ul>` : ""}
    ${b.falling.length ? `<p class="meta" style="margin-top:12px">많이 내린 것</p><ul class="rows">${b.falling.slice(0, 4).map(row).join("")}</ul>` : ""}
    <p class="note">${esc(b.region)} 기준 · ${fmtDate(b.compared.mid[0])} → ${fmtDate(b.compared.mid[1])} 비교 · kg당 가격</p></section>`;
}

function resultRow(r) {
  const bad = (r.counts["비쌈"] || 0) + (r.counts["조금 비쌈"] || 0), chk = r.counts["확인 필요"] || 0;
  const v = chk ? "확인 필요" : r.overpay_estimate > 0 ? "비쌈" : "적정";
  return `<li><a class="row row--link" href="#/r/${r.id}">
    <span class="row__icon">${fmtDate(r.date).replace("월 ", "/").replace("일", "")}</span>
    <span class="row__main"><b>${esc(r.supplier || "업체명 없음")}</b><small>합계 ${won(r.total)}원 · 비싼 줄 ${bad}${chk ? ` · 확인 ${chk}` : ""}</small></span>
    <span class="row__value"><b>${r.overpay_estimate > 0 ? `+${won(r.overpay_estimate)}원` : "적정"}</b><small>${chip(v)}</small></span></a></li>`;
}

// ---------- 명세서 올리기 ----------
async function viewCheck() {
  const samples = await cached("samples", () => api("/api/samples").then((r) => r.samples).catch(() => []));
  page.innerHTML = `<div class="view">
    <a class="back" href="#/">처음으로</a>
    <h1 class="h1" style="margin-top:8px">받은 거래명세서를<br>${state.ai ? "찍어서 올려" : "넣어"} 주세요</h1>
    ${state.ai ? `<p class="lead">표 전체가 보이게 반듯하게 찍으면 더 정확해요. 사진은 값지기 에이전트(Be My Agent)로 보내 읽고, 이 웹에는 저장하지 않아요.</p>
    <label class="drop" id="drop" style="margin-top:24px">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8h3l1.5-2h7L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>
      <b>사진 찍기 · 사진 고르기</b><small>JPG, PNG · 10MB까지</small>
      <input type="file" id="file" accept="image/*" capture="environment" class="sr">
    </label>` : `<p class="lead">명세서를 보면서 품목, 규격, 수량, 단가를 적어 주세요. 고기는 이력번호도 적으면 등급까지 확인해요.</p>
    <button type="button" class="btn btn--primary btn--block" id="manual" style="margin-top:24px">직접 입력하기</button>`}
    ${samples.length ? `<section class="section" style="margin-top:32px"><h2 class="h2">명세서가 없으면 예시로 해 보세요</h2>
      <div class="samples">${samples.map((s, i) => `<button type="button" class="sample" data-i="${i}"><img src="${s.image}" alt=""><span><b>${esc(s.title)}</b><small>${esc(s.desc)}</small></span></button>`).join("")}</div>
      ${state.ai ? `<p class="note">예시 사진도 실제로 읽어서 판정해요 (30초쯤).</p>` : ""}</section>` : ""}
    ${state.ai ? `<p style="margin-top:24px"><button type="button" class="link-btn" id="manual">사진 없이 직접 입력하기</button></p>` : ""}
  </div>`;
  if (state.ai) {
  const drop = $("#drop");
  ["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("is-over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("is-over")));
  drop.addEventListener("drop", (e) => { e.preventDefault(); if (e.dataTransfer.files[0]) readPhoto(e.dataTransfer.files[0]); });
  $("#file").addEventListener("change", (e) => e.target.files[0] && readPhoto(e.target.files[0]));
  }
  $$(".sample").forEach((b) => b.addEventListener("click", async () => {
    const s = samples[+b.dataset.i];
    if (!state.ai) { useSample(s.statement); return; }
    const blob = await fetch(s.image).then((r) => r.blob());
    readPhoto(new File([blob], s.image.split("/").pop(), { type: blob.type || "image/jpeg" }), s.statement);
  }));
  $("#manual").addEventListener("click", () => { state.draft = { supplier: "", date: today(), lines: [blankLine(), blankLine(), blankLine()], check: null }; location.hash = "#/check/edit"; });
}
const blankLine = () => ({ name: "", spec: "", unit: "", qty: 1, unit_price: "", trace_no: "" });

function useSample(st) { state.draft = { ...st, lines: st.lines.map((l) => ({ ...l })), check: null }; location.hash = "#/check/edit"; }

async function readPhoto(file, fallback) {
  if (file.size > 10 * 1024 * 1024) return toast("사진은 10MB 이하로 올려 주세요");
  const w = working("명세서를 읽고 있어요", [["사진 읽기", "품목·규격·수량·단가를 찾아요"], ["이력번호 찾기", "고기 줄의 12자리 번호"], ["합계 검산", "줄 금액의 합과 명세서 합계를 맞춰 봐요"]]);
  const fd = new FormData(); fd.append("image", file);
  try {
    const r = await api("/api/statements/read", { method: "POST", body: fd });
    w.finish();
    state.draft = { ...r.statement, date: r.statement.date || today() };
  } catch (e) {
    w.close();
    if (!fallback) return toast(e.message);
    toast("사진 판독을 쓸 수 없어 예시 내용으로 채웠어요");
    return useSample(fallback);
  }
  location.hash = "#/check/edit";
}

// ---------- 표 확인·수정 ----------
function viewEdit() {
  const d = state.draft;
  if (!d) { location.hash = "#/check"; return; }
  const ck = d.check;
  const uncertain = new Set((ck && ck.uncertain_lines) || []);
  page.innerHTML = `<div class="view">
    <a class="back" href="#/check">${state.ai ? "다시 찍기" : "뒤로"}</a>
    <h1 class="h1" style="margin-top:8px">${ck ? "읽은 내용이 맞는지<br>확인해 주세요" : "명세서 내용을<br>확인해 주세요"}</h1>
    <p class="lead">칸을 눌러 고치면 돼요.${ck ? " 노란 줄은 글씨가 흐려 확인이 필요한 줄이에요." : ""}</p>
    ${ck ? `<p class="check-line ${ck.match === false ? "is-bad" : "is-ok"}">${ck.match === false
      ? `줄 금액의 합(${won(ck.lines_sum)}원)이 명세서 합계(${won(ck.total)}원)와 달라요. 빠진 줄이나 틀린 숫자가 없는지 봐 주세요.`
      : `줄 금액의 합 ${won(ck.lines_sum)}원${ck.total ? `이 명세서 합계와 맞아요` : ""}.`}</p>` : ""}
    <div class="fields">
      <div class="field"><label for="f-sup">업체명</label><input id="f-sup" value="${esc(d.supplier)}" placeholder="예: A식자재"></div>
      <div class="field"><label for="f-date">거래일자</label><input id="f-date" type="date" value="${esc(d.date)}"></div>
    </div>
    <div class="edit-wrap"><table class="edit" aria-label="명세서 품목">
      <thead><tr><th style="width:26%">품목</th><th>규격</th><th>단위</th><th style="width:9%">수량</th><th style="width:15%">단가(원)</th><th style="width:19%">이력번호</th><th></th></tr></thead>
      <tbody id="rows">${d.lines.map((l, i) => editRow(l, uncertain.has(i))).join("")}</tbody></table></div>
    <button type="button" class="add-btn" id="add">줄 추가</button>
    <p class="note">고기 줄의 이력번호(12자리)는 등급·도축일 확인에 써요. 명세서에 있으면 꼭 넣어 주세요.</p>
    <div class="actions actions--sticky"><a class="btn btn--secondary" href="#/check">${state.ai ? "다시 찍기" : "뒤로"}</a><button type="button" class="btn btn--primary" id="go">판정하기</button></div>
  </div>`;
  $("#add").addEventListener("click", () => { $("#rows").insertAdjacentHTML("beforeend", editRow(blankLine(), false)); });
  $("#rows").addEventListener("click", (e) => { if (e.target.closest(".del")) e.target.closest("tr").remove(); });
  $("#go").addEventListener("click", submitJudge);
}
function editRow(l, unc) {
  return `<tr class="${unc ? "is-uncertain" : ""}" data-std="${esc(l.std_name || "")}">
    <td><input name="name" value="${esc(l.name)}" aria-label="품목"></td>
    <td><input name="spec" value="${esc(l.spec)}" aria-label="규격" placeholder="1kg"></td>
    <td><input name="unit" value="${esc(l.unit)}" aria-label="단위" placeholder="kg"></td>
    <td><input name="qty" class="n" inputmode="decimal" value="${esc(l.qty)}" aria-label="수량"></td>
    <td><input name="unit_price" class="n" inputmode="numeric" value="${l.unit_price === "" ? "" : esc(Math.round(l.unit_price))}" aria-label="단가"></td>
    <td><input name="trace_no" value="${esc(l.trace_no || "")}" aria-label="이력번호" inputmode="numeric"></td>
    <td><button type="button" class="del" aria-label="이 줄 지우기">×</button></td></tr>`;
}
async function submitJudge() {
  const num = (v) => parseFloat(String(v).replace(/[^\d.]/g, ""));
  const lines = $$("#rows tr").map((tr) => {
    const g = (n) => $(`[name=${n}]`, tr).value.trim();
    const std = tr.dataset.std;
    return { name: g("name"), std_name: std && std === g("name") ? null : (std || null), spec: g("spec"), unit: g("unit"), qty: num(g("qty")) || 1, unit_price: num(g("unit_price")), trace_no: g("trace_no") || null };
  }).filter((l) => l.name && l.unit_price > 0);
  if (!lines.length) return toast("품목과 단가가 있는 줄이 하나 이상 있어야 해요");
  const body = { store: "", supplier: $("#f-sup").value.trim(), date: $("#f-date").value || today(), lines };
  try { body.store = await ensureStore(); } catch (e) { return toast(e.message); }
  // 줄마다 판정이 끝나는 대로 화면에 띄운다 (서버가 한 줄씩 보내 줌)
  overlay.innerHTML = `<div class="working" role="dialog" aria-modal="true" aria-live="polite"><div class="working__card working__card--live">
    <p class="h2">줄마다 따져 보고 있어요 <span class="muted num" id="lv-n">0/${lines.length}</span></p>
    <p class="meta">공공 시세 · 축산물 이력 · 지난 구매가와 대조해요</p>
    <div class="progress"><span id="lv-bar" style="width:0"></span></div>
    <ol class="live-lines" id="lv"></ol></div></div>`;
  try {
    const r = await fetch("/api/statements/judge/stream", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(typeof d.detail === "string" ? d.detail : "입력값을 확인해 주세요"); }
    const reader = r.body.getReader(), dec = new TextDecoder(); let buf = "", doneId = null;
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let k; while ((k = buf.indexOf("\n")) > -1) {
        const ev = JSON.parse(buf.slice(0, k)); buf = buf.slice(k + 1);
        if (ev.type === "line") {
          $("#lv-n").textContent = `${ev.i + 1}/${ev.total}`; $("#lv-bar").style.width = `${((ev.i + 1) / ev.total) * 100}%`;
          const why = (ev.steps || []).slice(-1)[0] || ev.reason || "";
          $("#lv").insertAdjacentHTML("afterbegin", `<li>${chip(ev.verdict)}<div><b>${esc(ev.name)}</b><small>${esc(prettyDates(why.replace(/^결론: [^—]+— /, "")))}</small></div></li>`);
        } else if (ev.type === "done") doneId = ev.id;
        else if (ev.type === "error") throw new Error(ev.detail);
      }
    }
    if (!doneId) throw new Error("판정을 끝내지 못했어요");
    state.draft = null;
    setTimeout(() => { overlay.innerHTML = ""; location.hash = `#/r/${doneId}`; }, 700);
  } catch (e) { overlay.innerHTML = ""; toast(e.message); }
}

// ---------- 판정 결과 ----------
const GROUP_TITLE = { "확인 필요": "확인할 것", "비쌈": "비싸요", "조금 비쌈": "조금 비싸요", "적정": "적정해요", "판정 불가": "비교 기준 없음" };

async function getResult(id) { return state.results[id] || (state.results[id] = await api(`/api/results/${id}`)); }

async function viewResult(id) {
  const res = await getResult(id);
  const s = res.summary, c = s.counts;
  const chk = c["확인 필요"] || 0, bad = (c["비쌈"] || 0) + (c["조금 비쌈"] || 0);
  const tone = chk ? "t-check" : s.overpay_estimate > 0 ? "t-bad" : "t-ok";
  const badge = chk ? "확인 필요" : s.overpay_estimate > 0 ? "비싼 줄 있음" : "적정";
  const title = chk ? `<em>확인이 필요한 줄</em>이<br>${chk}개 있어요` : s.overpay_estimate > 0 ? `적정가보다<br><em>${won(s.overpay_estimate)}원</em> 더 냈어요` : `모두 <em>적정한 값</em>이에요`;
  const sub = `${s.lines}줄 중 비싼 줄 ${bad}개${chk ? `, 확인할 줄 ${chk}개` : ""}예요. 줄을 누르면 왜 그런지 볼 수 있어요.`;
  const rows = res.results.map((r, i) => ({ ...r, _i: i }));
  const todo = (res.todo || []).filter((t) => t.kind !== "saved" && t.kind !== "ok");
  page.innerHTML = `<div class="view">
    <p class="summary">${esc(s.supplier || "업체명 없음")} · ${fmtDate(s.date)} 명세서 · ${s.lines}줄</p>
    <div class="verdict ${tone}">
      <span class="badge">${badge}</span>
      <h1 class="verdict__title">${title}</h1>
      <p class="verdict__sub">${sub}</p>
    </div>
    <dl class="cmp">
      <div class="cmp__row"><dt>명세서 합계</dt><dd><b>${won(s.total)}원</b></dd></div>
      <div class="cmp__row"><dt>적정가보다 더 낸 돈</dt><dd><b class="${s.overpay_estimate > 0 ? "is-bad" : ""}">${won(s.overpay_estimate)}원</b><small>합계의 ${s.total ? ((s.overpay_estimate / s.total) * 100).toFixed(1) : 0}% · 추정</small></dd></div>
    </dl>

    ${todo.length ? `<section class="todo ${tone}">
      <h2 class="todo__title">지금 할 일</h2>
      <div class="asks"><ul class="asks__list asks__list--do">${todo.map((t) => `<li><b>${esc(t.title)}</b><span>${esc(t.items.slice(0, 3).join(", "))}${t.items.length > 3 ? ` 외 ${t.items.length - 3}개` : ""}${t.amount ? ` · 약 ${won(t.amount)}원` : ""}</span></li>`).join("")}</ul></div>
      ${res.questions && res.questions.length ? `<button type="button" class="link-btn" id="show-asks">업체에 보낼 문자 보기</button>` : ""}
    </section>` : ""}
    ${s.pattern ? `<p class="alert">${esc(s.pattern)}</p>` : ""}

    ${ORDER.filter((v) => c[v]).map((v) => `<section class="section">
      <h2 class="section-title">${GROUP_TITLE[v]} <span class="count">${c[v]}</span></h2>
      ${v === "판정 불가" ? `<p class="block__lead">공공 시세가 없거나 처음 사는 품목이에요. 이번 값을 저장해 두고 다음부터 비교해요.</p>` : ""}
      <ul class="offers">${rows.filter((r) => r.verdict === v).sort((a, b) => (b.overpay || 0) - (a.overpay || 0)).map((r) => offerRow(id, r)).join("")}</ul>
    </section>`).join("")}

    <section class="more-list">
      <h2 class="more-list__title">더 알아보기</h2>
      ${res.questions && res.questions.length ? moreItem(`#/r/${id}/asks`, "chat", "업체에 뭐라고 말하죠?", `근거를 붙인 문자 ${res.questions.length}개 · 복사해서 보내면 돼요`) : ""}
      ${res.origin_board && res.origin_board.rows.length ? moreItem(`#/r/${id}/origin`, "board", "원산지 표시판은요?", "명세서·이력번호로 만든 초안 · 인쇄") : ""}
      ${moreItem("#/suppliers", "bars", "업체끼리 비교하면요?", "업체 성적표 A~D · 같은 품목 업체별 단가")}
      ${moreItem("#/menus", "bowl", "메뉴 원가는 괜찮나요?", "방금 받은 단가로 원가율을 다시 계산해요")}
    </section>

    <div class="result-foot">
      <p class="result-foot__source">${fmtDate(s.date)} 기준 가락시장 경락가, KAMIS 중도매·소매가, 축산물품질평가원 이력·등급, 우리 가게 지난 구매가로 따졌어요.</p>
      <p class="result-foot__note">결과는 판단을 돕는 참고값이에요. 배송·품질·결제 조건에 따라 적정 가격은 달라질 수 있어요.</p>
      <div class="actions no-print"><button type="button" class="btn btn--secondary" onclick="print()">종이로 뽑기</button><a class="btn btn--primary" href="#/check">다른 명세서 확인하기</a></div>
    </div>
  </div>`;
  const sa = $("#show-asks"); if (sa) sa.addEventListener("click", () => (location.hash = `#/r/${id}/asks`));
}

function offerRow(id, r) {
  const l = r.line;
  const sub = r.verdict === "확인 필요" && r.warnings && r.warnings.length ? r.warnings[0]
    : r.overpay > 0 ? `약 ${won(r.overpay)}원 더 냈어요`
    : r.verdict === "적정" ? (r.vs_last ? `지난번보다 ${sign(r.vs_last.change_pct)}` : "적정한 값이에요")
    : prettyDates((r.reason || "").split(" · ")[0]);
  return `<li><a class="offer" href="#/r/${id}/${r._i}">
    <span class="offer__icon">${itemIcon(r.item_key || l.std_name || l.name)}</span>
    <span class="offer__what">${esc(l.name)}<span>${esc(sub)}</span></span>
    <span class="offer__money">${won(l.unit_price)}원${chip(r.verdict)}</span></a></li>`;
}

// 품목 한 줄 화면 (제값 결과 화면과 같은 구성)
async function viewLine(id, i) {
  const res = await getResult(id);
  const r = res.results[+i];
  if (!r) { location.hash = `#/r/${id}`; return; }
  const l = r.line, v = r.verdict, unit = r.base_unit || "kg";
  const tone = TONE[v] || "t-none";
  const nm = esc(l.name);
  const title = {
    "적정": `${nm} 값은<br><em>적정해요</em>`, "조금 비쌈": `${nm} 값은<br><em>조금 비싸요</em>`,
    "비쌈": `${nm} 값은<br><em>비싸요</em>`, "확인 필요": `${nm} 줄은<br><em>확인이 필요해요</em>`,
    "판정 불가": `${nm} 값은<br><em>비교할 기준</em>이 아직 없어요`,
  }[v];
  const steps = r.steps || [];
  const traceIssue = /이력/.test(r.reason || "") && !/없음/.test(r.reason || "");
  const subText = v === "확인 필요"
    ? (traceIssue ? "명세서에 적힌 내용과 축산물 이력 기록이 달라요. 업체에 확인해 보세요." : "명세서에서 확인할 점이 있어요. 업체에 확인해 보세요.")
    : prettyDates(steps.length ? steps[steps.length - 1].replace(/^결론: [^—]+— /, "").replace(/^결론: /, "") : r.reason || "");
  const qs = (res.questions || []).filter((q) => q.startsWith(l.name));
  const facts = [];
  if (r.vs_last) facts.push(["같은 업체 지난번", `${fmtDate(r.vs_last.date)} ${won(r.vs_last.unit_price)}원 → 이번 ${arrow(r.vs_last.change_pct)}`]);
  if (r.cheaper_elsewhere) { const c = r.cheaper_elsewhere; facts.push(["더 싼 곳", `${fmtDate(c.date)} ${esc(c.supplier || "")} ${won(c.unit_price)}원`]); }
  if (r.long_term && r.long_term.headline) facts.push(["장기 흐름", esc(r.long_term.headline.replace(/^\S+ /, ""))]);
  if (r.method === "내 구매 이력" && r.history && r.history.length) facts.push(["구매 이력", r.history.slice(-3).map((h) => `${fmtDate(h.date)} ${won(h.unit_price)}원`).join(" → ")]);
  if (r.confidence) facts.push(["판정 신뢰도", esc(r.confidence)]);
  page.innerHTML = `<div class="view">
    <a class="back" href="#/r/${id}">명세서 전체</a>
    <p class="summary" style="margin-top:4px">${esc(res.summary.supplier || "")} · ${fmtDate(res.summary.date)} · ${esc([l.spec, `${l.qty}${l.unit || ""}`].filter(Boolean).join(" × "))}</p>
    <div class="verdict ${tone}">
      <span class="badge">${esc(lab(v))}</span>
      <h1 class="verdict__title">${title}</h1>
      <p class="verdict__sub">${esc(subText)}</p>
    </div>
    ${(r.warnings || []).length ? `<div class="warns">${r.warnings.map((w) => `<p>${esc(prettyDates(w))}</p>`).join("")}</div>` : ""}
    ${r.my_price != null && r.fair_upper ? `<dl class="cmp ${tone}">
      <div class="cmp__row cmp__row--mine"><dt>받은 값</dt><dd><b>${unit}당 ${won(r.my_price)}원</b><small>${won(l.unit_price)}원 × ${l.qty}${esc(l.unit || "")}${r.unit_estimated ? " · 개수→무게 환산 추정" : ""}</small></dd></div>
      <div class="cmp__row"><dt>적정한 값</dt><dd><b>${unit}당 ${won(r.fair_upper)}원까지</b><small>${esc(r.fair_basis || "")}</small></dd></div>
    </dl>${rangebar(r)}` : ""}

    ${steps.length > 1 ? `<section class="block"><h2 class="block__title">이렇게 따졌어요</h2>
      <ol class="why-steps">${steps.slice(0, -1).map((x) => `<li>${esc(prettyDates(x))}</li>`).join("")}</ol></section>` : ""}

    ${facts.length ? `<section class="block"><h2 class="block__title">함께 보면 좋은 것</h2><dl class="facts2">${facts.map(([k, x]) => `<div><dt>${k}</dt><dd>${x}</dd></div>`).join("")}</dl></section>` : ""}

    ${qs.length ? `<section class="todo ${tone}"><h2 class="todo__title">업체에 이렇게 물어보세요</h2>
      <div class="asks"><ul class="asks__list">${qs.map((q) => `<li>${esc(prettyDates(q).replace(new RegExp("^" + l.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ":?\\s*"), ""))}</li>`).join("")}</ul></div>
      <button type="button" class="link-btn" id="copy-q">복사하기</button></section>` : ""}

    <section class="more-list">
      <h2 class="more-list__title">더 알아보기</h2>
      ${r.item_key ? moreItem(`#/item/${encodeURIComponent(r.item_key)}`, "chart", `${esc(r.item_key)} 시세는 어떻게 흘러왔나요?`, "최근 4주 · 3년 흐름") : ""}
      ${moreItem(`#/r/${id}`, "receipt", "명세서 전체 보기", `${res.summary.lines}줄 판정 결과`)}
    </section>
    ${sources(r) ? `<details class="table-view"><summary>자료 출처</summary><p class="note">${sources(r)}</p></details>` : ""}
  </div>`;
  const cq = $("#copy-q"); if (cq) cq.addEventListener("click", () => navigator.clipboard.writeText(qs.join("\n")).then(() => (cq.textContent = "복사했어요")));
}

async function viewAsks(id) {
  const res = await getResult(id);
  page.innerHTML = `<div class="view">
    <a class="back" href="#/r/${id}">명세서 전체</a>
    <h1 class="detail-title">업체에 이렇게 물어보세요</h1>
    <p class="block__lead">공공 시세·이력 기록 같은 근거를 붙였어요. 그대로 복사해서 문자로 보내도 돼요.</p>
    <div class="say">${(res.questions || []).map((q) => `<p>· ${esc(prettyDates(q))}</p>`).join("")}</div>
    <button type="button" class="link-btn" id="copy-q">전부 복사하기</button>
  </div>`;
  $("#copy-q").addEventListener("click", (e) => navigator.clipboard.writeText(res.questions.map((q) => "· " + q).join("\n")).then(() => (e.target.textContent = "복사했어요")));
}

async function viewOrigin(id) {
  const res = await getResult(id);
  page.innerHTML = `<div class="view"><a class="back" href="#/r/${id}">명세서 전체</a>${originBoard(res.origin_board)}
    <div class="actions no-print"><button type="button" class="btn btn--primary" onclick="print()">인쇄하기</button></div></div>`;
}


function sources(r) {
  const s = [], refs = r.refs || {};
  const a = refs.auction, m = refs.mid, t = refs.retail;
  if (a && a.p50 != null) s.push(`경락가: ${esc(a.market)} ${fmtDate(a.date)} ${a.trades}건 ${won(a.volume_kg)}kg, 10~90% ${won(a.p10)}~${won(a.p90)}원 (중앙 ${won(a.p50)}원)`);
  else if (a) s.push(`도체 경락가(뼈 포함, 참고): ${esc(a.grade)} ${won(a.price)}원/kg · ${esc(a.period)} ${won(a.head)}두`);
  if (m) s.push(`중도매가: KAMIS ${esc(m.region)} ${fmtDate(m.date)} ${won(m.price)}원`);
  if (t) s.push(`소매가: KAMIS ${esc(t.region)} ${fmtDate(t.date)} ${t.n}곳 ${won(t.min)}~${won(t.max)}원 (중앙 ${won(t.price)}원)`);
  if (r.part_note) s.push(esc(r.part_note));
  return s.join("<br>");
}

// 구간 막대 (제값과 같은 모양): 적정 · 조금 비쌈 · 비쌈 세 칸, 칸 안에 이름, 받은 값 위치에 검은 표시
function rangebar(r) {
  const me = r.my_price, fair = r.fair_upper;
  if (me == null || !fair) return "";
  const meat = (r.method || "").startsWith("이력번호");
  const ceil = r.ceiling || null;
  let badFrom = meat ? (ceil ? ceil * 1.05 : fair * 1.17) : (ceil || fair * 1.15);
  if (badFrom <= fair * 1.03) badFrom = fair * 1.12; // 소매가가 상한보다 낮을 때도 '조금 비쌈' 칸이 보이게
  const lo = Math.min(me, fair * 0.55) * 0.95, hi = Math.max(me * 1.08, badFrom + (badFrom - fair) * 0.9);
  const X = (v) => Math.max(1.5, Math.min(98.5, ((v - lo) / (hi - lo)) * 100));
  const a = X(fair), b = X(badFrom);
  const edge = X(me) > 85 ? "right" : X(me) < 15 ? "left" : "";
  return `<figure class="scale" aria-label="받은 값 ${won(me)}원, 적정 ${won(fair)}원까지">
    <div class="scale__track">
      <span class="scale__zone scale__zone--ok" style="width:${a}%">적정</span>
      <span class="scale__zone scale__zone--warn" style="left:${a}%;width:${b - a}%">${b - a > 13 ? "조금 비쌈" : ""}</span>
      <span class="scale__zone scale__zone--bad" style="left:${b}%;width:${100 - b}%">${100 - b > 9 ? "비쌈" : ""}</span>
      <span class="scale__offer" style="left:${X(me)}%" ${edge ? `data-edge="${edge}"` : ""}><span class="scale__offer-label">받은 값 ${won(me)}원</span></span>
    </div>
    <div class="scale__ticks"><span style="left:${a}%">${won(fair)}</span><span style="left:${b}%">${won(badFrom)}</span></div>
  </figure>`;
}


function originBoard(ob) {
  if (!ob || !ob.rows || !ob.rows.length) return "";
  const seen = new Map();
  ob.rows.forEach((r) => { const k = r.item; const v = seen.get(k) || []; if (!v.includes(r.origin)) v.push(r.origin); seen.set(k, v); });
  return `<section class="section"><div class="section__head"><h2 class="h2">원산지 표시판 초안</h2><button type="button" class="link-btn no-print" id="print-board">인쇄하기</button></div>
    <p class="lead">명세서와 이력번호로 만든 초안이에요. 메뉴에 실제로 쓰는 재료에 맞춰 확인한 뒤 걸어 두세요.</p>
    <div class="board"><h3>원산지 표시</h3><dl>${[...seen].map(([k, v]) => `<dt>${esc(k)}</dt><dd class="${v.includes("확인 필요") ? "miss" : ""}">${esc(v.join(", "))}</dd>`).join("")}</dl></div>
    ${ob.missing.length ? `<p class="note">'확인 필요': ${esc(ob.missing.join(", "))} — 명세서나 포장지에서 원산지를 확인하세요.</p>` : ""}</section>`;
}

const ICONS = {
  bars: '<path d="M5 19V11M12 19V5M19 19v-6"/>', calendar: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
  bowl: '<path d="M4 11h16a8 8 0 0 1-16 0zM9 7c0-1.5 1-2 1-3.5M14 7c0-1.5 1-2 1-3.5"/>', chart: '<path d="M4 19h16M6 15l4-4 3 3 5-6"/>',
  receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
  chat: '<path d="M5 5h14v10H10l-4 4v-4H5z"/>', board: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h8M8 17h5"/>', key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8-8M16 7l2 2"/>',
};
const moreItem = (href, icon, title, desc) => `<a class="more-item" href="${href}"><span class="more-item__icon"><svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[icon]}</svg></span>
  <span class="more-item__title">${esc(title)}</span><span class="more-item__desc">${desc}</span></a>`;

// ---------- 시세 ----------
async function viewMarket() {
  const [brief, items] = await Promise.all([cached("brief", () => api("/api/brief").catch(() => null)), cached("items", () => api("/api/items"))]);
  const groups = Object.entries(items);
  page.innerHTML = `<div class="view">
    <h1 class="h1">시세</h1>
    <p class="lead">품목을 고르면 최근 4주 경락가·중도매가·소매가와 3년 흐름을 보여 드려요.</p>
    <div class="search"><input id="q" type="search" placeholder="품목 찾기 (예: 대파, 양파, 고등어)" aria-label="품목 찾기"></div>
    <div id="pills">${groups.filter(([g]) => g !== "축산").map(([g, list]) => `<div class="grp"><p class="group-label">${esc(g)}</p><div class="choices">${list.map((n) => `<a class="item-card" href="#/item/${encodeURIComponent(n)}" data-n="${esc(n)}">${itemIcon(n)}<b>${esc(n)}</b></a>`).join("")}</div></div>`).join("")}</div>
    ${brief ? briefSection(brief) : ""}
  </div>`;
  $("#q").addEventListener("input", (e) => {
    const q = e.target.value.trim();
    $$("#pills a").forEach((a) => (a.hidden = q && !a.dataset.n.includes(q)));
    $$("#pills .grp").forEach((g) => (g.hidden = !$$("a", g).some((a) => !a.hidden)));
  });
}

async function viewItem(name) {
  const [p, tr, lt] = await Promise.all([api(`/api/prices/${encodeURIComponent(name)}`), api(`/api/trends/${encodeURIComponent(name)}?days=28`), api(`/api/trends/${encodeURIComponent(name)}/long`).catch(() => null)]);
  const unit = p.base_unit;
  const main = p.mid || p.retail || (p.auction && { price: p.auction.p50, date: p.auction.date, source: "경락가" });
  const ch = tr.change_pct.mid ?? tr.change_pct.retail ?? tr.change_pct.auction;
  let cmp = null;
  if (state.store) cmp = await api(`/api/stores/${state.store}/compare?item=${encodeURIComponent(name)}`).catch(() => null);
  page.innerHTML = `<div class="view">
    <a class="back" href="#/market">시세</a>
    <div class="quote-head"><span class="quote-head__icon">${itemIcon(p.item_key)}</span><h1 class="h1">${esc(p.item_key)}</h1></div>
    <div class="quote"><span class="meta">${p.mid ? "중도매가" : p.retail ? "소매가" : "경락가"} · ${fmtDate(main && main.date)} · 서울</span>
      <span class="quote__price">${won(main && main.price)}<small>원 / ${unit}</small></span>
      <span class="quote__change">4주 전보다 ${ch == null ? "-" : Math.abs(ch) < 0.5 ? "변동 없음" : arrow(ch)}</span></div>
    <div class="vlines">
      <div class="vline"><span class="vline__label">경락가 (바닥)</span><span class="vline__value">${p.auction ? won(p.auction.p50) : "-"}<small>원</small></span><span class="vline__hint">${p.auction ? `가락시장 ${p.auction.trades}건` : "자료 없음"}</span></div>
      <div class="vline"><span class="vline__label">중도매가</span><span class="vline__value">${p.mid ? won(p.mid.price) : "-"}<small>원</small></span><span class="vline__hint">식당 구매가에 가장 가까움</span></div>
      <div class="vline"><span class="vline__label">소매가 (천장)</span><span class="vline__value">${p.retail ? won(p.retail.price) : "-"}<small>원</small></span><span class="vline__hint">${p.retail ? `${p.retail.n}곳 중앙값` : "자료 없음"}</span></div>
    </div>
    <section class="section"><h2 class="h2">최근 4주</h2>
      <div id="c1"></div></section>
    ${lt && lt.available ? `<section class="section"><h2 class="h2">3년 흐름</h2>
      ${lt.headline ? `<p class="insight">${esc(lt.headline).replace(/([+-]\d+%)/g, "<b>$1</b>")}</p>` : ""}
      <div id="c2"></div><p class="note">${esc(lt.basis)}</p></section>` : ""}
    ${cmp && cmp.by_supplier.length ? `<section class="section"><h2 class="h2">내가 산 값 (업체별 최근)</h2><ul class="rows">${cmp.by_supplier.map((x, i) => `<li class="row"><span class="row__icon">${i + 1}</span>
      <span class="row__main"><b>${esc(x.supplier || "업체명 없음")}</b><small>${fmtDate(x.date)} · ${esc(x.name)} ${esc(x.spec)}</small></span>
      <span class="row__value"><b>${won(x.unit_price)}원</b>${i === 0 && cmp.by_supplier.length > 1 ? `<small>${chip("적정", "")}</small>` : ""}</span></li>`).join("")}</ul></section>` : ""}
  </div>`;
  lineChart($("#c1"), tr.dates, ["auction", "mid", "retail"].filter((k) => tr.series[k].some((v) => v)).map((k) => ({ ...SERIES[k], values: tr.series[k] })), unit);
  if (lt && lt.available) lineChart($("#c2"), lt.series.map((s) => s.month), [{ name: "중도매가(월)", color: "#257de0", values: lt.series.map((s) => s.price) }], unit, true);
}

// 선 차트: 축 하나, 가는 선, 끝에 직접 이름표, 마우스를 올리면 세로선 + 값 상자, 표로 보기
function lineChart(el, labels, series, unit, monthly = false) {
  if (!el || !labels.length) { if (el) el.innerHTML = `<p class="empty">자료가 없어요</p>`; return; }
  const W = 720, H = 260, L = 52, R = 70, T = 16, B = 30;
  const vals = series.flatMap((s) => s.values.filter((v) => v != null));
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.12 || hi * 0.1; lo = Math.max(0, lo - pad); hi += pad;
  const step = niceStep((hi - lo) / 4); lo = Math.floor(lo / step) * step; hi = Math.ceil(hi / step) * step;
  const x = (i) => L + (labels.length === 1 ? 0 : (i / (labels.length - 1)) * (W - L - R));
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const grid = []; for (let v = lo; v <= hi + 1e-9; v += step) grid.push(v);
  // 주말·공휴일처럼 조사가 없는 날은 건너뛰고 앞뒤 값을 이어서 그린다
  const path = (vs) => { let d = ""; vs.forEach((v, i) => { if (v == null) return; d += `${d ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; }); return d; };
  const every = Math.ceil(labels.length / 6);
  const xt = labels.map((l, i) => [l, i]).filter((_, i, a) => i === 0 || i === a.length - 1 || (i % every === 0 && a.length - 1 - i >= every * 0.6));
  const fl = (l) => monthly ? l.replace(/^(\d{4})-(\d{2})$/, (_, y2, m) => `${y2.slice(2)}.${+m}`) : fmtDate(l).replace("월 ", "/").replace("일", "");
  // 끝 이름표: 겹치지 않게 아래로 민다
  const ends = series.map((s) => { let i = s.values.length - 1; while (i >= 0 && s.values[i] == null) i--; return i >= 0 ? { s, i, yy: y(s.values[i]) } : null; }).filter(Boolean).sort((a, b) => a.yy - b.yy);
  for (let k = 1; k < ends.length; k++) if (ends[k].yy - ends[k - 1].yy < 16) ends[k].yy = ends[k - 1].yy + 16;
  el.innerHTML = `${series.length > 1 ? `<ul class="legend">${series.map((s) => `<li><i style="border-color:${s.color}"></i>${esc(s.name)}</li>`).join("")}</ul>` : ""}
    <div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(series.map((s) => s.name).join(", "))} 추이">
      <g class="grid">${grid.map((v) => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}"/>`).join("")}</g>
      <g class="axis">${grid.map((v) => `<text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${man(v)}</text>`).join("")}
        ${xt.map(([l, i]) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${fl(l)}</text>`).join("")}</g>
      ${series.map((s) => `<path class="ln" d="${path(s.values)}" stroke="${s.color}"/>`).join("")}
      ${ends.map((e) => `<circle cx="${x(e.i)}" cy="${y(e.s.values[e.i])}" r="4" fill="${e.s.color}" stroke="#fff" stroke-width="2"/><text class="lbl" x="${x(e.i) + 8}" y="${e.yy + 4}" fill="${e.s.color}">${won(e.s.values[e.i])}</text>`).join("")}
      <g class="hover" visibility="hidden"><line y1="${T}" y2="${H - B}"/>${series.map((s) => `<circle r="5" fill="${s.color}" stroke="#fff" stroke-width="2"/>`).join("")}</g>
      <rect class="hit" x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}"/>
    </svg><div class="tooltip" hidden></div></div>
    <p class="note" style="margin-top:4px">주말·공휴일은 조사하지 않아 앞뒤 값을 이어서 그렸어요.</p>
    <details class="table-view"><summary>표로 보기</summary><table><thead><tr><th>날짜</th>${series.map((s) => `<th>${esc(s.name)}</th>`).join("")}</tr></thead>
      <tbody>${labels.map((l, i) => `<tr><td>${esc(l)}</td>${series.map((s) => `<td>${won(s.values[i])}</td>`).join("")}</tr>`).join("")}</tbody></table></details>`;
  const svg = $("svg", el), hov = $(".hover", el), tip = $(".tooltip", el);
  const move = (ev) => {
    const r = svg.getBoundingClientRect(), px = ((ev.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(labels.length - 1, Math.round(((px - L) / (W - L - R)) * (labels.length - 1))));
    hov.setAttribute("visibility", "visible");
    $("line", hov).setAttribute("x1", x(i)); $("line", hov).setAttribute("x2", x(i));
    $$("circle", hov).forEach((c, k) => { const v = series[k].values[i]; c.setAttribute("visibility", v == null ? "hidden" : "visible"); if (v != null) { c.setAttribute("cx", x(i)); c.setAttribute("cy", y(v)); } });
    tip.hidden = false; tip.style.left = `${(x(i) / W) * 100}%`;
    tip.innerHTML = `<b>${esc(monthly ? labels[i] : fmtDate(labels[i]))}</b>${series.map((s) => `<div><span><i style="background:${s.color}"></i>${esc(s.name)}</span><span>${won(s.values[i])}원</span></div>`).join("")}`;
  };
  const rect = $(".hit", el);
  rect.addEventListener("mousemove", move); rect.addEventListener("touchstart", (e) => move(e.touches[0]), { passive: true });
  rect.addEventListener("mouseleave", () => { hov.setAttribute("visibility", "hidden"); tip.hidden = true; });
}
function niceStep(raw) { const p = Math.pow(10, Math.floor(Math.log10(raw || 1))); const n = raw / p; return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p; }

// ---------- 내 가게 ----------
function noStore() {
  page.innerHTML = `<div class="view"><h1 class="h1">내 가게</h1>
    <p class="lead">명세서를 한 번 판정하면 가게가 만들어지고, 구매 단가·업체 성적표·월간 리포트가 쌓여요.</p>
    <div style="display:grid;gap:8px;margin-top:24px"><a class="btn btn--primary btn--block" href="#/check">첫 명세서 확인하기</a>
    <button type="button" class="btn btn--secondary btn--block" id="demo2">예시 가게 둘러보기</button></div></div>`;
  $("#demo2").addEventListener("click", (e) => startDemo(e.currentTarget));
}

async function viewStore() {
  if (!state.store) return noStore();
  let info; try { info = await api(`/api/stores/${state.store}`); } catch (e) { if (e.status === 404) { localStorage.removeItem("gj.store"); state.store = ""; return noStore(); } throw e; }
  const list = (await api(`/api/stores/${state.store}/results?limit=50`)).results;
  const months = [...new Set(list.map((r) => (r.date || "").slice(0, 7)).filter(Boolean))].sort().reverse();
  const month = sessionStorage.getItem("gj.month") && months.includes(sessionStorage.getItem("gj.month")) ? sessionStorage.getItem("gj.month") : months[0];
  const rep = month ? await api(`/api/stores/${state.store}/report?month=${month}`) : null;
  const menus = await api(`/api/stores/${state.store}/menus`).catch(() => ({ menus: [] }));
  const cats = rep ? Object.entries(rep.spend_by_category) : [];
  const maxCat = Math.max(1, ...cats.map(([, v]) => v));
  page.innerHTML = `<div class="view">
    <div class="store-head"><h1 class="h1">${esc(info.name)}</h1>
      ${months.length > 1 ? `<select id="month" aria-label="달 고르기" style="height:44px;border-radius:10px;border:1.5px solid var(--line-strong);padding:0 10px">${months.map((m) => `<option ${m === month ? "selected" : ""} value="${m}">${m.replace("-", "년 ")}월</option>`).join("")}</select>` : ""}</div>
    ${!rep ? `<p class="empty" style="margin-top:24px">아직 판정한 명세서가 없어요. <a href="#/check">첫 명세서 확인하기</a></p>` : `
    <p class="lead">${month.replace("-", "년 ")}월 · 명세서 ${rep.statements}장</p>
    <div class="stats">
      <div class="stat"><span>식자재 지출</span><b>${won(rep.total)}<small>원</small></b></div>
      <div class="stat stat--bad"><span>더 낸 돈 (추정)</span><b>${won(rep.overpay_estimate)}<small>원</small></b></div>
      <div class="stat"><span>지출 대비</span><b>${rep.overpay_rate_pct}<small>%</small></b></div>
    </div>
    ${rep.top_overpaid.length ? `<section class="section"><h2 class="h2">많이 더 낸 줄</h2><ul class="rows">${rep.top_overpaid.slice(0, 5).map((t) => `<li><a class="row row--link" href="#/r/${t.result_id}">
      <span class="row__main"><b>${esc(t.item)}</b><small>${fmtDate(t.date)} · ${esc(t.supplier || "")}</small></span>
      <span class="row__value"><b>+${won(t.overpay)}원</b><small>${chip(t.verdict)}</small></span></a></li>`).join("")}</ul></section>` : ""}
    ${rep.warnings.length ? `<section class="section"><h2 class="h2">고기 확인할 것</h2><div class="warns">${rep.warnings.map((w) => `<p>${esc(w.item)} · ${esc(w.warning)}</p>`).join("")}</div></section>` : ""}
    <section class="section"><div class="section__head"><h2 class="h2">업체 성적표</h2><a class="more" href="#/suppliers">자세히</a></div>
      <ul class="rows">${rep.suppliers.map(supplierRow).join("")}</ul></section>
    <section class="section"><h2 class="h2">어디에 썼나요</h2>${cats.map(([k, v]) => `<div class="hbar"><span>${esc(k)}</span><span class="hbar__track"><i style="width:${(v / maxCat) * 100}%"></i></span><b>${man(v)}원</b></div>`).join("")}</section>`}
    <section class="section"><div class="section__head"><h2 class="h2">판정한 명세서</h2></div><ul class="rows">${list.slice(0, 10).map(resultRow).join("") || `<p class="empty">없어요</p>`}</ul></section>
    <section class="section"><h2 class="h2">더 알아보기</h2>
      ${moreItem("#/menus", "bowl", "메뉴 원가율", menus.menus.length ? `메뉴 ${menus.menus.length}개 · 가장 높은 <b>${esc(menus.menus[0].name)} ${menus.menus[0].cost_ratio_pct ?? "-"}%</b>` : "메뉴를 넣으면 받은 단가로 원가율을 계산해요")}
      ${moreItem("#/suppliers", "bars", "업체 성적표", "업체마다 더 낸 돈 비율·비싼 줄 비율·인상 횟수")}
      ${moreItem("#/check", "receipt", "명세서 확인하기", "새로 받은 명세서를 판정해요")}
    </section>
    <details class="table-view" style="margin-top:32px"><summary>가게 키 (다른 기기에서 이어 쓰기)</summary>
      <p class="note">이 키가 있으면 이 가게의 판정 기록을 볼 수 있어요. 비밀번호처럼 보관하세요.</p><div class="key-box">${esc(state.store)}</div>
      <p style="margin-top:10px;display:flex;gap:16px;flex-wrap:wrap"><button type="button" class="link-btn" id="use-key">다른 가게 키 넣기</button><button type="button" class="link-btn" id="rename">가게 이름 바꾸기</button><button type="button" class="link-btn" id="reset">새 가게로 시작</button></p></details>
  </div>`;
  const sel = $("#month"); if (sel) sel.addEventListener("change", () => { sessionStorage.setItem("gj.month", sel.value); viewStore(); });
  $("#use-key").addEventListener("click", async () => { const k = prompt("가게 키를 붙여 넣어 주세요"); if (!k) return; try { const s = await api(`/api/stores/${k.trim()}`); setStore(s); viewStore(); } catch { toast("등록되지 않은 가게 키예요"); } });
  $("#rename").addEventListener("click", () => toast("가게 이름 바꾸기는 다음 버전에서 열려요"));
  $("#reset").addEventListener("click", () => { if (confirm("이 기기에서 지금 가게 연결을 끊고 새로 시작할까요? (가게 키를 적어 두면 다시 이어 쓸 수 있어요)")) { localStorage.removeItem("gj.store"); state.store = ""; viewStore(); } });
}

function supplierRow(s) {
  return `<li class="row"><span class="grade g-${s.grade}" aria-label="${s.grade}등급">${s.grade}</span>
    <span class="row__main"><b>${esc(s.supplier)}</b><small>명세서 ${s.statements}장 · 비싼 줄 ${s.bad_line_pct}% · 인상 ${s.rises}건${s.check_lines ? ` · 확인 ${s.check_lines}` : ""}</small></span>
    <span class="row__value"><b>${s.overpay > 0 ? `+${won(s.overpay)}원` : "0원"}</b><small class="muted">지출의 ${s.overpay_rate_pct}%</small></span></li>`;
}

async function viewSuppliers() {
  if (!state.store) return noStore();
  const r = await api(`/api/stores/${state.store}/suppliers`);
  page.innerHTML = `<div class="view"><a class="back" href="#/store">내 가게</a>
    <h1 class="h1" style="margin-top:8px">업체 성적표</h1>
    <p class="lead">판정한 명세서를 업체별로 모았어요. 더 낸 돈 비율과 비싼 줄 비율로 등급을 매겨요.</p>
    ${r.suppliers.length ? r.suppliers.map((s) => `<section class="block">
      <div style="display:flex;gap:14px;align-items:center"><span class="grade g-${s.grade}">${s.grade}</span><div><p class="h2">${esc(s.supplier)}</p><p class="meta">명세서 ${s.statements}장 · 합계 ${won(s.total)}원</p></div></div>
      <div class="stats"><div class="stat stat--bad"><span>더 낸 돈</span><b>${won(s.overpay)}<small>원</small></b><small>지출의 ${s.overpay_rate_pct}%</small></div>
        <div class="stat"><span>비싼 줄</span><b>${s.bad_line_pct}<small>%</small></b></div><div class="stat"><span>지난번보다 오른 줄</span><b>${s.rises}<small>건</small></b></div></div>
      ${s.top_items.length ? `<p class="meta" style="margin-top:16px">많이 더 낸 품목</p><ul class="rows">${s.top_items.map((t) => `<li class="row"><span class="row__main"><b>${esc(t.item)}</b></span><span class="row__value"><b>+${won(t.overpay)}원</b></span></li>`).join("")}</ul>` : ""}
    </section>`).join("") : `<p class="empty" style="margin-top:24px">판정한 명세서가 없어요</p>`}
    <p class="note">${esc(r.grade_rule)}</p></div>`;
}

// ---------- 메뉴 원가 ----------
async function viewMenus() {
  if (!state.store) return noStore();
  const r = await api(`/api/stores/${state.store}/menus`);
  const st = { "양호": "t-ok", "주의": "t-warn", "높음": "t-bad" };
  page.innerHTML = `<div class="view"><a class="back" href="#/store">내 가게</a>
    <h1 class="h1" style="margin-top:8px">메뉴 원가율</h1>
    <p class="lead">1인분 재료 사용량을 넣으면, 명세서로 받은 최근 단가(없으면 공공 시세)로 원가율을 계산해요. 30% 이하 양호 · 35% 이하 주의.</p>
    <ul class="rows" style="margin-top:16px">${r.menus.map((m, i) => `<li><button type="button" class="row row--link" data-i="${i}" style="display:flex">
      <span class="row__main"><b>${esc(m.name)}</b><small>판매가 ${won(m.price)}원 · 원가 ${won(m.cost)}원${Math.abs(m.cost_change_pct || 0) >= 0.5 ? ` · 원가 ${arrow(m.cost_change_pct)}` : ""}${m.missing.length ? ` · 단가 모름 ${m.missing.length}` : ""}</small>
        <span class="ratio ${st[m.status] || "t-none"}"><i style="width:${Math.min(100, (m.cost_ratio_pct || 0) / 50 * 100)}%"></i><u style="left:60%" title="30%"></u><u style="left:70%" title="35%"></u></span></span>
      <span class="row__value"><b>${m.cost_ratio_pct ?? "-"}%</b><small>${m.status ? `<span class="chip ${st[m.status]}">${m.status}</span>` : ""}</small></span></button></li>`).join("") || `<p class="empty">아직 메뉴가 없어요</p>`}</ul>
    <div id="detail"></div>
    <button type="button" class="add-btn" id="new-menu" style="margin-top:20px">메뉴 추가</button>
    <div id="form"></div></div>`;
  $$("[data-i]").forEach((b) => b.addEventListener("click", () => {
    const m = r.menus[+b.dataset.i];
    $("#detail").innerHTML = `<section class="block"><p class="h2">${esc(m.name)}</p><dl class="facts">${m.ingredients.map((g) => `<div><dt>${esc(g.name)} ${g.qty}${esc(g.unit)}</dt><dd>${g.cost == null ? `<span class="muted">${esc(g.error || "단가 모름")}</span>` : `<b>${won(g.cost)}원</b> <span class="muted">· ${esc(g.source)}${g.prev_cost != null ? ` · 직전 ${won(g.prev_cost)}원` : ""}</span>`}</dd></div>`).join("")}</dl>
      <p style="margin-top:8px"><button type="button" class="link-btn" id="edit-m">고치기</button> · <button type="button" class="link-btn" id="del-m">지우기</button></p></section>`;
    $("#edit-m").addEventListener("click", () => menuForm(m));
    $("#del-m").addEventListener("click", async () => { if (confirm(`${m.name}을(를) 지울까요?`)) { await api(`/api/stores/${state.store}/menus/${encodeURIComponent(m.name)}`, { method: "DELETE" }); viewMenus(); } });
    $("#detail").scrollIntoView({ behavior: "smooth", block: "nearest" });
  }));
  $("#new-menu").addEventListener("click", () => menuForm({ name: "", price: "", ingredients: [{ name: "", qty: "", unit: "g" }, { name: "", qty: "", unit: "g" }] }));
}
function menuForm(m) {
  const row = (g) => `<tr><td><input name="n" value="${esc(g.name)}" placeholder="재료 (예: 대파)"></td><td><input name="q" class="n" inputmode="decimal" value="${esc(g.qty)}" placeholder="30"></td>
    <td><select name="u" style="height:42px;border-radius:9px;border:0;background:#fff;padding:0 6px">${["g", "kg", "ml", "L", "개"].map((u) => `<option ${u === g.unit ? "selected" : ""}>${u}</option>`).join("")}</select></td><td><button type="button" class="del" aria-label="지우기">×</button></td></tr>`;
  $("#form").innerHTML = `<div class="menu-form"><div class="fields" style="margin-top:0"><div class="field"><label for="m-n">메뉴 이름</label><input id="m-n" value="${esc(m.name)}"></div>
    <div class="field"><label for="m-p">판매가(원)</label><input id="m-p" inputmode="numeric" value="${esc(m.price)}"></div></div>
    <table class="edit"><thead><tr><th>재료</th><th style="width:22%">1인분 양</th><th style="width:18%">단위</th><th></th></tr></thead><tbody id="ings">${m.ingredients.map(row).join("")}</tbody></table>
    <button type="button" class="add-btn" id="add-ing">재료 추가</button>
    <p class="note">재료 이름을 명세서 품목명과 같게 쓰면 내가 산 단가로 계산해요.</p>
    <button type="button" class="btn btn--primary btn--block" id="save-m" style="margin-top:12px">저장하고 계산하기</button></div>`;
  $("#add-ing").addEventListener("click", () => $("#ings").insertAdjacentHTML("beforeend", row({ name: "", qty: "", unit: "g" })));
  $("#ings").addEventListener("click", (e) => { if (e.target.closest(".del")) e.target.closest("tr").remove(); });
  $("#save-m").addEventListener("click", async () => {
    const name = $("#m-n").value.trim(), price = parseFloat($("#m-p").value.replace(/[^\d.]/g, ""));
    const ingredients = $$("#ings tr").map((tr) => ({ name: $("[name=n]", tr).value.trim(), qty: parseFloat($("[name=q]", tr).value), unit: $("[name=u]", tr).value })).filter((g) => g.name && g.qty > 0);
    if (!name || !(price > 0) || !ingredients.length) return toast("메뉴 이름, 판매가, 재료를 하나 이상 넣어 주세요");
    try { await api(`/api/stores/${state.store}/menus/${encodeURIComponent(name)}`, { method: "PUT", body: { price, ingredients } }); viewMenus(); }
    catch (e) { toast(e.message); }
  });
  $("#form").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---------- 물어보기 ----------
const SUGGEST = ["요즘 많이 오른 채소 뭐야?", "대파 지금 얼마야? 작년이랑 비교해 줘", "이번 달 어느 업체가 제일 비쌌어?", "식용유 업체별로 얼마에 샀어?", "메뉴 원가율 괜찮아?", "이력번호 002197002894 조회해 줘"];
function loadChat() { try { return JSON.parse(sessionStorage.getItem("gj.chat") || "[]"); } catch { return []; } }
function saveChat(m) { sessionStorage.setItem("gj.chat", JSON.stringify(m.slice(-20))); }
const fmtReply = (t) => esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\n/g, "<br>");

function viewAsk() {
  if (!state.ai) { location.hash = "#/"; return; }
  const msgs = loadChat();
  page.innerHTML = `<div class="view ask">
    <h1 class="h1">물어보기</h1>
    <p class="lead">시세·업체·메뉴 원가를 말로 물어보세요. 값지기 에이전트가 공공 자료를 찾아보고, 우리 가게 기록과 함께 답해요.</p>
    <div class="chat" id="chat">
      <div class="msg-row msg-row--bot"><span class="avatar" aria-hidden="true">값</span><div class="msg msg--bot">안녕하세요, 값지기예요. 예를 들어 "요즘 많이 오른 채소 뭐야?", "A식자재 어때?"처럼 물어보세요.${state.store ? "" : "<br><small class='muted'>가게 기록에 대한 질문은 명세서를 한 번 판정한 뒤에 답할 수 있어요.</small>"}</div></div>
      ${msgs.map(msgHtml).join("")}
    </div>
    <div class="suggest" id="suggest">${SUGGEST.map((q) => `<button type="button">${esc(q)}</button>`).join("")}</div>
    <form class="ask__form" id="ask-form"><input id="ask-in" autocomplete="off" placeholder="궁금한 것을 적어 주세요" aria-label="질문"><button type="submit" aria-label="보내기"></button></form>
    ${msgs.length ? `<p style="margin-top:8px"><button type="button" class="link-btn" id="clear">대화 지우기</button></p>` : ""}
  </div>`;
  $$("#suggest button").forEach((b) => b.addEventListener("click", () => send(b.textContent)));
  $("#ask-form").addEventListener("submit", (e) => { e.preventDefault(); const v = $("#ask-in").value.trim(); if (v) send(v); });
  const cl = $("#clear"); if (cl) cl.addEventListener("click", () => { saveChat([]); viewAsk(); });
  window.scrollTo(0, document.body.scrollHeight);
}
function msgHtml(m) {
  if (m.role === "user") return `<div class="msg-row msg-row--me"><div class="msg msg--me">${esc(m.content)}</div></div>`;
  return `<div class="msg-row msg-row--bot"><span class="avatar" aria-hidden="true">값</span><div class="msg msg--bot">${fmtReply(m.content)}
    ${m.sources && m.sources.length ? `<span class="msg__src">찾아본 자료 · ${m.sources.map(esc).join(" · ")}</span>` : ""}</div></div>`;
}
async function send(text) {
  const msgs = loadChat(); msgs.push({ role: "user", content: text }); saveChat(msgs);
  const chat = $("#chat");
  chat.insertAdjacentHTML("beforeend", msgHtml({ role: "user", content: text }) +
    `<div class="msg-row msg-row--bot" id="pending"><span class="avatar" aria-hidden="true">값</span><div class="msg msg--bot"><span class="typing"><i></i><i></i><i></i></span> 자료를 찾아보는 중이에요… <small class="muted">(시세·기록을 직접 조회해서 10~30초 걸려요)</small></div></div>`);
  $("#ask-in").value = ""; $("#ask-in").disabled = true; $("#suggest").hidden = true;
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  try {
    const r = await api("/api/chat", { method: "POST", body: { store: state.store || null, messages: msgs.map(({ role, content }) => ({ role, content })) } });
    msgs.push({ role: "assistant", content: r.reply, sources: r.sources }); saveChat(msgs);
    $("#pending").outerHTML = msgHtml(msgs[msgs.length - 1]);
  } catch (e) {
    $("#pending").outerHTML = `<div class="msg-row msg-row--bot"><span class="avatar">값</span><div class="msg msg--bot">${esc(e.message)}</div></div>`;
    msgs.pop(); saveChat(msgs);
  }
  $("#ask-in").disabled = false; $("#ask-in").focus();
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
}

// 빌더 에이전트가 연결돼 있을 때만 사진 읽기와 물어보기를 보여 준다
api("/api/health").then((h) => { state.ai = !!h.ai; }).catch(() => {}).finally(() => {
  $$('[data-nav="ask"]').forEach((a) => (a.hidden = !state.ai));
  route();
});
})();
