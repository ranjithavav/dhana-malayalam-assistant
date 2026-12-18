"use strict";
// Music player for songs Dhana sends (from the PC's music folder). One playlist per browser.
// Quiet while Dhana listens or speaks ("ducking"), full volume again afterwards.
(() => {
  const $ = (id) => document.getElementById(id);
  const STEP = 0.15, DUCK = 0.15;

  class DhanaMusic {
    constructor({ onChange } = {}) {
      this.onChange = onChange || (() => {});
      this.audio = new Audio();
      this.audio.preload = "auto";
      this.tracks = []; this.i = 0; this.ducked = false; this.fails = 0;
      this.volume = Number(localStorage.getItem("dhana.musicVol") || 0.8);
      this.audio.addEventListener("ended", () => this.next(true));
      this.audio.addEventListener("error", () => { if (this.tracks.length && ++this.fails < Math.min(5, this.tracks.length)) this.next(true); else this.stop(); });
      this.audio.addEventListener("playing", () => { this.fails = 0; this._ui(); });
      this.audio.addEventListener("pause", () => this._ui());
      $("pl-prev").addEventListener("click", () => this.previous());
      $("pl-next").addEventListener("click", () => this.next());
      $("pl-stop").addEventListener("click", () => this.stop());
      $("pl-toggle").addEventListener("click", () => (this.audio.paused ? this.resume() : this.pause()));
      if ("mediaSession" in navigator) {
        const ms = navigator.mediaSession;
        ms.setActionHandler("play", () => this.resume());
        ms.setActionHandler("pause", () => this.pause());
        ms.setActionHandler("nexttrack", () => this.next());
        ms.setActionHandler("previoustrack", () => this.previous());
        try { ms.setActionHandler("stop", () => this.stop()); } catch { /* older browsers */ }
      }
    }

    get playing() { return !!this.tracks.length && !this.audio.paused; }
    get active() { return !!this.tracks.length; }

    _apply() { this.audio.volume = Math.max(0, Math.min(1, this.ducked ? this.volume * DUCK : this.volume)); }

    _load() {
      const t = this.tracks[this.i];
      if (!t) return;
      this.audio.src = t.url;
      this._apply();
      this.audio.play().catch(() => this._ui("ടാപ്പ് ചെയ്ത് തുടങ്ങൂ"));
      if ("mediaSession" in navigator && window.MediaMetadata) {
        navigator.mediaSession.metadata = new MediaMetadata({ title: t.title, artist: "Dhana", album: t.category || "" });
      }
      this._ui();
    }

    _ui(note) {
      const t = this.tracks[this.i];
      $("player").hidden = !t;
      if (t) {
        $("pl-title").textContent = t.title;
        $("pl-sub").textContent = note || `${t.category ? t.category + " · " : ""}${this.i + 1} / ${this.tracks.length}`;
        $("pl-toggle").textContent = this.audio.paused ? "▶" : "❚❚";
        $("pl-toggle").setAttribute("aria-label", this.audio.paused ? "Play" : "Pause");
      }
      this.onChange(this);
    }

    run(action) {
      switch (action.action) {
        case "play": return this.play(action.tracks || []);
        case "stop": return this.stop();
        case "pause": return this.pause();
        case "resume": return this.resume();
        case "next": return this.next();
        case "previous": return this.previous();
        case "louder": return this.setVolume(this.volume + STEP);
        case "softer": return this.setVolume(this.volume - STEP);
      }
    }

    play(tracks) { if (!tracks.length) return; this.tracks = tracks; this.i = 0; this.fails = 0; this._load(); }
    stop() { this.audio.pause(); this.audio.removeAttribute("src"); this.audio.load(); this.tracks = []; this._ui(); }
    pause() { this.audio.pause(); }
    resume() { if (this.tracks.length) { this._apply(); this.audio.play().catch(() => {}); } }
    next(auto = false) {
      if (!this.tracks.length) return;
      if (auto && this.i + 1 >= this.tracks.length) this.i = 0; else this.i = (this.i + 1) % this.tracks.length;
      this._load();
    }
    previous() {
      if (!this.tracks.length) return;
      if (this.audio.currentTime > 5) { this.audio.currentTime = 0; return; }
      this.i = (this.i - 1 + this.tracks.length) % this.tracks.length; this._load();
    }
    setVolume(v) { this.volume = Math.max(0.05, Math.min(1, v)); localStorage.setItem("dhana.musicVol", String(this.volume)); this._apply(); }
    duck(on) { if (this.ducked !== on) { this.ducked = on; this._apply(); } }
  }

  window.DhanaMusic = DhanaMusic;
})();
