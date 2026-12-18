"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const lines = (s) => s.split("\n").map((x) => x.trim()).filter(Boolean);

  let skills = [], current = null, dirty = false, cm = null;

  async function api(path, opts = {}) {
    const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
    if (res.status === 401 && path !== "/api/admin/login") { show(false); throw new Error("Please log in again."); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join("; ") : (data.detail || `HTTP ${res.status}`));
    return data;
  }

  // ---------- login ----------
  function show(loggedIn) {
    $("login-card").classList.toggle("hidden", loggedIn);
    $("panel").classList.toggle("hidden", !loggedIn);
    $("logout").classList.toggle("hidden", !loggedIn);
    if (loggedIn) { loadSkills(); loadUnmatched(); }
  }

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("login-err").textContent = "";
    try {
      await api("/api/admin/login", { method: "POST", body: JSON.stringify({ password: $("password").value }) });
      $("password").value = "";
      show(true);
    } catch (err) { $("login-err").textContent = err.message; }
  });
  $("logout").addEventListener("click", async () => { await api("/api/admin/logout", { method: "POST" }); show(false); });

  // ---------- tabs ----------
  document.querySelectorAll(".tab").forEach((t) => t.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("on", x === t));
    $("tab-skills").classList.toggle("hidden", t.dataset.tab !== "skills");
    $("tab-unmatched").classList.toggle("hidden", t.dataset.tab !== "unmatched");
    $("tab-wake").classList.toggle("hidden", t.dataset.tab !== "wake");
    $("tab-qa").classList.toggle("hidden", t.dataset.tab !== "qa");
    if (t.dataset.tab === "unmatched") loadUnmatched();
    if (t.dataset.tab === "qa") loadQA();
    if (t.dataset.tab === "wake") loadWake();
    else stopWakeTest();
  }));

  // ---------- skill list ----------
  async function loadSkills() {
    skills = await api("/api/admin/skills");
    const ul = $("skills");
    ul.replaceChildren();
    for (const s of skills) {
      const li = el("li", `skill${current === s.id ? " on" : ""}${s.enabled ? "" : " off"}`);
      li.tabIndex = 0;
      const t = el("div", "skill-name", s.name);
      const meta = el("div", "small-muted");
      meta.append(el("span", `tag ${s.kind === "script" ? "script" : ""}`, s.kind === "script" ? "script" : "answer"), " ", s.id);
      if (!s.enabled) meta.append(" ", el("span", "tag off", "off"));
      if (s.error) meta.append(" ", el("span", "tag off", "error"));
      li.append(t, meta);
      const open = () => openSkill(s.id);
      li.addEventListener("click", open);
      li.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
      ul.append(li);
    }
  }

  // ---------- new skill ----------
  $("new-btn").addEventListener("click", () => { $("new-form").classList.remove("hidden"); $("new-name").focus(); });
  $("new-cancel").addEventListener("click", () => { $("new-form").classList.add("hidden"); $("new-err").textContent = ""; });
  $("new-name").addEventListener("input", () => {
    if ($("new-id").dataset.touched) return;
    $("new-id").value = $("new-name").value.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").replace(/^[^a-z]+/, "").slice(0, 40);
  });
  $("new-id").addEventListener("input", () => { $("new-id").dataset.touched = "1"; });
  $("new-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("new-err").textContent = "";
    const kind = document.querySelector('input[name="kind"]:checked').value;
    try {
      const r = await api("/api/admin/skills", { method: "POST", body: JSON.stringify({ id: $("new-id").value.trim(), name: $("new-name").value.trim(), kind }) });
      $("new-form").reset(); delete $("new-id").dataset.touched; $("new-form").classList.add("hidden");
      await loadSkills();
      openSkill(r.id);
    } catch (err) { $("new-err").textContent = err.message; }
  });

  // ---------- editor ----------
  function ensureEditor() {
    if (cm) return;
    cm = CodeMirror.fromTextArea($("f-code"), {
      mode: "python", theme: matchMedia("(prefers-color-scheme: dark)").matches ? "material-darker" : "default",
      lineNumbers: true, indentUnit: 4, tabSize: 4, indentWithTabs: false, matchBrackets: true,
      autoCloseBrackets: true, styleActiveLine: true, viewportMargin: Infinity,
      extraKeys: { Tab: (c) => c.replaceSelection("    "), "Ctrl-S": () => save(), "Cmd-S": () => save() },
    });
    cm.on("change", () => { dirty = true; markSaved(""); });
  }

  function showCode(code) {
    const has = !!(code && code.trim());
    $("code-wrap").classList.toggle("hidden", !has);
    $("add-code").classList.toggle("hidden", has);
    if (has) { ensureEditor(); cm.setValue(code); cm.refresh(); }
    else if (cm) cm.setValue("");
  }

  async function openSkill(id) {
    if (dirty && current && current !== id && !confirm("You have unsaved changes. Leave this skill without saving?")) return;
    try {
      const s = await api(`/api/admin/skills/${encodeURIComponent(id)}`);
      current = id;
      $("editor-empty").classList.add("hidden");
      $("edit-form").classList.remove("hidden");
      $("f-name").value = s.name;
      $("f-id").textContent = `ID: ${s.id}`;
      $("f-enabled").checked = s.enabled;
      $("f-phrases").value = s.phrases.join("\n");
      $("f-responses").value = s.responses.join("\n");
      $("f-patterns").value = (s.patterns || []).join("\n");
      $("adv").open = !!(s.patterns && s.patterns.length);
      showCode(s.code);
      $("edit-err").textContent = s.error || "";
      $("t-out").classList.add("hidden");
      markSaved("");
      dirty = false;
      document.querySelectorAll(".skill").forEach((li, i) => li.classList.toggle("on", skills[i] && skills[i].id === id));
    } catch (err) { alert(err.message); }
  }

  ["f-name", "f-phrases", "f-responses", "f-enabled", "f-patterns"].forEach((id) => $(id).addEventListener("input", () => { dirty = true; markSaved(""); }));
  function markSaved(t) { $("saved").textContent = t; }

  $("add-code").addEventListener("click", () => {
    showCode(`from dhana.speak import number_ml, time_ml, date_ml, money_ml, duration_ml


def run(ctx):
    # ctx.text, ctx.slots["numbers"], ctx.user, ctx.local, ctx.store.get()/set()
    return {"say": "മറുപടി ഇവിടെ"}
`);
    dirty = true;
    cm.focus();
  });

  async function save() {
    if (!current) return false;
    $("edit-err").textContent = "";
    $("save").disabled = true;
    try {
      const body = {
        name: $("f-name").value.trim(), enabled: $("f-enabled").checked,
        phrases: lines($("f-phrases").value), responses: lines($("f-responses").value),
        patterns: lines($("f-patterns").value),
        code: cm && !$("code-wrap").classList.contains("hidden") ? cm.getValue() : "",
      };
      const r = await api(`/api/admin/skills/${encodeURIComponent(current)}`, { method: "PUT", body: JSON.stringify(body) });
      dirty = false;
      markSaved(r.error ? "" : "Saved ✓ — live now");
      if (r.error) $("edit-err").textContent = r.error;
      await loadSkills();
      return true;
    } catch (err) { $("edit-err").textContent = err.message; return false; }
    finally { $("save").disabled = false; }
  }
  $("edit-form").addEventListener("submit", (e) => { e.preventDefault(); save(); });

  $("delete").addEventListener("click", async () => {
    if (!current || !confirm(`Delete skill "${$("f-name").value}"?\n\nIt is moved to skills\\.trash and can be restored from there.`)) return;
    try {
      const r = await api(`/api/admin/skills/${encodeURIComponent(current)}`, { method: "DELETE" });
      current = null; dirty = false;
      $("edit-form").classList.add("hidden");
      $("editor-empty").classList.remove("hidden");
      $("editor-empty").textContent = `Deleted. Moved to ${r.moved_to}.`;
      await loadSkills();
    } catch (err) { $("edit-err").textContent = err.message; }
  });

  async function runTest() {
    if (dirty && !(await save())) return;
    const out = $("t-out");
    out.classList.remove("hidden", "bad");
    out.textContent = "…";
    try {
      const r = await api("/api/admin/test", { method: "POST", body: JSON.stringify({ skill_id: current, text: $("t-text").value }) });
      if (r.error) { out.classList.add("bad"); out.textContent = r.error; return; }
      const match = $("t-text").value.trim()
        ? (r.score ? `this phrase matches this skill (${Math.round(r.score * 100)}%)` : "⚠ this phrase would NOT reach this skill — add it to Phrases")
        : "no phrase given";
      out.textContent = `${r.text}\n\n${match} · ${r.ms} ms${r.detail ? `\n${r.detail}` : ""}`;
    } catch (err) { out.classList.add("bad"); out.textContent = err.message; }
  }
  $("t-run").addEventListener("click", runTest);
  $("t-text").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); runTest(); } });

  window.addEventListener("beforeunload", (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

  // ---------- not understood ----------
  async function loadUnmatched() {
    const items = await api("/api/admin/unmatched");
    $("unmatched-count").textContent = items.length ? String(items.length) : "";
    const tbody = $("unmatched");
    tbody.replaceChildren();
    if (!items.length) { const tr = el("tr"); const td = el("td", "small-muted", "Nothing yet."); td.colSpan = 4; tr.append(td); tbody.append(tr); return; }
    if (!skills.length) skills = await api("/api/admin/skills");
    for (const u of items) {
      const tr = el("tr");
      const sel = el("select", "field");
      for (const s of skills) { const o = el("option", null, s.name); o.value = s.id; if (s.id === u.best_skill) o.selected = true; sel.append(o); }
      const add = el("button", "btn small", "Add");
      add.type = "button";
      add.addEventListener("click", async () => {
        try {
          await api(`/api/admin/skills/${encodeURIComponent(sel.value)}/phrases`, { method: "POST", body: JSON.stringify({ phrase: u.text }) });
          await api(`/api/admin/unmatched/${u.id}`, { method: "DELETE" });
          tr.remove();
          loadUnmatched();
        } catch (err) { alert(err.message); }
      });
      const del = el("button", "btn ghost small", "Ignore");
      del.type = "button";
      del.addEventListener("click", async () => { await api(`/api/admin/unmatched/${u.id}`, { method: "DELETE" }); tr.remove(); loadUnmatched(); });
      const pick = el("td"); pick.append(sel);
      const act = el("td", "nowrap"); act.append(add, " ", del);
      tr.append(el("td", "small-muted", new Date(u.ts * 1000).toLocaleString()), el("td", null, u.text), pick, act);
      tbody.append(tr);
    }
  }

  // ---------- Q&A import ----------
  let qaChecked = null;  // the text that was last checked (Save only saves what was checked)

  function qaRow(n, it, onDelete) {
    const tr = el("tr");
    const q = el("td");
    it.q.forEach((x, i) => q.append(el("div", i ? "small-muted" : null, x)));
    const a = el("td");
    it.a.forEach((x, i) => a.append(el("div", i ? "small-muted" : null, (i ? "or: " : "") + x)));
    const last = el("td", "nowrap");
    if (it.clash) last.append(el("span", "qa-warn", `already answered by “${it.clash.name}” (${Math.round(it.clash.score * 100)}%)`));
    if (onDelete) {
      const b = el("button", "btn ghost small", "Delete"); b.type = "button";
      b.addEventListener("click", onDelete); last.append(b);
    }
    tr.append(el("td", "small-muted", String(n)), q, a, last);
    return tr;
  }

  async function loadQA(keepTarget) {
    const cols = await api("/api/admin/qa");
    const box = $("qa-cols"); box.replaceChildren();
    if (!cols.length) box.append(el("p", "small-muted", "None yet — paste your first questions below."));
    for (const c of cols) {
      const row = el("div", "qa-col");
      const name = el("button", "linkish", `${c.name}`); name.type = "button";
      name.addEventListener("click", () => openQA(c.id));
      const on = el("input"); on.type = "checkbox"; on.checked = c.enabled; on.title = "Enabled";
      on.addEventListener("change", () => api(`/api/admin/qa/${c.id}/enabled`, { method: "POST", body: JSON.stringify({ enabled: on.checked }) }).catch((e) => alert(e.message)));
      const exp = el("a", "btn ghost small", "Export"); exp.href = `/api/admin/qa/${c.id}/export`;
      const del = el("button", "btn ghost small danger", "Delete"); del.type = "button";
      del.addEventListener("click", async () => {
        if (!confirm(`Delete the collection “${c.name}” with ${c.count} questions? Export it first if you may want it back.`)) return;
        await api(`/api/admin/qa/${c.id}`, { method: "DELETE" }); loadQA();
      });
      const lab = el("label", "small-muted"); lab.append(on, " on");
      row.append(name, el("span", "small-muted", `${c.count} questions${c.error ? " · error: " + c.error : ""}`), lab, exp, del);
      box.append(row);
    }
    const sel = $("qa-target"), prev = keepTarget ?? sel.value;
    sel.replaceChildren();
    const n = el("option", null, "+ New collection"); n.value = ""; sel.append(n);
    for (const c of cols) { const o = el("option", null, c.name); o.value = c.id; sel.append(o); }
    sel.value = cols.some((c) => c.id === prev) ? prev : (cols[0] ? cols[0].id : "");
    $("qa-name").classList.toggle("hidden", sel.value !== "");
  }
  $("qa-target").addEventListener("change", () => { $("qa-name").classList.toggle("hidden", $("qa-target").value !== ""); qaChecked = null; $("qa-save").disabled = true; });

  async function openQA(id) {
    const c = await api(`/api/admin/qa/${id}`);
    $("qa-target").value = id; $("qa-name").classList.add("hidden");
    $("qa-msg").textContent = `${c.name}: ${c.items.length} questions`;
    $("qa-problems").replaceChildren();
    const rows = $("qa-rows"); rows.replaceChildren();
    c.items.forEach((it, i) => rows.append(qaRow(i + 1, it, async () => {
      if (!confirm(`Delete “${it.q[0]}”?`)) return;
      await api(`/api/admin/qa/${id}/${i}`, { method: "DELETE" }); openQA(id); loadQA(id);
    })));
    $("qa-table").classList.toggle("hidden", !c.items.length);
  }

  $("qa-text").addEventListener("input", () => { qaChecked = null; $("qa-save").disabled = true; });
  $("qa-preview").addEventListener("click", async () => {
    const text = $("qa-text").value;
    $("qa-msg").textContent = "Checking…";
    try {
      const r = await api("/api/admin/qa/preview", { method: "POST", body: JSON.stringify({ text, collection: $("qa-target").value }) });
      const rows = $("qa-rows"); rows.replaceChildren();
      r.items.forEach((it, i) => rows.append(qaRow(i + 1, it)));
      $("qa-table").classList.toggle("hidden", !r.items.length);
      const probs = $("qa-problems"); probs.replaceChildren();
      for (const p of r.problems) probs.append(el("div", "qa-warn", p));
      const clashes = r.items.filter((x) => x.clash).length;
      $("qa-msg").textContent = `${r.items.length} questions found` + (clashes ? ` · ${clashes} already answered elsewhere (they will still be added)` : "") +
        (r.problems.length ? ` · ${r.problems.length} notes below` : "");
      qaChecked = r.items.length ? text : null;
      $("qa-save").disabled = !qaChecked;
    } catch (e) { $("qa-msg").textContent = e.message; }
  });

  $("qa-save").addEventListener("click", async () => {
    if (qaChecked == null) return;
    const target = $("qa-target").value, name = $("qa-name").value.trim();
    if (!target && !name) { $("qa-msg").textContent = "Give the new collection a name."; $("qa-name").focus(); return; }
    if ($("qa-replace").checked && target && !confirm("Replace ALL questions in this collection with the ones checked here?")) return;
    $("qa-save").disabled = true; $("qa-msg").textContent = "Saving… (Dhana learns the new questions)";
    try {
      const r = await api("/api/admin/qa/import", { method: "POST", body: JSON.stringify({ text: qaChecked, collection: target, name, replace: $("qa-replace").checked }) });
      $("qa-msg").textContent = `Saved: ${r.added} new, ${r.updated} updated · ${r.total} in this collection. Try them in the chat!`;
      $("qa-text").value = ""; $("qa-name").value = ""; $("qa-replace").checked = false; qaChecked = null;
      await loadQA(r.id); openQA(r.id);
      $("qa-msg").textContent = `Saved: ${r.added} new, ${r.updated} updated · ${r.total} in this collection. Try them in the chat!`;
    } catch (e) { $("qa-msg").textContent = e.message; $("qa-save").disabled = false; }
  });

  // ---------- wake word ----------
  const mic = { ctx: null, node: null, rate: 48000, sink: null };
  let wkInfo = null, wkPoll = null, wkTest = null;

  async function ensureMic() {
    if (mic.ctx) { if (mic.ctx.state === "suspended") await mic.ctx.resume(); return; }
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    mic.ctx = new AudioContext();
    mic.rate = mic.ctx.sampleRate;
    await mic.ctx.audioWorklet.addModule("/static/recorder-worklet.js");
    mic.node = new AudioWorkletNode(mic.ctx, "dhana-recorder");
    mic.node.port.onmessage = (e) => { if (mic.sink) mic.sink(e.data); };
    mic.ctx.createMediaStreamSource(stream).connect(mic.node);
  }

  function beep() {
    const t = mic.ctx.currentTime, o = mic.ctx.createOscillator(), g = mic.ctx.createGain();
    o.frequency.value = 880; o.connect(g); g.connect(mic.ctx.destination);
    g.gain.setValueAtTime(0.1, t); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.15);
    o.start(t); o.stop(t + 0.16);
  }

  // record `seconds` of audio -> Int16Array at 16 kHz
  function record(seconds, onLevel) {
    return new Promise((resolve) => {
      const rs = new DhanaResampler(mic.rate), parts = [];
      let n = 0;
      mic.sink = (block) => {
        let s = 0; for (const v of block) s += v * v;
        onLevel && onLevel(Math.sqrt(s / block.length));
        const p = rs.push(block); parts.push(p); n += p.length;
        if (n >= seconds * 16000) {
          mic.sink = null;
          const out = new Int16Array(n); let o = 0; for (const q of parts) { out.set(q, o); o += q.length; }
          resolve(out);
        }
      };
    });
  }

  function level(v) { $("wk-level-bar").style.width = `${Math.min(100, v * 600)}%`; }

  async function recordSample(kind) {
    const btn = kind === "positive" ? $("wk-rec-pos") : $("wk-rec-bg");
    const msg = $("wk-rec-msg");
    btn.disabled = true;
    try {
      await ensureMic();
      if (kind === "positive") {
        msg.textContent = "Get ready…";
        await new Promise((r) => setTimeout(r, 500));
        beep();
        await new Promise((r) => setTimeout(r, 180));
        msg.textContent = "Say “ഹേ ധന” now";
        const pcm = await record(2.2, level);
        level(0);
        msg.textContent = "Saving…";
        await api("/api/admin/wakeword/positive", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: pcm.buffer });
        msg.textContent = "Saved ✓";
      } else {
        btn.textContent = "Recording… 30 s";
        const t0 = Date.now(), timer = setInterval(() => { btn.textContent = `Recording… ${Math.max(0, 30 - Math.round((Date.now() - t0) / 1000))} s`; }, 500);
        const pcm = await record(30, level);
        clearInterval(timer); level(0);
        await api("/api/admin/wakeword/background", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: pcm.buffer });
      }
      await loadWake();
    } catch (err) {
      msg.textContent = err.message.includes("Permission") || err.name === "NotAllowedError" ? "Microphone not allowed" : err.message;
    } finally {
      btn.disabled = false;
      if (kind === "background") btn.textContent = "● Record 30 s of background";
    }
  }

  function recList(box, kind, items) {
    box.replaceChildren();
    items.forEach((r, i) => {
      const chip = el("span", "wk-chip");
      const play = el("button", "btn ghost small", `▶ ${i + 1}`);
      play.type = "button"; play.title = `${r.seconds} s`;
      play.addEventListener("click", () => new Audio(`/api/admin/wakeword/${kind}/${r.name}.wav`).play());
      const del = el("button", "btn ghost small danger", "✕");
      del.type = "button"; del.title = "Delete";
      del.addEventListener("click", async () => { await api(`/api/admin/wakeword/${kind}/${r.name}`, { method: "DELETE" }); loadWake(); });
      chip.append(play, del);
      box.append(chip);
    });
  }

  function showTraining(t) {
    const running = !!t.running;
    $("wk-train").disabled = running;
    $("wk-progress").classList.toggle("hidden", !running && t.state !== "done");
    $("wk-progress-bar").style.width = `${Math.round((t.progress || (t.state === "done" ? 1 : 0)) * 100)}%`;
    $("wk-train-msg").textContent = t.message || "";
    $("wk-log").classList.toggle("hidden", !(t.log && t.log.length));
    $("wk-log").textContent = (t.log || []).slice(-8).join("\n");
    clearTimeout(wkPoll);
    if (running) wkPoll = setTimeout(loadWake, 2000);
  }

  async function loadWake() {
    try { wkInfo = await api("/api/admin/wakeword"); } catch (err) { $("wk-model").textContent = err.message; return; }
    const m = wkInfo.model;
    $("wk-model").textContent = m.available
      ? `Model trained ${m.created}. Sensitivity thresholds: low ${m.thresholds.low}, normal ${m.thresholds.normal}, high ${m.thresholds.high}.`
      : "No wake word model yet — record samples and press Train.";
    const n = wkInfo.positive.length;
    $("wk-pos-count").textContent = `— ${n} recorded${n < 20 ? " (aim for 20+)" : " ✓"}`;
    recList($("wk-pos"), "positive", wkInfo.positive);
    recList($("wk-bg"), "background", wkInfo.background);
    showTraining(wkInfo.training || {});
  }

  $("wk-rec-pos").addEventListener("click", () => recordSample("positive"));
  $("wk-rec-bg").addEventListener("click", () => recordSample("background"));
  $("wk-train").addEventListener("click", async () => {
    try { await api("/api/admin/wakeword/train", { method: "POST" }); } catch (err) { $("wk-train-msg").textContent = err.message; }
    loadWake();
  });

  function stopWakeTest() {
    if (!wkTest) return;
    wkTest.close(); wkTest = null; mic.sink = null;
    $("wk-test").textContent = "Start listening";
    $("wk-meter").classList.add("hidden");
  }

  $("wk-test").addEventListener("click", async () => {
    if (wkTest) { stopWakeTest(); return; }
    try {
      await ensureMic();
      const info = await (await fetch("/api/info")).json();
      if (!info.wakeword.available) { $("wk-test-msg").textContent = "Train a model first."; return; }
      const thr = info.wakeword.thresholds.normal;
      let hits = 0, last = 0;
      $("wk-thr").style.left = `${thr * 100}%`;
      wkTest = new DhanaWake({
        onScore: (s) => {
          $("wk-meter-bar").style.width = `${s * 100}%`;
          const now = performance.now();
          if (s >= thr && now - last > 2000) {
            last = now; hits++; beep();
            $("wk-test-msg").textContent = `Heard “Hey Dhana” ${hits}× (score ${s.toFixed(2)}, needs ${thr})`;
          }
        },
      });
      $("wk-test-msg").textContent = "Loading…";
      const engine = await wkTest.init();
      mic.sink = (block) => wkTest && wkTest.feed(block, mic.rate);
      $("wk-test").textContent = "Stop";
      $("wk-meter").classList.remove("hidden");
      $("wk-test-msg").textContent = `Listening (${engine === "browser" ? "on this device" : "on the server"}) — say “ഹേ ധന”.`;
    } catch (err) { $("wk-test-msg").textContent = err.message; stopWakeTest(); }
  });

  api("/api/admin/me").then((me) => {
    if (!me.configured) {
      $("login-card").classList.remove("hidden");
      $("login-err").textContent = "No admin password yet. On the Dhana PC, in the Dhana folder with the venv active, run: python scripts/set_admin_password.py";
      return;
    }
    show(me.logged_in);
  }).catch((e) => { $("login-err").textContent = e.message; $("login-card").classList.remove("hidden"); });
})();
