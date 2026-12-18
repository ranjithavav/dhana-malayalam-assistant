"use strict";
// Dhana's face: two glowing eyes that blink, look around, follow the pointer and show a mood.
// Reads the orb's data-state (idle / listening / thinking / speaking / error) and data-mood
// (happy / confused / sad / music / sleepy) — app.js only sets those; all motion lives here and in CSS.
(() => {
  const orb = document.getElementById("orb");
  if (!orb) return;
  const eyes = orb.querySelector(".eyes");
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const rnd = (a, b) => a + Math.random() * (b - a);
  let gazeTimer = 0, pointerUntil = 0, lastActive = performance.now();

  const look = (x, y) => { eyes.style.setProperty("--gx", `${x.toFixed(1)}px`); eyes.style.setProperty("--gy", `${y.toFixed(1)}px`); };
  const state = () => orb.dataset.state || "idle";
  const mood = () => orb.dataset.mood || "";

  // ---------- blinking ----------
  function blink() {
    const closed = ["music", "sleepy"].includes(mood());
    if (!closed && !document.hidden) {
      orb.classList.add("blink");
      setTimeout(() => orb.classList.remove("blink"), 120);
      if (Math.random() < 0.2) setTimeout(() => { orb.classList.add("blink"); setTimeout(() => orb.classList.remove("blink"), 110); }, 260);
    }
    setTimeout(blink, state() === "listening" ? rnd(3500, 7000) : rnd(2200, 5500));
  }

  // ---------- where the eyes look ----------
  function gaze() {
    clearTimeout(gazeTimer);
    const s = state(), m = mood();
    let next = rnd(1400, 3800);
    if (performance.now() < pointerUntil && s === "idle") { gazeTimer = setTimeout(gaze, 500); return; }
    if (s === "thinking") { look(Math.random() < 0.5 ? -9 : 9, rnd(-9, -6)); next = rnd(450, 900); }
    else if (s === "listening") { look(rnd(-1.5, 1.5), rnd(-1, 1)); next = rnd(900, 1600); }
    else if (s === "speaking") { look(rnd(-3, 3), rnd(-2, 1)); next = rnd(900, 1800); }
    else if (s === "error" || m === "sad") look(rnd(-2, 2), 6);
    else if (m === "sleepy") look(0, 5);
    else if (m === "music") look(0, -1);
    else if (calm) look(0, 0);
    else if (Math.random() < 0.3) look(0, 0);
    else look(rnd(-8, 8), rnd(-5, 4));
    gazeTimer = setTimeout(gaze, next);
  }

  // follow the pointer while idle
  window.addEventListener("pointermove", (e) => {
    lastActive = performance.now();
    if (calm || state() !== "idle" || mood() === "music") return;
    const r = orb.getBoundingClientRect();
    const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2);
    const d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 260);
    look((dx / d) * 10 * k, (dy / d) * 7 * k);
    pointerUntil = performance.now() + 1800;
    if (mood() === "sleepy") orb.dataset.mood = "";
  }, { passive: true });

  // ---------- sleepy after a long quiet time ----------
  setInterval(() => {
    if (state() === "idle" && !mood() && performance.now() - lastActive > 120000) { orb.dataset.mood = "sleepy"; gaze(); }
  }, 5000);

  // react at once when the state or mood changes
  new MutationObserver(() => {
    lastActive = performance.now();
    if (state() !== "idle" && mood() === "sleepy") orb.dataset.mood = "";
    pointerUntil = 0;
    gaze();
  }).observe(orb, { attributes: true, attributeFilter: ["data-state", "data-mood"] });

  ["keydown", "pointerdown"].forEach((ev) => window.addEventListener(ev, () => {
    lastActive = performance.now();
    if (mood() === "sleepy") orb.dataset.mood = "";
  }, { passive: true }));

  setTimeout(blink, 1500);
  gaze();
})();
