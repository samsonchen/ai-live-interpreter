// Turns the microphone's sound into 16 kHz, mono, 16-bit frames of 100 ms.
const OUT = 16000;
const FRAME = OUT / 10;
const HALF = 16; // the filter looks this many output samples' worth of sound to each side, which removes what 16 kHz can't hold

class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / OUT;
    this.half = Math.ceil(HALF * Math.max(1, this.ratio));
    this.input = new Float32Array(this.half * 2 + 8192);
    this.length = this.half; // starts with silence
    this.at = this.half; // where the next output sample lies in the input
    this.frame = new Int16Array(FRAME);
    this.filled = 0;
    // The filter as a table: 64 steps between two input samples.
    this.steps = 64;
    const cut = Math.min(1, 1 / this.ratio) * 0.94;
    this.table = Array.from({ length: this.steps + 1 }, (_, step) => {
      const taps = new Float32Array(this.half * 2);
      let sum = 0;
      for (let i = 0; i < taps.length; i++) {
        const x = i - this.half + 1 - step / this.steps;
        const sinc = x === 0 ? 1 : Math.sin(Math.PI * cut * x) / (Math.PI * cut * x);
        taps[i] = sinc * (0.5 + 0.5 * Math.cos((Math.PI * x) / (this.half + 1)));
        sum += taps[i];
      }
      return taps.map((tap) => tap / sum);
    });
  }

  process([channels]) {
    if (!channels.length) return true;
    const size = channels[0].length;
    for (let i = 0; i < size; i++) {
      let sum = 0;
      for (const channel of channels) sum += channel[i];
      this.input[this.length + i] = sum / channels.length;
    }
    this.length += size;
    while (this.at + this.half < this.length) {
      const whole = Math.floor(this.at);
      const taps = this.table[Math.round((this.at - whole) * this.steps)];
      let value = 0;
      for (let i = 0, from = whole - this.half + 1; i < taps.length; i++) value += taps[i] * this.input[from + i];
      this.frame[this.filled++] = Math.max(-1, Math.min(1, value)) * 32767;
      this.at += this.ratio;
      if (this.filled === FRAME) {
        const whole = this.frame.slice().buffer;
        this.port.postMessage(whole, [whole]);
        this.filled = 0;
      }
    }
    const used = Math.floor(this.at) - this.half;
    if (used > 4096) {
      this.input.copyWithin(0, used, this.length);
      this.length -= used;
      this.at -= used;
    }
    return true;
  }
}

registerProcessor("capture", Capture);
