// Status: Curious — animated brand mark.
//
// Usage: <canvas class="sc-emblem" data-variant="neon"></canvas> anywhere on the page, then load
// this script. Every such canvas animates on its own. A .sc-wordmark next to it picks up the same
// palette for its gradient text. No dependencies, no build step.
//
// Everything is drawn in a 200 × 300 "design space" and scaled to the canvas. The question mark is
// one sampled path (arc → bezier → line), so anything can be placed "t of the way along it".
// Motion is all sines and phases, so it loops smoothly and never needs random state per frame.
// It pauses when off-screen, and draws a single still frame for prefers-reduced-motion.
(function () {
  "use strict";

  // Cyclic palettes (first stop == last) so colors can flow along the path without a seam.
  const PALETTES = {
    neon: ["#00D8FF", "#1F6BFF", "#7A2CFF", "#E0218A", "#FF6A00", "#7A2CFF", "#00D8FF"],
    aurora: ["#00F0A8", "#00B4FF", "#2E5BFF", "#7B2FF7", "#00B4FF", "#00F0A8"],
    ember: ["#FFB300", "#FF5E00", "#F0124F", "#A10FB5", "#F0124F", "#FFB300"],
    mono: ["#7DF9FF", "#00B7FF", "#0057FF", "#00B7FF", "#7DF9FF"],
  };
  // Gradient used for the "CURIOUS" text (non-cyclic, left → right)
  const WORD_STOPS = {
    neon: ["#00D8FF", "#1F6BFF", "#7A2CFF", "#E0218A", "#FF6A00"],
    aurora: ["#00F0A8", "#00B4FF", "#2E5BFF", "#7B2FF7"],
    ember: ["#FFB300", "#FF5E00", "#F0124F", "#A10FB5"],
    mono: ["#7DF9FF", "#00B7FF", "#0057FF"],
  };

  const W = 200;
  const H = 300;
  const TAU = Math.PI * 2;
  const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ── small helpers ──
  const hex = (h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
  const mix = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
  const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
  const frac = (x) => x - Math.floor(x);
  // Deterministic pseudo-random, so the layout is identical on every load
  const rand = (i) => frac(Math.sin(i * 127.1 + 311.7) * 43758.5453);

  function paletteSampler(stops) {
    const cols = stops.map(hex);
    return (t) => {
      t = frac(t) * (cols.length - 1);
      const i = Math.floor(t);
      return mix(cols[i], cols[Math.min(i + 1, cols.length - 1)], t - i);
    };
  }

  // ── the question-mark path ──
  const HOOK = { x: 100, y: 94, r: 64 };
  const DOT = { x: 100, y: 260, r: 13 };

  function buildPath() {
    const pts = [];
    const a0 = (160 * Math.PI) / 180;
    const a1 = (400 * Math.PI) / 180;
    for (let i = 0; i <= 140; i++) {
      const a = a0 + ((a1 - a0) * i) / 140;
      pts.push({ x: HOOK.x + HOOK.r * Math.cos(a), y: HOOK.y + HOOK.r * Math.sin(a) });
    }
    // Bezier from the end of the arc, continuing its tangent, into the stem
    const p0 = pts[pts.length - 1];
    const tan = { x: -Math.sin(a1), y: Math.cos(a1) };
    const c1 = { x: p0.x + tan.x * 34, y: p0.y + tan.y * 34 };
    const c2 = { x: 100, y: 152 };
    const p3 = { x: 100, y: 180 };
    for (let i = 1; i <= 50; i++) {
      const u = i / 50;
      const v = 1 - u;
      pts.push({
        x: v * v * v * p0.x + 3 * v * v * u * c1.x + 3 * v * u * u * c2.x + u * u * u * p3.x,
        y: v * v * v * p0.y + 3 * v * v * u * c1.y + 3 * v * u * u * c2.y + u * u * u * p3.y,
      });
    }
    for (let i = 1; i <= 16; i++) pts.push({ x: 100, y: 180 + (34 * i) / 16 });

    // Cumulative length + unit normals, so we can place things by t and offset sideways
    let total = 0;
    pts[0].s = 0;
    for (let i = 1; i < pts.length; i++) {
      total += Math.hypot(pts[i].x - pts[i - 1].x, pts[i].y - pts[i - 1].y);
      pts[i].s = total;
    }
    for (let i = 0; i < pts.length; i++) {
      const a = pts[Math.max(0, i - 1)];
      const b = pts[Math.min(pts.length - 1, i + 1)];
      const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
      pts[i].nx = -(b.y - a.y) / len;
      pts[i].ny = (b.x - a.x) / len;
      pts[i].t = pts[i].s / total;
    }
    return { pts, total };
  }

  const PATH = buildPath();

  function at(t) {
    const pts = PATH.pts;
    t = Math.max(0, Math.min(1, t));
    let lo = 0;
    let hi = pts.length - 1;
    while (hi - lo > 1) {
      const mid = (lo + hi) >> 1;
      if (pts[mid].t < t) lo = mid;
      else hi = mid;
    }
    const a = pts[lo];
    const b = pts[hi];
    const k = b.t === a.t ? 0 : (t - a.t) / (b.t - a.t);
    return { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, nx: a.nx, ny: a.ny };
  }

  // ── static layout (computed once) ──
  // Network nodes: some ride the arc (offset a little to either side), some float inside the hook.
  const NODES = [];
  for (let i = 0; i < 11; i++) {
    const t = 0.02 + i * 0.058 + (rand(i) - 0.5) * 0.02;
    const p = at(t);
    const off = (rand(i + 20) - 0.5) * 22;
    NODES.push({ x: p.x + p.nx * off, y: p.y + p.ny * off, t, r: 2.2 + rand(i + 40) * 2.4, ph: rand(i + 60) * TAU });
  }
  [
    [74, 88], [92, 64], [116, 62], [84, 108], [104, 92], [70, 64],
  ].forEach(([x, y], i) =>
    NODES.push({ x, y, t: 0.15 + i * 0.07, r: 1.8 + rand(i + 80) * 2, ph: rand(i + 90) * TAU })
  );
  const EDGES = [];
  for (let i = 0; i < NODES.length; i++) {
    for (let j = i + 1; j < NODES.length; j++) {
      const d = Math.hypot(NODES[i].x - NODES[j].x, NODES[i].y - NODES[j].y);
      if (d < 44) EDGES.push([i, j, d]);
    }
  }
  const SPARKLES = [
    { x: 26, y: 62, s: 8, ph: 0.0 },
    { x: 166, y: 26, s: 10, ph: 1.7 },
    { x: 186, y: 58, s: 5, ph: 3.1 },
    { x: 38, y: 150, s: 4.5, ph: 4.4 },
    { x: 150, y: 196, s: 5, ph: 2.3 },
  ];
  const DUST = Array.from({ length: 22 }, (_, i) => ({
    x: rand(i + 100) * W,
    y: rand(i + 200) * H,
    r: 0.5 + rand(i + 300) * 1.1,
    v: 3 + rand(i + 400) * 6,
    ph: rand(i + 500) * TAU,
  }));

  // ── one animated emblem ──
  function Emblem(canvas) {
    const ctx = canvas.getContext("2d");
    let variant = canvas.dataset.variant || "neon";
    let sample = paletteSampler(PALETTES[variant] || PALETTES.neon);
    let running = false;
    let visible = true;
    let raf = 0;
    const start = performance.now() - 4000; // start mid-motion, not from a cold frame
    let scale = 1;
    let ox = 0;
    let oy = 0;

    function resize() {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.round(rect.width * dpr));
      canvas.height = Math.max(1, Math.round(rect.height * dpr));
      scale = Math.min(canvas.width / W, canvas.height / H);
      ox = (canvas.width - W * scale) / 2;
      oy = (canvas.height - H * scale) / 2;
    }

    const isLight = () => document.documentElement.getAttribute("data-theme") === "light";

    function color(t, light) {
      const c = sample(t);
      return light ? mix(c, [10, 10, 30], 0.18) : c;
    }

    function star(x, y, s, rot) {
      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(rot);
      ctx.beginPath();
      for (let k = 0; k < 4; k++) {
        const a = (k * Math.PI) / 2;
        ctx.quadraticCurveTo(0, 0, Math.cos(a) * s, Math.sin(a) * s);
        ctx.quadraticCurveTo(0, 0, Math.cos(a + Math.PI / 4) * s * 0.18, Math.sin(a + Math.PI / 4) * s * 0.18);
      }
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }

    function draw(now) {
      const time = (now - start) / 1000;
      const light = isLight();
      const flow = time * 0.045; // how fast the colors slide along the tube
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.setTransform(scale, 0, 0, scale, ox, oy);
      ctx.globalCompositeOperation = light ? "source-over" : "lighter";
      ctx.lineCap = "round";
      ctx.lineJoin = "round";

      // 1. drifting dust
      for (const d of DUST) {
        const y = frac((d.y - time * d.v) / H) * H;
        const a = 0.25 + 0.25 * Math.sin(time * 1.3 + d.ph);
        ctx.fillStyle = rgba(color(d.x / W + flow, light), light ? a * 0.6 : a);
        ctx.beginPath();
        ctx.arc(d.x + Math.sin(time * 0.5 + d.ph) * 4, y, d.r, 0, TAU);
        ctx.fill();
      }

      // 2. network edges (nodes breathe on small Lissajous orbits)
      const pos = NODES.map((n, i) => ({
        x: n.x + Math.sin(time * 0.7 + n.ph) * 2.6,
        y: n.y + Math.cos(time * (0.55 + (i % 3) * 0.12) + n.ph) * 2.6,
      }));
      ctx.lineWidth = 0.9;
      for (const [i, j, d] of EDGES) {
        const pulse = 0.5 + 0.5 * Math.sin(time * 1.6 - (NODES[i].t + NODES[j].t) * 9);
        const a = Math.pow(1 - d / 44, 1.2) * (0.25 + 0.45 * pulse);
        ctx.strokeStyle = rgba(color((NODES[i].t + NODES[j].t) / 2 + flow, light), light ? a * 0.8 : a);
        ctx.beginPath();
        ctx.moveTo(pos[i].x, pos[i].y);
        ctx.lineTo(pos[j].x, pos[j].y);
        ctx.stroke();
      }
      // a signal hopping along one edge at a time
      if (EDGES.length) {
        const hop = time * 1.4;
        const e = EDGES[Math.floor(hop) % EDGES.length];
        const k = frac(hop);
        const a = pos[e[0]];
        const b = pos[e[1]];
        ctx.fillStyle = light ? "rgba(20,20,40,0.7)" : "rgba(255,255,255,0.9)";
        ctx.beginPath();
        ctx.arc(a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k, 1.4, 0, TAU);
        ctx.fill();
      }

      // 3. the tube: wide soft glow, then the bright core, then a thin hot center line
      const pts = PATH.pts;
      const passes = light
        ? [[16, 0.12], [9.5, 1], [2.4, 0.4]]
        : [[32, 0.06], [19, 0.12], [9.5, 1], [2.8, 0.6]];
      passes.forEach(([w, a], pass) => {
        ctx.lineWidth = w;
        const step = 4;
        for (let i = 0; i < pts.length - 1; i += step) {
          const j = Math.min(i + step, pts.length - 1);
          const c = color(pts[i].t * 0.85 - flow, light);
          ctx.strokeStyle = pass === passes.length - 1 ? rgba(mix(c, [255, 255, 255], light ? 0.5 : 0.65), a) : rgba(c, a);
          ctx.beginPath();
          ctx.moveTo(pts[i].x, pts[i].y);
          for (let k = i + 1; k <= j; k++) ctx.lineTo(pts[k].x, pts[k].y);
          ctx.stroke();
        }
      });

      // 4. circuit traces beside the lower curve and stem, with marching dashes and end pads
      [-13, 13].forEach((off, side) => {
        const t0 = 0.74;
        const t1 = 0.985;
        ctx.lineWidth = 1.1;
        ctx.setLineDash([3, 5]);
        ctx.lineDashOffset = -time * 14 * (side ? 1 : -1);
        ctx.strokeStyle = rgba(color(0.75 + side * 0.1 - flow, light), light ? 0.6 : 0.75);
        ctx.beginPath();
        for (let t = t0; t <= t1; t += 0.006) {
          const p = at(t);
          if (t === t0) ctx.moveTo(p.x + p.nx * off, p.y + p.ny * off);
          else ctx.lineTo(p.x + p.nx * off, p.y + p.ny * off);
        }
        ctx.stroke();
        ctx.setLineDash([]);
        [t0, t1].forEach((t) => {
          const p = at(t);
          ctx.beginPath();
          ctx.arc(p.x + p.nx * off, p.y + p.ny * off, 2, 0, TAU);
          ctx.stroke();
        });
      });

      // 5. data packets riding the tube, each with a fading tail
      for (let k = 0; k < 3; k++) {
        const head = frac(time * 0.16 + k / 3);
        for (let s = 0; s < 14; s++) {
          const t = head - s * 0.006;
          if (t < 0) break;
          const p = at(t);
          const a = (1 - s / 14) * (light ? 0.7 : 0.95);
          ctx.fillStyle = s === 0 ? (light ? `rgba(255,255,255,${a})` : `rgba(255,255,255,${a})`) : rgba(color(t - flow, light), a * 0.8);
          ctx.beginPath();
          ctx.arc(p.x, p.y, s === 0 ? 3.4 : 3 * (1 - s / 16), 0, TAU);
          ctx.fill();
        }
      }

      // 6. nodes: soft halo + crisp core, gently pulsing
      pos.forEach((p, i) => {
        const n = NODES[i];
        const glow = 0.55 + 0.45 * Math.sin(time * 2 + n.ph);
        const c = color(n.t + flow, light);
        if (!light) {
          const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, n.r * 4);
          g.addColorStop(0, rgba(c, 0.5 * glow));
          g.addColorStop(1, rgba(c, 0));
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(p.x, p.y, n.r * 4, 0, TAU);
          ctx.fill();
        }
        ctx.fillStyle = light ? rgba(c, 0.95) : rgba(mix(c, [255, 255, 255], 0.35 * glow), 1);
        ctx.beginPath();
        ctx.arc(p.x, p.y, n.r * (0.85 + 0.15 * glow), 0, TAU);
        ctx.fill();
      });

      // 7. a tiny live bar chart inside the hook
      for (let b = 0; b < 4; b++) {
        const h = 7 + 9 * (0.5 + 0.5 * Math.sin(time * (1.1 + b * 0.27) + b * 1.9)) + b * 3;
        const x = 116 + b * 6.5;
        ctx.fillStyle = rgba(color(0.45 + b * 0.06 - flow, light), light ? 0.85 : 0.9);
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x, 130 - h, 4.2, h, 1.5);
        else ctx.rect(x, 130 - h, 4.2, h);
        ctx.fill();
      }

      // 8. the dot: radar ping, ring, glowing core
      const cyc = frac(time / 2.6);
      const dotC = color(0.98 - flow, light);
      ctx.lineWidth = 2;
      ctx.strokeStyle = rgba(dotC, (1 - cyc) * (light ? 0.5 : 0.7));
      ctx.beginPath();
      ctx.arc(DOT.x, DOT.y, DOT.r + 4 + cyc * 26, 0, TAU);
      ctx.stroke();
      ctx.lineWidth = 2.4;
      ctx.strokeStyle = rgba(dotC, light ? 0.9 : 0.95);
      ctx.beginPath();
      ctx.arc(DOT.x, DOT.y, DOT.r + 5, 0, TAU);
      ctx.stroke();
      if (!light) {
        const g = ctx.createRadialGradient(DOT.x, DOT.y, 0, DOT.x, DOT.y, DOT.r * 3.2);
        g.addColorStop(0, rgba(dotC, 0.55));
        g.addColorStop(1, rgba(dotC, 0));
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(DOT.x, DOT.y, DOT.r * 3.2, 0, TAU);
        ctx.fill();
      }
      const core = ctx.createRadialGradient(DOT.x - 3, DOT.y - 3, 1, DOT.x, DOT.y, DOT.r);
      core.addColorStop(0, light ? "rgba(255,255,255,1)" : "rgba(255,255,255,0.95)");
      core.addColorStop(0.45, rgba(dotC, 1));
      core.addColorStop(1, rgba(mix(dotC, [0, 0, 40], 0.35), 1));
      ctx.fillStyle = core;
      ctx.beginPath();
      ctx.arc(DOT.x, DOT.y, DOT.r * (0.92 + 0.08 * Math.sin(time * 3)), 0, TAU);
      ctx.fill();
      // stem → dot connector
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = rgba(color(0.97 - flow, light), 0.8);
      ctx.beginPath();
      ctx.moveTo(100, 216);
      ctx.lineTo(100, DOT.y - DOT.r - 5);
      ctx.stroke();

      // 9. sparkles: twinkle (sin²) and turn slowly
      for (const s of SPARKLES) {
        const tw = Math.pow(Math.sin(time * 1.2 + s.ph), 2);
        const c = color(s.x / W * 0.6 + 0.2 + flow, light);
        ctx.fillStyle = rgba(mix(c, [255, 255, 255], light ? 0 : 0.45), 0.35 + 0.65 * tw);
        star(s.x, s.y, s.s * (0.55 + 0.45 * tw), time * 0.3 + s.ph);
      }
      ctx.globalCompositeOperation = "source-over";
    }

    function loop(now) {
      if (!running) return;
      draw(now);
      raf = requestAnimationFrame(loop);
    }

    function play() {
      if (running || reduceMotion || !visible) return;
      running = true;
      raf = requestAnimationFrame(loop);
    }

    function stop() {
      running = false;
      cancelAnimationFrame(raf);
    }

    function redraw() {
      resize();
      draw(performance.now());
    }

    new ResizeObserver(redraw).observe(canvas);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((entries) => {
        visible = entries[0].isIntersecting;
        if (visible) play();
        else stop();
      }).observe(canvas);
    }
    // Theme toggles change the look even when paused (reduced motion)
    new MutationObserver(() => {
      if (!running) draw(performance.now());
    }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    resize();
    draw(performance.now() + 1800);
    play();

    return {
      setVariant(v) {
        variant = PALETTES[v] ? v : "neon";
        canvas.dataset.variant = variant;
        sample = paletteSampler(PALETTES[variant]);
        applyWordmark(canvas, variant);
        if (!running) draw(performance.now());
      },
    };
  }

  // The gradient text in the wordmark follows the emblem's palette
  function applyWordmark(canvas, variant) {
    const brand = canvas.closest(".sc-brand");
    const word = brand && brand.querySelector(".sc-word2");
    if (!word) return;
    const stops = WORD_STOPS[variant] || WORD_STOPS.neon;
    word.style.setProperty("--sc-grad", `linear-gradient(90deg, ${stops.join(", ")}, ${stops[0]})`);
  }

  function init(root) {
    (root || document).querySelectorAll("canvas.sc-emblem").forEach((c) => {
      if (c.__sc) return;
      c.__sc = Emblem(c);
      applyWordmark(c, c.dataset.variant || "neon");
    });
  }

  window.StatusCurious = { init, palettes: Object.keys(PALETTES) };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => init());
  else init();
})();
