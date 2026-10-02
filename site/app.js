// せたがや 政務活動費まる見え — 画面の描画・グラフ・検索
// 依存ライブラリなし。データは data/index.json と data/seimu-<年度>.json（scripts/parse.py が生成）。

// ---------- 小道具 ----------
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") {
      for (const [p, val] of Object.entries(v)) p.startsWith("--") ? el.style.setProperty(p, val) : (el.style[p] = val);
    }
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v; // 固定のSVGなど、こちらで書いた文字列だけに使う
    else el.setAttribute(k, v === true ? "" : v);
  }
  add(el, kids);
  return el;
}
function add(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k == null || k === false) continue;
    el.append(k.nodeType ? k : document.createTextNode(String(k)));
  }
  return el;
}
/** 子要素を入れかえる。null や false は無視する（replaceChildren は null を「null」という文字にしてしまう） */
function fill(el, ...kids) {
  el.textContent = "";
  return add(el, kids);
}
const nf = new Intl.NumberFormat("ja-JP");
const yen = (n) => "¥" + nf.format(Math.round(n));
const pct = (v, d = 1) => (v * 100).toFixed(d) + "%";
/** 1億3,200万円 のような大づかみの表記。[数字部分, 単位] */
function bigParts(n) {
  n = Math.round(n);
  if (n >= 1e8) {
    const oku = Math.floor(n / 1e8), man = Math.round((n % 1e8) / 1e4);
    return [`${oku}億${man ? nf.format(man) : ""}`, man ? "万円" : "円"];
  }
  if (n >= 1e5) return [nf.format(Math.round(n / 1e4)), "万円"];
  return [nf.format(n), "円"];
}
const bigText = (n) => bigParts(n).join("");
const norm = (s) => (s || "").normalize("NFKC").toLowerCase().replace(/\s+/g, "")
  .replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------- 支出項目（色は項目に固定） ----------
// 並び = 全体の金額が大きい順。積み上げグラフもこの順で積む。
const ORDER = [4, 7, 8, 0, 3, 1, 2, 6, 5];
const COLOR = { 4: "var(--c1)", 7: "var(--c2)", 8: "var(--c3)", 0: "var(--c4)", 3: "var(--c5)", 1: "var(--c6)", 2: "var(--c7)", 6: "var(--c8)", 5: "var(--c-other)" };
const ICON = {
  0: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5.5 5.5"/>',
  1: '<path d="M2.5 9L12 4.5 21.5 9 12 13.5z"/><path d="M6.5 11.2V16c1.6 1.5 3.4 2.2 5.5 2.2s3.9-.7 5.5-2.2v-4.8M21.5 9v5"/>',
  2: '<path d="M7 8V3.5h10V8M7 16.5H4.5a1.5 1.5 0 0 1-1.5-1.5V9.5A1.5 1.5 0 0 1 4.5 8h15A1.5 1.5 0 0 1 21 9.500V15a1.5 1.5 0 0 1-1.5 1.500H17"/><path d="M7 13.500h10V20.500H7z"/>',
  3: '<path d="M12 6.500C10 5 7.500 4.500 4 4.500V18c3.500 0 6 .5 8 2 2-1.500 4.500-2 8-2V4.500c-3.500 0-6 .5-8 2zM12 6.500V20"/>',
  4: '<path d="M4 10v4h3l8 4.500V5.500L7 10zM7 14l1.500 5.500h2.500L9.800 15.600M18 9.500a3.500 3.500 0 0 1 0 5"/>',
  5: '<path d="M6 3.500h9l3.500 3.500V20.500H6z"/><path d="M14.500 3.500V7.500H18.500M9 12h6M9 15.500h6"/>',
  6: '<path d="M3.500 5.500h11v8H8.500l-3 2.800V13.500H3.500z"/><path d="M14.500 9.500h6v7.500h-2v2.500l-3-2.500h-4.500v-3.500"/>',
  7: '<rect x="4" y="5" width="16" height="10.500" rx="1.500"/><path d="M2 19h20M10 19l.5-3.500M14 19l-.5-3.500"/>',
  8: '<circle cx="12" cy="8" r="3.800"/><path d="M4.500 20.500c.8-4 3.700-6 7.500-6s6.700 2 7.500 6"/>',
};
const SHORT = { 0: "調査", 1: "研究研修", 2: "資料作成", 3: "資料購入", 4: "広報広聴", 5: "要請陳情", 6: "会議", 7: "事務", 8: "人件" };
const catIcon = (i) => h("span", { class: "cat-ico", "aria-hidden": "true",
  html: `<svg viewBox="0 0 24 24" width="22" height="22" class="stroke-ink" style="stroke-width:1.700">${ICON[i]}</svg>` });
const dot = (i) => h("i", { class: "dot", style: { background: i == null ? "var(--c-rest)" : COLOR[i] } });

// ---------- 吹き出し（ツールチップ） ----------
const tipEl = document.getElementById("tooltip");
function tip(el, build) {
  const show = (x, y) => {
    fill(tipEl, ...[build()].flat());
    tipEl.hidden = false;
    const r = tipEl.getBoundingClientRect();
    tipEl.style.left = Math.max(8, Math.min(x + 14, innerWidth - r.width - 8)) + "px";
    tipEl.style.top = Math.max(8, y - r.height - 14 < 8 ? y + 18 : y - r.height - 14) + "px";
  };
  el.addEventListener("pointerenter", (e) => show(e.clientX, e.clientY));
  el.addEventListener("pointermove", (e) => show(e.clientX, e.clientY));
  el.addEventListener("pointerleave", () => { tipEl.hidden = true; });
  el.addEventListener("focus", () => { const r = el.getBoundingClientRect(); show(r.left + r.width / 2, r.top); });
  el.addEventListener("blur", () => { tipEl.hidden = true; });
  if (!el.hasAttribute("tabindex") && !/^(A|BUTTON)$/.test(el.tagName)) el.tabIndex = 0;
  return el;
}
const ttRow = (color, label, value) => h("div", { class: "tt-row" },
  h("span", {}, color ? h("i", { style: { background: color } }) : null, label), h("strong", {}, value));

// ---------- 説明の小窓（支出項目の決まり・按分の読み方など） ----------
const infoDlg = h("dialog", { class: "info", "aria-labelledby": "info-title" });
document.body.append(infoDlg);
infoDlg.addEventListener("click", (e) => { if (e.target === infoDlg) infoDlg.close(); });
function openInfo(title, ...body) {
  fill(infoDlg, h("h2", { id: "info-title" }, title), h("div", { class: "info-body" }, body),
    h("form", { method: "dialog", class: "row", style: { justifyContent: "flex-end" } }, h("button", { class: "btn small" }, "とじる")));
  infoDlg.showModal();
}
const ext = (href, text) => h("a", { href, target: "_blank", rel: "noopener" }, text);
function catInfo(i) {
  openInfo(`${CATS[i].name}とは`,
    h("p", {}, h("strong", {}, CATS[i].plain), "です。"),
    h("p", {}, "条例での定義：", CATS[i].desc),
    h("p", {}, "政党活動・選挙活動・後援会活動の経費や、飲食を主な目的にした会議の経費などは、どの項目にも入れられません。"),
    h("p", { class: "src" }, "出典：", ext(D.meta.ordinanceUrl, "世田谷区政務活動費の交付に関する条例 別表"), "　",
      h("a", { href: `#/${CUR}/rules`, onclick: () => infoDlg.close() }, "使えるもの・使えないものを一覧で見る")));
}
const ANBUN_RE = /按分|案分|[0-9０-９]+\s*割|[0-9０-９]+\s*[%％]|[0-9０-９]\s*分の\s*[0-9０-９]|[×xX✕]\s*0?[.．][0-9]/;
function anbunInfo() {
  openInfo("「8割計上」「按分」とは",
    h("p", {}, "携帯電話、ガソリン、事務所、インターネット回線など、政務活動とそれ以外の両方に使っているものは、", h("strong", {}, "政務活動に使った割合だけ"), "を計上する決まりです。これを按分（あんぶん）といいます。"),
    h("p", {}, "たとえば「携帯電話代 8割計上」は、請求額の8割を政務活動費として計上した、という意味です。"),
    h("p", {}, "このため、明細の金額は領収書に書かれた金額より小さくなります。割合は帳簿ごとに違い（5割・6割・8割・9割など）、このサイトでは割合が妥当かどうかの判断はしていません。"),
    h("p", { class: "src" }, "出典：", ext(D.meta.ordinanceUrl, "条例 別表の備考（ガソリン代・事務所費・通信費・人件費の按分）")));
}

// ---------- 数字のカウントアップ ----------
const io = new IntersectionObserver((ents) => {
  for (const en of ents) {
    if (!en.isIntersecting) continue;
    io.unobserve(en.target);
    const el = en.target, to = Number(el.dataset.to), fmt = el._fmt;
    if (reduceMotion) { el.textContent = fmt(to); continue; }
    const t0 = performance.now(), dur = 900;
    const step = (t) => {
      const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(to * e);
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
}, { threshold: 0.3 });
function countUp(to, fmt = (n) => nf.format(Math.round(n))) {
  const el = h("span", { "data-to": to }, fmt(to));
  el._fmt = fmt;
  queueMicrotask(() => io.observe(el));
  return el;
}

// ---------- データ（年度ごとに保持し、表示中の年度を D / M / S に入れる） ----------
let YEARS = [], Y = {}, CUR = null, ALL = [];
let D, M, CATS, S;
let ROSTER = null;
const UI = { people: { q: "", sort: "official" } }; // 画面を行き来しても保つ入力
// 明細1行の並び。RAW=補正前の読み（あれば）、RC=領収書PDFのページ [ファイル番号, 開始, 終了, 1=金額一致/0=推定]
// WAS: 欄の外の文字を除いた行の、元の読み [メモ欄, 内容欄, 領収書等No.]
const E = { DATE: 0, KIND: 1, CAT: 2, AMT: 3, TEXT: 4, THEME: 5, NO: 6, PAGE: 7, FLAGS: 8, RAW: 9, RC: 10, WAS: 11 };

function prepare(data) {
  const D = data, M = data.members, months = data.meta.months, gm = data.meta.grantMonths;
  const S = {
    income: 0, spent: 0, remainder: 0, over: 0, overCount: 0, headcount: 0,
    cat: new Array(9).fill(0), monthly: months.map(() => new Array(9).fill(0)),
    expenses: [], amounts: [], ledgerSpent: 0,
  };
  for (const m of M) {
    m.year = data.meta.year;
    S.income += m.income; S.spent += m.total; S.remainder += m.remainder; S.headcount += m.headcount;
    if (m.total > m.income) { S.over += m.total - m.income; S.overCount++; }
    m.per = m.total / m.headcount;
    m.perPM = m.per / gm; // 1人・1か月あたり（年度をまたいでくらべるときの単位）
    m.catPM = m.cats.map((c) => c.amount / m.headcount / gm);
    m.rate = m.income ? m.total / m.income : 0;
    m.topCat = ORDER.reduce((a, b) => (m.cats[b].amount > m.cats[a].amount ? b : a), ORDER[0]);
    m.cats.forEach((c, i) => { S.cat[i] += c.amount; });
    m.nExp = 0;
    m.ledgerSpent = 0;
    m.monthly = months.map(() => new Array(9).fill(0));
    m.entries.forEach((e, i) => { e.i = i; });
    for (const e of m.entries) {
      if (e[E.KIND] !== 0) continue;
      m.nExp++;
      m.ledgerSpent += e[E.AMT];
      S.ledgerSpent += e[E.AMT];
      S.expenses.push([m, e]);
      S.amounts.push(e[E.AMT]);
      const mi = e[E.DATE] ? months.indexOf(e[E.DATE].slice(0, 7)) : -1;
      if (mi >= 0 && e[E.CAT] >= 0) { m.monthly[mi][e[E.CAT]] += e[E.AMT]; S.monthly[mi][e[E.CAT]] += e[E.AMT]; }
    }
  }
  S.amounts.sort((a, b) => a - b);
  S.median = S.amounts[Math.floor(S.amounts.length / 2)];
  S.used = S.income - S.remainder; // 交付額の範囲内で使われた額
  const pm = S.headcount * gm;
  S.perPM = S.spent / pm; S.catPM = S.cat.map((v) => v / pm); S.restPM = S.remainder / pm;
  S.rate = S.income ? S.spent / S.income : 0;
  return { D, M, S, year: data.meta.year, label: data.meta.fiscalYear };
}
function setYear(y) { CUR = y; ({ D, M, S } = Y[y]); CATS = D.meta.categories; }
/** 会派別議員名簿（区議会の公式ページ）を、各報告に結びつける */
function attachRoster(roster) {
  ROSTER = roster;
  if (!roster) return;
  for (const y of YEARS) for (const m of Y[y.year].M) {
    const g = m.kind === "会派" ? roster.groups.find((x) => x.report === m.name) : roster.groups.find((x) => x.members.includes(m.name));
    if (!g) continue;
    m.group = g.name;
    if (m.kind === "会派") m.rosterMembers = g.members;
    m.search = [...m.search, norm(g.name), ...(m.kind === "会派" ? g.members.map(norm) : [])];
  }
}
const rosterNote = () => ROSTER ? `区議会の「会派別議員名簿」（${ROSTER.asOf.replace(/-/g, "/")}現在）による` : "";
const yl = (y) => Y[y].label;
const rs = (y) => y.label.replace("年度", "").replace("令和", "R"); // 「R5」のような短い表記
const byKey = (y, key) => Y[y].M.find((m) => m.key === key);
const hrefHome = (y = CUR) => `#/${y}/`;
/** その人のページ。o で明細のしぼりこみ（q, cat）や、目立たせる行（e）を引き継げる */
function hrefM(m, y = m.year, o = {}) {
  const p = new URLSearchParams();
  if (o.q) p.set("q", o.q);
  if (o.cat != null) p.set("cat", o.cat);
  if (o.e != null) p.set("e", o.e);
  const q = p.toString();
  return `#/${y}/m/${encodeURIComponent(m.key)}${q ? "?" + q : ""}`;
}
function hrefFind(o = {}, y = CUR) {
  const p = new URLSearchParams();
  if (o.q) p.set("q", o.q);
  if (o.cat != null) p.set("cat", o.cat);
  if (o.who) p.set("who", o.who);
  if (o.from) p.set("from", o.from);
  if (o.to) p.set("to", o.to);
  if (o.min) p.set("min", o.min);
  if (o.max) p.set("max", o.max);
  if (o.sort && o.sort !== "amount") p.set("sort", o.sort);
  if (o.all) p.set("all", "1");
  const q = p.toString();
  return `#/${y}/find${q ? "?" + q : ""}`;
}
/** リンク以外から画面を切りかえる（先頭から表示する） */
function go(href) { navByLink = true; location.hash = href; }
/** ページ内の目次。ヘッダーの下に追従する */
function toc(items) {
  return h("nav", { class: "toc", "aria-label": "このページの目次" }, h("div", { class: "wrap" },
    h("span", { class: "toc-label" }, "このページ"),
    items.filter(Boolean).map(([id, label]) => h("button", { type: "button", onclick: () => document.getElementById(id)?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth" }) }, label))));
}

// ---------- グラフ部品 ----------
function segBar(parts, { thin = false, animate = true } = {}) {
  const total = parts.reduce((a, p) => a + p.value, 0) || 1;
  const bar = h("div", { class: "seg-bar" + (thin ? " thin" : "") + (animate ? " grow" : ""), role: "img",
    "aria-label": parts.filter((p) => p.value > 0).map((p) => `${p.label} ${pct(p.value / total)}`).join("、") });
  for (const p of parts) {
    if (p.value <= 0) continue;
    const seg = h("div", { class: "seg", style: { flex: `${p.value} 0 0`, background: p.color } });
    if (!thin) tip(seg, () => [h("div", { class: "tt-head" }, p.label), h("b", {}, yen(p.value)), `全体の ${pct(p.value / total)}`]);
    bar.append(seg);
  }
  return bar;
}
const catParts = (amounts) => ORDER.map((i) => ({ label: CATS[i].name, value: amounts[i], color: COLOR[i] }));

function tableView(heads, rows, label = "表で見る") {
  return h("details", { class: "table-view" }, h("summary", {}, label),
    h("table", {}, h("thead", {}, h("tr", {}, heads.map((t, i) => h("th", { class: i ? "r" : "" }, t)))),
      h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c, i) => h("td", { class: i ? "r" : "" }, c)))))));
}

function niceMax(v) {
  const p = Math.pow(10, Math.floor(Math.log10(v || 1)));
  for (const k of [1, 1.5, 2, 3, 4, 5, 6, 8, 10]) if (v <= k * p) return k * p;
  return 10 * p;
}
/** 月別の積み上げ縦棒 */
function monthColumns(monthly, { active = null } = {}) {
  const months = D.meta.months;
  const sums = monthly.map((r) => ORDER.reduce((a, i) => a + ((active && !active.has(i)) ? 0 : r[i]), 0));
  const max = niceMax(Math.max(...sums, 1));
  const box = h("div", { class: "cols", role: "img", "aria-label": "月ごとの支出額の棒グラフ" });
  for (const f of [0.5, 1]) {
    const v = max * f;
    box.append(h("div", { class: "grid-line", style: { bottom: f * 100 + "%" } }, h("span", {}, v >= 1e4 ? nf.format(v / 1e4) + "万" : nf.format(v))));
  }
  box.append(h("div", { class: "base" }));
  months.forEach((ym, mi) => {
    const col = h("div", { class: "col" });
    const stack = h("div", { class: "stack rise", style: { height: (sums[mi] / max) * 100 + "%", animationDelay: mi * 35 + "ms" } });
    for (const i of ORDER) {
      const v = (active && !active.has(i)) ? 0 : monthly[mi][i];
      if (v > 0) stack.append(h("i", { style: { flex: `${v} 0 0`, background: COLOR[i] } }));
    }
    col.append(stack);
    tip(col, () => [h("div", { class: "tt-head" }, `${ym.slice(0, 4)}年${Number(ym.slice(5))}月`), h("b", {}, yen(sums[mi])),
      ...ORDER.filter((i) => monthly[mi][i] > 0 && (!active || active.has(i))).map((i) => ttRow(COLOR[i], CATS[i].name, yen(monthly[mi][i])))]);
    box.append(col);
  });
  const x = h("div", { class: "cols-x", "aria-hidden": "true" }, months.map((ym) => h("span", {}, Number(ym.slice(5)) + "月")));
  return h("div", {}, box, x);
}
const monthTable = (monthly) => tableView(["月", ...ORDER.map((i) => CATS[i].name), "合計"],
  D.meta.months.map((ym, mi) => [`${ym.slice(0, 4)}年${Number(ym.slice(5))}月`, ...ORDER.map((i) => yen(monthly[mi][i])), yen(monthly[mi].reduce((a, b) => a + b, 0))]));

function catLegend(amounts, { total } = {}) {
  const t = total ?? amounts.reduce((a, b) => a + b, 0);
  return h("div", { class: "legend" }, ORDER.filter((i) => amounts[i] > 0).map((i) =>
    h("span", { class: "item" }, dot(i), CATS[i].name, " ", h("b", {}, pct(amounts[i] / (t || 1))))));
}

// ---------- ヒーローの絵 ----------
const HERO_ART = `
<svg viewBox="0 0 440 360" role="img" aria-label="領収書を虫めがねでのぞいている絵">
  <g class="float d2"><circle cx="64" cy="62" r="20" fill="#fcfcfb" stroke="#0b0b0b" stroke-width="2.500"/><path d="M57 54l7 9 7-9M64 63v11M57 65h14M57 70h14" fill="none" stroke="#0b0b0b" stroke-width="2.500" stroke-linecap="round" stroke-linejoin="round"/></g>
  <g transform="rotate(-6 210 180)">
    <path d="M118 44h170a8 8 0 0 1 8 8v236l-14-10-14 10-14-10-14 10-14-10-14 10-14-10-14 10-14-10-14 10-14-10-14 10V52a8 8 0 0 1 8-8z" fill="#fcfcfb" stroke="#0b0b0b" stroke-width="2.500" stroke-linejoin="round"/>
    <path d="M138 78h76M138 104h118M138 126h118M138 148h96M138 170h118M138 192h70" stroke="#0b0b0b" stroke-width="2.500" stroke-linecap="round"/>
    <path d="M232 78h36" stroke="#0b0b0b" stroke-width="6" stroke-linecap="round"/>
    <path d="M138 226h130" stroke="#0b0b0b" stroke-width="2.500" stroke-dasharray="2 7" stroke-linecap="round"/>
    <path d="M138 248h44M214 248h54" stroke="#0b0b0b" stroke-width="5" stroke-linecap="round"/>
  </g>
  <g class="float">
    <circle cx="296" cy="214" r="62" fill="#fcfcfb" fill-opacity=".55" stroke="#0b0b0b" stroke-width="5"/>
    <path d="M262 196c8-16 26-24 44-20" fill="none" stroke="#0b0b0b" stroke-width="2.500" stroke-linecap="round"/>
    <path d="M342 260l44 46" stroke="#0b0b0b" stroke-width="14" stroke-linecap="round"/>
    <path d="M342 260l44 46" stroke="#ffd84a" stroke-width="6" stroke-linecap="round"/>
  </g>
  <g class="float d3">
    <ellipse cx="74" cy="304" rx="34" ry="11" fill="#fcfcfb" stroke="#0b0b0b" stroke-width="2.500"/>
    <path d="M40 292v12M108 292v12" stroke="#0b0b0b" stroke-width="2.500"/>
    <ellipse cx="74" cy="292" rx="34" ry="11" fill="#fcfcfb" stroke="#0b0b0b" stroke-width="2.500"/>
    <path d="M40 280v12M108 280v12" stroke="#0b0b0b" stroke-width="2.500"/>
    <ellipse cx="74" cy="280" rx="34" ry="11" fill="#fcfcfb" stroke="#0b0b0b" stroke-width="2.500"/>
  </g>
  <g fill="none" stroke="#0b0b0b" stroke-width="2.500" stroke-linecap="round">
    <path d="M364 60v20M354 70h20"/><path d="M396 136v12M390 142h12"/><path d="M28 186v14M21 193h14"/>
  </g>
</svg>`;

// ---------- ホーム ----------
const WORDS = ["タクシー", "駐車", "ガソリン", "新聞", "書籍", "印刷", "ポスティング", "郵送", "携帯", "事務所", "研修", "視察", "ホームページ", "茶菓"];

function memberMatches(q) {
  const k = norm(q);
  if (!k) return [];
  return M.filter((m) => norm(m.name).includes(k) || m.search.some((s) => s.includes(k)));
}

function searchBox() {
  const input = h("input", { type: "search", name: "q", autocomplete: "off", "aria-label": "議員・会派の名前、または支出の内容で検索",
    placeholder: "名前、または「タクシー」「新聞」など" });
  const box = h("div", { class: "suggest", hidden: true });
  const form = h("form", { class: "search", role: "search" }, input, h("button", { class: "btn", type: "submit" }, "さがす"), box);
  const refresh = () => {
    const q = input.value.trim();
    const hits = memberMatches(q).slice(0, 8);
    fill(box, );
    if (!q) { box.hidden = true; return; }
    for (const m of hits) {
      const via = m.rosterMembers?.find((n) => norm(n).includes(norm(q)));
      box.append(h("a", { href: hrefM(m) }, h("span", {}, m.name), h("small", {}, via ? `${via} さんが所属・会派でまとめて報告` : m.kind + "・支出 " + bigText(m.total))));
    }
    box.append(h("a", { href: hrefFind({ q }) }, h("span", {}, `「${q}」を明細からさがす`), h("small", {}, "全 " + nf.format(S.expenses.length) + " 件から")));
    box.hidden = false;
  };
  input.addEventListener("input", refresh);
  input.addEventListener("focus", refresh);
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    const hits = memberMatches(q);
    go(hits.length === 1 ? hrefM(hits[0]) : hrefFind({ q }));
  });
  document.addEventListener("click", (e) => { if (!form.contains(e.target)) box.hidden = true; });
  return form;
}

function hero() {
  const goWord = (w) => go(hrefFind({ q: w }));
  return h("section", { class: "hero" }, h("div", { class: "wrap hero-in" },
    h("div", {},
      h("span", { class: "eyebrow" }, `世田谷区議会｜${D.meta.fiscalYear}（${D.meta.period}）`),
      h("h1", {}, "区議会議員の", h("br"), h("span", { class: "mark" }, "政務活動費"), "、", h("br"), "何に使われた？"),
      h("p", { class: "lead" }, "議員1人あたり月24万円。区が公開している収支報告書と会計帳簿から、",
        h("b", {}, nf.format(S.expenses.length) + "件"), "の支出を1件ずつ見られるようにしました。"),
      searchBox(),
      h("div", { class: "hero-tags" }, "たとえば", ["タクシー", "新聞", "印刷", "携帯"].map((w) => h("button", { type: "button", onclick: () => goWord(w) }, w)))),
    h("div", { class: "hero-art" },
      h("div", { class: "bubble b1" }, "政務活動費って？", h("br"), h("span", { style: { fontWeight: 600 } }, "調査や区民への報告など、議員の活動のために区から交付されるお金。議員報酬とは別です。")),
      h("div", { html: HERO_ART }),
      h("div", { class: "bubble b2" }, "使い残したら？", h("br"), h("span", { style: { fontWeight: 600 } }, "「残余」として報告します。区長は残余の返還を命じることができます（条例第12条）。")))));
}

function sectionSplit(id, en, title, desc, ...body) {
  return h("section", { class: "section", id }, h("div", { class: "wrap split" },
    h("div", { class: "split-label" }, h("span", { class: "en" }, en), h("h2", {}, title), desc ? h("p", {}, desc) : null),
    h("div", {}, body)));
}
const qHead = (q, sub) => h("div", {}, h("h3", { class: "q" }, q), h("p", { class: "q-sub" }, sub));

function tileFlow() {
  const [iv, iu] = bigParts(S.income);
  const usedPct = S.used / S.income;
  const bar = h("div", { class: "flow-bar grow", role: "img", "aria-label": `交付額のうち ${pct(usedPct)} が使われ、${pct(1 - usedPct)} が残余` },
    tip(h("div", { class: "used", style: { flex: `${S.used} 0 0` } }, `使った ${pct(usedPct, 0)}`), () => [h("div", { class: "tt-head" }, "交付額の範囲内で使われた額"), h("b", {}, yen(S.used))]),
    tip(h("div", { class: "back", style: { flex: `${S.remainder} 0 0` } }, "残余"), () => [h("div", { class: "tt-head" }, "使い残し（残余）"), h("b", {}, yen(S.remainder))]));
  return h("div", { class: "card tile w6" },
    qHead("ぜんぶでいくら？ どれだけ使った？", "交付額・支出額・残余の合計"),
    h("div", { class: "row" }, h("span", { class: "badge-round" }, `${D.meta.grantMonths}か月`, h("br"), `${S.headcount}人ぶん`),
      h("div", { class: "big num" }, countUp(S.income, (n) => bigParts(n)[0]), h("small", {}, iu))),
    h("div", { class: "flow" }, bar,
      h("div", { class: "flow-keys" },
        h("div", { class: "k" }, h("span", {}, "交付額の範囲内で使った額"), h("b", { class: "num" }, bigText(S.used))),
        h("div", { class: "k rest" }, h("span", {}, `使い残し（残余）・交付額の ${pct(1 - usedPct, 0)}`), h("b", { class: "num" }, bigText(S.remainder))),
        h("div", { class: "k out" }, h("span", {}, `交付額を超えた支出（${S.overCount}件の報告）`), h("b", { class: "num" }, bigText(S.over))))),
    h("p", { class: "tile-note" }, `交付額は 月24万円 × ${D.meta.grantMonths}か月 × 議員${S.headcount}人。交付額を超えた分は政務活動費からは支払われません。`),
    totalsNote());
}
/** 「収支報告書の集計」と「会計帳簿の集計」を並べて示す。差があれば説明へ進める */
function totalsNote() {
  const d = S.ledgerSpent - S.spent;
  return h("div", { class: "totals" },
    h("div", {}, h("span", {}, "収支報告書の集計"), h("b", { class: "num" }, yen(S.spent)), h("small", {}, "このページのグラフと、人ごとの金額はこちら")),
    h("div", {}, h("span", {}, "会計帳簿の集計"), h("b", { class: "num" }, yen(S.ledgerSpent)), h("small", {}, "明細を1件ずつ足した額。「使いみちでさがす」はこちら")),
    h("div", {}, h("span", {}, "2つの差"), h("b", { class: "num" }, d === 0 ? "なし" : (d > 0 ? "+" : "−") + nf.format(Math.abs(d)) + "円"),
      d === 0 ? h("small", {}, "1円単位で一致") : h("a", { href: `#/${CUR}/about?s=accuracy` }, "差がある報告と理由を見る")));
}

function tileTop() {
  const top = ORDER[0];
  return h("div", { class: "card tile w4" },
    qHead("いちばん多い使いみちは？", "支出項目別の金額"),
    h("div", { class: "row" }, h("div", { class: "big num" }, countUp(S.cat[top] / S.spent * 100, (n) => n.toFixed(1)), h("small", {}, "%")),
      h("div", {}, h("div", { class: "row", style: { gap: "8px" } }, catIcon(top), h("strong", { style: { fontSize: "20px" } }, CATS[top].name)),
        h("div", { class: "tile-note" }, CATS[top].plain + "。区政レポートの印刷や配布などが入ります。"))),
    segBar(catParts(S.cat)),
    h("div", { class: "legend" }, ORDER.map((i) => h("a", { class: "item", href: hrefFind({ cat: i }), style: { textDecoration: "none" } }, dot(i), CATS[i].name, " ", h("b", {}, S.cat[i] / S.spent < 0.001 ? "0.0%" : pct(S.cat[i] / S.spent))))),
    tableView(["支出項目", "金額", "割合"], ORDER.map((i) => [CATS[i].name, yen(S.cat[i]), pct(S.cat[i] / S.spent)])));
}

function tileHist() {
  const bins = [["〜999円", 0, 1000], ["1千円台〜", 1000, 5000], ["5千円〜", 5000, 10000], ["1万円〜", 10000, 100000], ["10万円〜", 100000, Infinity]];
  const counts = bins.map(([, lo, hi]) => S.amounts.filter((a) => a >= lo && a < hi).length);
  const max = Math.max(...counts);
  const cols = h("div", { class: "cols", style: { height: "120px", paddingLeft: "0" }, role: "img", "aria-label": "1件あたりの金額の分布" }, h("div", { class: "base", style: { left: "0" } }));
  bins.forEach(([label], i) => {
    const col = h("div", { class: "col" }, h("div", { class: "stack rise", style: { height: (counts[i] / max) * 100 + "%", animationDelay: i * 60 + "ms" } }, h("i", { style: { flex: "1", background: "var(--seq)" } })));
    tip(col, () => [h("div", { class: "tt-head" }, label), h("b", {}, nf.format(counts[i]) + "件"), `全体の ${pct(counts[i] / S.amounts.length)}`]);
    cols.append(col);
  });
  return h("div", { class: "card tile w2" },
    qHead("1件いくらぐらい？", "支出1件あたりの金額の分布"),
    h("div", {}, h("div", { class: "tile-note" }, "まんなかの値（中央値）"), h("div", { class: "big mid num" }, countUp(S.median, (n) => nf.format(Math.round(n))), h("small", {}, "円"))),
    h("div", {}, cols, h("div", { class: "cols-x", style: { paddingLeft: "0", fontSize: "10.500px" }, "aria-hidden": "true" }, bins.map(([l]) => h("span", {}, l)))),
    h("p", { class: "tile-note" }, `全${nf.format(S.amounts.length)}件のうち ${pct(counts[0] / S.amounts.length, 0)} が1,000円未満。駐車場代や交通費などの小さな支出が数多く並びます。`),
    tableView(["金額", "件数"], bins.map(([l], i) => [l, nf.format(counts[i])])));
}

function tileWaffle() {
  // 議員1人・1か月の24万円を、1マス=1万円で表す（端数は大きい順に割り当て）
  const denom = S.headcount * D.meta.grantMonths;
  const scale = S.used / S.spent; // 交付額を超えた分を除いて24万円に収める
  const parts = ORDER.map((i) => ({ key: i, label: CATS[i].name, value: (S.cat[i] * scale) / denom, color: COLOR[i] }));
  parts.push({ key: null, label: "使い残し（残余）", value: S.remainder / denom, color: "var(--c-rest)" });
  const raw = parts.map((p) => p.value / 10000);
  const cells = raw.map(Math.floor);
  const rest = 24 - cells.reduce((a, b) => a + b, 0);
  raw.map((v, i) => [v - Math.floor(v), i]).sort((a, b) => b[0] - a[0]).slice(0, rest).forEach(([, i]) => { cells[i]++; });
  const grid = h("div", { class: "waffle", role: "img", "aria-label": "24万円の使いみちの内訳（1マス1万円）" });
  let n = 0;
  parts.forEach((p, pi) => {
    for (let k = 0; k < cells[pi]; k++) {
      const c = h("i", { style: { background: p.color, animationDelay: n++ * 28 + "ms" } });
      tip(c, () => [h("div", { class: "tt-head" }, p.label), h("b", {}, yen(p.value)), "1人・1か月あたりの平均"]);
      grid.append(c);
    }
  });
  return h("div", { class: "card tile" },
    qHead("毎月の24万円、どう使われた？", "議員1人・1か月あたりの平均"),
    h("div", { class: "row", style: { alignItems: "flex-start", gap: "20px" } }, h("div", { style: { flex: "1 1 220px" } }, grid, h("div", { class: "tile-note", style: { marginTop: "6px" } }, "1マス ＝ 約1万円")),
      h("div", { class: "stack-v", style: { flex: "1 1 180px", gap: "4px", fontSize: "13.500px" } }, parts.filter((p) => p.value >= 500).map((p) =>
        h("div", { class: "row between", style: { gap: "8px", flexWrap: "nowrap" } }, h("span", { class: "row", style: { gap: "6px", flexWrap: "nowrap" } }, dot(p.key), p.label), h("strong", { class: "tnum" }, yen(p.value)))))));
}

function tileMonths() {
  return h("div", { class: "card tile" },
    qHead("いつ多く使われた？", "月別の支出額（会計帳簿の日付による）"),
    monthColumns(S.monthly), catLegend(S.cat), monthTable(S.monthly));
}

function tileRates() {
  // 使った割合ごとに報告を並べる（1つの点 = 1つの報告）
  const binW = 0.1, nb = 12;
  const bins = Array.from({ length: nb }, () => []);
  for (const m of M) bins[Math.min(nb - 1, Math.floor(m.rate / binW + 1e-9))].push(m);
  const maxN = Math.max(...bins.map((b) => b.length));
  const wrap = h("div", { style: { display: "grid", gridTemplateColumns: `repeat(${nb}, minmax(0, 1fr))`, alignItems: "end", gap: "2px", minHeight: maxN * 18 + "px", borderBottom: "1px solid var(--axis)", paddingBottom: "4px" } });
  bins.forEach((b) => {
    const col = h("div", { style: { display: "flex", flexDirection: "column-reverse", alignItems: "center", gap: "4px" } });
    b.sort((x, y) => x.rate - y.rate).forEach((m) => {
      const a = h("a", { href: hrefM(m), "aria-label": `${m.name} 使った割合 ${pct(m.rate, 0)}`, style: { width: "24px", height: "14px", display: "grid", placeItems: "center" } },
        h("i", { style: { width: "12px", height: "12px", borderRadius: "50%", background: "var(--seq)", display: "block", boxShadow: "0 0 0 2px var(--surface)" } }));
      tip(a, () => [h("div", { class: "tt-head" }, m.name), h("b", {}, pct(m.rate)), `支出 ${yen(m.total)} ／ 交付 ${yen(m.income)}`]);
      col.append(a);
    });
    wrap.append(col);
  });
  const withRest = M.filter((m) => m.remainder > 0).length;
  return h("div", { class: "card tile w6" },
    qHead("使い切った？ 使い残した？", "交付額に対する支出額の割合（1つの点＝1つの報告）"),
    h("div", { class: "row", style: { gap: "28px" } },
      h("div", {}, h("div", { class: "tile-note" }, "残余があった報告"), h("div", { class: "big mid num" }, countUp(withRest), h("small", {}, `／${M.length}件`))),
      h("div", {}, h("div", { class: "tile-note" }, "交付額以上を支出した報告"), h("div", { class: "big mid num" }, countUp(M.length - withRest), h("small", {}, "件")))),
    h("div", {}, wrap, h("div", { style: { display: "grid", gridTemplateColumns: `repeat(${nb}, minmax(0, 1fr))`, fontSize: "11px", color: "var(--muted)", marginTop: "4px" }, "aria-hidden": "true" },
      Array.from({ length: nb }, (_, i) => h("span", { style: { textAlign: "left" } }, i % 2 === 0 ? i * 10 + "%" : "")))),
    h("p", { class: "tile-note" }, "点にカーソルを合わせると名前が出ます。クリックするとその人のページへ。割合が高い・低いこと自体は、良し悪しを意味しません。"),
    tableView(["名前", "支出額", "交付額", "割合"], [...M].sort((a, b) => b.rate - a.rate).map((m) => [m.name, yen(m.total), yen(m.income), pct(m.rate)])));
}

function peopleSection() {
  const st = UI.people; // 詳細へ行って戻っても、しぼりこみと並びを保つ
  const grid = h("div", { class: "people" });
  const count = h("span", { class: "count" });
  const lead = h("p", { class: "src", style: { margin: "0 0 12px" } });
  const draw = () => {
    const k = norm(st.q);
    let list = M.filter((m) => !k || norm(m.name).includes(k) || m.search.some((s) => s.includes(k)));
    if (st.sort === "spent") list = [...list].sort((a, b) => b.per - a.per);
    if (st.sort === "rest") list = [...list].sort((a, b) => b.remainder / b.headcount - a.remainder / a.headcount);
    count.textContent = `${list.length}件`;
    fill(lead, st.sort === "official" ? "区の公開ページと同じ順（会派 → 議員の五十音順）です。" : "会派は所属議員の人数で割った「1人あたり」の金額で並べ、カードの大きな数字も1人あたりにしています。");
    fill(grid, list.map((m) => personCard(m, st)));
    if (!list.length) grid.append(h("p", { class: "empty" }, `「${st.q}」にあてはまる人・会派は見つかりませんでした。`, h("br"),
      h("button", { class: "linkish", type: "button", onclick: () => { st.q = ""; input.value = ""; draw(); } }, "しぼりこみを解除")));
  };
  const btn = (key, label) => h("button", { type: "button", "aria-pressed": String(st.sort === key), onclick: (e) => {
    st.sort = key; e.currentTarget.parentNode.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); draw(); } }, label);
  const input = h("input", { type: "search", value: st.q, placeholder: "名前・会派名でしぼりこむ", "aria-label": "名前・会派名でしぼりこむ", oninput: (e) => { st.q = e.target.value; draw(); } });
  const tools = h("div", { class: "toolbar", style: { marginBottom: "8px" } }, input,
    h("div", { class: "seg-ctrl", role: "group", "aria-label": "並びかえ" }, btn("official", "区の公開順"), btn("spent", "1人あたり支出が多い順"), btn("rest", "1人あたり残余が多い順")),
    count);
  draw();
  const nG = M.filter((m) => m.kind === "会派").length;
  return sectionSplit("people", "PEOPLE", "人でさがす", `${nG}つの会派と${M.length - nG}人の議員、あわせて${M.length}件の報告があります。`,
    h("div", { class: "bubble flat", style: { marginBottom: "14px" } }, h("strong", {}, "会派でまとめて報告している議員は、個人のカードがありません。"),
      M.filter((m) => m.kind === "会派").map((m) => m.name).join("・"), "の議員は、会派のページに所属議員の名前を載せています。会派の報告からは、議員ごとの内訳は分かりません。",
      ROSTER ? "名前を入れると、所属する会派が見つかります。" : ""),
    tools, lead, grid,
    ROSTER ? h("p", { class: "src" }, "会派名と所属議員は、", ext(ROSTER.source, rosterNote().replace("による", "")), "によります。過去の年度の途中で異動があった場合は反映していません。") : null);
}

function personCard(m, st = UI.people) {
  const amounts = m.cats.map((c) => c.amount);
  const perMode = st.sort !== "official" && m.headcount > 1; // 並べる基準と、目に入る数字をそろえる
  const k = norm(st.q);
  const via = k && !norm(m.name).includes(k) ? m.rosterMembers?.find((n) => norm(n).includes(k)) : null;
  const main = st.sort === "rest" ? m.remainder / m.headcount : perMode ? m.per : m.total;
  return h("a", { class: "person", href: hrefM(m) },
    h("div", { class: "row between" }, h("span", { class: "nm" }, m.name), h("span", { class: "chip" }, m.kind === "会派" ? `会派・${m.headcount}人` : "議員")),
    via ? h("div", { class: "via" }, `${via} さんが所属`) : m.group && m.kind !== "会派" ? h("div", { class: "via muted" }, m.group) : null,
    h("div", { class: "amt num" }, yen(main), h("small", {}, st.sort === "rest" ? (m.headcount > 1 ? "1人あたり残余" : "残余") : perMode ? "1人あたり支出" : "支出"),
      m.headcount > 1 ? h("small", { style: { display: "block", margin: "4px 0 0" } }, perMode || st.sort === "rest" ? `会派全体の支出 ${yen(m.total)}` : `1人あたり ${yen(m.per)}`) : null),
    m.total > 0 ? segBar(catParts(amounts), { thin: true, animate: false }) : h("div", { class: "seg-bar thin" }, h("div", { class: "seg", style: { flex: "1", background: "var(--c-rest)" } })),
    h("div", { class: "top" }, m.total > 0 ? [dot(m.topCat), `${CATS[m.topCat].name} が ${pct(m.cats[m.topCat].amount / m.total, 0)}`] : "支出の計上なし"),
    h("div", { class: "meta" }, h("span", {}, `明細 ${nf.format(m.nExp)}件`), h("span", {}, m.remainder > 0 ? `残余 ${yen(m.remainder)}` : "残余 なし")));
}

function wordStats(w) {
  const k = norm(w);
  let n = 0, sum = 0;
  for (const [, e] of S.expenses) if (norm(e[E.TEXT]).includes(k) || norm(e[E.THEME]).includes(k)) { n++; sum += e[E.AMT]; }
  return { n, sum };
}

function findSection() {
  return sectionSplit("what", "WHAT FOR", "使いみちでさがす", "条例で決められた9つの支出項目と、よく出てくる言葉から明細をたどれます。",
    h("div", { class: "cats" }, ORDER.map((i) => {
      const users = M.filter((m) => m.cats[i].amount > 0).length;
      return h("a", { class: "catcard", href: hrefFind({ cat: i }), style: { "--cc": COLOR[i] } },
        h("h3", {}, catIcon(i), CATS[i].name),
        h("p", { class: "plain" }, CATS[i].plain),
        h("div", { class: "amt num" }, bigText(S.cat[i]), h("small", {}, `${users}件の報告で計上`)));
    })),
    h("div", { style: { marginTop: "28px" } }, qHead("この言葉、何件ある？", "会計帳簿の「内容」欄に出てくる言葉"),
      h("div", { class: "words", style: { marginTop: "12px" } }, WORDS.map((w) => {
        const s = wordStats(w);
        return s.n ? h("a", { class: "word", href: hrefFind({ q: w }) }, w, h("small", {}, `${nf.format(s.n)}件`)) : null;
      }))));
}

function rulesSection() {
  return sectionSplit("rules", "RULES", "どんなルール？", "世田谷区の条例で決められている内容を、かんたんにまとめました。",
    h("div", { class: "rules" },
      h("div", { class: "card" }, h("h3", { class: "q" }, "いくら交付される？"),
        h("div", { class: "big mid num", style: { margin: "10px 0 4px" } }, "24", h("small", {}, "万円／月（議員1人）")),
        h("ul", {}, h("li", {}, "会派に交付する場合は、月24万円 × 所属議員数。"), h("li", {}, "会派に交付されるときは、その会派の議員個人には交付されません。"), h("li", {}, "3か月ぶんずつ交付され、年度が終わったら収支報告書を議長に提出します。"))),
      h("div", { class: "card" }, h("h3", { class: "q" }, "使えるのは9つの項目"),
        h("ul", {}, [0, 1, 2, 3, 4, 5, 6, 7, 8].map((i) => h("li", {}, h("strong", {}, CATS[i].name), "：", CATS[i].plain)))),
      h("div", { class: "card" }, h("h3", { class: "q" }, "使えないもの（一部）"),
        h("ul", {}, ["政党活動、選挙活動、後援会活動の経費", "飲食を主な目的にした研究会・会議の経費", "プリペイドカード等の購入費", "自家用車の車検・保険・修理などの維持費", "親族の雇用にかかる人件費、親族への調査委託", "自分や親族が所有する物件の事務所費"].map((t) => h("li", {}, t))),
        h("p", { class: "tile-note", style: { marginTop: "8px" } }, "ガソリン代・通信費・事務所費などは、政務活動に使った分だけを計上する「按分（あんぶん）」が必要です。明細に「50%計上」「8割計上」とあるのはこのためです。"))),
    h("p", { class: "src" }, "出典：", h("a", { href: D.meta.ordinanceUrl, target: "_blank", rel: "noopener" }, "世田谷区政務活動費の交付に関する条例（別表・備考）"), "、",
      h("a", { href: D.meta.overviewUrl, target: "_blank", rel: "noopener" }, "政務活動費の概要"), `（${D.meta.sourceCheckedAt} 確認）`));
}

function statusCounts(members = M) {
  const by = (st) => members.filter((m) => m.check.status === st);
  return { exact: by("exact"), rounding: by("rounding"), mismatch: by("mismatch") };
}
function dataNoteSection() {
  const sc = statusCounts();
  const hasRc = M.some((m) => m.files.receiptMap);
  return sectionSplit("data", "ABOUT DATA", "このデータについて", null,
    h("div", { class: "card stack-v" },
      h("p", {}, `世田谷区議会が公開している「政務活動費収支報告（${D.meta.fiscalYear}分）」の収支報告書と会計帳簿（PDF・スキャン画像）を、機械で読み取ってデータにしています。`),
      h("div", { class: "verify" }, h("span", { html: '<svg viewBox="0 0 24 24" class="stroke-ink"><circle cx="12" cy="12" r="9"/><path d="M8 12.500l2.800 2.800L16.500 9.500"/></svg>' }),
        h("div", {}, h("strong", {}, `${M.length}件の報告のうち ${sc.exact.length}件は、会計帳簿の集計が収支報告書の金額と1円単位で一致。`),
          sc.rounding.length ? ` ${sc.rounding.length}件は数円の差（原本の端数処理とみられます）。` : "",
          sc.mismatch.length ? ` ${sc.mismatch.length}件は、原本の会計帳簿と収支報告書の金額そのものに差があります。` : "",
          sc.exact.length < M.length ? [" ", h("a", { href: `#/${CUR}/about?s=accuracy` }, "差がある報告の一覧")] : null)),
      h("p", { class: "tile-note" }, "「内容」欄などの文字は読み取りの誤りが残っている場合があります。明細の1行ごとに、会計帳簿の該当ページ",
        hasRc ? "と領収書のページ" : "", "を開けます。", hasRc ? "" : "領収書は取り込んでいないため、PDFの先頭から開きます。"),
      h("div", { class: "row" }, h("a", { class: "btn small", href: `#/${CUR}/about` }, "作り方と注意点をくわしく"),
        h("a", { class: "btn small", href: D.meta.sourcePage, target: "_blank", rel: "noopener" }, "区の公開ページ（原本）"))));
}

function viewHome() {
  return h("div", {}, hero(),
    toc([["numbers", "数字で見る"], ["people", "人でさがす"], ["what", "使いみち"], ["rules", "ルール"], ["data", "データについて"]]),
    sectionSplit("numbers", "NUMBERS", "数字で見る", `${D.meta.fiscalYear}に交付された政務活動費の全体像です。グラフにカーソルを合わせると金額が出ます。`,
      h("div", { class: "bento" }, tileFlow(), tileTop(), tileHist(), tileWaffle(), tileMonths(), tileRates(), YEARS.length > 1 ? tileYears() : null)),
    peopleSection(), findSection(), rulesSection(), dataNoteSection());
}

// ---------- 明細テーブル（個別ページ・検索ページ共通） ----------
const FLAG_LABEL = { b: "金額は残高から算出", u: "金額未確認", y: "日は読み取れず", x: "日付は読み取れず", d: "日付は推定", c: "項目は推定" };
function fmtDate(d, flags) {
  if (!d) return "—";
  const [y, m, dd] = d.split("-").map(Number);
  return `${y}/${m}/${flags.includes("y") ? "?" : dd}`;
}
function markText(text, q) {
  if (!q) return text;
  const out = [], low = text.normalize("NFKC").toLowerCase(), k = q.normalize("NFKC").toLowerCase();
  if (low.length !== text.length || !k) return text;
  let i = 0, j;
  while ((j = low.indexOf(k, i)) >= 0) {
    if (j > i) out.push(text.slice(i, j));
    out.push(h("mark", {}, text.slice(j, j + k.length)));
    i = j + k.length;
  }
  out.push(text.slice(i));
  return out;
}
/** 区が公開しているPDFのURL。page を付けると、対応するブラウザではそのページから開く */
const docUrl = (m, file, page) => Y[m.year].D.meta.docBase + file + (page ? `#page=${page}` : "");
/** 明細1行から、会計帳簿の該当ページと領収書のページを開くリンク */
function originLinks(m, e) {
  const out = [h("a", { href: docUrl(m, m.files.ledger, e[E.PAGE]), target: "_blank", rel: "noopener", title: "会計帳簿PDFの、この行があるページを開く" }, `帳簿 p.${e[E.PAGE]}`)];
  if (e[E.KIND] !== 0 || !m.files.receipts.length) return out;
  const rc = e[E.RC];
  if (rc) {
    const [fi, p0, p1, kind] = rc, f = m.files.receipts[fi];
    const title = kind === 1 ? "この金額が印字されている領収書のページを開く"
      : kind === 2 ? "按分する前の金額（領収書の金額 × 割合 ＝ 帳簿の金額）が印字されているページを開く"
      : kind === 3 ? "この領収書等No.が書かれているページを開く（金額は手書きなどで読み取れていません）"
      : "前後の領収書や日付から推定したページを開く（手書きの領収書などは推定になります）";
    out.push(h("a", { href: docUrl(m, f.file, p0), target: "_blank", rel: "noopener", title },
      `領収書 p.${p0}${kind === 0 ? (p1 > p0 ? `〜${p1}` : "付近") : ""}`, m.files.receipts.length > 1 ? `（${fi + 1}）` : "", kind === 2 ? h("small", {}, "按分前の金額") : null));
  } else if (e[E.NO]) {
    out.push(h("a", { href: docUrl(m, m.files.receipts[0].file), target: "_blank", rel: "noopener", title: "領収書PDFを先頭から開く（領収書等No.を手がかりに探してください）" }, "領収書PDF"));
  }
  return out;
}
/** 文字の読み取りの状況（機械の読みのまま／補正した／原本を見て直した）を区別して示す */
function readingNote(m, e) {
  const fl = e[E.FLAGS], raw = e[E.RAW], out = [];
  if (fl.includes("m") && raw) out.push(h("details", { class: "rd" }, h("summary", {}, "原本を見て文字を修正"), "機械の読み取りは「", raw, "」でした。原本の画像を目で確認して直しています。"));
  else if (fl.includes("f") && raw) out.push(h("details", { class: "rd" }, h("summary", {}, "表記を補正"), "機械の読み取りは「", raw, "」でした。小さな半角カナなど崩れて読まれやすい語を、原本で確認済みの表記に置きかえています。"));
  const was = e[E.WAS];
  if (was && (was[0] || was[1])) out.push(h("details", { class: "rd" }, h("summary", {}, "欄の外の文字を除去"),
    was[0] ? ["メモ欄の機械の読み取りは「", was[0], "」でした。"] : null, was[1] ? ["内容欄の機械の読み取りは「", was[1], "」でした。"] : null,
    "表の罫線や、となりの欄（月日・支出項目）の文字を読みこんだものとみて、その部分だけを除いています。言葉そのものは書きかえていません。",
    h("a", { href: docUrl(m, m.files.ledger, e[E.PAGE]), target: "_blank", rel: "noopener" }, "原本で確認")));
  if (was && was[2] != null) out.push(h("details", { class: "rd" }, h("summary", {}, "No.は前後から推定"),
    was[2] ? ["領収書等No. の機械の読み取りは「", was[2], "」でした。"] : "領収書等No. は機械では読み取れませんでした。",
    "前後の行の番号が1ずつ増えているため、あいだの番号を当てはめています。",
    h("a", { href: docUrl(m, m.files.ledger, e[E.PAGE]), target: "_blank", rel: "noopener" }, "原本で確認")));
  if (fl.includes("t")) out.push(h("span", { class: "flag warn" }, "文字の読み取りに不安あり・", h("a", { href: docUrl(m, m.files.ledger, e[E.PAGE]), target: "_blank", rel: "noopener" }, "原本で確認")));
  return out;
}
/** 「このサイトについて」用: 収支報告書の備考をどこまで原本と照合したか（年度ごとの件数つき） */
function reportNotesLine() {
  const parts = YEARS.map((y) => {
    const cs = Y[y.year].M.flatMap((m) => m.cats);
    const checked = cs.filter((c) => c.checked).length, fixed = cs.filter((c) => c.raw !== undefined).length;
    return checked === cs.length ? `${y.label}は${fixed}か所` : null;
  }).filter(Boolean);
  const at = D.meta.reportNotesCheckedAt;
  return parts.length === YEARS.length
    ? `収支報告書の備考欄（1件につき9項目）は、3年度ぶんの全項目を原本の画像と目で照合しました${at ? `（${at}）` : ""}。機械の読み取りと違っていたところは原本のとおりに直し（${parts.join("、")}）、その項目には「原本を見て文字を修正」と表示して、機械が読み取ったままの文字も確認できるようにしています。原本の表記はそのまま写しており、誤字と思われる箇所も直していません。`
    : "収支報告書の備考欄は、記号や1文字だけの読み取り（金額の「0」を文字と読んだものなど）を表示から除いています。読みが割れた備考には「読み取りに不安あり」と表示しています。";
}
/** 収支報告書の備考の確認状況（原本を見て直した／原本の表記のまま／機械の読みに不安あり） */
function reportNoteStatus(m, c) {
  const out = [];
  const pdf = (label, file) => h("a", { href: docUrl(m, file), target: "_blank", rel: "noopener" }, label);
  if (c.raw !== undefined) out.push(h("details", { class: "rd" }, h("summary", {}, "原本を見て文字を修正"),
    c.raw ? ["機械の読み取りは「", c.raw, "」でした。"] : "機械では読み取れていませんでした。", "収支報告書の画像を目で確認して写しています。", pdf("原本を開く", m.files.report)));
  if (c.remark) out.push(h("span", { class: "flag" }, c.remark));
  if (c.weak) out.push(h("span", { class: "flag warn" }, "備考の読み取りに不安あり・", pdf("原本で確認", m.files.report)));
  return out;
}
function ledgerTable(rows, { showWho = false, showYear = false, q = "", step = 100, empty = null, carry = {} } = {}) {
  // rows: [member, entry][]
  let shown = step, focus = null;
  const tbody = h("tbody");
  const more = h("div", { class: "more" });
  const rowId = (m, e) => `r-${m.year}-${m.id}-${e.i}`;
  const draw = () => {
    fill(tbody, rows.slice(0, shown).map(([m, e]) => {
      const income = e[E.KIND] === 1, c = e[E.CAT], text = e[E.TEXT] || "";
      return h("tr", { class: (income ? "in" : "") + (focus === e ? " focus" : ""), id: rowId(m, e) },
        h("td", { class: "d" }, fmtDate(e[E.DATE], e[E.FLAGS])),
        showWho ? h("td", { class: "who" }, h("a", { href: hrefM(m, m.year, { ...carry, e: e.i }), title: "この人のページで、この支出を見る（しぼりこみはそのまま）" }, m.name), showYear ? h("span", { class: "ychip" }, yl(m.year).replace("年度", "")) : null) : null,
        h("td", { class: "c" }, income ? h("span", { class: "chip" }, "受入れ")
          : c >= 0 ? h("button", { class: "catbtn", type: "button", title: `${CATS[c].name}の決まりを見る`, onclick: () => catInfo(c) }, dot(c), CATS[c].name) : "—"),
        h("td", { class: "t" }, markText(text || "（内容は空欄か、読み取れていません）", q),
          !income && ANBUN_RE.test(text) ? h("button", { class: "flag link", type: "button", onclick: anbunInfo }, "按分とは？") : null,
          e[E.THEME] ? h("span", { class: "th" }, "メモ：", markText(e[E.THEME], q)) : null,
          [...e[E.FLAGS]].filter((f) => FLAG_LABEL[f]).map((f) => h("span", { class: "flag" }, FLAG_LABEL[f])),
          e[E.FLAGS].includes("r") ? h("span", { class: "flag", title: "原本の残高が、表示されている金額の足し引きと1〜2円ずれています" }, "原本に端数ずれ") : null,
          readingNote(m, e)),
        h("td", { class: "r a" }, (income ? "+" : "") + yen(e[E.AMT])),
        h("td", { class: "r o" }, e[E.NO] ? h("span", { class: "no" }, "No." + e[E.NO]) : null, originLinks(m, e)));
    }));
    fill(more, rows.length > shown ? h("button", { class: "btn", type: "button", onclick: () => { shown += step * 2; draw(); } }, `さらに表示（残り ${nf.format(rows.length - shown)}件）`) : null);
  };
  draw();
  if (!rows.length) return empty || h("p", { class: "empty" }, "あてはまる明細がありません。");
  const el = h("div", {}, h("div", { class: "ledger-wrap" }, h("table", { class: "ledger" },
    h("thead", {}, h("tr", {}, h("th", {}, "日付"), showWho ? h("th", {}, "名前") : null, h("th", {}, "支出項目"), h("th", {}, "内容"), h("th", { class: "r" }, "金額"), h("th", { class: "r" }, "原本で確かめる"))),
    tbody)), more);
  /** 指定した行を表示範囲に入れ、目立たせて、そこまで移動する */
  el.reveal = (e) => {
    const k = rows.findIndex(([, x]) => x === e);
    if (k < 0) return false;
    if (k >= shown) shown = k + 20;
    focus = e;
    draw();
    const id = rowId(rows[k][0], e);
    afterPaint(() => document.getElementById(id)?.scrollIntoView({ block: "center", behavior: "instant" }));
    return true;
  };
  return el;
}

// ---------- 個別ページ ----------
const DOC_ICON = '<svg viewBox="0 0 24 24" class="stroke-ink"><path d="M6 3.500h9l3.500 3.500V20.500H6z"/><path d="M14.500 3.500V7.500H18.500M9 12h6M9 15.500h6"/></svg>';
/** その人の年度ごとの推移（1人・1か月あたりにそろえて比べる） */
function memberYears(m) {
  const rows = YEARS.map((y) => ({ y, mm: byKey(y.year, m.key) }));
  const grant = D.meta.monthlyGrant;
  const max = Math.max(grant, ...rows.map((r) => (r.mm ? r.mm.perPM : 0))) * 1.04;
  const list = h("div", { class: "yrows" }, rows.map(({ y, mm }) => {
    if (!mm) return h("div", { class: "yrow none" }, h("div", { class: "yl" }, y.label), h("div", { class: "muted" }, "この年度の報告は見つかりません"), h("div"));
    const track = h("div", { class: "ytrack" },
      h("div", { class: "yfill", style: { width: (mm.perPM / max) * 100 + "%" } },
        mm.total ? segBar(ORDER.map((i) => ({ label: `${CATS[i].name}（月あたり）`, value: mm.catPM[i], color: COLOR[i] }))) : null),
      h("i", { class: "gline", style: { left: (grant / max) * 100 + "%" } }));
    return h("a", { class: "yrow" + (y.year === m.year ? " on" : ""), href: hrefM(mm), "aria-current": y.year === m.year ? "true" : null },
      h("div", { class: "yl" }, y.label, y.year === m.year ? h("small", {}, "表示中") : null), track,
      h("div", { class: "yv num" }, yen(mm.perPM), h("small", {}, mm.total ? `使った割合 ${pct(mm.rate, 0)}` : "支出なし")));
  }));
  // 前の年度との差を一文で
  const idx = rows.findIndex((r) => r.y.year === m.year);
  const prev = idx > 0 ? rows[idx - 1].mm : null;
  let line = null;
  if (prev) {
    const diff = m.perPM - prev.perPM;
    const ci = ORDER.reduce((a, b) => (Math.abs(m.catPM[b] - prev.catPM[b]) > Math.abs(m.catPM[a] - prev.catPM[a]) ? b : a), ORDER[0]);
    const cd = m.catPM[ci] - prev.catPM[ci];
    line = Math.abs(diff) < 1 ? `前の年度（${yl(prev.year)}）と、1か月あたりの支出はほぼ同じでした。`
      : `前の年度（${yl(prev.year)}）とくらべて、1か月あたりの支出は ${yen(Math.abs(diff))} ${diff > 0 ? "多く" : "少なく"}なりました。`
        + (Math.abs(cd) >= 1 ? `いちばん変化が大きいのは${CATS[ci].name}（月あたり ${cd > 0 ? "+" : "−"}${yen(Math.abs(cd)).slice(1)}円）です。` : "");
  }
  return h("section", { class: "block", id: "m-years", style: { paddingBottom: 0 } }, h("div", { class: "wrap" },
    qHead(`${YEARS.length}年でどう変わった？`, `${m.headcount > 1 ? "議員1人・" : ""}1か月あたりの支出額（年度をクリックで切りかえ）`),
    h("div", { class: "card stack-v", style: { gap: "14px" } },
      line ? h("p", { style: { fontWeight: 700 } }, line) : null, list,
      h("div", { class: "legend" }, h("span", { class: "item" }, h("i", { class: "gkey" }), "点線は交付額（月24万円）"),
        ORDER.filter((i) => rows.some((r) => r.mm && r.mm.cats[i].amount > 0)).map((i) => h("span", { class: "item" }, dot(i), CATS[i].name))),
      tableView(["年度", "支出計上額", "月あたり" + (m.headcount > 1 ? "（1人）" : ""), "使った割合", "残余", ...ORDER.map((i) => SHORT[i] + "／月")],
        rows.filter((r) => r.mm).map(({ y, mm }) => [y.label, yen(mm.total), yen(mm.perPM), pct(mm.rate), yen(mm.remainder), ...ORDER.map((i) => yen(mm.catPM[i]))])),
      h("p", { class: "tile-note" }, "令和5年度は11か月ぶん（2023年5月〜）のため、年度の合計ではなく1か月あたりの金額でくらべています。"))));
}

function viewMember(key, params = new URLSearchParams()) {
  const m = M.find((x) => x.key === key);
  if (!m) {
    const others = YEARS.filter((y) => byKey(y.year, key));
    return h("section", { class: "block" }, h("div", { class: "wrap" }, h("p", { class: "empty" },
      `${yl(CUR)}の報告に「${key}」は見つかりませんでした。`, h("br"),
      others.length ? ["ほかの年度：", others.map((y) => [" ", h("a", { href: hrefM(byKey(y.year, key)) }, y.label)])] : h("a", { href: hrefHome() }, "ホームへもどる"))));
  }
  document.title = `${m.name}｜せたがや 政務活動費まる見え`;
  const amounts = m.cats.map((c) => c.amount);
  const over = Math.max(0, m.total - m.income);
  const pdf = (label, file, page) => h("a", { href: docUrl(m, file, page), target: "_blank", rel: "noopener" }, label);
  const head = h("section", { class: "page-head", id: "m-top" }, h("div", { class: "wrap" },
    h("p", { class: "crumb" }, h("a", { href: hrefHome() }, "ホーム"), " › ", h("a", { href: `#/${CUR}/people` }, "人でさがす"), " › ", m.name),
    h("h1", {}, m.name),
    h("div", { class: "sub" }, h("span", { class: "chip solid" }, m.kind === "会派" ? `会派（議員${m.headcount}人ぶん）` : "議員"),
      m.kind !== "会派" && m.group ? h("span", { class: "chip", title: rosterNote() }, `会派：${m.group}`) : null,
      h("span", {}, `${D.meta.fiscalYear}（${D.meta.period}）`), m.submitted ? h("span", {}, `収支報告書の提出日 ${m.submitted.replace(/-/g, "/")}`) : null),
    m.kind === "会派" ? h("div", { class: "roster" },
      m.rosterMembers ? h("p", {}, h("strong", {}, "所属議員："), m.rosterMembers.join("、"), h("small", {}, `（${rosterNote()}。${yl(m.year)}の当時と同じとは限りません。${m.rosterMembers.length === m.headcount ? "人数は、交付額から求めた人数と合っています" : `交付額から求めた人数は${m.headcount}人で、名簿の人数とは違います`}）`)) : null,
      h("p", {}, "この会派は政務活動費をまとめて受け取り、まとめて報告しています。", h("strong", {}, "議員ごとにいくら使ったかは、公開されている資料からは分かりません。"), "このページの金額は会派全体のもので、ほかの人とくらべるときは1人あたりに直しています。")) : null,
    h("div", { class: "quickdocs" }, h("span", {}, "原本PDF"), pdf("収支報告書", m.files.report), pdf("会計帳簿", m.files.ledger),
      m.files.receipts.map((r) => pdf(r.label.replace("その他の証拠書類", ""), r.file)),
      h("button", { class: "linkish", type: "button", onclick: () => document.getElementById("m-docs")?.scrollIntoView() }, "読み取りの確認状況")),
    h("div", { class: "kpis" },
      h("div", { class: "kpi" }, h("div", { class: "lb" }, "交付された額"), h("div", { class: "v num" }, yen(m.income)),
        h("div", { class: "ex" }, `月24万円 × ${D.meta.grantMonths}か月${m.headcount > 1 ? ` × ${m.headcount}人` : ""}`)),
      h("div", { class: "kpi" }, h("div", { class: "lb" }, "支出として計上した額"), h("div", { class: "v num" }, yen(m.total)),
        h("div", { class: "ex" }, m.headcount > 1 ? `1人あたり ${yen(m.per)}・` : "", `明細 ${nf.format(m.nExp)}件`)),
      h("div", { class: "kpi" }, h("div", { class: "lb" }, over ? "交付額を超えた支出" : "使い残し（残余）"), h("div", { class: "v num" }, yen(over || m.remainder)),
        h("div", { class: "ex" }, over ? "超えた分は政務活動費からは支払われません" : m.remainder ? "区長は残余の返還を命じることができます" : "残余なし")),
      h("div", { class: "kpi" }, h("div", { class: "lb" }, "交付額に対する支出の割合"), h("div", { class: "v num" }, pct(m.rate)),
        h("div", { class: "meter", role: "img", "aria-label": `交付額の ${pct(m.rate)} を支出` }, h("i", { style: { width: Math.min(100, m.rate * 100) + "%" } }))))));

  // 項目別
  const avg = S.cat.map((v) => v / S.headcount);
  const maxBar = Math.max(...amounts.map((a) => a / m.headcount), ...avg, 1);
  const bars = h("div", { class: "hbars" }, ORDER.map((i) => {
    const per = amounts[i] / m.headcount;
    const row = h("div", { class: "hbar" + (amounts[i] ? "" : " zero") },
      h("div", { class: "name" }, h("button", { class: "catbtn", type: "button", title: `${CATS[i].name}の決まりを見る`, onclick: () => catInfo(i) }, catIcon(i), CATS[i].name)),
      h("div", { class: "track" }, h("div", { class: "fill grow", style: { width: (per / maxBar) * 100 + "%", background: COLOR[i] } }),
        h("div", { class: "avg", style: { left: `calc(${(avg[i] / maxBar) * 100}% - 1px)` } })),
      h("div", { class: "val num" }, yen(amounts[i]), m.total ? h("small", {}, pct(amounts[i] / m.total)) : null),
      m.cats[i].note || amounts[i] ? h("div", { class: "note" },
        m.cats[i].note ? ["報告書の備考：", m.cats[i].note] : null,
        reportNoteStatus(m, m.cats[i]),
        amounts[i] ? h("button", { class: "linkish sm", type: "button", onclick: () => setFilter({ cat: i }) }, `この項目の明細を見る`) : null) : null);
    tip(row.querySelector(".track"), () => [h("div", { class: "tt-head" }, CATS[i].name), h("b", {}, yen(amounts[i])),
      m.headcount > 1 ? ttRow(null, "1人あたり", yen(per)) : null, ttRow(null, "全体の1人あたり平均", yen(avg[i]))]);
    return row;
  }));
  const secCats = h("section", { class: "block", id: "m-cats" }, h("div", { class: "wrap" },
    qHead("何にいくら使った？", "収支報告書の項目別支出額"),
    h("div", { class: "card stack-v", style: { gap: "18px" } },
      m.total ? h("p", { style: { fontWeight: 700 } }, `いちばん多いのは${CATS[m.topCat].name}で、支出の ${pct(amounts[m.topCat] / m.total, 0)} でした。`)
        : h("p", { style: { fontWeight: 700 } }, "支出の計上はなく、交付額の全額が残余として報告されています。"),
      bars,
      h("div", { class: "legend" }, h("span", { class: "item" }, h("i", { style: { width: "2px", height: "14px", background: "var(--ink)", display: "inline-block" } }), `全体（議員${S.headcount}人）の1人あたり平均`),
        m.headcount > 1 ? h("span", { class: "item" }, "棒の長さは1人あたりの金額") : null, h("span", { class: "item" }, "項目名を押すと、その項目の決まりが開きます")))));

  // 月別
  const active = new Set(ORDER);
  const chartBox = h("div", {});
  const drawChart = () => fill(chartBox, monthColumns(m.monthly, { active }));
  const legend = h("div", { class: "legend" }, ORDER.filter((i) => amounts[i] > 0).map((i) => h("button", { class: "item", type: "button", "aria-pressed": "true", title: "クリックで表示／非表示",
    onclick: (e) => { active.has(i) ? active.delete(i) : active.add(i); e.currentTarget.setAttribute("aria-pressed", String(active.has(i))); drawChart(); } }, dot(i), CATS[i].name)));
  drawChart();
  const big = m.entries.filter((e) => e[E.KIND] === 0).sort((a, b) => b[E.AMT] - a[E.AMT]).slice(0, 5);
  const secMonth = m.total ? h("section", { class: "block", id: "m-months", style: { paddingTop: 0 } }, h("div", { class: "wrap grid2" },
    h("div", {}, qHead("いつ使った？", "月別の支出額（会計帳簿の日付による）"), h("div", { class: "card stack-v" }, chartBox, legend, monthTable(m.monthly))),
    h("div", {}, qHead("金額の大きい支出は？", "1件あたりの金額が大きい順に5件（押すと明細の行へ）"), h("div", { class: "card biglist" }, big.map((e) =>
      h("button", { type: "button", onclick: () => showEntry(e) },
        h("span", {}, h("b", {}, e[E.TEXT] || "（内容は空欄か、読み取れていません）"), h("small", {}, dot(e[E.CAT]), CATS[e[E.CAT]]?.name, "・", fmtDate(e[E.DATE], e[E.FLAGS]))),
        h("strong", { class: "num" }, yen(e[E.AMT])))))))) : null;

  // 明細（検索から来たときは、調べていた言葉・項目を引き継ぐ）
  const pc = params.get("cat");
  let fcat = pc === "in" ? "in" : pc != null && pc !== "" && !Number.isNaN(Number(pc)) ? Number(pc) : null;
  let fq = params.get("q") || "", fsort = "date", table = null;
  const cameWith = Boolean(fq || fcat != null);
  const tableBox = h("div", {});
  const sumLine = h("p", { class: "summary-line" });
  const banner = h("div", {});
  const input = h("input", { type: "search", value: fq, placeholder: "内容でしぼりこむ（例：タクシー）", "aria-label": "内容でしぼりこむ", oninput: (e) => { fq = e.target.value.trim(); syncM(); drawLedger(); } });
  const chips = h("div", { class: "filters", role: "group", "aria-label": "支出項目でしぼりこむ" });
  const syncM = () => { history.replaceState(null, "", hrefM(m, m.year, { q: fq, cat: fcat })); refreshChrome(); };
  const paintChips = () => chips.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b._key === fcat)));
  const clearFilter = () => { fq = ""; fcat = null; input.value = ""; paintChips(); syncM(); drawLedger(); };
  const drawLedger = () => {
    let rows = m.entries.filter((e) => (fcat == null ? true : fcat === "in" ? e[E.KIND] === 1 : e[E.KIND] === 0 && e[E.CAT] === fcat)
      && (!fq || norm(e[E.TEXT]).includes(norm(fq)) || norm(e[E.THEME]).includes(norm(fq))));
    if (fsort === "amount") rows = [...rows].sort((a, b) => b[E.AMT] - a[E.AMT]);
    const exp = rows.filter((e) => e[E.KIND] === 0);
    fill(sumLine, h("b", { class: "num" }, nf.format(exp.length)), "件の支出・合計 ", h("b", { class: "num" }, yen(exp.reduce((a, e) => a + e[E.AMT], 0))),
      h("span", { class: "muted", style: { fontWeight: 600, fontSize: "13px" } }, "（会計帳簿の集計）"));
    const cond = [fq ? `「${fq}」` : "", typeof fcat === "number" ? CATS[fcat].name : fcat === "in" ? "受入れ" : ""].filter(Boolean).join("・");
    fill(banner, cond ? h("div", { class: "bubble flat from" }, h("span", {}, h("strong", {}, cond), " でしぼりこんでいます。"),
      h("button", { class: "btn small", type: "button", onclick: clearFilter }, "すべての明細を見る"),
      cameWith ? h("a", { class: "btn small", href: hrefFind({ q: fq, cat: typeof fcat === "number" ? fcat : null }) }, "ほかの人もふくめて見る") : null) : null);
    table = ledgerTable(rows.map((e) => [m, e]), { q: fq, empty: h("div", { class: "empty" }, `${cond || "この条件"} にあてはまる明細は、${m.name}の${yl(m.year)}の帳簿にはありません。`, h("br"),
      h("button", { class: "btn small", type: "button", style: { marginTop: "10px" }, onclick: clearFilter }, "しぼりこみを解除")) });
    fill(tableBox, table);
  };
  const setFilter = ({ cat = null, q = "" }) => { fcat = cat; fq = q; input.value = q; paintChips(); syncM(); drawLedger(); document.getElementById("ledger")?.scrollIntoView(); };
  /** 特定の1件を明細の表で目立たせる（しぼりこみは解除する） */
  const showEntry = (e) => {
    if (fq || fcat != null || fsort !== "date") { fq = ""; fcat = null; input.value = ""; paintChips(); syncM(); drawLedger(); }
    table?.reveal?.(e);
  };
  const mkChip = (key, label, n, i) => {
    const b = h("button", { class: "fchip", type: "button", "aria-pressed": String(fcat === key), onclick: () => { fcat = key; paintChips(); syncM(); drawLedger(); } },
      i != null ? dot(i) : null, label, h("small", {}, nf.format(n)));
    b._key = key;
    return b;
  };
  chips.append(mkChip(null, "すべて", m.entries.length));
  for (const i of ORDER) { const n = m.entries.filter((e) => e[E.KIND] === 0 && e[E.CAT] === i).length; if (n) chips.append(mkChip(i, CATS[i].name, n, i)); }
  chips.append(mkChip("in", "受入れ", m.entries.filter((e) => e[E.KIND] === 1).length));
  drawLedger();
  const rm = m.files.receiptMap;
  const secLedger = h("section", { class: "block", id: "ledger", style: { paddingTop: 0 } }, h("div", { class: "wrap" },
    qHead("1件ずつ見る", "会計帳簿の全明細"),
    h("div", { class: "toolbar", style: { marginTop: "14px", marginBottom: 0 } }, input,
      h("select", { "aria-label": "並びかえ", onchange: (e) => { fsort = e.target.value; drawLedger(); } }, h("option", { value: "date" }, "帳簿の順"), h("option", { value: "amount" }, "金額が大きい順"))),
    chips, banner, sumLine, tableBox,
    h("p", { class: "src" }, "右端の「帳簿 p.◯」は、会計帳簿PDFのそのページを開きます。",
      rm ? [`「領収書 p.◯」は、領収書に印字された金額と日付${rm.byLabel ? "、領収書に書かれた番号" : ""}を読み取り、帳簿と突き合わせて割り出したページです（番号つきの${nf.format(rm.numbered)}件のうち、金額が一致 ${nf.format(rm.matched)}件、按分前の金額で一致 ${nf.format(rm.ratio)}件${rm.label ? `、番号で一致 ${nf.format(rm.label)}件` : ""}）。`,
          rm.reliable ? "裏づけが足りない行は、前後の領収書や日付から推定したページ（「付近」「〜」）を示すか、領収書PDFを先頭から開きます。"
            : "この人の領収書は番号順に綴じられていないため、金額と日付の両方が合うなど、行ごとに確かめられたものだけにページを示し、ほかは領収書PDFを先頭から開きます。",
          "同じ日に同じ金額の領収書が複数ある場合は、別の領収書のページが開くことがあります。"]
        : m.files.receipts.length ? "この年度は領収書のページを割り出していないため、領収書PDFは先頭から開きます。「No.」（領収書等No.）を手がかりに探してください。" : "",
      "ブラウザによっては、PDFが先頭ページから開くことがあります。")));

  // 原本
  const st = m.check.status;
  const diffs = Object.entries(m.check.diff);
  const diffText = diffs.map(([i, v]) => `${CATS[i].name} ${v > 0 ? "+" : "−"}${nf.format(Math.abs(v))}円`).join("、");
  const verify = h("div", { class: "verify" }, h("span", { html: '<svg viewBox="0 0 24 24" class="stroke-ink"><circle cx="12" cy="12" r="9"/><path d="M8 12.500l2.800 2.800L16.500 9.500"/></svg>' }),
    h("div", {}, st === "exact" ? h("strong", {}, "会計帳簿を項目ごとに集計した金額が、収支報告書の金額と1円単位で一致しました。")
      : st === "rounding" ? [h("strong", {}, "会計帳簿の集計と収支報告書の金額に、数円の差があります。"),
        (m.check.roundingRows ? ` 原本の会計帳簿に、表示金額と残高が1〜2円合わない行が${m.check.roundingRows}行あるためです（按分の端数処理とみられます）。` : " 按分の端数処理によるものとみられます（推測）。")
        + "差（帳簿−報告書）：" + diffText + "。このページの項目別の金額は収支報告書の値です。"]
      : [h("strong", {}, "会計帳簿の集計と、収支報告書の金額に差があります。"),
        " 差（帳簿−報告書）：" + diffText + "。このページの項目別の金額は収支報告書の値、1件ずつの明細は会計帳簿の値です。", m.check.note ? " " + m.check.note : ""],
      m.check.flaggedRows ? ` 金額の文字が読み取れず、残高の差から求めた行が${m.check.flaggedRows}行あります。` : "",
      m.check.reportFixedFromLedger.length ? ` 収支報告書の${m.check.reportFixedFromLedger.map((i) => CATS[i].name).join("・")}の金額は読み取りが不鮮明だったため、会計帳簿の集計（合計欄と一致）を採用しています。` : "",
      m.check.totalFixed ? " 収支報告書の合計欄は読み取りが不鮮明だったため、項目別の金額の合計（会計帳簿の集計と一致）を採用しています。" : "",
      m.check.incomeFixed ? " 収支報告書の収入欄は読み取りが不鮮明だったため、会計帳簿の受入れ額の合計を採用しています。" : "",
      m.check.remainderRead !== undefined && m.check.remainderRead !== m.remainder ? " 収支報告書の残余欄は読み取りが不鮮明だったため、収入から支出を引いた額を表示しています。" : ""));
  const nT = m.entries.filter((e) => e[E.FLAGS].includes("t")).length, nF = m.entries.filter((e) => e[E.FLAGS].includes("f")).length, nM = m.entries.filter((e) => e[E.FLAGS].includes("m")).length;
  const nNote = m.cats.filter((c) => c.raw !== undefined).length;
  const nN = m.entries.filter((e) => e[E.FLAGS].includes("n")).length, nK = m.entries.filter((e) => e[E.FLAGS].includes("k")).length;
  const docLink = (label, file, sub) => h("a", { class: "doc", href: docUrl(m, file), target: "_blank", rel: "noopener" }, h("span", { html: DOC_ICON }), h("span", {}, h("b", {}, label), h("small", {}, sub)));
  const secDocs = h("section", { class: "block", id: "m-docs", style: { paddingTop: 0 } }, h("div", { class: "wrap" },
    qHead("原本で確かめる", "世田谷区議会が公開しているPDFと、読み取りの確認状況"),
    h("div", { class: "card stack-v", style: { gap: "16px" } },
      h("div", { class: "docs" }, docLink("収支報告書", m.files.report, "PDF・1ページ"), docLink("会計帳簿", m.files.ledger, `PDF・${m.files.ledgerPages}ページ`),
        m.files.receipts.map((r) => docLink(r.label, r.file, [r.pages ? `${r.pages}ページ` : "PDF", r.bytes ? `約${Math.max(1, Math.round(r.bytes / 1048576))}MB` : ""].filter(Boolean).join("・"))),
        m.files.receipts.length ? null : h("div", { class: "doc", style: { borderStyle: "dashed" } }, h("span", {}, h("b", {}, "領収書その他の証拠書類"), h("small", {}, "区のページでは「-」（掲載なし）")))),
      verify,
      h("div", { class: "tile-note" }, h("strong", {}, "文字の読み取り（会計帳簿）："),
        `明細${nf.format(m.entries.length)}行のうち、原本を目で見て直した行が${nM}行、崩れやすい語の表記を補正した行が${nF}行、罫線など欄の外の文字を除いた行が${nN}行、領収書等No.を前後から推定した行が${nK}行、読み取りに不安が残る行が${nT}行あります。それぞれの行に印を付け、手を加えた行では機械が読み取ったままの文字も確認できます。印のない行は機械の読み取りのままです。`),
      m.cats.every((c) => c.checked) ? h("div", { class: "tile-note" }, h("strong", {}, "文字の読み取り（収支報告書の備考）："),
        `9項目すべてを原本の画像と目で照合しました${D.meta.reportNotesCheckedAt ? `（${D.meta.reportNotesCheckedAt}）` : ""}。`,
        nNote ? `機械の読み取りと違っていた${nNote}項目は原本のとおりに直し、「使いみち」の該当項目に印を付けています。` : "機械の読み取りと原本に違いはありませんでした。") : null)));

  const view = h("div", {}, head,
    toc([["m-top", "概要"], YEARS.length > 1 ? ["m-years", "年度の変化"] : null, ["m-cats", "使いみち"], m.total ? ["m-months", "月別・大きな支出"] : null, ["ledger", "明細"], ["m-docs", "原本"]]),
    YEARS.length > 1 ? memberYears(m) : null, secCats, secMonth, secLedger, secDocs);
  // 画面に出たあとの動き: 検索から来たときは明細へ、特定の1件が指定されていればその行へ
  const pe = params.get("e");
  const target = pe != null ? m.entries[Number(pe)] : null;
  if (target) view._after = () => { if (!table?.reveal?.(target)) document.getElementById("ledger")?.scrollIntoView({ behavior: "instant" }); };
  else if (cameWith) view._after = () => document.getElementById("ledger")?.scrollIntoView({ behavior: "instant" });
  return view;
}

// ---------- 使いみちでさがす ----------
const matchEntry = (e, k, cat) => (cat == null || e[E.CAT] === cat) && (!k || norm(e[E.TEXT]).includes(k) || norm(e[E.THEME]).includes(k));
/** 言葉・項目にあてはまる支出を年度ごとに集計する */
function statsByYear(q, cat, who = "") {
  const k = norm(q);
  return YEARS.map((y) => {
    const c = Y[y.year];
    let n = 0, sum = 0;
    for (const [m, e] of c.S.expenses) if (matchEntry(e, k, cat) && (!who || m.key === who)) { n++; sum += e[E.AMT]; }
    return { y, n, sum, perPM: sum / (c.S.headcount * c.D.meta.grantMonths) };
  });
}
/** 年度ごとの件数・金額を並べた帯。クリックでその年度へ */
function yearStrip(stats, { color = "var(--seq)", href, current = CUR, all = false } = {}) {
  const max = Math.max(...stats.map((s) => s.perPM), 1e-9);
  return h("div", { class: "ystrip" }, stats.map((s) => h("a", { class: "ycell" + (!all && s.y.year === current ? " on" : ""), href: href(s.y.year) },
    h("div", { class: "yl" }, s.y.label),
    h("div", { class: "ybar" }, h("i", { class: "grow", style: { width: (s.perPM / max) * 100 + "%", background: color } })),
    h("div", { class: "num", style: { fontWeight: 800, fontSize: "18px" } }, yen(s.sum)),
    h("div", { class: "muted", style: { fontSize: "12px" } }, `${nf.format(s.n)}件・1人1か月あたり ${yen(s.perPM)}`))));
}

const AMOUNT_PRESETS = [["", "金額：すべて"], ["0-999", "1,000円未満"], ["1000-9999", "1,000円〜1万円未満"], ["10000-99999", "1万円〜10万円未満"], ["100000-", "10万円以上"]];
function viewFind(params) {
  document.title = "使いみちでさがす｜せたがや 政務活動費まる見え";
  const st = {
    q: params.get("q") || "", cat: params.has("cat") && params.get("cat") !== "" ? Number(params.get("cat")) : null,
    who: params.get("who") || "", from: params.get("from") || "", to: params.get("to") || "",
    min: params.get("min") || "", max: params.get("max") || "",
    sort: params.get("sort") || "amount", all: params.get("all") === "1",
  };
  const out = h("div", { id: "find-results" }), strip = h("div", {}), emptyBox = h("div", {}), found = h("p", { class: "found", "aria-live": "polite" });
  // 条件を変えたら URL も書きかえ、ヘッダーの年度スイッチにも今の条件を引き継がせる
  const sync = () => { history.replaceState(null, "", hrefFind(st)); refreshChrome(); };
  const months = () => (st.all ? YEARS.flatMap((y) => Y[y.year].D.meta.months) : D.meta.months);
  const match = (m, e, k) => matchEntry(e, k, st.cat)
    && (!st.who || m.key === st.who)
    && (!st.from || (e[E.DATE] || "").slice(0, 7) >= st.from) && (!st.to || (e[E.DATE] || "9999").slice(0, 7) <= st.to)
    && (!st.min || e[E.AMT] >= Number(st.min)) && (!st.max || e[E.AMT] <= Number(st.max));
  const conds = () => [
    st.q && ["言葉「" + st.q + "」", () => { st.q = ""; input.value = ""; }],
    st.cat != null && ["項目：" + CATS[st.cat].name, () => { st.cat = null; paintChips(); desc(); }],
    st.who && ["人：" + (M.find((m) => m.key === st.who)?.name || st.who), () => { st.who = ""; whoSel.value = ""; }],
    (st.from || st.to) && ["期間", () => { st.from = st.to = ""; fromSel.value = toSel.value = ""; }],
    (st.min || st.max) && ["金額", () => { st.min = st.max = ""; amtSel.value = ""; }],
  ].filter(Boolean);
  const draw = () => {
    const k = norm(st.q);
    const src = st.all ? ALL : S.expenses;
    let rows = src.filter(([m, e]) => match(m, e, k));
    const total = rows.reduce((a, [, e]) => a + e[E.AMT], 0);
    const ledgerAll = st.all ? YEARS.reduce((a, y) => a + Y[y.year].S.ledgerSpent, 0) : S.ledgerSpent;
    const reportAll = st.all ? YEARS.reduce((a, y) => a + Y[y.year].S.spent, 0) : S.spent;
    if (st.sort === "amount") rows = [...rows].sort((a, b) => b[1][E.AMT] - a[1][E.AMT]);
    else rows = [...rows].sort((a, b) => (a[1][E.DATE] || "").localeCompare(b[1][E.DATE] || ""));
    const color = st.cat != null ? COLOR[st.cat] : "var(--seq)";
    const active = conds();
    fill(found, h("b", { class: "num" }, nf.format(rows.length)), "件・合計 ", h("b", { class: "num" }, yen(total)),
      rows.length ? h("button", { class: "linkish", type: "button", onclick: () => document.getElementById("find-list")?.scrollIntoView() }, "明細の一覧へ ↓") : null);
    fill(strip, YEARS.length > 1 ? h("div", { class: "card stack-v", style: { marginBottom: "18px" } },
      qHead(active.length ? "年度でどう変わった？" : "年度ごとの支出", "言葉と項目にあてはまる支出の件数と金額（年度をクリックで切りかえ）"),
      yearStrip(statsByYear(st.q, st.cat, st.who), { color, all: st.all, href: (y) => hrefFind({ ...st, all: false, from: "", to: "" }, y) }),
      h("p", { class: "tile-note" }, "棒の長さは「議員1人・1か月あたり」の金額です（令和5年度は11か月ぶんのため）。", st.from || st.to || st.min || st.max ? "期間・金額のしぼりこみは、この帯には反映していません。" : "")) : null);
    // 人ごとの集計（年度をまとめるときは同じ人を合算）
    const by = new Map();
    for (const [m, e] of rows) {
      const v = by.get(m.key) || { m, n: 0, sum: 0, per: 0 };
      v.n++; v.sum += e[E.AMT]; v.per += e[E.AMT] / m.headcount; v.m = m;
      by.set(m.key, v);
    }
    const ranked = [...by.values()].sort((a, b) => b.per - a.per);
    const max = Math.max(...ranked.map((v) => v.per), 1);
    const top = ranked.slice(0, 12);
    const carry = { q: st.q, cat: st.cat }; // その人のページへ、調べていた言葉と項目を引き継ぐ
    if (!rows.length) {
      // 0件のときは、何を外せば見つかるかをその場で試せるようにする
      const tryWithout = (undo) => () => { undo(); sync(); draw(); };
      // 回復の操作は年度の比較より上に置く（下に埋もれると気づけない）
      fill(out);
      fill(emptyBox, h("div", { class: "card empty-card", style: { marginBottom: "18px" } }, h("h3", { class: "q" }, "あてはまる支出が見つかりませんでした"),
        h("p", {}, st.all ? `${YEARS.length}年ぶんの会計帳簿をさがしましたが、いまの条件に合う明細はありません。` : `${yl(CUR)}の会計帳簿には、いまの条件に合う明細がありません。`),
        h("div", { class: "row" },
          active.map(([label, undo]) => h("button", { class: "btn small", type: "button", onclick: tryWithout(undo) }, `${label} を外す`)),
          !st.all && YEARS.length > 1 ? h("button", { class: "btn small", type: "button", onclick: () => { st.all = true; paintScope(); sync(); draw(); } }, `${YEARS.length}年ぶんでさがす`) : null,
          active.length > 1 ? h("button", { class: "btn small primary", type: "button", onclick: () => { active.forEach(([, undo]) => undo()); sync(); draw(); } }, "条件をすべて外す") : null),
        h("p", { class: "tile-note" }, "帳簿の書き方は人によって違います。「タクシー」が「交通費」と書かれていることもあるので、別の言葉でも試してみてください。")));
      return;
    }
    fill(emptyBox);
    fill(out,
      h("p", { class: "summary-line" }, h("span", { class: "chip solid", style: { marginRight: "8px" } }, st.all ? `${YEARS.length}年ぶん` : yl(CUR)),
        h("b", { class: "num" }, nf.format(rows.length)), "件・合計 ", h("b", { class: "num" }, yen(total)),
        h("span", { class: "muted", style: { fontWeight: 600, fontSize: "13px" } }, `（会計帳簿の集計。全体の ${pct(total / ledgerAll)}・${by.size}件の報告で計上）`)),
      !active.length && ledgerAll !== reportAll ? h("p", { class: "src", style: { marginTop: 0 } }, `この合計は会計帳簿の明細を1件ずつ足したものです。収支報告書の合計（${yen(reportAll)}）とは ${nf.format(Math.abs(ledgerAll - reportAll))}円の差があります。`,
        h("a", { href: `#/${CUR}/about?s=accuracy` }, "差がある報告と理由")) : null,
      h("div", { class: "card stack-v", style: { margin: "14px 0 20px" } },
        qHead("だれの報告に多い？", `1人あたりの金額が大きい順${ranked.length > 12 ? "（上位12件）" : ""}${st.all ? "・" + YEARS.length + "年ぶんの合計" : ""}`),
        h("div", { class: "hbars", style: { gap: "9px" } }, top.map((v) => {
          const row = h("div", { class: "hbar" }, h("div", { class: "name" }, h("a", { href: hrefM(v.m, st.all ? CUR : v.m.year, carry), title: `${v.m.name}のページで、この条件の明細を見る` }, v.m.name)),
            h("div", { class: "track" }, h("div", { class: "fill grow", style: { width: (v.per / max) * 100 + "%", background: color } })),
            h("div", { class: "val num", style: { fontSize: "14px" } }, yen(v.per), h("small", {}, `${nf.format(v.n)}件${v.m.headcount > 1 ? "・1人あたり" : ""}`)));
          tip(row.querySelector(".track"), () => [h("div", { class: "tt-head" }, v.m.name), h("b", {}, yen(v.sum)), `${nf.format(v.n)}件${v.m.headcount > 1 ? `・1人あたり ${yen(v.per)}` : ""}`]);
          return row;
        })),
        h("p", { class: "tile-note" }, "名前を押すと、その人のページで", h("strong", {}, "同じ言葉・項目にしぼった明細"), "が開きます。金額が多い・少ないこと自体は、良し悪しを意味しません。活動の仕方や、帳簿の書き方（まとめて書くか、細かく書くか）によっても変わります。"),
        tableView(["名前", "件数", "金額", "1人あたり"], ranked.map((v) => [v.m.name, nf.format(v.n), yen(v.sum), yen(v.per)]), "全員ぶんを表で見る")),
      h("div", { id: "find-list" }, ledgerTable(rows, { showWho: true, showYear: st.all, q: st.q, carry })));
  };
  const input = h("input", { type: "search", value: st.q, placeholder: "内容でさがす（例：タクシー、新聞、ポスティング）", "aria-label": "内容でさがす",
    oninput: (e) => { st.q = e.target.value.trim(); sync(); draw(); } });
  const chips = h("div", { class: "filters", role: "group", "aria-label": "支出項目でしぼりこむ" });
  const paintChips = () => chips.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b._key === st.cat)));
  const mk = (key, label) => { const b = h("button", { class: "fchip", type: "button", "aria-pressed": String(st.cat === key), onclick: () => { st.cat = key; paintChips(); sync(); draw(); desc(); } }, key != null ? dot(key) : null, label); b._key = key; return b; };
  chips.append(mk(null, "すべての項目"), ...ORDER.map((i) => mk(i, CATS[i].name)));
  const scope = h("div", { class: "seg-ctrl", role: "group", "aria-label": "さがす範囲" });
  const paintScope = () => { scope.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b._val === st.all))); fillMonths(); };
  const scopeBtn = (val, label) => { const b = h("button", { type: "button", "aria-pressed": String(st.all === val), onclick: () => { st.all = val; paintScope(); sync(); draw(); } }, label); b._val = val; return b; };
  scope.append(scopeBtn(false, yl(CUR) + "だけ"), scopeBtn(true, `${YEARS.length}年ぶんまとめて`));
  // 人・期間・金額でさらにしぼる
  const whoSel = h("select", { "aria-label": "人でしぼりこむ", onchange: (e) => { st.who = e.target.value; sync(); draw(); } },
    h("option", { value: "" }, "人：全員"), M.map((m) => h("option", { value: m.key, selected: st.who === m.key }, m.name)));
  const fromSel = h("select", { "aria-label": "期間のはじめ", onchange: (e) => { st.from = e.target.value; sync(); draw(); } });
  const toSel = h("select", { "aria-label": "期間のおわり", onchange: (e) => { st.to = e.target.value; sync(); draw(); } });
  const ymLabel = (ym) => `${ym.slice(0, 4)}年${Number(ym.slice(5))}月`;
  const fillMonths = () => {
    fill(fromSel, h("option", { value: "" }, "期間：はじめから"), months().map((ym) => h("option", { value: ym, selected: st.from === ym }, ymLabel(ym) + "から")));
    fill(toSel, h("option", { value: "" }, "おわりまで"), months().map((ym) => h("option", { value: ym, selected: st.to === ym }, ymLabel(ym) + "まで")));
  };
  fillMonths();
  const amtKey = `${st.min}${st.min || st.max ? "-" : ""}${st.max}`;
  const amtSel = h("select", { "aria-label": "金額でしぼりこむ", onchange: (e) => { const [a = "", b = ""] = e.target.value.split("-"); st.min = a; st.max = b; sync(); draw(); } },
    AMOUNT_PRESETS.map(([v, label]) => h("option", { value: v, selected: v === amtKey }, label)));
  const descBox = h("div", {});
  const desc = () => fill(descBox, st.cat == null ? null : h("div", { class: "bubble flat", style: { marginBottom: "14px" } }, h("strong", {}, CATS[st.cat].name, "とは："), CATS[st.cat].desc, h("span", { class: "muted" }, "（条例 別表より）")));
  desc(); draw();
  return h("div", {},
    h("section", { class: "page-head" }, h("div", { class: "wrap" },
      h("p", { class: "crumb" }, h("a", { href: hrefHome() }, "ホーム"), " › 使いみちでさがす"),
      h("h1", {}, "使いみちでさがす"),
      h("p", { class: "sub" }, `${yl(CUR)}は ${nf.format(S.expenses.length)}件、${YEARS.length}年ぶんあわせて ${nf.format(ALL.length)}件の支出を、言葉・項目・人・期間・金額でさがせます。`),
      h("div", { class: "toolbar", style: { marginTop: "18px", marginBottom: 0 } }, input,
        YEARS.length > 1 ? scope : null,
        h("select", { "aria-label": "並びかえ", onchange: (e) => { st.sort = e.target.value; sync(); draw(); } },
          h("option", { value: "amount", selected: st.sort === "amount" }, "金額が大きい順"), h("option", { value: "date", selected: st.sort === "date" }, "日付の順"))),
      h("div", { class: "toolbar narrow", style: { marginTop: "10px", marginBottom: 0 } }, whoSel, fromSel, toSel, amtSel),
      found,
      h("div", { class: "words", style: { marginTop: "12px" } }, WORDS.map((w) => h("button", { class: "word", type: "button", style: { fontSize: "13px", padding: "3px 12px" },
        onclick: () => { st.q = w; input.value = w; sync(); draw(); } }, w))))),
    h("section", { class: "block" }, h("div", { class: "wrap" }, chips, descBox, emptyBox, strip, out)));
}

// ---------- くらべる ----------
function viewCompare() {
  document.title = "くらべる｜せたがや 政務活動費まる見え";
  let mode = "amount", sortKey = "official", dir = -1;
  const box = h("div", {});
  const cols = [...ORDER];
  const value = (m, key) => key === "total" ? m.per : key === "rest" ? m.remainder / m.headcount : key === "rate" ? m.rate
    : mode === "amount" ? m.cats[key].amount / m.headcount : (m.total ? m.cats[key].amount / m.total : 0);
  const unit = (u) => h("small", { class: "unit-tag" }, `〈${u}〉`);
  const explain = h("p", { class: "src", style: { margin: "0 0 12px" } });
  const draw = () => {
    fill(explain, mode === "amount"
      ? "どの列も「1人あたり・千円」です（会派は所属議員数で割っています）。"
      : "項目の列は「その人の支出計を100%としたときの割合（%）」です。支出計と残余の列は、金額（1人あたり・千円）のままです。");
    let list = [...M];
    if (sortKey !== "official") list.sort((a, b) => dir * (value(a, sortKey) - value(b, sortKey)));
    const max = mode === "amount" ? Math.max(...M.flatMap((m) => cols.map((c) => value(m, c)))) : 1;
    const th = (key, label) => h("th", { class: "r" }, h("button", { type: "button", "aria-sort": sortKey === key ? (dir < 0 ? "descending" : "ascending") : null,
      onclick: () => { if (sortKey === key) dir = -dir; else { sortKey = key; dir = -1; } draw(); } }, label, sortKey === key ? (dir < 0 ? " ▼" : " ▲") : ""));
    const cell = (m, c) => {
      const v = value(m, c), f = Math.pow(v / max, mode === "amount" ? 0.6 : 1);
      const span = h("span", { class: "cell", style: { background: v > 0 ? `color-mix(in srgb, var(--seq) ${Math.round(6 + f * 94)}%, var(--surface))` : "transparent", color: f > 0.5 ? "#fff" : "var(--text)" } },
        v > 0 ? (mode === "amount" ? nf.format(Math.round(v / 1000)) : (v * 100).toFixed(0)) : "·");
      tip(span, () => [h("div", { class: "tt-head" }, `${m.name}・${CATS[c].name}`), h("b", {}, yen(m.cats[c].amount)),
        m.headcount > 1 ? ttRow(null, "1人あたり", yen(m.cats[c].amount / m.headcount)) : null, ttRow(null, "支出に占める割合", m.total ? pct(m.cats[c].amount / m.total) : "—")]);
      return h("td", {}, span);
    };
    fill(box, h("div", { class: "heat-wrap" }, h("table", { class: "heat" },
      h("thead", {}, h("tr", {}, h("th", {}, h("button", { type: "button", onclick: () => { sortKey = "official"; draw(); } }, "名前（区の公開順）")),
        th("total", ["支出計", unit("千円")]), cols.map((c) => th(c, [SHORT[c], unit(mode === "amount" ? "千円" : "%")])), th("rest", ["残余", unit("千円")]))),
      h("tbody", {}, list.map((m) => h("tr", {},
        h("td", {}, h("a", { href: hrefM(m) }, m.name), m.headcount > 1 ? h("span", { class: "muted", style: { fontSize: "11px" } }, ` ${m.headcount}人`) : null),
        h("td", {}, h("span", { class: "cell", style: { fontWeight: 800 } }, nf.format(Math.round(m.per / 1000)))),
        cols.map((c) => cell(m, c)),
        h("td", {}, h("span", { class: "cell" }, m.remainder ? nf.format(Math.round(m.remainder / m.headcount / 1000)) : "·"))))))));
  };
  const modeBtn = (key, label) => h("button", { type: "button", "aria-pressed": String(mode === key), onclick: (e) => {
    mode = key; e.currentTarget.parentNode.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === e.currentTarget))); draw(); } }, label);
  draw();
  return h("div", {},
    h("section", { class: "page-head" }, h("div", { class: "wrap" },
      h("p", { class: "crumb" }, h("a", { href: hrefHome() }, "ホーム"), " › くらべる"),
      h("h1", {}, "くらべる"),
      h("p", { class: "sub" }, `${yl(CUR)}の${M.length}件の報告を、支出項目ごとに一覧でくらべます。色が濃いほど金額（または割合）が大きいことを表します。`))),
    h("section", { class: "block" }, h("div", { class: "wrap" },
      h("div", { class: "toolbar", style: { marginBottom: "8px" } }, h("div", { class: "seg-ctrl", role: "group", "aria-label": "表示の切りかえ" }, modeBtn("amount", "金額でくらべる"), modeBtn("share", "割合でくらべる")),
        h("div", { class: "scale" }, "少ない", h("i"), "多い"), h("span", { class: "count" }, "見出しをクリックで並びかえ")),
      explain, box,
      h("p", { class: "src" }, "金額は収支報告書の集計です。金額が多い・少ないこと自体は、良し悪しを意味しません。"))));
}

// ---------- 3年のうつりかわり ----------
/** 年度ごとの「1人・1か月あたりの支出」を積み上げの横棒で並べる */
function overallYearRows() {
  const grant = D.meta.monthlyGrant;
  const max = Math.max(grant, ...YEARS.map((y) => Y[y.year].S.perPM)) * 1.04;
  return h("div", { class: "yrows" }, YEARS.map((y) => {
    const c = Y[y.year], cs = c.S;
    return h("a", { class: "yrow" + (y.year === CUR ? " on" : ""), href: hrefHome(y.year) },
      h("div", { class: "yl" }, y.label, h("small", {}, `${c.D.meta.grantMonths}か月ぶん`)),
      h("div", { class: "ytrack" },
        h("div", { class: "yfill", style: { width: (cs.perPM / max) * 100 + "%" } },
          segBar(ORDER.map((i) => ({ label: `${CATS[i].name}（1人・月あたり）`, value: cs.catPM[i], color: COLOR[i] })))),
        h("i", { class: "gline", style: { left: (grant / max) * 100 + "%" } })),
      h("div", { class: "yv num" }, yen(cs.perPM), h("small", {}, `使った割合 ${pct(cs.rate, 0)}`)));
  }));
}
const yearLegend = () => h("div", { class: "legend" }, h("span", { class: "item" }, h("i", { class: "gkey" }), "点線は交付額（月24万円）"),
  ORDER.filter((i) => YEARS.some((y) => Y[y.year].S.cat[i] > 0)).map((i) => h("span", { class: "item" }, dot(i), CATS[i].name)));

function tileYears() {
  return h("div", { class: "card tile w6" },
    qHead(`${YEARS.length}年でどう変わった？`, "議員1人・1か月あたりの支出額"),
    overallYearRows(), yearLegend(),
    h("div", { class: "row" }, h("a", { class: "btn primary", href: `#/${CUR}/trend` }, `${YEARS.length}年のうつりかわりをくわしく見る`)));
}

function viewTrend() {
  document.title = "年度のうつりかわり｜せたがや 政務活動費まる見え";
  const first = YEARS[0], last = YEARS[YEARS.length - 1];
  const span = `${first.label}〜${last.label}`;

  // A: 年度カード
  const cards = h("div", { class: "ycards" }, YEARS.map((y) => {
    const c = Y[y.year], cs = c.S, [v, u] = bigParts(cs.spent);
    return h("a", { class: "card pop ycard", href: hrefHome(y.year) },
      h("div", { class: "row between" }, h("strong", { style: { fontSize: "20px" } }, y.label), h("span", { class: "chip" }, c.D.meta.period)),
      h("div", {}, h("div", { class: "tile-note" }, "支出として計上された額"), h("div", { class: "big mid num" }, v, h("small", {}, u))),
      h("div", { class: "meter", role: "img", "aria-label": `交付額の ${pct(cs.rate)} を支出` }, h("i", { style: { width: Math.min(100, cs.rate * 100) + "%" } })),
      h("div", { class: "tile-note" }, `交付額 ${bigText(cs.income)} の ${pct(cs.rate, 0)}`, h("br"), `残余 ${bigText(cs.remainder)}・明細 ${nf.format(cs.expenses.length)}件`));
  }));

  // C: 支出項目ごとの小さなグラフ
  const minis = h("div", { class: "mini-grid" }, ORDER.map((i) => {
    const vals = YEARS.map((y) => Y[y.year].S.catPM[i]);
    const mx = Math.max(...vals, 1);
    const d = vals[vals.length - 1] - vals[0];
    const cols = h("div", { class: "mini-cols" }, YEARS.map((y, k) => {
      const col = h("div", { class: "mini-col" }, h("span", { class: "num" }, vals[k] >= 10000 ? (vals[k] / 10000).toFixed(1) + "万" : nf.format(Math.round(vals[k]))),
        h("i", { class: "rise", style: { height: Math.max(2, (vals[k] / mx) * 64) + "px", background: COLOR[i], animationDelay: k * 80 + "ms" } }),
        h("small", {}, rs(y)));
      tip(col, () => [h("div", { class: "tt-head" }, `${y.label}・${CATS[i].name}`), h("b", {}, yen(vals[k])), "議員1人・1か月あたり", ttRow(null, "年度の合計", yen(Y[y.year].S.cat[i]))]);
      return col;
    }));
    return h("a", { class: "mini", href: hrefFind({ cat: i }) }, h("div", { class: "row", style: { gap: "8px", flexWrap: "nowrap" } }, catIcon(i), h("strong", {}, CATS[i].name)), cols,
      h("div", { class: "tile-note" }, Math.abs(d) < 1 ? "ほぼ変わらず" : `${rs(first)}→${rs(last)}　${d > 0 ? "+" : "−"}${nf.format(Math.round(Math.abs(d)))}円/月`));
  }));

  // D: 人ごとの表
  const keys = [];
  for (const y of [...YEARS].reverse()) for (const m of Y[y.year].M) if (!keys.includes(m.key)) keys.push(m.key);
  const people = keys.map((key, order) => {
    const ms = YEARS.map((y) => byKey(y.year, key));
    const have = ms.filter(Boolean);
    return { key, order, ms, name: have[have.length - 1].name, change: ms[0] && ms[ms.length - 1] ? ms[ms.length - 1].perPM - ms[0].perPM : null };
  });
  const pmax = Math.max(...people.flatMap((p) => p.ms.map((m) => (m ? m.perPM : 0))), 1);
  let sortKey = "official", dir = -1;
  const tbox = h("div", {});
  const drawTable = () => {
    const list = [...people];
    if (sortKey === "change") list.sort((a, b) => dir * ((a.change ?? -Infinity) - (b.change ?? -Infinity)));
    else if (sortKey !== "official") list.sort((a, b) => dir * ((a.ms[sortKey]?.perPM ?? -1) - (b.ms[sortKey]?.perPM ?? -1)));
    const th = (key, label) => h("th", { class: "r" }, h("button", { type: "button", "aria-sort": sortKey === key ? (dir < 0 ? "descending" : "ascending") : null,
      onclick: () => { if (sortKey === key) dir = -dir; else { sortKey = key; dir = -1; } drawTable(); } }, label, sortKey === key ? (dir < 0 ? " ▼" : " ▲") : ""));
    fill(tbox, h("div", { class: "heat-wrap" }, h("table", { class: "heat ptable" },
      h("thead", {}, h("tr", {}, h("th", {}, h("button", { type: "button", onclick: () => { sortKey = "official"; drawTable(); } }, "名前（区の公開順）")),
        YEARS.map((y, k) => th(k, y.label)), th("change", `${rs(first)}→${rs(last)}の変化（円/月）`))),
      h("tbody", {}, list.map((p) => h("tr", {},
        h("td", {}, h("a", { href: hrefM(p.ms.filter(Boolean).pop(), CUR) }, p.name)),
        p.ms.map((m, k) => {
          if (!m) return h("td", {}, h("span", { class: "cell muted" }, "—"));
          const cell = h("a", { class: "cell barcell", href: hrefM(m), style: { "--w": (m.perPM / pmax) * 100 + "%" } }, yen(m.perPM));
          tip(cell, () => [h("div", { class: "tt-head" }, `${p.name}・${YEARS[k].label}`), h("b", {}, yen(m.perPM)), "1か月あたり" + (m.headcount > 1 ? "（議員1人あたり）" : ""),
            ttRow(null, "年度の合計", yen(m.total)), ttRow(null, "使った割合", pct(m.rate))]);
          return h("td", {}, cell);
        }),
        h("td", {}, h("span", { class: "cell" }, p.change == null ? "—" : Math.abs(p.change) < 1 ? "±0" : `${p.change > 0 ? "▲ +" : "▼ −"}${nf.format(Math.round(Math.abs(p.change)))}`))))))));
  };
  drawTable();

  // E: 言葉でくらべる
  let q = "タクシー";
  const wbox = h("div", {});
  const drawWord = () => {
    const st = statsByYear(q, null);
    fill(wbox, q ? yearStrip(st, { all: true, href: (y) => hrefFind({ q }, y) }) : h("p", { class: "empty" }, "言葉を入れてください。"),
      q ? h("p", { class: "tile-note", style: { marginTop: "8px" } }, `年度をクリックすると、その年度の「${q}」の明細が開きます。`) : null);
  };
  const winput = h("input", { type: "search", value: q, placeholder: "例：タクシー、新聞、ポスティング", "aria-label": "くらべる言葉", oninput: (e) => { q = e.target.value.trim(); drawWord(); } });
  drawWord();

  return h("div", {},
    h("section", { class: "page-head" }, h("div", { class: "wrap" },
      h("p", { class: "crumb" }, h("a", { href: hrefHome() }, "ホーム"), " › 年度のうつりかわり"),
      h("h1", {}, `${YEARS.length}年のうつりかわり`),
      h("p", { class: "sub" }, `${span}の政務活動費を、年度をまたいでくらべます。令和5年度だけ11か月ぶんなので、金額は「1か月あたり」にそろえています。`))),
    h("section", { class: "block" }, h("div", { class: "wrap" },
      qHead("年度ごとに、いくら使われた？", "支出計上額・交付額に対する割合・残余"), h("div", { style: { marginTop: "16px" } }, cards))),
    h("section", { class: "block", style: { paddingTop: 0 } }, h("div", { class: "wrap" },
      qHead("1か月の24万円、使いみちは変わった？", "議員1人・1か月あたりの支出額（全体の平均）"),
      h("div", { class: "card stack-v", style: { gap: "14px" } }, overallYearRows(), yearLegend(),
        tableView(["年度", "月あたり支出", ...ORDER.map((i) => SHORT[i])], YEARS.map((y) => [y.label, yen(Y[y.year].S.perPM), ...ORDER.map((i) => yen(Y[y.year].S.catPM[i]))]))))),
    h("section", { class: "block", style: { paddingTop: 0 } }, h("div", { class: "wrap" },
      qHead("増えた項目、減った項目は？", "支出項目別・議員1人1か月あたりの金額（たて軸は項目ごとにちがいます）"),
      h("div", { style: { marginTop: "16px" } }, minis))),
    h("section", { class: "block", style: { paddingTop: 0 } }, h("div", { class: "wrap" },
      qHead("この言葉、年度でどう変わった？", "会計帳簿の「内容」欄に出てくる言葉の件数と金額"),
      h("div", { class: "card stack-v", style: { gap: "12px" } },
        h("div", { class: "toolbar", style: { marginBottom: 0 } }, winput),
        h("div", { class: "words" }, WORDS.map((w) => h("button", { class: "word", type: "button", style: { fontSize: "13px", padding: "3px 12px" }, onclick: () => { q = w; winput.value = w; drawWord(); } }, w))),
        wbox))),
    h("section", { class: "block", style: { paddingTop: 0 } }, h("div", { class: "wrap" },
      qHead(`ひとりずつ、${YEARS.length}年をならべると？`, "1か月あたりの支出額（会派は議員1人あたり）・見出しをクリックで並びかえ"),
      h("div", { style: { marginTop: "16px" } }, tbox),
      h("p", { class: "src" }, "金額が増えた・減ったこと自体は、良し悪しを意味しません。名前や金額をクリックすると、その人のページが開きます。"))));
}

// ---------- このサイトについて ----------
function viewAbout() {
  document.title = "このサイトについて｜せたがや 政務活動費まる見え";
  const a = (href, text) => h("a", { href, target: "_blank", rel: "noopener" }, text);
  const nReports = YEARS.reduce((n, y) => n + Y[y.year].M.length, 0);
  return h("div", {},
    h("section", { class: "page-head" }, h("div", { class: "wrap" },
      h("p", { class: "crumb" }, h("a", { href: hrefHome() }, "ホーム"), " › このサイトについて"),
      h("h1", {}, "このサイトについて"))),
    h("section", { class: "block" }, h("div", { class: "wrap prose" },
      h("h2", {}, "何のためのサイト？"),
      h("p", {}, "世田谷区議会の政務活動費について、「この人は何に使っているのだろう」と気になった区民が、公開資料を自分の目で確かめやすくするためのサイトです。評価やランキングをつけることが目的ではありません。"),
      h("p", {}, h("strong", {}, "世田谷区・世田谷区議会の公式サイトではありません。")),
      h("h2", {}, "もとの資料"),
      h("ul", {},
        YEARS.map((y) => h("li", {}, a(Y[y.year].D.meta.sourcePage, `政務活動費収支報告（${y.label}分）`), `｜世田谷区議会。対象期間は${Y[y.year].D.meta.period}。`)),
        h("li", {}, "いずれも、収支報告書・会計帳簿・領収書その他の証拠書類が、会派・議員ごとにPDFで公開されています。"),
        h("li", {}, a(D.meta.ordinanceUrl, "世田谷区政務活動費の交付に関する条例"), "、", a(D.meta.overviewUrl, "政務活動費の概要"), "｜制度の説明と支出項目の定義。"),
        h("li", {}, `資料の確認日：${D.meta.sourceCheckedAt}`)),
      h("h2", {}, "データの作り方"),
      h("ol", {},
        h("li", {}, `${YEARS.length}年度ぶん・のべ${nReports}件の報告について、収支報告書と会計帳簿のPDFを取得。いずれもスキャン画像のため、文字認識（OCR）で読み取りました。`),
        h("li", {}, "読み違いを減らすため、解像度などを変えて複数回読み取り、欄ごとに多数決を取っています。"),
        h("li", {}, "会計帳簿には「受・払・残」の欄があります。「残 ＝ 前の行の残 ＋ 受 − 払」が成り立つかを全行で検算し、合わない行は読み直しています。"),
        h("li", {}, "最後に、会計帳簿を支出項目ごとに集計し、収支報告書の金額と突き合わせています。")),
      h("h2", { id: "accuracy" }, "どのくらい正確？"),
      h("p", {}, "このサイトには、2つの集計があります。", h("strong", {}, "収支報告書の集計"), "（議員・会派が議長に出した報告書の金額。ホームや人ごとの金額はこちら）と、",
        h("strong", {}, "会計帳簿の集計"), "（帳簿の明細を1件ずつ足した金額。「使いみちでさがす」や明細の合計はこちら）です。ほとんどの報告で両者は1円単位で一致しますが、一致しない報告があるため、全体の合計にも差が出ます。"),
      h("div", { class: "table-scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["年度", "収支報告書の集計", "会計帳簿の集計", "差"].map((t, i) => h("th", { class: i ? "r" : "" }, t)))),
        h("tbody", {}, YEARS.map((y) => { const cs = Y[y.year].S, d = cs.ledgerSpent - cs.spent; return h("tr", {}, h("td", {}, y.label), h("td", { class: "r" }, yen(cs.spent)), h("td", { class: "r" }, yen(cs.ledgerSpent)), h("td", { class: "r" }, d ? (d > 0 ? "+" : "−") + nf.format(Math.abs(d)) + "円" : "なし")); })))),
      h("p", {}, h("strong", {}, "差がある報告（帳簿−報告書）")),
      h("ul", {}, YEARS.flatMap((y) => Y[y.year].M.filter((m) => m.check.status !== "exact").map((m) => {
        const d = m.ledgerSpent - m.total;
        return h("li", {}, y.label, "・", h("a", { href: hrefM(m) }, m.name), `：${d > 0 ? "+" : d < 0 ? "−" : "±"}${nf.format(Math.abs(d))}円。`,
          m.check.status === "rounding" ? "原本の端数処理によるとみられる数円の差です（推測）。" : (m.check.note || "原本の会計帳簿と収支報告書の金額に差があります。"));
      }))),
      h("ul", {},
        YEARS.map((y) => {
          const c = Y[y.year], ex = c.M.filter((m) => m.check.status === "exact").length, ro = c.M.filter((m) => m.check.status === "rounding"), ng = c.M.filter((m) => m.check.status === "mismatch");
          const fl = c.S.expenses.filter(([, e]) => e[E.FLAGS].includes("b")).length, tx = c.S.expenses.filter(([, e]) => e[E.FLAGS].includes("t")).length;
          return h("li", {}, h("strong", {}, `${y.label}：${c.M.length}件中${ex}件`), "は、会計帳簿の集計が収支報告書の項目別金額と1円単位で一致。",
            ro.length ? `${ro.length}件（${ro.map((m) => m.name).join("、")}）は、原本の会計帳簿にある端数処理による数円の差。` : "",
            ng.length ? `${ng.length}件（${ng.map((m) => m.name).join("、")}）は、会計帳簿の集計と収支報告書の金額に差があります（その人のページに内訳を表示）。` : "",
            `残高の差から金額を求めた行が${fl}行、文字の読み取りに不安がある行が${tx}行（明細${nf.format(c.S.expenses.length)}行のうち）。`);
        }),
        h("li", {}, "原本の会計帳簿に、表示されている金額の足し引きと残高が1〜2円合わない行があります。按分計算の端数処理によるものとみられます（推測）。これは読み取りの誤りではないため直さず、「原本に端数ずれ」と表示しています。"),
        h("li", {}, "「内容」やメモ欄の文字には、読み取りの誤りが残っている場合があります。日付が読み取りにくい行は、前後の並びから推定し「日付は推定」と表示しています。"),
        h("li", {}, "機械が読み取った文字に手を加えた行は、手の加え方を区別して示しています。「原本を見て文字を修正」は原本の画像を目で確認した行、「表記を補正」は崩れやすい語（半角カナなど）を原本で確認済みの表記に置きかえた行、「欄の外の文字を除去」は表の罫線やとなりの欄の文字（例：「m 請願・陳情」の m）を除いた行、「No.は前後から推定」は領収書等No.を前後の行の番号から当てはめた行です。いずれも、機械が読み取ったままの文字を行の中で確認できます。"),
        h("li", {}, "読み違いとみられる形（記号がまじる、先頭の文字が欠けている、など）が残っている行は、言葉を推測で書きかえず、「文字の読み取りに不安あり」と表示して会計帳簿の該当ページへ案内しています。"),
        h("li", {}, reportNotesLine())),
      h("h2", { id: "receipts" }, "領収書のページについて"),
      h("ul", {},
        h("li", {}, "明細の1行ごとに、会計帳簿PDFの該当ページを開けます（すべての年度）。"),
        YEARS.some((y) => Y[y.year].M.some((m) => m.files.receiptMap))
          ? [h("li", {}, `${YEARS.filter((y) => Y[y.year].M.some((m) => m.files.receiptMap)).map((y) => y.label).join("・")}は、領収書PDFのページも割り出しています。領収書に印字された金額と日付を読み取り、帳簿の金額・日付と突き合わせる方法です。`,
            (() => { const ms = YEARS.flatMap((y) => Y[y.year].M.filter((m) => m.files.receiptMap)); const sum = (k) => ms.reduce((n, m) => n + (m.files.receiptMap[k] || 0), 0);
              return `番号つきの明細${nf.format(sum("numbered"))}件のうち、金額が一致したページが見つかったのは${nf.format(sum("matched"))}件、按分前の金額（領収書の金額×割合）で一致したのは${nf.format(sum("ratio"))}件、領収書に書かれた番号で見つかったのは${nf.format(sum("label"))}件です。`; })()),
            h("li", {}, "まず「金額と日付の両方が、同じ領収書の中で合うページが1つだけ」の行を確定します。残りの行は、番号順に綴じられている綴りに限り、確定した行の並びを手がかりに対応づけます。そのうえで、裏づけ（日付、番号、ほかのページにない金額、前後の行にはさまれている）がある行だけにページを示します。"),
            h("li", {}, "毎月同じ金額が出る支出（新聞代、通信費、サブスクリプションなど）は、別の月の明細にも同じ金額が載っていることがあるため、金額が合うだけではページを示しません。"),
            h("li", {}, `領収書の番号がはっきり書かれていて機械でも読める綴り（${YEARS.flatMap((y) => Y[y.year].M.filter((m) => m.files.receiptMap?.byLabel)).length}件の報告）では、番号も手がかりにしています。番号の順にページが並び、金額と日付で確定した行とも合っていることを確かめられた場合に限ります（ページに印字された画像の通し番号を、領収書の番号と取り違えないため）。`),
            h("li", {}, `番号順に綴じられていない綴り（${YEARS.flatMap((y) => Y[y.year].M.filter((m) => m.files.receiptMap && !m.files.receiptMap.reliable)).length}件の報告）では、行ごとに確かめられたものだけにページを示しています。`),
            h("li", {}, "裏づけが足りない行は、前後の領収書や日付から推定したページ（「付近」「〜」）を示すか、領収書PDFを先頭から開きます。同じ日に同じ金額の領収書が複数ある場合は、別の領収書のページが開くことがあります。")] : null,
        YEARS.every((y) => Y[y.year].M.some((m) => m.files.receiptMap)) ? null
          : h("li", {}, "それ以外の年度は、領収書PDFが先頭から開きます。「領収書等No.」を手がかりに探してください。")),
      ROSTER ? [h("h2", { id: "roster" }, "会派と所属議員について"),
        h("p", {}, "会派名と所属議員は、", ext(ROSTER.source, `世田谷区議会「${ROSTER.title}」`), `（${ROSTER.asOf.replace(/-/g, "/")}現在）によります。過去の年度の途中で会派の異動があった場合は反映していません。`),
        h("p", {}, "政務活動費を会派でまとめて受け取っているのは、公明党・日本共産党・生活者ネットワークの3会派です。それ以外の議員は、会派に所属していても個人で受け取り、個人で報告しています。")] : null,
      h("h2", {}, "数字を見るときの注意"),
      h("ul", {},
        h("li", {}, h("strong", {}, "政務活動費は、政治資金とは別の制度です。"), "政治団体の収入・支出（政治資金収支報告書）は、このサイトでは扱っていません。"),
        h("li", {}, "金額が多い・少ない、増えた・減ったこと自体は、良し悪しを意味しません。支出の意味は、帳簿の記載だけでは判断できないことがあります。"),
        h("li", {}, "会派（公明党、日本共産党、生活者ネットワーク）は、所属議員の人数ぶんをまとめて報告しています。くらべるときは1人あたりに直しています。"),
        h("li", {}, "令和5年度の交付額は 月24万円 × 11か月（2023年5月〜2024年3月）ぶんです。2023年4月に区議会議員選挙があり、任期の切りかわりにあたるためとみられます（推測）。このため、年度をまたいでくらべるときは「1か月あたり」の金額にそろえています。"),
        h("li", {}, "月別のグラフは会計帳簿の日付で集計しています。年度末にまとめて記帳される支出があるため、3月が大きくなることがあります。"),
        h("li", {}, "収支報告書の「残余」は使い残した額です。条例第12条により、区長は残余の返還を命じることができます。実際の返還の手続きや時期は、このサイトでは確認していません。"),
        h("li", {}, "支出が交付額を超えた場合、収支報告書の残余は0円になります。超えた分は政務活動費からは支払われません。")),
      h("h2", {}, "デザインについて"),
      h("p", {}, "国内のWebデザインギャラリー3つから参考サイトを選び、次の要素を取り入れています。"),
      h("ul", {},
        h("li", {}, a("https://circus-agent.jp/job-listing/100k", "circusAGENT 求人10万件突破特設サイト"), "（Web Design Clip 掲載）：タイルを並べた「数字で見る」、大きな数字と小さな単位、追従するセクション名。"),
        h("li", {}, a("https://facts.city.fukuoka.lg.jp/", "Fukuoka Facts"), "（SANKOU! 掲載）：問いかけと正式な統計名を組にした見出し、項目ごとの色分け、出典と更新日の明記。"),
        h("li", {}, a("https://info.monex.co.jp/introduction/", "マネックス証券 投資がはじめての方へ"), "（MUUUUU.ORG 掲載）：話し言葉の説明、1色と黒い線の絵、吹き出し。")),
      h("p", {}, "グラフの色は、色の見え方の多様性に配慮したパレットを使い、色だけに頼らないよう項目名と表を併記しています。"))));
}

function viewNotFound() {
  return h("section", { class: "block" }, h("div", { class: "wrap" }, h("p", { class: "empty" }, "ページが見つかりませんでした。", h("br"), h("a", { href: hrefHome() }, "ホームへもどる"))));
}

// ---------- ルーティング ----------
// 形: #/<年度>/<ページ>  例: #/r7/ , #/r6/m/青空こうじ , #/r7/find?q=タクシー , #/r7/trend
const HOME_ANCHORS = ["people", "numbers", "what", "rules", "data"];
let navByLink = false, lastNav = "home";
/** 描画のあとに実行する（裏のタブでは requestAnimationFrame が止まるので、その場合はすぐ実行） */
const afterPaint = (fn) => (document.hidden ? setTimeout(fn, 0) : requestAnimationFrame(fn));
const scrollPos = new Map(); // 画面ごとのスクロール位置（「戻る」で元の場所に戻すため）
history.scrollRestoration = "manual";
addEventListener("scroll", () => { scrollPos.set(location.hash, scrollY); }, { passive: true });
document.addEventListener("click", (e) => { if (e.target.closest?.('a[href^="#/"]')) navByLink = true; }, true);

function parseHash() {
  const raw = location.hash.replace(/^#/, "") || "/";
  const [path, query = ""] = raw.split("?");
  const seg = path.split("/").filter(Boolean);
  let year = CUR || YEARS[YEARS.length - 1].year;
  if (seg.length && Y[seg[0]]) year = seg.shift();
  return { year, rest: "/" + seg.join("/"), query };
}
/** メニューと年度スイッチを、いまの年度・いまのページ・いまの条件を保ったリンクにする */
function refreshChrome() {
  const { rest, query } = parseHash();
  const navPath = { home: "", people: "people", find: "find", compare: "compare", trend: "trend", about: "about" };
  document.querySelectorAll(".site-nav a").forEach((a) => {
    a.href = `#/${CUR}/${navPath[a.dataset.nav]}`;
    a.dataset.nav === lastNav ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
  });
  document.querySelector(".brand").href = hrefHome();
  // 年度だけを変える。検索語や項目はそのまま引き継ぐ（行の指定 e と期間は年度ごとに違うので外す）
  const p = new URLSearchParams(query);
  ["e", "from", "to"].forEach((k) => p.delete(k));
  const q = p.toString();
  const sw = document.getElementById("yearSwitch");
  fill(sw, h("span", { class: "ys-label" }, "年度"), YEARS.map((y) => h("a", { href: `#/${y.year}${rest}${q ? "?" + q : ""}`,
    "aria-current": y.year === CUR ? "true" : null, title: `${y.label}に切りかえ（いまの条件はそのまま）` }, rs(y))));
  sw.hidden = YEARS.length < 2;
}
function route() {
  // 「#app」など、このサイトの画面を表さないハッシュでは画面を切りかえない
  if (location.hash && !location.hash.startsWith("#/") && CUR) return;
  const { year, rest, query } = parseHash();
  setYear(year);
  const params = new URLSearchParams(query);
  const app = document.getElementById("app");
  let view, nav = "home", after = null;
  document.title = `せたがや 政務活動費まる見え｜${yl(CUR)}`;
  const mm = rest.match(/^\/m\/(.+)$/);
  const anchor = rest.slice(1);
  if (mm) { view = viewMember(decodeURIComponent(mm[1]), params); nav = "people"; }
  else if (rest === "/find") { view = viewFind(params); nav = "find"; }
  else if (rest === "/compare") { view = viewCompare(); nav = "compare"; }
  else if (rest === "/trend") { view = viewTrend(); nav = "trend"; }
  else if (rest === "/about") { view = viewAbout(); nav = "about"; if (params.get("s")) after = () => document.getElementById(params.get("s"))?.scrollIntoView({ behavior: "instant" }); }
  else if (HOME_ANCHORS.includes(anchor)) { view = viewHome(); nav = anchor === "people" ? "people" : "home"; after = () => document.getElementById(anchor)?.scrollIntoView({ behavior: "instant" }); }
  else if (rest === "/") view = viewHome();
  else view = viewNotFound();
  tipEl.hidden = true;
  if (infoDlg.open) infoDlg.close();
  fill(app, view);
  lastNav = nav;
  refreshChrome();
  // リンクで来たときは先頭（または指定の場所）から。ブラウザの「戻る」「進む」で来たときは元の位置へ
  const back = !navByLink ? scrollPos.get(location.hash) : null;
  navByLink = false;
  afterPaint(() => {
    if (back != null) scrollTo({ top: back, behavior: "instant" });
    else if (view._after) view._after();
    else if (after) after();
    else scrollTo({ top: 0, behavior: "instant" });
  });
}

// 「本文へスキップ」: 画面は切りかえず、いまのページの本文にフォーカスを移す
document.querySelector(".skip").addEventListener("click", (e) => {
  e.preventDefault();
  const app = document.getElementById("app");
  app.focus({ preventScroll: true });
  app.scrollIntoView();
});
// ヘッダーの高さ（折り返すと変わる）を、目次の追従位置に使う
const syncHeaderHeight = () => document.documentElement.style.setProperty("--hh", document.querySelector(".site-header").offsetHeight + "px");
addEventListener("resize", syncHeaderHeight);

fetch("data/index.json").then((r) => r.json()).then(async (idx) => {
  const datas = await Promise.all(idx.years.map((y) => fetch("data/" + y.file).then((r) => r.json())));
  YEARS = idx.years;
  datas.forEach((d) => { Y[d.meta.year] = prepare(d); });
  ALL = YEARS.flatMap((y) => Y[y.year].S.expenses);
  attachRoster(idx.roster);
  addEventListener("hashchange", route);
  route();
  syncHeaderHeight();
}).catch((err) => {
  fill(document.getElementById("app"), h("p", { class: "loading" }, "データを読み込めませんでした。" + err.message));
});
