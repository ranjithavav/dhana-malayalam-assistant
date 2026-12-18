"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), input = $("input"), form = $("composer"), orb = $("orb"), statusEl = $("status");
  const send = $("send"), micBtn = $("mic");

  // ---------- settings (stored per browser) ----------
  const prefs = Object.assign({ voice: "", speed: 1.0, autoplay: true, showHeard: true, wake: false, wakeSens: "" },
    JSON.parse(localStorage.getItem("dhana.prefs") || "{}"));
  const savePrefs = () => localStorage.setItem("dhana.prefs", JSON.stringify(prefs));

  let info = null;
  let voiceReady = false, earsReady = false;
  let idleText = "";

  let setState = function (state, text) {
    orb.dataset.state = state;
    statusEl.textContent = text ?? idleText;
  };

  function refreshIdleText() {
    if (earsReady && wake.on) idleText = "“ഹേ ധന” എന്ന് വിളിക്കൂ, അല്ലെങ്കിൽ മൈക്ക് അമർത്തൂ";
    else if (earsReady) idleText = "മൈക്ക് അമർത്തി സംസാരിക്കൂ, അല്ലെങ്കിൽ ടൈപ്പ് ചെയ്യൂ";
    else if (info && info.speech_input.status === "error") idleText = "ടൈപ്പ് ചെയ്ത് ചോദിക്കൂ (മൈക്ക് ലഭ്യമല്ല)";
    else idleText = "ടൈപ്പ് ചെയ്ത് ചോദിക്കൂ… (ശബ്ദ മോഡലുകൾ ലോഡ് ചെയ്യുന്നു)";
    if (!secureMic()) idleText = "ടൈപ്പ് ചെയ്ത് ചോദിക്കൂ (മൈക്കിന് https വേണം)";
    if (orb.dataset.state === "idle") statusEl.textContent = idleText;
  }

  function secureMic() { return window.isSecureContext && navigator.mediaDevices && window.AudioWorkletNode; }

  async function loadInfo() {
    try {
      info = await (await fetch("/api/info")).json();
    } catch { setTimeout(loadInfo, 3000); return; }
    voiceReady = info.voice.status === "ready";
    earsReady = info.speech_input.status === "ready" && secureMic();
    micBtn.disabled = !earsReady;
    $("credit").textContent = voiceReady ? `ശബ്ദം: ${info.voice.credit}` : "";
    const sel = $("voice");
    if (!sel.options.length) {
      for (const v of info.voice.voices) { const o = document.createElement("option"); o.value = v.id; o.textContent = v.name; sel.append(o); }
      sel.value = prefs.voice || info.voice.default;
    }
    refreshIdleText();
    setupWakeUI();
    if (info.voice.status === "loading" || info.speech_input.status === "loading") setTimeout(loadInfo, 3000);
  }

  // settings panel
  $("settings-btn").addEventListener("click", () => {
    const open = $("settings").classList.toggle("hidden") === false;
    $("settings-btn").setAttribute("aria-expanded", String(open));
  });
  $("voice").addEventListener("change", (e) => { prefs.voice = e.target.value; savePrefs(); });
  $("speed").value = prefs.speed; $("speed-val").textContent = `${Number(prefs.speed).toFixed(2)}×`;
  $("speed").addEventListener("input", (e) => { prefs.speed = Number(e.target.value); $("speed-val").textContent = `${prefs.speed.toFixed(2)}×`; savePrefs(); });
  $("autoplay").checked = prefs.autoplay;
  $("autoplay").addEventListener("change", (e) => { prefs.autoplay = e.target.checked; savePrefs(); if (!prefs.autoplay) stopSpeaking(); });
  $("show-heard").checked = prefs.showHeard;
  $("show-heard").addEventListener("change", (e) => { prefs.showHeard = e.target.checked; savePrefs(); });

  // ---------- messages ----------
  // Only the latest exchange is shown: a new question (or a reminder) sends the previous one away.
  let turn = null;
  function newTurn() {
    for (const old of chat.querySelectorAll(".turn:not(.leaving), .hint")) {
      old.style.height = `${old.offsetHeight}px`;           // fixed height, so it can shrink smoothly
      old.classList.add("leaving");
      requestAnimationFrame(() => { old.style.height = "0px"; });
      setTimeout(() => old.remove(), 450);
    }
    turn = document.createElement("div");
    turn.className = "turn";
    chat.appendChild(turn);
  }

  function addMessage(role, text, meta, miss) {
    const isBot = role.startsWith("bot");
    if (!turn || !isBot || role.includes("reminder") || turn.querySelector(".msg.bot")) newTurn();
    const el = document.createElement("div");
    el.className = `msg ${role}${miss ? " miss" : ""}`;
    el.textContent = text;
    if (meta) { const m = document.createElement("span"); m.className = "meta"; m.textContent = meta; el.appendChild(m); }
    turn.appendChild(el);
    chat.scrollTop = 0;
    return el;
  }

  function addReplay(el, urls) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "replay"; b.textContent = "▶"; b.setAttribute("aria-label", "Play the answer again");
    b.addEventListener("click", (e) => { e.stopPropagation(); blockedAudio = null; speak(urls, performance.now()); });
    el.appendChild(b);
  }

  // ---------- music + mood of the face ----------
  let pendingMusic = null, moodTimer = 0, followUp = false;
  window.__music = null; // set below for debugging in the console
  const music = new DhanaMusic({ onChange: () => updateMood() });
  window.__music = music;

  let moodUntil = 0;
  function updateMood(m) {
    if (m) { clearTimeout(moodTimer); orb.dataset.mood = m; moodUntil = performance.now() + 3500; moodTimer = setTimeout(() => updateMood(), 3500); return; }
    if (performance.now() < moodUntil || orb.dataset.mood === "sleepy") return;  // let a reply's mood finish
    orb.dataset.mood = music.playing ? "music" : "";
  }

  // a music action waits for Dhana to finish speaking — or runs at once if you ask something new meanwhile
  function flushMusic() { if (pendingMusic) { const a = pendingMusic; pendingMusic = null; music.run(a); } }

  function onAction(a) {
    if (!a || a.type !== "music") return;
    if (["stop", "pause"].includes(a.action)) music.run(a);   // at once, so Dhana's answer is heard
    else pendingMusic = a;                                     // after Dhana has finished speaking
  }

  function showReply(r, t0) {
    const parts = [];
    if (r.skill) parts.push(`${r.skill} · ${Math.round(r.score * 100)}%`);
    if (r.asr_ms != null) parts.push(`കേൾവി ${Math.round(r.asr_ms)} ms`);
    parts.push(`ആകെ ${Math.round(performance.now() - t0)} ms`);
    const miss = !r.skill && !["name-only", "silence"].includes(r.method);
    const el = addMessage("bot", r.text, parts.join(" · "), miss);
    if (r.audio && r.audio.length) addReplay(el, r.audio);
    onAction(r.action);
    if (r.method === "name-only" && earsReady) followUp = true;  // "Hey Dhana" … pause … question
    updateMood(r.error ? "sad" : miss ? "confused" : (r.skill && !r.action) ? "happy" : "");
    if (r.audio && r.audio.length && prefs.autoplay) speak(r.audio, t0);
    else { setState("idle"); }
  }

  // ---------- speaking ----------
  // Phones only allow sound after a tap, and limit how many <audio> players a page may create. So Dhana's voice
  // goes through ONE Web Audio context: unlocked by the first tap, it then also plays answers that come after
  // "Hey Dhana" (no tap). Sentences are fetched ahead while the previous one plays.
  let speakToken = 0, current = null, blockedAudio = null;
  const voice = { ctx: null, gain: null };

  function voiceCtx() {
    if (!voice.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      voice.ctx = new AC();
      voice.gain = voice.ctx.createGain();
      voice.gain.connect(voice.ctx.destination);
    }
    return voice.ctx;
  }
  // every tap / key press keeps the voice unlocked (phones suspend it after the screen was off)
  const unlockVoice = () => {
    const c = voiceCtx();
    if (c.state !== "running") c.resume().catch(() => {});
    if (blockedAudio) { const b = blockedAudio; blockedAudio = null; speak(b, performance.now()); }
  };
  ["pointerdown", "keydown", "touchend"].forEach((ev) => document.addEventListener(ev, unlockVoice, { capture: true, passive: true }));

  async function ensureRunning(c) {
    if (c.state === "running") return true;
    try { await Promise.race([c.resume(), new Promise((r) => setTimeout(r, 400))]); } catch { /* blocked */ }
    return c.state === "running";
  }

  function stopSpeaking() {
    speakToken++;
    if (current) { try { current.onended = null; current.stop(); } catch { /* already stopped */ } current = null; }
    if (orb.dataset.state === "speaking") setState("idle");
  }

  async function speak(urls, t0) {
    stopSpeaking();
    const token = speakToken;
    const c = voiceCtx();
    setState("thinking", "ശബ്ദം തയ്യാറാക്കുന്നു…");
    if (!(await ensureRunning(c))) {
      if (token !== speakToken) return;
      blockedAudio = urls;                      // played on the next tap
      setState("idle", "ശബ്ദം കേൾക്കാൻ സ്ക്രീനിൽ ഒന്ന് ടാപ്പ് ചെയ്യൂ (Tap to hear)");
      return;
    }
    blockedAudio = null;
    const load = (u) => fetch(u).then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.arrayBuffer(); })
      .then((b) => c.decodeAudioData(b)).catch(() => null);
    const buffers = urls.map(() => null);
    buffers[0] = load(urls[0]);
    let first = true;
    for (let i = 0; i < urls.length; i++) {
      if (i + 1 < urls.length) buffers[i + 1] = load(urls[i + 1]);   // fetch the next sentence meanwhile
      const buf = await buffers[i];
      buffers[i] = null;
      if (token !== speakToken) return;
      if (!buf) continue;                                             // skip a sentence that failed
      if (c.state !== "running" && !(await ensureRunning(c))) {
        blockedAudio = urls.slice(i);
        setState("idle", "ശബ്ദം കേൾക്കാൻ സ്ക്രീനിൽ ഒന്ന് ടാപ്പ് ചെയ്യൂ (Tap to hear)");
        return;
      }
      await new Promise((done) => {
        const src = c.createBufferSource();
        src.buffer = buf;
        src.connect(voice.gain);
        src.onended = done;
        current = src;
        src.start();
        if (first) { first = false; setState("speaking", `സംസാരിക്കുന്നു… (ആദ്യ ശബ്ദം ${Math.round(performance.now() - t0)} ms)`); }
      });
      if (token !== speakToken) return;
    }
    current = null;
    setState("idle");
  }

  // Back to waiting: forget the conversation audio so the wake word does not fire on it
  const _setState = setState;
  setState = function (state, text) {
    const was = orb.dataset.state;
    _setState(state, text);
    music.duck(state !== "idle" && state !== "error");
    if (state === "idle" && was !== "idle" && wake.det) { wake.det.reset(); wake.quietUntil = performance.now() + 600; }
    if (state === "idle") flushMusic();
    if (state === "idle" && followUp) { followUp = false; setTimeout(() => { if (orb.dataset.state === "idle") { chime(); startListening(false); } }, 120); }
  };

  // ---------- typed questions ----------
  async function ask(text) {
    text = text.trim();
    if (!text) return;
    flushMusic();
    stopSpeaking();
    addMessage("user", text);
    input.value = "";
    send.disabled = true;
    setState("thinking", "ആലോചിക്കുന്നു…");
    const t0 = performance.now();
    try {
      const res = await fetch("/api/chat", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, voice: prefs.voice, speed: prefs.speed, audio: prefs.autoplay }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      showReply(await res.json(), t0);
    } catch (e) {
      addMessage("bot", "സെർവറുമായി ബന്ധപ്പെടാൻ കഴിഞ്ഞില്ല. Dhana ഓടുന്നുണ്ടോ എന്ന് നോക്കൂ.", String(e.message || e), true);
      setState("error", "കണക്ഷൻ പ്രശ്നം");
    } finally { send.disabled = false; }
  }

  form.addEventListener("submit", (e) => { e.preventDefault(); ask(input.value); });
  document.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => ask(c.textContent)));

  // ---------- listening (mic -> end-of-speech detection -> 16 kHz PCM -> server) ----------
  const mic = { ctx: null, stream: null, node: null, active: false, chunks: [], rate: 48000,
                speech: false, silenceMs: 0, totalMs: 0, floor: 0.004, held: false };
  // End of speech: a pause of SILENCE_END_MS (longer while the sentence is still short, so a pause between
  // words does not cut you off). Speech must rise above `start` to count, and only falls back to silence
  // below the lower `keep` level, so soft syllables are not taken for silence.
  const SILENCE_END_MS = 850, SILENCE_SHORT_MS = 1200, NO_SPEECH_MS = 7000, WAKE_GRACE_MS = 450;

  async function ensureMic() {
    if (mic.ctx) return;
    mic.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    mic.ctx = new AudioContext();
    mic.rate = mic.ctx.sampleRate;
    await mic.ctx.audioWorklet.addModule("/static/recorder-worklet.js");
    const src = mic.ctx.createMediaStreamSource(mic.stream);
    mic.node = new AudioWorkletNode(mic.ctx, "dhana-recorder");
    mic.node.port.onmessage = (e) => onAudio(e.data);
    src.connect(mic.node);
  }

  function onAudio(block) {
    if (!mic.active) {
      // learn the background noise level while idle: follows quiet moments quickly, rises only very slowly
      // (so talking — e.g. "Hey Dhana" itself — is not mistaken for background noise)
      const lv = rms(block);
      mic.floor = lv < mic.floor ? 0.7 * mic.floor + 0.3 * lv : 0.998 * mic.floor + 0.002 * lv;
      if (wake.pending) wake.pending.push(block);  // keep everything said while the wake word is being checked
      if (wake.on && wake.det) {
        wake.preroll.push(block);
        let n = 0; for (const b of wake.preroll) n += b.length;
        while (wake.preroll.length > 1 && n - wake.preroll[0].length >= mic.rate * PREROLL_S) n -= wake.preroll.shift().length;
        if (orb.dataset.state === "idle" && !wake.checking) wake.det.feed(block, mic.rate);
      }
      return;
    }
    mic.chunks.push(block);
    const ms = (block.length / mic.rate) * 1000;
    mic.totalMs += ms;
    const level = rms(block);
    orb.style.setProperty("--level", Math.min(1, level * 12).toFixed(2));
    const start = Math.max(0.010, mic.floor * 3), keep = Math.max(0.006, mic.floor * 1.8);
    if (mic.graceMs > 0) mic.graceMs -= ms;                       // the end of "Hey Dhana" itself
    else if (level > start || (mic.speech && level > keep)) { mic.speech = true; mic.silenceMs = 0; mic.speechMs += ms; }
    else if (mic.speech) mic.silenceMs += ms;
    const maxMs = ((info && info.speech_input.max_seconds) || 20) * 1000;
    if (mic.held) { if (mic.totalMs >= maxMs) finishListening(); return; }
    const endMs = mic.speechMs < 1500 ? SILENCE_SHORT_MS : SILENCE_END_MS;
    if ((mic.speech && mic.silenceMs >= endMs) || mic.totalMs >= maxMs) finishListening();
    else if (!mic.speech && mic.totalMs >= NO_SPEECH_MS) cancelListening("ഒന്നും കേട്ടില്ല");
  }

  function rms(b) { let s = 0; for (let i = 0; i < b.length; i++) s += b[i] * b[i]; return Math.sqrt(s / b.length); }

  async function startListening(held = false, preroll = null) {
    if (!earsReady || mic.active) return;
    flushMusic();
    stopSpeaking();
    try { await ensureMic(); } catch (e) {
      addMessage("bot", "മൈക്ക് ഉപയോഗിക്കാൻ അനുവാദം കിട്ടിയില്ല. ബ്രൗസറിൽ മൈക്ക് അനുവദിക്കൂ.", String(e.message || e), true);
      return;
    }
    if (mic.ctx.state === "suspended") await mic.ctx.resume();
    Object.assign(mic, { active: true, chunks: preroll ? preroll.slice() : [], speech: false, silenceMs: 0, totalMs: 0,
                         speechMs: 0, graceMs: preroll ? WAKE_GRACE_MS : 0, held });
    micBtn.classList.add("on");
    setState("listening", held ? "കേൾക്കുന്നു… (Space വിടുമ്പോൾ നിർത്തും)" : "കേൾക്കുന്നു… സംസാരിക്കൂ");
  }

  function cancelListening(msg) {
    mic.active = false;
    micBtn.classList.remove("on");
    orb.style.removeProperty("--level");
    setState("idle", msg || idleText);
    if (msg) setTimeout(() => { if (orb.dataset.state === "idle") setState("idle"); }, 2500);
  }

  function toPcm16(chunks, inRate) {
    let n = 0; for (const c of chunks) n += c.length;
    const all = new Float32Array(n); let o = 0; for (const c of chunks) { all.set(c, o); o += c.length; }
    const ratio = inRate / 16000, outLen = Math.floor(n / ratio), out = new Int16Array(outLen);
    for (let i = 0; i < outLen; i++) {
      // average the input samples that fall into this output sample (simple low-pass + decimate)
      const start = Math.floor(i * ratio), end = Math.min(n, Math.floor((i + 1) * ratio));
      let s = 0; for (let j = start; j < end; j++) s += all[j];
      const v = Math.max(-1, Math.min(1, s / Math.max(1, end - start)));
      out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
    }
    return out;
  }

  async function finishListening() {
    if (!mic.active) return;
    const hadSpeech = mic.speech || mic.held;
    const chunks = mic.chunks;
    cancelListening();
    if (!hadSpeech || !chunks.length) { setState("idle", "ഒന്നും കേട്ടില്ല"); return; }
    const pcm = toPcm16(chunks, mic.rate);
    setState("thinking", "മനസ്സിലാക്കുന്നു…");
    const t0 = performance.now();
    const params = new URLSearchParams({ voice: prefs.voice || "", speed: String(prefs.speed), audio: String(prefs.autoplay) });
    try {
      const res = await fetch(`/api/listen?${params}`, { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: pcm.buffer });
      const r = await res.json();
      if (!res.ok) throw new Error(r.detail || `HTTP ${res.status}`);
      if (r.transcript) addMessage("user", prefs.showHeard ? r.transcript : "🎤", prefs.showHeard ? `${r.audio_seconds} s` : null);
      showReply(r, t0);
    } catch (e) {
      addMessage("bot", "ക്ഷമിക്കണം, കേൾക്കുന്നതിൽ ഒരു പ്രശ്നം ഉണ്ടായി.", String(e.message || e), true);
      setState("error", "പ്രശ്നം");
    }
  }

  function toggleListening() { mic.active ? finishListening() : startListening(false); }
  micBtn.addEventListener("click", toggleListening);
  orb.addEventListener("click", toggleListening);

  // Hold Space to talk (when not typing)
  document.addEventListener("keydown", (e) => {
    if (e.code !== "Space" || e.repeat || document.activeElement === input) return;
    if (["SELECT", "INPUT", "BUTTON"].includes(document.activeElement?.tagName)) return;
    e.preventDefault();
    startListening(true);
  });
  document.addEventListener("keyup", (e) => {
    if (e.code === "Space" && mic.active && mic.held) { e.preventDefault(); finishListening(); }
  });

  // ---------- wake word ("Hey Dhana") ----------
  const PREROLL_S = 1.3;   // keep the whole "Hey Dhana" so speech recognition hears clean words (they are ignored)
  const wake = { on: false, det: null, preroll: [], last: 0, quietUntil: 0, starting: false, checking: false, pending: null };

  function wakeThreshold() {
    const t = (info && info.wakeword && info.wakeword.thresholds) || {};
    return t[prefs.wakeSens] ?? t.normal ?? 0.5;
  }
  // lower score that is double-checked by speech recognition on the server ("did someone say ധന?")
  function candidateThreshold() {
    const c = (info && info.wakeword && info.wakeword.candidate) || null;
    return c && earsReady ? (c[prefs.wakeSens] ?? c.normal ?? 1) : 1;
  }

  function setupWakeUI() {
    const w = info && info.wakeword;
    $("wake-set").hidden = !(w && w.available && earsReady);
    if (!w || !w.available) return;
    if (!prefs.wakeSens) prefs.wakeSens = w.sensitivity || "normal";
    $("wake").checked = prefs.wake;
    $("wake-sens").value = prefs.wakeSens;
    if (prefs.wake && !wake.on && !wake.starting) enableWake();
  }

  function chime() {
    if (!mic.ctx) return;
    const t = mic.ctx.currentTime, g = mic.ctx.createGain();
    g.connect(mic.ctx.destination);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.12, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.28);
    for (const [f, d] of [[660, 0], [990, 0.09]]) {
      const o = mic.ctx.createOscillator(); o.frequency.value = f; o.connect(g); o.start(t + d); o.stop(t + d + 0.2);
    }
  }

  function onWakeScore(s) {
    wake.lastScore = s;
    if (!wake.on || mic.active || wake.checking || orb.dataset.state !== "idle") return;
    const now = performance.now();
    if (now < wake.quietUntil || now - wake.last < 2000) return;
    if (s >= wakeThreshold()) {            // sure: wake at once
      wake.last = now;
      chime();
      const pre = wake.preroll; wake.preroll = [];
      startListening(false, pre);
      wake.det.reset();
    } else if (s >= candidateThreshold()) checkWake();   // maybe: ask the server to confirm the name
  }

  async function checkWake() {
    wake.checking = true; wake.last = performance.now();
    const pre = wake.preroll.slice();
    wake.pending = [];
    let ok = false;
    try {
      const pcm = toPcm16(pre, mic.rate);
      const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), 2500);
      const res = await fetch("/api/wakeword/verify", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: pcm.buffer, signal: ctl.signal });
      clearTimeout(timer);
      ok = res.ok && (await res.json()).ok;
    } catch { /* server busy or offline: only sure detections wake */ }
    const after = wake.pending || [];
    wake.pending = null; wake.checking = false;
    if (wake.det) wake.det.reset();
    if (!ok || !wake.on || mic.active || orb.dataset.state !== "idle") return;
    wake.preroll = [];
    chime();
    await startListening(false, pre.concat(after));
    // the question may already have started during the check
    const start = Math.max(0.010, mic.floor * 3);
    for (const b of after) if (rms(b) > start) { mic.speech = true; mic.speechMs += (b.length / mic.rate) * 1000; }
    mic.graceMs = 0;
  }

  async function enableWake() {
    wake.starting = true;
    $("wake-note").textContent = "തയ്യാറാക്കുന്നു…";
    try {
      await ensureMic();
      wake.det = new DhanaWake({ onScore: onWakeScore, onStatus: (st) => { if (st === "closed" && wake.on) { $("wake-note").textContent = "സെർവർ ബന്ധം മുറിഞ്ഞു — വീണ്ടും ശ്രമിക്കുന്നു"; disableWake(); setTimeout(enableWake, 3000); } } });
      const engine = await wake.det.init();
      wake.on = true;
      $("wake-note").textContent = engine === "browser" ? "ഈ ഉപകരണത്തിൽ തന്നെ കേൾക്കുന്നു (ശബ്ദം പുറത്തുപോകുന്നില്ല)"
                                                          : "സെർവറിൽ കേൾക്കുന്നു (ഈ ബ്രൗസറിന് സ്വയം കഴിയില്ല)";
      if (mic.ctx.state === "suspended") {
        $("wake-note").textContent += " · തുടങ്ങാൻ പേജിൽ ഒന്ന് ടാപ്പ് ചെയ്യൂ";
        const resume = () => { mic.ctx.resume(); document.removeEventListener("pointerdown", resume); document.removeEventListener("keydown", resume); };
        document.addEventListener("pointerdown", resume); document.addEventListener("keydown", resume);
      }
    } catch (e) {
      wake.on = false; prefs.wake = false; savePrefs(); $("wake").checked = false;
      $("wake-note").textContent = "ഉണരൽ ലഭ്യമല്ല: " + (e.message || e);
    } finally { wake.starting = false; refreshIdleText(); }
  }

  function disableWake() {
    wake.on = false;
    if (wake.det) wake.det.close();
    wake.det = null; wake.preroll = [];
    $("wake-note").textContent = "";
    refreshIdleText();
  }

  $("wake").addEventListener("change", (e) => {
    prefs.wake = e.target.checked; savePrefs();
    if (prefs.wake) enableWake(); else disableWake();
  });
  $("wake-sens").addEventListener("change", (e) => { prefs.wakeSens = e.target.value; savePrefs(); });

  // ---------- reminders (checked every 15 s; each one arrives once, in the browser that set it) ----------
  async function checkReminders() {
    try {
      const params = new URLSearchParams({ voice: prefs.voice || "", speed: String(prefs.speed) });
      const due = await (await fetch(`/api/reminders?${params}`)).json();
      for (const r of due) {
        const el = addMessage("bot reminder", `⏰ ${r.text}`, "ഓർമ്മപ്പെടുത്തൽ");
        if (r.audio && r.audio.length) addReplay(el, r.audio);
        if (r.audio && r.audio.length && prefs.autoplay && !mic.active) speak(r.audio, performance.now());
      }
    } catch { /* server restarting — try again next time */ }
  }
  setInterval(checkReminders, 15000);

  // for troubleshooting in the browser console: DhanaDebug.info(), DhanaDebug.lastScore
  window.DhanaDebug = { info: () => info, wake, voice, get lastScore() { return wake.lastScore; } };

  setState("idle", "ലോഡ് ചെയ്യുന്നു…");
  loadInfo();
})();
