"use strict";
// "Hey Dhana" detector shared by the chat page and the admin page.
// Feed it microphone blocks (Float32, any sample rate); it calls onScore(score) every 80 ms.
// Runs on this device (Web Worker + WebAssembly) and falls back to the Dhana server if that is not possible.
(() => {
  // ----- 16 kHz resampler: windowed-sinc low-pass + linear interpolation, streaming -----
  class Resampler {
    constructor(rate) {
      this.ratio = rate / 16000;
      const N = rate > 16000 ? 48 : 1, fc = 7400 / rate;
      this.taps = new Float32Array(N);
      if (N === 1) this.taps[0] = 1;
      else {
        let sum = 0;
        for (let k = 0; k < N; k++) {
          const m = k - (N - 1) / 2;
          const sinc = m === 0 ? 2 * fc : Math.sin(2 * Math.PI * fc * m) / (Math.PI * m);
          const w = 0.54 - 0.46 * Math.cos((2 * Math.PI * k) / (N - 1));
          this.taps[k] = sinc * w; sum += this.taps[k];
        }
        for (let k = 0; k < N; k++) this.taps[k] /= sum;
      }
      this.hist = new Float32Array(N);
      this.t = 0;
    }
    push(x) {
      const N = this.taps.length, buf = new Float32Array(N + x.length);
      buf.set(this.hist); buf.set(x, N);
      const f = (i) => { let s = 0; const base = i + N; for (let k = 0; k < N; k++) s += this.taps[k] * buf[base - k]; return s; };
      const out = [];
      let t = this.t;
      while (Math.floor(t) + 1 < x.length) {
        const i = Math.floor(t), fr = t - i;
        const y = f(i) * (1 - fr) + f(i + 1) * fr;
        out.push(Math.max(-32768, Math.min(32767, Math.round(y * 32767))));
        t += this.ratio;
      }
      this.t = t - x.length;
      this.hist = buf.slice(buf.length - N);
      return Int16Array.from(out);
    }
  }

  class DhanaWake {
    constructor({ onScore, onStatus } = {}) {
      this.onScore = onScore || (() => {});
      this.onStatus = onStatus || (() => {});
      this.engine = null;          // "browser" | "server"
      this.resampler = null;
      this.rate = 0;
      this.paused = false;
    }

    async init(preferServer = false) {
      if (!preferServer) {
        try { await this._initWorker(); this.engine = "browser"; return this.engine; }
        catch (e) { console.warn("Wake word: on-device engine not available, using the server.", e); }
      }
      await this._initServer();
      this.engine = "server";
      return this.engine;
    }

    _initWorker() {
      return new Promise((resolve, reject) => {
        const w = new Worker("/static/wakeword-worker.js");
        const timer = setTimeout(() => { w.terminate(); reject(new Error("timeout")); }, 30000);
        w.onmessage = (e) => {
          const m = e.data;
          if (m.type === "ready") { clearTimeout(timer); this.worker = w; w.onmessage = (ev) => this._fromWorker(ev.data); resolve(); }
          else if (m.type === "error") { clearTimeout(timer); w.terminate(); reject(new Error(m.message)); }
        };
        w.onerror = (e) => { clearTimeout(timer); w.terminate(); reject(new Error(e.message || "worker error")); };
        w.postMessage({ type: "init" });
      });
    }

    _fromWorker(m) {
      if (m.type === "score") for (const s of m.scores) this.onScore(s);
      else if (m.type === "error") this.onStatus("error", m.message);
    }

    _initServer() {
      return new Promise((resolve, reject) => {
        const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/wakeword/stream`);
        ws.binaryType = "arraybuffer";
        let opened = false;
        ws.onopen = () => { opened = true; this.ws = ws; resolve(); };
        ws.onmessage = (e) => { try { for (const s of JSON.parse(e.data).s || []) this.onScore(s); } catch { /* ignore */ } };
        ws.onerror = () => { if (!opened) reject(new Error("server wake word not available")); };
        ws.onclose = () => { this.ws = null; if (opened) this.onStatus("closed"); };
      });
    }

    feed(block, rate) {
      if (this.paused || !this.engine) return;
      if (!this.resampler || rate !== this.rate) { this.resampler = new Resampler(rate); this.rate = rate; }
      const pcm = this.resampler.push(block);
      if (!pcm.length) return;
      if (this.worker) this.worker.postMessage({ type: "audio", pcm }, [pcm.buffer]);
      else if (this.ws && this.ws.readyState === 1) this.ws.send(pcm.buffer);
    }

    reset() {
      if (this.worker) this.worker.postMessage({ type: "reset" });
      else if (this.ws && this.ws.readyState === 1) this.ws.send("reset");
    }

    close() {
      if (this.worker) this.worker.terminate();
      if (this.ws) this.ws.close();
      this.worker = this.ws = null;
      this.engine = null;
    }
  }

  window.DhanaWake = DhanaWake;
  window.DhanaResampler = Resampler;
})();
