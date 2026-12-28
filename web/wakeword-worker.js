"use strict";
// Runs the "Hey Dhana" model in the browser (same steps as dhana/wakeword/features.py, Stream).
// Input: 16 kHz Int16 audio. Output: one score per 80 ms.
importScripts("/static/vendor/onnxruntime/ort.wasm.min.js");
ort.env.wasm.numThreads = 1;               // no SharedArrayBuffer needed
ort.env.wasm.wasmPaths = "/static/vendor/onnxruntime/";

const CHUNK = 1280, PIECE = CHUNK + 480, WINDOW = 16;
let mel = null, emb = null, clf = null;
let pending = new Int16Array(0), raw = new Float32Array(0);
let melBuf = [], embBuf = [];
let queue = [], busy = false;

function resetState() {
  pending = new Int16Array(0); raw = new Float32Array(0);
  melBuf = Array.from({ length: 76 }, () => new Float32Array(32).fill(1));
  embBuf = [];
}

function layer(l) {
  const out = l.w.length, inp = l.w[0].length, w = new Float32Array(out * inp);
  for (let o = 0; o < out; o++) w.set(l.w[o], o * inp);
  return { w, b: Float32Array.from(l.b), g: l.g && Float32Array.from(l.g), beta: l.beta && Float32Array.from(l.beta), out, inp };
}

function dense(L, x) {
  const y = new Float32Array(L.out);
  for (let o = 0; o < L.out; o++) {
    let s = L.b[o]; const off = o * L.inp;
    for (let i = 0; i < L.inp; i++) s += L.w[off + i] * x[i];
    y[o] = s;
  }
  if (L.g) { // LayerNorm + ReLU
    let m = 0; for (const v of y) m += v; m /= y.length;
    let v2 = 0; for (const v of y) v2 += (v - m) * (v - m); v2 /= y.length;
    const d = Math.sqrt(v2 + 1e-5);
    for (let o = 0; o < y.length; o++) y[o] = Math.max(0, ((y[o] - m) / d) * L.g[o] + L.beta[o]);
  }
  return y;
}

function classify() {
  const x = new Float32Array(WINDOW * 96);
  for (let i = 0; i < WINDOW; i++) x.set(embBuf[i], i * 96);
  const z = dense(clf[2], dense(clf[1], dense(clf[0], x)))[0];
  return 1 / (1 + Math.exp(-Math.max(-30, Math.min(30, z))));
}

async function step(chunk) {
  const r = new Float32Array(raw.length + CHUNK);
  r.set(raw); r.set(chunk, raw.length);
  for (let i = raw.length; i < r.length; i++) r[i] += Math.floor(Math.random() * 3) - 1; // +-1 dither, as in training
  raw = r.length > PIECE ? r.slice(r.length - PIECE) : r;
  if (raw.length < PIECE) return null;
  const m = await mel.run({ input: new ort.Tensor("float32", raw, [1, PIECE]) });
  const spec = m.output.data; // [1,1,8,32]
  for (let f = 0; f < 8; f++) {
    const row = new Float32Array(32);
    for (let b = 0; b < 32; b++) row[b] = spec[f * 32 + b] / 10 + 2;
    melBuf.push(row);
  }
  melBuf = melBuf.slice(-76);
  const flat = new Float32Array(76 * 32);
  for (let f = 0; f < 76; f++) flat.set(melBuf[f], f * 32);
  const e = await emb.run({ input_1: new ort.Tensor("float32", flat, [1, 76, 32, 1]) });
  embBuf.push(Float32Array.from(e[emb.outputNames[0]].data));
  if (embBuf.length > WINDOW) embBuf.shift();
  return embBuf.length === WINDOW ? classify() : 0;
}

async function drain() {
  if (busy) return;
  busy = true;
  try {
    while (queue.length) {
      const pcm = queue.shift();
      const all = new Int16Array(pending.length + pcm.length);
      all.set(pending); all.set(pcm, pending.length);
      let o = 0; const scores = [];
      while (all.length - o >= CHUNK) {
        const s = await step(Float32Array.from(all.subarray(o, o + CHUNK)));
        o += CHUNK;
        if (s !== null) scores.push(s);
      }
      pending = all.slice(o);
      if (scores.length) postMessage({ type: "score", scores });
      if (queue.length > 25) queue = queue.slice(-5); // fell behind (slow device): skip ahead
    }
  } catch (e) {
    postMessage({ type: "error", message: String(e && e.message || e) });
  } finally { busy = false; }
}

onmessage = async (ev) => {
  const m = ev.data;
  if (m.type === "init") {
    try {
      const opts = { executionProviders: ["wasm"] };
      [mel, emb] = await Promise.all([
        ort.InferenceSession.create("/api/wakeword/files/melspectrogram.onnx", opts),
        ort.InferenceSession.create("/api/wakeword/files/embedding_model.onnx", opts),
      ]);
      const data = await (await fetch("/api/wakeword/files/hey_dhana.json")).json();
      clf = data.layers.map(layer);
      resetState();
      // warm-up so the first real chunk is fast
      for (let i = 0; i < 2; i++) await step(new Float32Array(CHUNK));
      resetState();
      postMessage({ type: "ready" });
    } catch (e) {
      postMessage({ type: "error", message: String(e && e.message || e) });
    }
  } else if (m.type === "audio") {
    queue.push(m.pcm);
    drain();
  } else if (m.type === "reset") {
    queue = []; resetState();
  }
};
