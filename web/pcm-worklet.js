// Captures mic audio (AudioContext runs at 16 kHz) and posts 16-bit PCM chunks of ~80 ms.
class PCMCapture extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Int16Array(1280); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]));
      this.buf[this.n++] = s < 0 ? s * 32768 : s * 32767;
      if (this.n === this.buf.length) {
        this.port.postMessage(this.buf.slice(0).buffer);
        this.n = 0;
      }
    }
    return true;
  }
}
registerProcessor('pcm-capture', PCMCapture);
