// Sends raw microphone samples (Float32, browser's native rate) to the page in ~32 ms blocks.
class DhanaRecorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buf = [];
    this.size = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) {
      this.buf.push(new Float32Array(ch));
      this.size += ch.length;
      if (this.size >= 1536) {
        const out = new Float32Array(this.size);
        let o = 0;
        for (const b of this.buf) { out.set(b, o); o += b.length; }
        this.port.postMessage(out, [out.buffer]);
        this.buf = [];
        this.size = 0;
      }
    }
    return true;
  }
}
registerProcessor("dhana-recorder", DhanaRecorder);
