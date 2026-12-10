"""Page-1 hero: "The Graveyard", one square per R4 $500 trade, revealed in three steps.

Vanilla JS + <canvas>, no libraries. Data: data/results/hero_trades.json (scripts/export_hero.py), embedded inline.
States: 1 alive pools only (gross, on time) -> 2 every pool (gross, on time) -> 3 every pool, net, 1 h late.
The counter is computed from the squares themselves, so it lands exactly on the published rates.
Plays once when scrolled into view (not with prefers-reduced-motion, and not with autoplay=False: page 1 passes
that for ?autoplay=0, so a recording is driven by clicks only). window.heroVirtual()/heroStep(dt)/heroPlay()
drive it on a virtual clock, for frame-exact recordings.
"""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st


HERO_FILE = "hero_trades.json"


def load_hero() -> dict | None:
    from app.common import results_fingerprint
    return _load_hero(results_fingerprint())


@st.cache_data(show_spinner=False)
def _load_hero(fingerprint: tuple) -> dict | None:  # keyed on the result files; see app.common.results_fingerprint
    p = Path(fingerprint[0]) / HERO_FILE
    return json.loads(p.read_text()) if p.exists() else None


def one_in(hero: dict) -> int:
    c = hero["counts"]
    return round(c["n"] / c["net_win"])


def hero_extras(fourth_lie: dict | None, posthoc_d4: dict | None) -> dict:
    """CIs of the three published rates (fourth_lie.json) and the post-hoc D4 upper bound (posthoc_d4.json)."""
    out: dict = {}
    if fourth_lie:
        lead = fourth_lie["lead_win_rates"]
        out["ci"] = [[lead[k]["ci_low"], lead[k]["ci_high"]] for k in
                     ("survivors_gross_on_time", "all_gross_on_time", "all_after_corrections")]
    if posthoc_d4:
        out["bound"] = next(r["share"] for r in posthoc_d4["rows"] if r["id"] == "e_no_impact")
    return out


def build_hero_html(hero: dict, standalone: bool = False, extras: dict | None = None, video: bool = False,
                    autoplay: bool = True) -> str:
    """standalone: full-window page (recordings). video: burned-in captions and footer instead of the panel UI.
    autoplay False: the hero stays in its first state until the button is clicked."""
    c, x = hero["counts"], extras or {}
    payload = json.dumps(hero, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    n_dead = c["n"] - c["alive"]
    lines = [
        ["What your backtest sees.", f"Only the {c['alive']:,} pools still alive today."],
        ["Add the pools that died.", f"{n_dead:,} dead pools join the {c['alive']:,}. Same rule, no costs yet."],
        ["After modelled costs.", "Fees, price impact and a 1-hour delay."],
    ]
    ci = x.get("ci")
    counts = [(c["alive_gross_win"], c["alive"]), (c["gross_win"], c["n"]), (c["net_win"], c["n"])]
    subs = [f"{k:,} of {n:,}" + (f" · 95% CI {100 * ci[i][0]:.1f}–{100 * ci[i][1]:.1f}" if ci else "")
            for i, (k, n) in enumerate(counts)]
    bound = x.get("bound")
    bound_line = ("Pre-registered cost model. With zero price impact on both entry and exit: "
                  f"{100 * bound:.1f}%, about 1 in {round(1 / bound)} (post-hoc upper bound, D4).") if bound else ""
    vid = [f"Backtest on pools still alive: 1 trade in {round(c['alive'] / c['alive_gross_win'])} wins",
           f"Add the {n_dead:,} pools that died",
           f"With modelled costs: 1 in {one_in(hero)}",
           (f"Zero price impact (entry and exit): 1 in {round(1 / bound)}" if bound else ""),
           f"{c['n']:,} trades · Solana launch pools, Q2 2025 · Data by CoinGecko API"]
    return HTML.replace("__AUTOPLAY__", "true" if autoplay else "false") \
        .replace("__DATA__", payload) \
        .replace("__LINES__", json.dumps(lines, ensure_ascii=False)) \
        .replace("__SUBS__", json.dumps(subs, ensure_ascii=False)) \
        .replace("__VID__", json.dumps(vid, ensure_ascii=False)) \
        .replace("__VIDEO__", "true" if video else "false") \
        .replace("__BOUND__", bound_line) \
        .replace("__ONEIN__", f"1 in {one_in(hero)}") \
        .replace("__HEIGHT__", "100vh" if standalone else "100%") \
        .replace("__SCALE__", "1.35" if standalone else "1")


def render_hero(hero: dict, extras: dict | None = None, height: int = 700, autoplay: bool = True) -> None:
    import streamlit.components.v1 as components
    components.html(build_hero_html(hero, extras=extras, autoplay=autoplay), height=height, scrolling=False)


HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root { --bg:#0B0B0C; --panel:#131416; --line:#26282B; --ink:#E6E6E6; --grey:#8A8F98; --amber:#FFA028; --red:#F0443A; --s:__SCALE__; }
  html, body { margin:0; height:100%; background:var(--bg); color:var(--ink); overflow:hidden; }
  #wrap { position:relative; height:__HEIGHT__; display:flex; flex-direction:column; box-sizing:border-box;
          border:1px solid var(--line); background:var(--bg); }
  #top { display:flex; justify-content:space-between; align-items:flex-end; gap:24px; padding:calc(14px*var(--s)) calc(18px*var(--s)) calc(10px*var(--s));
         border-bottom:1px solid var(--line); background:var(--panel); }
  .lab { font:500 calc(11px*var(--s))/1.4 'IBM Plex Mono', monospace; letter-spacing:.14em; text-transform:uppercase; color:var(--amber); }
  #line { font:500 calc(26px*var(--s))/1.2 'IBM Plex Sans', sans-serif; margin-top:calc(8px*var(--s)); }
  #sub { font:400 calc(13px*var(--s))/1.4 'IBM Plex Mono', monospace; color:var(--grey); margin-top:calc(4px*var(--s)); }
  #right { text-align:right; white-space:nowrap; }
  #count { font:500 calc(64px*var(--s))/1 'IBM Plex Mono', monospace; font-variant-numeric:tabular-nums; color:var(--amber); }
  #countlab { font:400 calc(11px*var(--s))/1.4 'IBM Plex Mono', monospace; letter-spacing:.1em; text-transform:uppercase; color:var(--grey); margin-top:4px; }
  #onein { font:500 calc(22px*var(--s))/1.2 'IBM Plex Mono', monospace; color:var(--red); opacity:0; margin-top:6px; height:calc(26px*var(--s)); }
  #countsub { font:400 calc(11px*var(--s))/1.4 'IBM Plex Mono', monospace; color:var(--ink); margin-top:3px; }
  #bound { font:400 calc(10.5px*var(--s))/1.45 'IBM Plex Mono', monospace; color:var(--grey); opacity:0; white-space:normal;
           max-width:calc(330px*var(--s)); margin:4px 0 0 auto; }
  /* video mode: burned-in captions, no panel UI */
  body.video #right, body.video #bottom, body.video .lab, body.video #sub { display:none; }
  body.video #top { padding:28px 36px 22px; min-height:150px; align-items:center; }
  body.video #line { font:500 56px/1.15 'IBM Plex Sans', sans-serif; margin:0; }
  #vsmall, #vfoot { display:none; }
  body.video #vsmall { display:block; font:400 32px/1.3 'IBM Plex Sans', sans-serif; color:var(--grey); margin-top:10px; opacity:0; }
  body.video #vfoot { display:block; font:400 28px/1 'IBM Plex Sans', sans-serif; color:var(--grey); padding:22px 36px;
                      border-top:1px solid var(--line); background:var(--panel); white-space:nowrap; }
  #field { position:relative; flex:1; min-height:0; }
  canvas { position:absolute; inset:0; width:100%; height:100%; display:block; }
  #bottom { display:flex; align-items:center; gap:22px; padding:calc(10px*var(--s)) calc(18px*var(--s)); border-top:1px solid var(--line); background:var(--panel); }
  #next { font:500 calc(12px*var(--s))/1 'IBM Plex Mono', monospace; letter-spacing:.1em; text-transform:uppercase; color:var(--bg);
          background:var(--amber); border:0; white-space:nowrap; flex:none; padding:calc(10px*var(--s)) calc(16px*var(--s)); cursor:pointer; }
  #next:focus-visible { outline:2px solid var(--ink); outline-offset:2px; }
  .leg { font:400 calc(11px*var(--s))/1 'IBM Plex Mono', monospace; color:var(--grey); display:flex; gap:16px; flex-wrap:wrap; }
  .leg i { display:inline-block; width:9px; height:9px; margin-right:6px; vertical-align:-1px; box-sizing:border-box; }
  #steps { margin-left:auto; white-space:nowrap; flex:none; font:400 calc(11px*var(--s))/1 'IBM Plex Mono', monospace; color:var(--grey); letter-spacing:.1em; }
  #steps b { color:var(--amber); font-weight:500; }
  #tip { position:absolute; pointer-events:none; display:none; background:#1B1C1F; border:1px solid var(--line); padding:7px 9px;
         font:400 11px/1.5 'IBM Plex Mono', monospace; color:var(--ink); white-space:nowrap; z-index:5; }
  #tip .g { color:var(--grey); }
  /* phones: stack the copy above the number, let the bottom bar wrap */
  @media (max-width: 560px) {
    #top { flex-direction:column; align-items:flex-start; gap:8px; padding:12px 14px 10px; }
    #line { font-size:21px; }
    #right { text-align:left; white-space:normal; }
    #count { font-size:44px; }
    #onein { height:auto; }
    #bound { margin:4px 0 0 0; max-width:none; }
    #bottom { flex-wrap:wrap; gap:10px 14px; padding:10px 14px; }
    .leg { order:3; width:100%; gap:8px 12px; }
  }
</style></head>
<body>
<div id="wrap">
  <div id="top">
    <div>
      <div class="lab">The graveyard · one square = one trade</div>
      <div id="line"></div>
      <div id="sub"></div>
      <div id="vsmall"></div>
    </div>
    <div id="right">
      <div id="cwrap"><div id="count">–</div>
      <div id="countlab">of trades made money</div>
      <div id="countsub"></div></div>
      <div id="onein">__ONEIN__</div>
      <div id="bound">__BOUND__</div>
    </div>
  </div>
  <div id="field"><canvas id="c" aria-label="Grid of 9,494 trades; amber squares made money"></canvas><div id="tip"></div></div>
  <div id="bottom">
    <button id="next" type="button">Reveal the dead →</button>
    <div class="leg"><span><i style="background:#FFA028"></i>made money</span><span><i id="lostsw"></i>lost</span>
      <span id="legfake" style="opacity:.25"><i style="background:#F0443A"></i>won before costs, lost after</span></div>
    <div id="steps"></div>
  </div>
  <div id="vfoot"></div>
</div>
<script id="data" type="application/json">__DATA__</script>
<script>
(() => {
  const D = JSON.parse(document.getElementById('data').textContent);
  const LINES = __LINES__, SUBS = __SUBS__, VID = __VID__, VIDEO = __VIDEO__, AUTOPLAY = __AUTOPLAY__;
  if (VIDEO) document.body.classList.add('video');
  const N = D.f.length, C = D.counts;
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const AMBER = [255,160,40], RED = [240,68,58], GREY = [78,82,90], LOST = [24,25,28], BGC = [11,11,12];
  const alive = new Uint8Array(N), gross = new Uint8Array(N), net = new Uint8Array(N);
  for (let i = 0; i < N; i++) { const f = D.f[i]; alive[i] = f & 1; gross[i] = (f >> 1) & 1; net[i] = (f >> 2) & 1; }

  // the 116 alive trades as a dense block: winners first, so the amber third reads at a glance
  const aliveIdx = [...Array(N).keys()].filter(i => alive[i]).sort((a, b) => (gross[b] - gross[a]) || (a - b));
  const slot = new Int32Array(N).fill(-1); aliveIdx.forEach((i, k) => slot[i] = k);
  const BC = 12, BR = Math.ceil(aliveIdx.length / BC);

  // per square: colour from -> (mid) -> to, block weight from -> to (1 = in the block, 0 = in the field)
  const c0 = new Float32Array(N*4), cm = new Float32Array(N*3), c2 = new Float32Array(N*4), hasMid = new Uint8Array(N);
  const b0 = new Float32Array(N), b2 = new Float32Array(N), dl = new Float32Array(N), du = new Float32Array(N);
  const MA = 0.22, MB = 0.42;  // red flash: rise until MA, hold until MB, then fade to LOST

  let seed = 20250401; const rnd = () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const jit = new Float32Array(N); for (let i = 0; i < N; i++) jit[i] = rnd();

  // clock: real time, or virtual (stepped) for recordings
  const T0 = performance.now() / 1000; let virt = false, vt = 0;
  const clock = () => virt ? vt : performance.now() / 1000 - T0;

  function look(i, s) {            // [r,g,b,a, blockWeight] of square i at rest in state s
    if (s === 0) return alive[i] ? [...(gross[i] ? AMBER : GREY), 1, 1] : [...BGC, 0, 0];
    if (s === 1) return [...(gross[i] ? AMBER : LOST), 1, 0];
    return [...(net[i] ? AMBER : LOST), 1, 0];
  }
  const ease = k => k < .5 ? 4*k*k*k : 1 - Math.pow(-2*k + 2, 3) / 2;   // easeInOutCubic
  function prog(i, t) { return du[i] > 0 ? Math.min(1, Math.max(0, (t - dl[i]) / du[i])) : (t >= dl[i] ? 1 : 0); }
  function cur(i, t, out) {         // out = [r,g,b,a,b,k]
    const k = prog(i, t), o = i*4;
    if (hasMid[i]) {
      const m = i*3; let a, bb, e;
      if (k < MA) { e = ease(k / MA); for (let j = 0; j < 3; j++) out[j] = c0[o+j] + (cm[m+j]-c0[o+j]) * e; }
      else if (k < MB) { for (let j = 0; j < 3; j++) out[j] = cm[m+j]; }
      else { e = ease((k - MB) / (1 - MB)); for (let j = 0; j < 3; j++) out[j] = cm[m+j] + (c2[o+j]-cm[m+j]) * e; }
      out[3] = c2[o+3];
    } else {
      const e = ease(k); for (let j = 0; j < 4; j++) out[j] = c0[o+j] + (c2[o+j]-c0[o+j]) * e;
    }
    out[4] = b0[i] + (b2[i] - b0[i]) * ease(k); out[5] = k; return out;
  }

  // layout: the field grid for all trades, and the big block for the alive ones
  const cv = document.getElementById('c'), ctx = cv.getContext('2d'), field = document.getElementById('field');
  let cols = 1, pitch = 4, size = 3, ox = 0, oy = 0, dpr = 1, bp = 30, bs = 26, bx = 0, by = 0, W = 0, H = 0;
  function layout() {
    W = field.clientWidth; H = field.clientHeight; dpr = window.devicePixelRatio || 1;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    const pad = 14, w = W - 2*pad, h = H - 2*pad;
    pitch = Math.sqrt(w * h / N);
    for (let k = 0; k < 60; k++) { cols = Math.floor(w / pitch); if (Math.ceil(N / cols) * pitch <= h) break; pitch *= 0.985; }
    size = Math.max(1, pitch * 0.8);
    ox = pad + (w - cols * pitch) / 2; oy = pad + (h - Math.ceil(N / cols) * pitch) / 2;
    bp = Math.min(h * 0.84 / BR, w * 0.62 / BC); bs = bp * 0.86;
    bx = (W - BC * bp) / 2 + (bp - bs) / 2; by = (H - BR * bp) / 2 + (bp - bs) / 2;
    draw(clock());
  }
  const tmp = [0,0,0,0,0,0];
  function draw(t) {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#0B0B0C'; ctx.fillRect(0, 0, W, H);
    const glow = [];
    for (let pass = 0; pass < 2; pass++) {       // pass 0: field squares; pass 1: alive squares on top (they fly)
      for (let i = 0; i < N; i++) {
        if ((pass === 1) !== (alive[i] === 1)) continue;
        const c = cur(i, t, tmp); if (c[3] < 0.01) continue;
        const bw = c[4];
        let x = ox + (i % cols) * pitch, y = oy + Math.floor(i / cols) * pitch, s = size;
        if (bw > 0 && slot[i] >= 0) {
          const k = slot[i];
          x += (bx + (k % BC) * bp - x) * bw; y += (by + Math.floor(k / BC) * bp - y) * bw; s += (bs - s) * bw;
        }
        if (s < 12 && c[0] > 200 && c[1] > 110 && c[2] < 90) glow.push(x, y, s, c[3] * Math.min(1, (12 - s) / 4));
        ctx.fillStyle = `rgba(${c[0]|0},${c[1]|0},${c[2]|0},${c[3].toFixed(3)})`;
        ctx.fillRect(x, y, s, s);
      }
    }
    // soft glow under lit squares, drawn additively on top
    ctx.globalCompositeOperation = 'lighter';
    for (let g = 0; g < glow.length; g += 4) {
      const [x, y, s, a] = [glow[g], glow[g+1], glow[g+2], glow[g+3]], r = Math.min(5, Math.max(1.5, s * 0.45));
      ctx.fillStyle = `rgba(255,140,20,${(0.13 * a).toFixed(3)})`; ctx.fillRect(x - r, y - r, s + 2*r, s + 2*r);
    }
    ctx.globalCompositeOperation = 'source-over';
  }

  // copy, counter, legend
  const $ = id => document.getElementById(id);
  const elCount = $('count'), elLine = $('line'), elSub = $('sub'), elOne = $('onein'), btn = $('next'), elSteps = $('steps'),
        legFake = $('legfake'), lostSw = $('lostsw'), elWrap = $('cwrap'), elCsub = $('countsub'), elBound = $('bound'),
        elVsmall = $('vsmall');
  $('vfoot').textContent = VID[4]; elVsmall.textContent = VID[3];
  const pct = x => (100 * x).toFixed(1) + '%';
  const EXACT = [C.alive_gross_win / C.alive, C.gross_win / C.n, C.net_win / C.n];
  let state = 0, animEnd = 0, oneAt = Infinity, settled = true, goAt = 0, settleAt = -1;
  function copy(s) {
    elLine.textContent = VIDEO ? VID[s] : LINES[s][0]; elSub.textContent = LINES[s][1];
    btn.textContent = ['Reveal the dead →', 'Add modelled costs →', 'Replay'][s];
    elSteps.innerHTML = [0,1,2].map(k => k === s ? `<b>${k+1}</b>` : `${k+1}`).join(' · ');
    legFake.style.opacity = .25;   // lit only while the red flash plays
    const sw = s === 0 ? GREY : LOST;
    lostSw.style.background = `rgb(${sw})`; lostSw.style.border = s === 0 ? '0' : '1px solid #3A3D44';
  }
  function showValue(s) { elCount.textContent = pct(EXACT[s]); elCsub.textContent = SUBS[s]; }

  function go(s, animate) {
    const t = clock(), anim = animate && !reduce;
    for (let i = 0; i < N; i++) {
      const c = cur(i, t, tmp), o = i*4, l = look(i, s);
      c0[o] = c[0]; c0[o+1] = c[1]; c0[o+2] = c[2]; c0[o+3] = c[3]; b0[i] = c[4];
      c2[o] = l[0]; c2[o+1] = l[1]; c2[o+2] = l[2]; c2[o+3] = l[3]; b2[i] = l[4];
      hasMid[i] = 0; dl[i] = t; du[i] = 0;
      if (!anim) continue;
      if (s === 1) {
        if (alive[i]) { dl[i] = t + jit[i] * 0.25; du[i] = 1.9; }                 // zoom-out: the block flies apart
        else { dl[i] = t + 0.7 + jit[i] * 1.4; du[i] = 0.45; }                      // the dead fill in around it
      } else if (s === 2) {
        if (gross[i] && !net[i]) { hasMid[i] = 1; cm.set(RED, i*3); dl[i] = t + jit[i] * 0.9; du[i] = 1.25; }   // flash red, go out
        else if (!gross[i] && net[i]) { dl[i] = t + 0.6 + jit[i] * 0.9; du[i] = 0.6; }                           // 50 new winners
      } else { dl[i] = t; du[i] = alive[i] ? 1.1 : 0.6; }                           // replay: back into the block
    }
    state = s; copy(s); elOne.style.opacity = 0; elBound.style.opacity = 0; elVsmall.style.opacity = 0; oneAt = Infinity;
    goAt = t; settleAt = -1;
    if (anim && s === 2) legFake.style.opacity = 1;
    animEnd = anim ? t + [1.1, 2.55, 2.15][s] : t;
    elCount.style.color = 'var(--amber)'; settled = false; kick();
  }

  // autoplay schedule (also used by Replay); ~2 s pause on every state
  let plan = [];
  const PLAN = [[2.6, () => go(1, true)], [6.95, () => go(2, true)], [12.0, () => { document.body.dataset.done = '1'; }]];
  function play() {
    if (reduce) { go(0, false); return; }
    const t = clock(), lead = state === 0 && settled ? 0 : 1.1;
    if (lead) go(0, true);
    plan = PLAN.map(([d, f]) => [t + lead + d, f]); kick();
  }
  function frame() {
    const t = clock();
    while (plan.length && plan[0][0] <= t) plan.shift()[1]();
    draw(t);
    // the counter only ever shows the three real values: it dims while the squares move, then the new value fades in
    if (!settled) {
      if (t < animEnd) elWrap.style.opacity = Math.max(0.25, 1 - (t - goAt) / 0.3);
      else {
        settled = true; settleAt = t; showValue(state); legFake.style.opacity = .25;
        if (state === 2) { elCount.style.color = 'var(--red)'; oneAt = t + 0.35; }
      }
    }
    if (settleAt >= 0) elWrap.style.opacity = Math.min(1, 0.25 + 0.75 * (t - settleAt) / 0.35);
    if (t >= oneAt) { const a = Math.min(1, (t - oneAt) / 0.6); elOne.style.opacity = a; elBound.style.opacity = a; elVsmall.style.opacity = a; }
    return !settled || plan.length || (oneAt !== Infinity && t < oneAt + 0.7) || (settleAt >= 0 && t < settleAt + 0.4);
  }
  let rafOn = false;
  function kick() { if (virt || rafOn) return; rafOn = true; requestAnimationFrame(loop); }
  function loop() { if (virt) { rafOn = false; return; } if (frame()) requestAnimationFrame(loop); else rafOn = false; }

  btn.addEventListener('click', () => {
    if (state === 2 && (settled || reduce)) { plan = []; play(); return; }
    plan = []; go((state + 1) % 3, true);
  });

  // hover
  const tip = $('tip');
  const sign = v => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v / 10).toLocaleString('en-US', {minimumFractionDigits: 1, maximumFractionDigits: 1}) + '%';
  function hit(x, y) {
    if (state === 0 && settled) {
      const cx = Math.floor((x - bx + (bp - bs) / 2) / bp), cy = Math.floor((y - by + (bp - bs) / 2) / bp), k = cy * BC + cx;
      return (cx >= 0 && cx < BC && cy >= 0 && k < aliveIdx.length) ? aliveIdx[k] : -1;
    }
    const cx = Math.floor((x - ox) / pitch), cy = Math.floor((y - oy) / pitch), i = cy * cols + cx;
    return (cx < 0 || cx >= cols || cy < 0 || i >= N || i < 0 || c2[i*4+3] < 0.5) ? -1 : i;
  }
  field.addEventListener('mousemove', (ev) => {
    const r = field.getBoundingClientRect(), x = ev.clientX - r.left, y = ev.clientY - r.top, i = hit(x, y);
    if (i < 0) { tip.style.display = 'none'; return; }
    const d = D.days[i];
    const life = alive[i] ? 'alive today' : (d < 0 ? 'dead · last trade on launch day' : `dead · lasted ${d} d`);
    tip.innerHTML = `${D.id[i]} <span class="g">· ${D.dex[D.d[i]]}</span><br>${life}<br>` +
      `<span class="g">before costs:</span> ${gross[i] ? 'made money' : 'lost'}` +
      (state === 2 ? `<br><span class="g">net, 1 h late:</span> ${sign(D.net[i])}` : '');
    tip.style.display = 'block';
    const tw = tip.offsetWidth; tip.style.left = Math.min(x + 14, r.width - tw - 6) + 'px'; tip.style.top = (y + 14) + 'px';
  });
  field.addEventListener('mouseleave', () => tip.style.display = 'none');

  // start in state 1 (index 0) at rest
  for (let i = 0; i < N; i++) { const l = look(i, 0), o = i*4; c0.set(l.slice(0, 4), o); c2.set(l.slice(0, 4), o); b0[i] = b2[i] = l[4]; }
  copy(0); showValue(0);
  new ResizeObserver(layout).observe(field); layout();

  // play once, the first time the hero is mostly in view
  let played = false;
  if (AUTOPLAY && !reduce && 'IntersectionObserver' in window) {
    const io = new IntersectionObserver((es) => {
      if (!played && es.some(e => e.isIntersecting)) { played = true; io.disconnect(); play(); }
    }, {threshold: 0.6});
    io.observe($('wrap'));
  }

  // hooks for frame-exact recordings
  window.heroVirtual = () => { vt = clock(); virt = true; };
  window.heroStep = (dt) => { vt += dt; frame(); };
  window.heroPlay = () => { played = true; plan = []; play(); };
  window.heroWhere = () => {       // position of a lit (net-winning, dead) square in the field, for screenshots
    const i = [...Array(N).keys()].find(i => net[i] && !alive[i] && (i % cols) > cols * 0.45 && Math.floor(i / cols) > 12);
    return {x: ox + (i % cols) * pitch + size / 2, y: oy + Math.floor(i / cols) * pitch + size / 2};
  };
})();
</script>
</body></html>
"""
