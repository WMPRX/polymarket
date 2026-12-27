"use strict";
const $ = s => document.querySelector(s), NS = "http://www.w3.org/2000/svg";
const el = (t, a = {}, ...c) => { const e = document.createElement(t); for (const k in a) k === "class" ? e.className = a[k] : k.startsWith("on") ? e.addEventListener(k.slice(2), a[k]) : a[k] === false || a[k] == null ? 0 : e.setAttribute(k, a[k]); e.append(...c.filter(x => x != null)); return e; };
const sv = (t, a = {}, txt) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (txt != null) e.textContent = txt; return e; };
const pct = v => v == null ? "–" : "%" + Math.round(v * 100), cent = v => (v * 100).toLocaleString("tr-TR", { maximumFractionDigits: 1 }) + " sent";
const usd = v => v.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " $", sgn = v => (v > 0 ? "+" : v < 0 ? "−" : "") + usd(Math.abs(v));
const D = t => new Date(t * 1000), saat = t => D(t).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
const gun = t => { const d = D(t), n = new Date(), y = new Date(n); y.setDate(n.getDate() + 1); return d.toDateString() === n.toDateString() ? "bugün" : d.toDateString() === y.toDateString() ? "yarın" : d.toLocaleDateString("tr-TR", { day: "numeric", month: "long", weekday: "short" }); };
const LIG = { epl: "Premier League", lal: "La Liga", bun: "Bundesliga", sea: "Serie A", fl1: "Ligue 1" };
const ad = s => (s || "").replace(/\s+(FC|AFC|CF)$/, "").replace(/^(FC|AFC)\s+/, "");
let S = null, pick = {}, chosen = null, series = {}, timer = 0, busy = false;

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Panel": "1" }, body: JSON.stringify(body) });
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("giriş gerekli"); }
  return r;
}
function showLogin() { $("#app").hidden = true; $("#login").hidden = false; $("#pw").focus(); }

$("#login").addEventListener("submit", async e => {
  e.preventDefault(); const err = $("#login-err"); err.textContent = "";
  try {
    const r = await api("/api/login", { password: $("#pw").value });
    if (r.ok) { $("#pw").value = ""; load(); }
    else err.textContent = r.status === 429 ? "Çok fazla yanlış deneme. 15 dakika sonra tekrar dene." : "Şifre yanlış.";
  } catch { err.textContent = "Sunucuya ulaşılamadı."; }
});

async function load() {
  clearTimeout(timer);
  if (!document.hidden && !busy) {
    busy = true;
    try {
      const r = await api("/api/state"); if (!r.ok) throw new Error("sunucu");
      S = await r.json(); $("#login").hidden = true; $("#app").hidden = false; render(); await charts();
    } catch (e) { if (!$("#app").hidden) warn("Panele ulaşılamıyor. Yeniden deneniyor; ekrandaki bilgiler eski olabilir."); else if ($("#login").hidden) showLogin(); }
    busy = false;
  }
  if ($("#login").hidden) { clearTimeout(timer); timer = setTimeout(load, 10000); }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && $("#login").hidden) load(); });
const warn = t => { const u = $("#uyari"); u.hidden = !t; if (u.textContent !== t) u.textContent = t || ""; };

function render() {
  const live = S.matches.filter(m => m.state === "in"), st = !S.alive ? ["Yanıt vermiyor", "--kotu", "M2 2 10 10M10 2 2 10"] : S.paused ? ["Duraklatıldı, kayıt sürüyor", "--ikincil", "M4 2V10M8 2V10"] : ["Çalışıyor, sanal para", "--iyi", "M2 6.5 5 9.5 10 3"];
  const ic = sv("svg", { width: 12, height: 12, "aria-hidden": "true" }), pa = sv("path", { d: st[2], fill: "none", "stroke-width": 2, "stroke-linecap": "round" }); pa.style.stroke = `var(${st[1]})`; ic.append(pa);
  $("#durum").replaceChildren(ic, st[0]);
  const pb = $("#pause"); pb.textContent = S.paused ? "Devam ettir" : "Duraklat"; pb.className = S.paused ? "ana" : "";
  warn(!S.alive ? (S.seen ? `Bot ${gun(S.seen)} ${saat(S.seen)} saatinden beri veri yazmıyor. Sunucuda bot konteynerini kontrol et.` : "Bot henüz veri yazmadı. Yeni başlatıldıysa bir dakika bekle.") : S.feed_ok === false && live.length ? "Polymarket fiyat akışı kesik. Bot yeniden bağlanana kadar işlem yapmaz." : "");
  sahne(live); kasa(); islemler(); siradaki(); gecmis();
  $("#log").replaceChildren(...S.log.map(l => el("li", {}, el("time", {}, `${D(l.ts).toLocaleDateString("tr-TR", { day: "2-digit", month: "2-digit" })} ${saat(l.ts)}`), (l.match ? l.match + ": " : "") + l.msg)));
}

const sonuc = m => [ad(m.home), "Beraberlik", ad(m.away)];
function sahne(live) {
  const root = $("#sahne"); let list = live;
  if (chosen) { const p = S.past.find(x => x.id === chosen) || S.matches.find(x => x.id === chosen); list = p ? [{ ...p, past: p.state === undefined || p.state === "post" }] : live; }
  const key = JSON.stringify(list.map(m => m.id)) + chosen;
  if (!list.length) return bos(root);
  if (root.dataset.key !== key) { root.dataset.key = key; root.replaceChildren(...(chosen ? [el("button", { type: "button", class: "sade", onclick: () => { chosen = null; render(); charts(); } }, "Canlı görünüme dön")] : []), ...list.map(m => el("article", { class: "mac", "data-id": m.id }, el("div", { class: "ust" }), el("div", { class: "alt" })))); }
  list.forEach((m, i) => {
    const box = root.querySelectorAll(".mac")[i], sc = m.score, n = sonuc(m);
    const top = [el("div", { class: "skor" }, el("div", { class: "takim" }, n[0]), el("div", { class: "sayi" }, sc ? `${sc[0]}–${sc[1]}` : "–"), el("div", { class: "takim" }, n[2])),
      el("p", { class: "dk" }, m.past ? `${gun(m.ko)}, maç bitti` : /HALFTIME/.test(m.status || "") ? "Devre arası" : `Dakika ${(m.clock || "–").replace(/'/g, "")}`)];
    if (!m.past) {
      const rows = n.map((x, k) => { const [b, a] = m.quotes[k], mid = b != null && a != null ? (a + b) / 2 : null, p = m.p && m.p[k], f = p != null && mid != null ? Math.round(p * 100) - Math.round(mid * 100) : null;
        return el("tr", {}, el("td", {}, x), el("td", {}, el("b", {}, pct(p))), el("td", {}, el("b", {}, pct(mid))), el("td", {}, f == null ? "–" : (f > 0 ? "+" : f < 0 ? "−" : "") + Math.abs(f))); });
      top.push(el("table", {}, el("thead", {}, el("tr", {}, ...["Sonuç", "Model", "Piyasa", "Fark (puan)"].map(x => el("th", { scope: "col" }, x)))), el("tbody", {}, ...rows)), el("p", { class: "neden" }, "Yeni işlem yok: ", el("b", {}, m.why)));
    }
    box.querySelector(".ust").replaceChildren(...top);
  });
}
function bos(root) {
  root.dataset.key = "bos"; const n = [...S.matches.filter(m => m.state === "pre"), ...S.upcoming.matches].filter(m => m.ko > S.now - 900).sort((a, b) => a.ko - b.ko)[0];
  if (!n) return root.replaceChildren(el("article", { class: "mac" }, el("p", {}, S.upcoming.ts ? "Önümüzdeki 7 günde Polymarket'te açılmış maç yok. Yeni maçlar açılınca burada görünür." : S.upcoming.error ? "Fikstür alınamadı. İki dakika sonra yeniden denenecek." : "Fikstür yükleniyor.")));
  const s = n.ko - S.now, k = s <= 0 ? "başlamak üzere" : s < 3600 ? `${Math.ceil(s / 60)} dakika sonra` : s < 172800 ? `${Math.floor(s / 3600)} saat ${Math.floor(s % 3600 / 60)} dakika sonra` : `${Math.floor(s / 86400)} gün sonra`;
  root.replaceChildren(el("article", { class: "mac" }, el("div", { class: "skor" }, el("div", { class: "takim" }, ad(n.home)), el("div", { class: "sayi saat" }, saat(n.ko)), el("div", { class: "takim" }, ad(n.away))),
    el("p", { class: "dk" }, `Sıradaki maç ${gun(n.ko)}, ${k}`), el("p", { class: "not" }, "Şu an canlı maç yok. Bot maçtan yarım saat önce izlemeye kendisi başlar; canlı skor ve olasılıklar burada görünür.")));
}
function kasa() {
  const s = S.summary, e = s.edge;
  $("#kasa").replaceChildren(el("p", { class: "kasa-s" }, usd(s.equity)), el("p", {}, s.closed ? el("span", { class: s.pnl < 0 ? "eksi" : "artı" }, sgn(s.pnl)) : "Henüz sonuçlanan işlem yok", s.closed ? `, ${s.closed} sonuçlanan işlem` : ""),
    el("p", { class: "not" }, e && e.ok ? `Fiyat avantajı umut verici: hisse başına ${cent(e.cent / 100)} (±${cent(e.pm / 100)}). Karar için sonuçları birlikte inceleyelim.` : `Avantaj kanıtlanmadı${e ? ` (${e.n} ölçüm)` : ""}. En az 200 işlem birikmeden kâr ya da zarar bir şey göstermez; gerçek para kullanma.`));
}
function islemler() {
  $("#islemler").replaceChildren(S.positions.length ? el("ul", { class: "liste" }, ...S.positions.slice(0, 20).map(p => {
    const t = p.k === 1 ? (p.side === "YES" ? "Beraberlik" : "Beraberlik olmaz") : ad(p.k === 0 ? p.home : p.away) + (p.side === "YES" ? " kazanır" : " kazanmaz");
    return el("li", {}, el("span", {}, t, el("small", {}, `${ad(p.home)} – ${ad(p.away)}, ${gun(p.ts)} ${saat(p.ts)}`), el("small", {}, `${p.shares.toLocaleString("tr-TR", { maximumFractionDigits: 1 })} hisse, ${cent(p.price)}; tahmin ${pct(p.q)}`)),
      el("span", { class: "sag" }, p.pnl == null ? "Açık" : el("span", { class: p.pnl < 0 ? "eksi" : "artı" }, sgn(p.pnl)), el("small", {}, usd(p.shares * p.price + p.fee) + " yatırıldı"))); })) : el("p", { class: "not" }, "Henüz işlem yok. Geçmiş testte bot 4–5 maçta bir işlem açtı."));
}
function siradaki() {
  const u = S.upcoming.matches.filter(m => m.ko > S.now).slice(0, 10);
  $("#siradaki").replaceChildren(u.length ? el("ul", { class: "liste" }, ...u.map(m => el("li", {}, el("span", {}, `${ad(m.home)} – ${ad(m.away)}`, el("small", {}, LIG[m.league] || "")), el("span", { class: "sag" }, saat(m.ko), el("small", {}, gun(m.ko)))))) : el("p", { class: "not" }, S.upcoming.ts ? "Açılmış maç yok." : S.upcoming.error ? "Fikstür alınamadı, yeniden denenecek." : "Yükleniyor."));
}
function gecmis() {
  $("#gecmis").replaceChildren(S.past.length ? el("ul", { class: "liste" }, ...S.past.slice(0, 15).map(m => el("li", {}, el("button", { type: "button", onclick: () => { chosen = m.id; render(); charts(); $("#sahne").scrollIntoView({ block: "start" }); } }, el("span", {}, `${ad(m.home)} – ${ad(m.away)}`), el("span", { class: "sag" }, (m.score ? m.score.join("–") + ", " : "") + gun(m.ko)))))) : el("p", { class: "not" }, "İlk maçtan sonra burada listelenir; seçince olasılık grafiği açılır."));
}

async function charts() {
  for (const box of document.querySelectorAll(".mac[data-id]")) {
    const id = box.dataset.id, old = series[id], past = S.past.some(m => m.id === id);
    if (!old || (!past && Date.now() - old.at > 30000)) { try { const r = await api("/api/match?id=" + encodeURIComponent(id)); if (!r.ok) throw 0; series[id] = { ...await r.json(), at: Date.now() }; } catch { continue; } }
    else if (box.dataset.drawn) continue;
    draw(box, id);
  }
}
function minute(s, t) { let r = null; for (const c of s.clock) { if (c[0] > t + 59) break; r = c; } return r && t - r[0] > 240 ? null : r; }
function draw(box, id) {
  const s = series[id], m = S.matches.find(x => x.id === id) || S.past.find(x => x.id === id); if (!m) return; box.dataset.drawn = 1;
  const k = pick[id] ?? 0, n = sonuc(m), alt = box.querySelector(".alt"), acik = alt.querySelector("details")?.open;
  if (s.points.length < 2) return alt.replaceChildren(el("p", { class: "not" }, "Grafik için veri toplanıyor."));
  const W = Math.max(280, box.querySelector(".ust").clientWidth), H = 230, L = 46, R = 10, T = 26, B = 24, x0 = s.points[0][0], x1 = Math.max(s.points.at(-1)[0], x0 + 600), X = t => L + (t - x0) / (x1 - x0) * (W - L - R), Y = v => T + (1 - v) * (H - T - B);
  const g = sv("svg", { viewBox: `0 0 ${W} ${H}`, height: H, role: "img", "aria-label": `${n[k]} olasılığı: model ve piyasa` });
  const h1 = s.clock.filter(c => c[1] === 1).at(-1), h2 = s.clock.find(c => c[1] === 2);
  if (h1 && h2 && h2[0] - h1[0] > 300) g.append(sv("rect", { class: "ara", x: X(h1[0] + 60), y: T, width: Math.max(0, X(h2[0]) - X(h1[0] + 60)), height: H - T - B }));
  for (const v of [0, .5, 1]) g.append(sv("line", { class: "izgara", x1: L, x2: W - R, y1: Y(v), y2: Y(v) }), sv("text", { x: L - 6, y: Y(v) + 4, "text-anchor": "end" }, "%" + v * 100));
  let last = -99; for (const [h, d] of [[1, 15], [1, 30], [2, 0], [2, 15], [2, 30], [2, 45]]) { const c = s.clock.find(c => c[1] === h && c[2] >= d && c[2] < d + 4), q = c && X(c[0]); if (c && q >= L && q <= W - R && q - last > 34) { g.append(sv("text", { x: Math.min(q, W - R - 8), y: H - 6, "text-anchor": "middle" }, (h === 2 ? 45 : 0) + d + "'")); last = q; } }
  let gl = -99; for (const a of s.goals) { const q = X(a.ts); if (q < L) continue; g.append(sv("line", { class: "gol", x1: q, x2: q, y1: T, y2: H - B })); if (q - gl > 30) { g.append(sv("text", { class: "gol-t", x: Math.min(Math.max(q, L + 10), W - R - 12), y: 16, "text-anchor": "middle" }, a.score.join("–"))); gl = q; } }
  for (const [c, i] of [["p", 1], ["m", 0]]) { let d = "", pen = false, pt = 0; for (const p of s.points) { const v = p[1 + k][i]; if (v == null || p[0] - pt > 300) pen = false; if (v != null) { d += `${pen ? "L" : "M"}${X(p[0]).toFixed(1)} ${Y(v).toFixed(1)}`; pen = true; pt = p[0]; } } g.append(sv("path", { class: "cz " + c, d })); }
  const tr = s.trades.filter(t => t.k === k); for (const t of tr) g.append(sv("circle", { class: "nok", r: 5, cx: X(t.ts), cy: Y(t.side === "YES" ? t.price : 1 - t.price) }));
  const im = sv("line", { class: "im", y1: T, y2: H - B, visibility: "hidden" }); g.append(im);
  const tip = el("div", { class: "ipucu", hidden: "" }), wrap = el("div", { class: "grafik", tabindex: "0", role: "group", "aria-label": "Grafik; sol ve sağ okla gez" }, g, tip); let cur = -1;
  const show = i => { cur = Math.max(0, Math.min(s.points.length - 1, i)); const p = s.points[cur], q = X(p[0]), c = minute(s, p[0]); im.setAttribute("x1", q); im.setAttribute("x2", q); im.setAttribute("visibility", "visible"); tip.hidden = false;
    tip.replaceChildren(el("div", {}, c ? `${(c[1] === 2 ? 45 : 0) + Math.round(c[2])}. dakika` : saat(p[0])), el("div", {}, el("i", { class: "m" }), el("b", {}, pct(p[1 + k][0])), " model"), el("div", {}, el("i", { class: "p" }), el("b", {}, pct(p[1 + k][1])), " piyasa"));
    const w = tip.offsetWidth; tip.style.left = (q + 12 + w > W ? Math.max(0, q - 12 - w) : q + 12) + "px"; };
  const hide = () => { tip.hidden = true; im.setAttribute("visibility", "hidden"); }, at = e => { const r = g.getBoundingClientRect(), t = x0 + ((e.clientX - r.left) * W / r.width - L) / (W - L - R) * (x1 - x0); let b = 0; s.points.forEach((p, i) => { if (Math.abs(p[0] - t) < Math.abs(s.points[b][0] - t)) b = i; }); show(b); };
  wrap.addEventListener("pointermove", at); wrap.addEventListener("pointerdown", at); wrap.addEventListener("pointerleave", hide); wrap.addEventListener("blur", hide);
  wrap.addEventListener("keydown", e => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); show(cur < 0 ? s.points.length - 1 : cur + (e.key === "ArrowLeft" ? -1 : 1)); } else if (e.key === "Escape") hide(); });
  const det = el("details", {}, el("summary", {}, "Tablo olarak göster"), el("div", { class: "kaydir" }, el("table", {}, el("thead", {}, el("tr", {}, ...["Saat", "Dakika", "Model", "Piyasa"].map(x => el("th", { scope: "col" }, x)))), el("tbody", {}, ...s.points.filter((p, i) => i % 5 === 0).map(p => { const c = minute(s, p[0]); return el("tr", {}, el("td", {}, saat(p[0])), el("td", {}, c ? String((c[1] === 2 ? 45 : 0) + Math.round(c[2])) : "–"), el("td", {}, pct(p[1 + k][0])), el("td", {}, pct(p[1 + k][1]))); }))))); det.open = !!acik;
  alt.replaceChildren(el("div", { class: "sec", role: "group", "aria-label": "Sonuç seç" }, ...n.map((x, i) => el("button", { type: "button", "aria-pressed": String(i === k), onclick: () => { pick[id] = i; draw(box, id); alt.querySelectorAll(".sec button")[i].focus(); } }, x))),
    el("div", { class: "anahtar" }, el("span", {}, el("i"), "Model"), el("span", { class: "p" }, el("i"), "Piyasa"), tr.length ? el("span", { class: "t" }, el("i"), "Sanal alış") : null), wrap, det);
}
let rz; addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => document.querySelectorAll(".mac[data-id]").forEach(b => series[b.dataset.id] && draw(b, b.dataset.id)), 150); });

const msg = t => $("#bakim-msg").textContent = t;
$("#pause").addEventListener("click", async e => { const b = e.currentTarget, on = !S.paused; b.disabled = true; try { const r = await api("/api/pause", { paused: on }); if (!r.ok) throw 0; S.paused = on; render(); } catch { warn("Değişiklik kaydedilemedi. Tekrar dene."); } b.disabled = false; });
async function rapor() { const r = await api("/api/report.txt"); if (!r.ok) throw new Error(); return r.text(); }
$("#rapor").addEventListener("click", async () => { msg("Rapor hazırlanıyor."); let t; try { t = await rapor(); } catch { return msg("Rapor alınamadı. Tekrar dene."); }
  // http uzerinden pano API'si kapali: eski yontem yedek
  let ok = false; try { await navigator.clipboard.writeText(t); ok = true; } catch { const a = el("textarea", { class: "gizli", readonly: "" }); a.value = t; document.body.append(a); a.select(); a.setSelectionRange(0, t.length); try { ok = document.execCommand("copy"); } catch { } a.remove(); }
  msg(ok ? "Rapor kopyalandı. Claude sohbetine yapıştırabilirsin." : "Tarayıcı kopyalamaya izin vermedi. “Raporu indir” düğmesini kullan."); });
$("#indir").addEventListener("click", async () => { try { const u = URL.createObjectURL(new Blob([await rapor()], { type: "text/plain" })), a = el("a", { href: u, download: "polymarket-rapor.txt" }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 10000); msg("Rapor indirildi."); } catch { msg("Rapor alınamadı. Tekrar dene."); } });
$("#check").addEventListener("click", async e => { const b = e.currentTarget; b.disabled = true; msg("Bağlantılar deneniyor, bir dakika sürebilir."); $("#checks").replaceChildren();
  try { const r = await api("/api/check", {}); if (r.status === 409) msg("Kontrol zaten sürüyor."); else { if (!r.ok) throw 0; const j = await r.json(), bad = j.filter(x => !x.ok).length; $("#checks").replaceChildren(...j.map(x => el("li", {}, `${x.ok ? "✓" : "✕"} ${x.name}${x.ok ? "" : ": " + x.error}`))); msg(bad ? `${bad} bağlantı çalışmıyor.` : "Bütün bağlantılar çalışıyor."); } } catch { msg("Kontrol yapılamadı. Tekrar dene."); } b.disabled = false; });
$("#cikis").addEventListener("click", async () => { try { await api("/api/logout", {}); } catch { } clearTimeout(timer); showLogin(); });
load();
