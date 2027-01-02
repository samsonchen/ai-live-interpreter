// The one connection to the host. Reconnects by itself, and keeps at most 3 s of sound that could not be sent.
const WAITS = [500, 1000, 2000, 4000, 8000];
const PING_EVERY = 20000;
const ANSWER_WITHIN = 10000;
const MAX_FRAMES = 30; // 3 s
const FULL = 32000; // bytes the browser may hold: 1 s of sound. Above this we hold the sound ourselves.

export class Socket {
  #ws = null; #tries = 0; #timer = 0; #ping = 0; #late = 0; #frames = []; #stopped = false; #ready = false; #seq = 0;

  // hello() gives the first message; on.message(m), on.state("open" | "closed"), on.weak(bool)
  constructor(hello, on) {
    this.hello = hello;
    this.on = on;
    addEventListener("online", () => this.#now());
    document.addEventListener("visibilitychange", () => { if (!document.hidden) this.check(); });
  }

  open() {
    clearTimeout(this.#timer);
    const url = new URL("/ws", location.href);
    url.protocol = url.protocol.replace("http", "ws");
    const ws = this.#ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    ws.onopen = () => ws.send(JSON.stringify(this.hello()));
    ws.onmessage = ({ data }) => {
      if (ws !== this.#ws) return;
      if (typeof data !== "string") return this.on.voice?.(data);
      const message = JSON.parse(data);
      clearTimeout(this.#late);
      if (message.type === "welcome") {
        this.#tries = 0;
        this.#ready = true;
        clearInterval(this.#ping);
        this.#ping = setInterval(() => this.check(), PING_EVERY);
        this.on.state("open");
      }
      if (message.type !== "pong") this.on.message(message);
      if (message.type === "welcome") this.#flush();
    };
    ws.onclose = () => { if (ws === this.#ws) this.#lost(); };
  }

  #lost() {
    clearInterval(this.#ping);
    clearTimeout(this.#late);
    this.#ws = null;
    this.#ready = false;
    if (this.#stopped) return;
    this.on.state("closed");
    const wait = WAITS[Math.min(this.#tries++, WAITS.length - 1)];
    this.#timer = setTimeout(() => this.open(), wait * (0.8 + Math.random() * 0.4));
  }

  #now() {
    if (!this.#stopped && !this.#ws) this.open();
  }

  // Is the connection still alive? A phone that slept often doesn't notice that it's gone.
  check() {
    if (!this.#ws) return this.#now();
    if (!this.#ready) return;
    this.send({ type: "ping", t: Math.round(performance.now()) });
    clearTimeout(this.#late);
    this.#late = setTimeout(() => {
      const ws = this.#ws;
      this.#lost();
      ws?.close();
    }, ANSWER_WITHIN);
  }

  send(message) {
    if (this.#ready && this.#ws.readyState === WebSocket.OPEN) this.#ws.send(JSON.stringify(message));
  }

  sound(pcm) {
    const frame = new Uint8Array(12 + pcm.byteLength);
    const view = new DataView(frame.buffer);
    view.setUint8(0, 1);
    view.setUint32(4, this.#seq++ >>> 0, true);
    view.setUint32(8, Math.round(performance.now()) >>> 0, true);
    frame.set(new Uint8Array(pcm), 12);
    this.#frames.push(frame);
    if (this.#frames.length > MAX_FRAMES) this.#frames.shift();
    this.#flush();
    this.on.weak(this.#frames.length > MAX_FRAMES / 3);
  }

  #flush() {
    while (this.#ready && this.#frames.length && this.#ws.readyState === WebSocket.OPEN && this.#ws.bufferedAmount < FULL) {
      this.#ws.send(this.#frames.shift());
    }
  }

  forgetSound() { this.#frames = []; }

  stop() {
    this.#stopped = true;
    clearTimeout(this.#timer);
    clearTimeout(this.#late);
    clearInterval(this.#ping);
    this.#ws?.close();
  }
}
