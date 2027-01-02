// EXPERIMENT: plays the spoken translations. Modes: "off", "ear" (earphones), "loud" (speaker; the microphone is closed meanwhile).
const RATE = 24000;

// A finished sentence as a WAV file, as loud as it can be
function file(pcm) {
  const peak = pcm.reduce((most, x) => Math.max(most, Math.abs(x)), 1);
  const out = new DataView(new ArrayBuffer(44 + pcm.length * 2));
  const text = (at, s) => [...s].forEach((c, i) => out.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); out.setUint32(4, 36 + pcm.length * 2, true); text(8, "WAVEfmt ");
  out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, 1, true);
  out.setUint32(24, RATE, true); out.setUint32(28, RATE * 2, true); out.setUint16(32, 2, true); out.setUint16(34, 16, true);
  text(36, "data"); out.setUint32(40, pcm.length * 2, true);
  pcm.forEach((x, i) => out.setInt16(44 + i * 2, (x * 31000) / peak, true));
  return URL.createObjectURL(new Blob([out.buffer], { type: "audio/wav" }));
}

export class Voice {
  #context = null; #next = 0; #playing = new Set(); #element = null; #waiting = []; #busy = false;
  mode = "off";

  // rest(on): close or open the microphone; resolves when that is done
  constructor(rest, played = () => {}) { this.rest = rest; this.played = played; }

  // Call this from a tap: browsers start sound only then.
  turn() {
    this.stop();
    this.mode = { off: "loud", loud: "ear", ear: "off" }[this.mode];
    if (this.mode === "ear") {
      this.#context = new AudioContext();
      this.#context.resume();
    } else if (this.mode === "loud") {
      // The same player for every sentence: once started by a tap, it may play later without one.
      this.#element ??= new Audio();
      this.#element.src = file(new Int16Array(RATE / 10));
      this.#element.play().catch(() => {});
    }
  }

  // A new sentence begins. The sound comes in bursts, so wait a little.
  sentence(wait) {
    if (this.#context) this.#next = Math.max(this.#next, this.#context.currentTime + wait);
  }

  play(data) {
    const pcm = new Int16Array(data, 4);
    if (this.mode === "loud") {
      this.#waiting.push(pcm);
      this.#aloud();
    } else if (this.mode === "ear") this.#piece(pcm);
  }

  #piece(pcm) {
    const buffer = this.#context.createBuffer(1, pcm.length, RATE);
    const out = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) out[i] = pcm[i] / 32768;
    const source = this.#context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.#context.destination);
    this.#next = Math.max(this.#next, this.#context.currentTime + 0.08);
    source.start(this.#next);
    this.#next += buffer.duration;
    this.#playing.add(source);
    source.onended = () => this.#playing.delete(source);
  }

  async #aloud() {
    if (this.#busy) return;
    this.#busy = true;
    await this.rest(true);
    while (this.#waiting.length) {
      const url = file(this.#waiting.shift()), player = this.#element;
      const began = performance.now();
      let error = "";
      const why = await new Promise((done) => {
        if (!player) return done();
        player.onended = player.onerror = player.onpause = (event) => done(event?.type ?? "stopped");
        player.src = url;
        player.play().catch((e) => { error = e.name; done("refused"); });
      });
      this.played({ mode: this.mode, ended: why, error, seconds: player?.duration || 0, took: (performance.now() - began) / 1000, volume: player?.volume ?? 0, muted: player?.muted ?? false });
      URL.revokeObjectURL(url);
    }
    this.#busy = false;
    await this.rest(false);
  }

  stop() {
    this.#waiting = [];
    if (this.#element) { // let go of it: an iPhone keeps the sound settings of a player that still exists
      this.#element.pause();
      this.#element.onended?.();
      this.#element.removeAttribute("src");
      this.#element.load();
      this.#element = null;
    }
    for (const source of this.#playing) source.stop();
    this.#playing.clear();
    this.#context?.close();
    this.#context = null;
    this.#next = 0;
  }
}
