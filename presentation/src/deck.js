// MemeAtlas en accès public — the camera.
//
// The talk is one picture: the chain, chapter by chapter. Each chapter is a node
// of the map and holds its slides, small, on a track. A camera flies over the
// picture: to the title, over the whole map, into a chapter, from slide to slide.
// Each move follows van Wijk & Nuij's smooth zoom-and-pan path ("Smooth and
// efficient zooming and panning", InfoVis 2003), the same path the Beamer theme
// computed into pages — here it is one CSS transform per frame, on the GPU, so
// nothing has to be pre-rendered and nothing lags.
//
// Modes (from the URL hash): the talk, starting at stop #N; #presentateur
// (opened with P: notes, timer, next stop, for a second screen).
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const world = $("#world"), viewport = $("#viewport");
  const mode = location.hash === "#presentateur" ? "presentateur" : "scene";
  const GAP = 170, ROWGAP = 230, TOPGAP = 420, RHO = 1.42;

  // ---- 1. chapters: colour, thumbnails, captions, slide numbers ---------------
  const chapters = $$(".chapter");
  const nbDiapos = $$(".slide").length;
  let numero = 0;
  chapters.forEach((ch) => {
    ch.style.setProperty("--c", ch.dataset.color);
    const track = $(".track", ch);
    const legendes = document.createElement("div");
    legendes.className = "caption";
    $$(".slide", track).forEach((sl) => {
      numero += 1;
      const th = document.createElement("div");
      th.className = "thumb";
      sl.before(th);
      th.appendChild(sl);
      const sp = document.createElement("span");
      sp.textContent = `${numero}. ${sl.dataset.caption}`;
      legendes.appendChild(sp);
      const pied = document.createElement("div");
      pied.className = "pied";
      pied.textContent = `MemeAtlas en accès public · ${numero} / ${nbDiapos}`;
      sl.appendChild(pied);
    });
    track.after(legendes);
  });
  const notesDe = (el) => { const n = el && el.querySelector(":scope > .notes-src"); return n ? n.innerHTML : ""; };
  const nomDe = (ch) => $("h2", ch).firstChild.textContent.trim();

  // ---- 2. the stops ------------------------------------------------------------
  const stops = [];
  stops.push({ type: "titre", el: $("#titre"), titre: "MemeAtlas en accès public", notes: notesDe($("#titre")) });
  stops.push({ type: "ensemble", titre: "La chaîne, de la machine de calcul au chercheur",
               notes: ($(".notes-src[data-pour=ensemble]") || {}).innerHTML || "" });
  chapters.forEach((ch) => {
    stops.push({ type: "chapitre", el: ch, ch, titre: nomDe(ch), notes: notesDe(ch) });
    $$(".thumb", ch).forEach((th) => {
      const sl = $(".slide", th);
      stops.push({ type: "diapo", el: th, slide: sl, ch, titre: `${nomDe(ch)} — ${sl.dataset.caption}`,
                   notes: notesDe(sl) });
    });
  });
  stops.push({ type: "ensemble", titre: "Merci — questions", notes: "<p>Questions.</p>" });

  // ---- 3. layout of the map ------------------------------------------------------
  let W = 0, H = 0;
  function disposer() {
    const cart = $("#titre");
    cart.style.left = "0px"; cart.style.top = "0px";
    const yA = cart.offsetHeight + TOPGAP;
    const rangA = chapters.filter((c) => c.dataset.row === "A");
    const rangB = chapters.filter((c) => c.dataset.row === "B");
    let x = 0, hA = 0;
    rangA.forEach((ch) => {
      ch.style.left = x + "px"; ch.style.top = yA + "px";
      x += ch.offsetWidth + GAP; hA = Math.max(hA, ch.offsetHeight);
    });
    const droite = x - GAP, yB = yA + hA + ROWGAP;
    let xr = droite;
    rangB.forEach((ch) => {                         // right to left: the chain turns back
      xr -= ch.offsetWidth; ch.style.left = xr + "px"; ch.style.top = yB + "px"; xr -= GAP;
    });
    cart.style.left = Math.max(0, (droite - cart.offsetWidth) / 2) + "px";
    W = Math.max(droite, cart.offsetWidth);
    H = yB + Math.max(...rangB.map((c) => c.offsetHeight));
    world.style.width = W + "px"; world.style.height = H + "px";
  }
  function rectDe(el) {                              // world units (world at identity)
    const w = world.getBoundingClientRect(), r = el.getBoundingClientRect();
    return { x: r.left - w.left, y: r.top - w.top, w: r.width, h: r.height };
  }
  function mesurer() {
    const t = world.style.transform;
    world.style.transform = "none";
    stops.forEach((st) => {
      st.r = st.type === "ensemble" ? { x: 0, y: 0, w: W, h: H } : rectDe(st.el);
      if (st.type === "chapitre") { st.r.y -= 90; st.r.h += 90; }   // room for Doge on the corner
    });
    chapters.forEach((ch) => { ch._r = rectDe(ch); });
    world.style.transform = t;
  }
  const MARGE = { titre: 0.1, ensemble: 0.04, chapitre: 0.08, diapo: 0 };

  // ---- 4. the edges between chapters, with translucent labels -----------------------
  function aretes() {
    const NS = "http://www.w3.org/2000/svg";
    let svg = $("#edges");
    if (svg) svg.remove();
    svg = document.createElementNS(NS, "svg");
    svg.id = "edges"; svg.setAttribute("width", W); svg.setAttribute("height", H);
    world.prepend(svg);
    for (let i = 0; i + 1 < chapters.length; i++) {
      const a = chapters[i]._r, b = chapters[i + 1]._r;
      let p0, p3, d0, d3;
      if (chapters[i].dataset.row !== chapters[i + 1].dataset.row) {           // down
        p0 = [a.x + a.w / 2, a.y + a.h]; p3 = [b.x + b.w / 2, b.y]; d0 = [0, 1]; d3 = [0, -1];
      } else if (b.x > a.x) {                                                     // right
        p0 = [a.x + a.w, a.y + a.h / 2]; p3 = [b.x, b.y + b.h / 2]; d0 = [1, 0]; d3 = [-1, 0];
      } else {                                                                    // left
        p0 = [a.x, a.y + a.h / 2]; p3 = [b.x + b.w, b.y + b.h / 2]; d0 = [-1, 0]; d3 = [1, 0];
      }
      const k = 0.45 * Math.hypot(p3[0] - p0[0], p3[1] - p0[1]);
      const p1 = [p0[0] + d0[0] * k, p0[1] + d0[1] * k], p2 = [p3[0] + d3[0] * k, p3[1] + d3[1] * k];
      const path = document.createElementNS(NS, "path");
      path.setAttribute("d", `M${p0} C${p1} ${p2} ${p3}`);
      svg.appendChild(path);
      const texte = chapters[i].dataset.edge;
      if (texte) {
        const m = [0, 1].map((j) => (p0[j] + 3 * p1[j] + 3 * p2[j] + p3[j]) / 8);
        const g = document.createElementNS(NS, "g"); g.setAttribute("class", "label");
        const rect = document.createElementNS(NS, "rect");
        const t = document.createElementNS(NS, "text");
        t.textContent = texte; t.setAttribute("text-anchor", "middle");
        t.setAttribute("x", m[0]); t.setAttribute("y", m[1] - 22);
        g.append(rect, t); svg.appendChild(g);
        const bb = t.getBBox();
        rect.setAttribute("x", bb.x - 12); rect.setAttribute("y", bb.y - 6);
        rect.setAttribute("width", bb.width + 24); rect.setAttribute("height", bb.height + 12);
        rect.setAttribute("rx", 8);
      }
    }
  }

  // ---- 5. the camera ------------------------------------------------------------------
  function vue(st, VW = viewport.clientWidth, VH = viewport.clientHeight) {
    const r = st.r, m = MARGE[st.type];
    return { cx: r.x + r.w / 2, cy: r.y + r.h / 2, w: Math.max(r.w, (r.h * VW) / VH) * (1 + m) };
  }
  function transformee(v, VW, VH) {
    const s = VW / v.w;
    return `translate(${VW / 2 - v.cx * s}px, ${VH / 2 - v.cy * s}px) scale(${s})`;
  }
  const poser = (v) => { world.style.transform = transformee(v, viewport.clientWidth, viewport.clientHeight); };
  function chemin(a, b) {                       // van Wijk & Nuij, rho = 1.42
    const dx = b.cx - a.cx, dy = b.cy - a.cy, u1 = Math.hypot(dx, dy), w0 = a.w, w1 = b.w, r2 = RHO * RHO;
    if (u1 < 1e-6) {
      const S = Math.abs(Math.log(w1 / w0)) / RHO, sg = w1 < w0 ? -1 : 1;
      return { S, at: (s) => ({ cx: a.cx, cy: a.cy, w: w0 * Math.exp(sg * RHO * s) }) };
    }
    const b0 = (w1 * w1 - w0 * w0 + r2 * r2 * u1 * u1) / (2 * w0 * r2 * u1);
    const b1 = (w1 * w1 - w0 * w0 - r2 * r2 * u1 * u1) / (2 * w1 * r2 * u1);
    const r0 = Math.log(-b0 + Math.sqrt(b0 * b0 + 1)), r1 = Math.log(-b1 + Math.sqrt(b1 * b1 + 1));
    const S = (r1 - r0) / RHO;
    return { S, at: (s) => {
      const u = (w0 / r2) * Math.cosh(r0) * Math.tanh(RHO * s + r0) - (w0 / r2) * Math.sinh(r0);
      return { cx: a.cx + (dx * u) / u1, cy: a.cy + (dy * u) / u1, w: (w0 * Math.cosh(r0)) / Math.cosh(RHO * s + r0) };
    } };
  }
  const doux = (k) => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);

  // Doge walks the map: he sits on the corner of the current chapter.
  const doge = $("#doge");
  function placeDoge(i) {
    const st = stops[i];
    const ch = st.ch || (st.type === "ensemble" && i > 1 ? chapters[chapters.length - 1] : null);
    if (ch) return { x: ch._r.x + ch._r.w - 92, y: ch._r.y - 72 };
    const r = stops[0].r;
    return { x: r.x + r.w - 150, y: r.y - 40 };
  }
  const poserDoge = (p) => { doge.style.left = p.x + "px"; doge.style.top = p.y + "px"; };

  let cur = 0, v = null, anim = 0;
  function aller(i, anime = true) {
    i = Math.max(0, Math.min(stops.length - 1, i));
    const avant = cur; cur = i;
    const cible = vue(stops[i]);
    const d0 = placeDoge(avant), d1 = placeDoge(i);
    cancelAnimationFrame(anim);
    habiller();
    const p = v && anime ? chemin(v, cible) : null;
    if (!p || !(p.S > 1e-4)) {
      v = cible; poser(v); poserDoge(d1); world.classList.remove("moving"); return;
    }
    const duree = Math.min(2400, 450 + 560 * p.S), t0 = performance.now();
    world.classList.add("moving");
    const pas = (t) => {
      const k = Math.min(1, (t - t0) / duree), e = doux(k);
      v = p.at(p.S * e); poser(v);
      poserDoge({ x: d0.x + (d1.x - d0.x) * e, y: d0.y + (d1.y - d0.y) * e });
      if (k < 1) anim = requestAnimationFrame(pas);
      else { v = cible; poser(v); world.classList.remove("moving"); }  // crisp again at rest
    };
    anim = requestAnimationFrame(pas);
  }

  // ---- 6. chrome: progress, counter, caption, notes, presenter ----------------------------
  function habiller() {
    const st = stops[cur];
    $("#progres").style.width = (100 * cur) / (stops.length - 1) + "%";
    $("#compteur").textContent = st.type === "diapo" ? "" : `${cur + 1} / ${stops.length}`;
    $("#legende").textContent = st.type === "diapo" ? "" : st.titre;
    $("#legende").style.display = st.type === "diapo" ? "none" : "";
    $("#notes").innerHTML = `<h5>${cur + 1} / ${stops.length} · ${st.titre}</h5>${st.notes}`;
    chapters.forEach((c) => c.classList.toggle("current", c === st.ch));
    $$(".thumb").forEach((t) => t.classList.toggle("here", t === st.el));
    if (mode === "scene") history.replaceState(null, "", "#" + (cur + 1));
    envoyer();
  }
  let pres = null;
  function envoyer() { if (pres && !pres.closed) pres.postMessage({ type: "stop", i: cur }, "*"); }
  function ouvrirPresentateur() {
    pres = window.open(location.href.split("#")[0] + "#presentateur", "memeatlas-presentateur",
                       "width=1280,height=800");
  }

  // ---- 7. the talk -----------------------------------------------------------------------------
  function scene() {
    const depart = parseInt(location.hash.slice(1), 10);
    aller(Number.isFinite(depart) ? depart - 1 : 0, false);
    const suivant = () => aller(cur + 1), precedent = () => aller(cur - 1);
    document.addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key;
      if (["ArrowRight", "ArrowDown", " ", "PageDown", "Enter"].includes(k)) { e.preventDefault(); suivant(); }
      else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].includes(k)) { e.preventDefault(); precedent(); }
      else if (k === "Home") aller(0);
      else if (k === "End") aller(stops.length - 1);
      else if (k === "o" || k === "O") aller(1);
      else if (k === "n" || k === "N") $("#notes").classList.toggle("visible");
      else if (k === "b" || k === "B" || k === ".") $("#noir").classList.toggle("visible");
      else if (k === "p" || k === "P") ouvrirPresentateur();
      else if (k === "?") $("#aide").classList.toggle("visible");
      else if (k === "f" || k === "F") {
        if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen();
      } else if (k === "Escape") { $("#aide").classList.remove("visible"); $("#noir").classList.remove("visible"); }
    });
    viewport.addEventListener("click", (e) => {
      const th = e.target.closest(".thumb");
      const i = th ? stops.findIndex((s) => s.el === th) : -1;
      if (i >= 0 && i !== cur) aller(i);
      else if (stops[cur].type === "diapo") suivant();
    });
    window.addEventListener("resize", () => { cancelAnimationFrame(anim); world.classList.remove("moving"); v = vue(stops[cur]); poser(v); });
    window.addEventListener("message", (e) => {
      const d = e.data || {};
      if (d.type === "pret") envoyer();
      if (d.type === "go") { if (d.dir) aller(cur + d.dir); else if (Number.isInteger(d.i)) aller(d.i); }
    });
  }

  // ---- 8. the presenter window -----------------------------------------------------------------
  function apercu(st, boite) {
    boite.innerHTML = "";
    const L = boite.clientWidth, f = L / 1600;
    if (st.type === "diapo") {
      const c = st.slide.cloneNode(true);
      c.style.transform = `scale(${f})`; c.style.setProperty("--c", st.ch.dataset.color);
      boite.appendChild(c);
    } else {
      const d = document.createElement("div");
      d.style.cssText = "position:absolute;inset:0;display:grid;place-items:center;color:#0B0B0B;" +
        `font:600 ${Math.round(42 * f * 2)}px 'Fira Sans';text-align:center;padding:4%`;
      d.textContent = st.type === "chapitre" ? `Chapitre : ${st.titre}` : st.titre;
      boite.appendChild(d);
    }
  }
  function presentateur() {
    document.body.classList.add("presentateur");
    const pv = $("#pv");
    pv.innerHTML = `<div class="haut"><span id="pv-pos"></span><span>écoulé <b id="pv-chrono">0:00</b>
      · <span id="pv-heure"></span></span></div>
      <div><div class="titre-stop" id="pv-t1"></div><div class="ecran" id="pv-cur"></div>
        <div class="titre-stop" style="margin-top:14px">ensuite : <span id="pv-t2"></span></div>
        <div class="ecran suivant" id="pv-next" style="width:60%"></div></div>
      <div class="pnotes" id="pv-notes"></div>`;
    const t0 = Date.now();
    setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000);
      $("#pv-chrono").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
      $("#pv-heure").textContent = new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
    }, 500);
    let i = 0;
    const montrer = (n) => {
      i = n; const st = stops[i], nx = stops[i + 1];
      $("#pv-pos").textContent = `${i + 1} / ${stops.length}`;
      $("#pv-t1").textContent = st.titre;
      $("#pv-t2").textContent = nx ? nx.titre : "fin";
      apercu(st, $("#pv-cur"));
      if (nx) apercu(nx, $("#pv-next")); else $("#pv-next").innerHTML = "";
      $("#pv-notes").innerHTML = st.notes || "<p>—</p>";
    };
    window.addEventListener("message", (e) => { if ((e.data || {}).type === "stop") montrer(e.data.i); });
    window.addEventListener("resize", () => montrer(i));
    const vers = (m) => window.opener && window.opener.postMessage(m, "*");
    document.addEventListener("keydown", (e) => {
      if (["ArrowRight", "ArrowDown", " ", "PageDown", "Enter"].includes(e.key)) { e.preventDefault(); vers({ type: "go", dir: 1 }); }
      else if (["ArrowLeft", "ArrowUp", "PageUp", "Backspace"].includes(e.key)) { e.preventDefault(); vers({ type: "go", dir: -1 }); }
    });
    montrer(0);
    vers({ type: "pret" });
  }

  // ---- go -------------------------------------------------------------------------------------------
  document.fonts.ready.then(() => {
    if (mode === "presentateur") { presentateur(); return; }
    disposer(); mesurer(); aretes();
    scene();
  });
})();
