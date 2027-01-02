// The microphone: choose it, remember it, change it during the session, and hand over frames of sound.
// Nothing here knows about mute or the network. Playing sound, if it ever comes, would be another module next to this one.
import { recall, remember } from "./store.js";

// Automatic gain would make a distant voice as loud as a near one, and the host compares loudness.
const SOUND = { echoCancellation: false, autoGainControl: false, noiseSuppression: true, channelCount: 1 };

export class Microphone {
  #context = null; #node = null; #source = null; #stream = null; #busy = Promise.resolve();
  devices = [];
  resting = false; #id = "";

  // on.frame(ArrayBuffer), on.change(): another microphone or list, on.notice("mic_gone" | "mic_missing" | "mic_failed")
  constructor(on) {
    this.on = on;
    navigator.mediaDevices?.addEventListener("devicechange", () => this.#devicesChanged());
    document.addEventListener("visibilitychange", () => { if (!document.hidden) this.#wake(); });
    document.addEventListener("click", () => this.#wake());
  }

  get track() { return this.#stream?.getAudioTracks()[0] ?? null; }
  get on_air() { return this.resting || this.track?.readyState === "live"; }
  get state() { return `${this.track?.readyState ?? "none"}/${this.resting ? "resting" : "open"}`; }
  get contexts() { return this.#context ? 1 : 0; }
  get label() { return this.track?.label || ""; }
  get id() { return this.track?.getSettings().deviceId ?? ""; }
  get settings() {
    const { autoGainControl, echoCancellation, noiseSuppression, sampleRate } = this.track?.getSettings() ?? {};
    return { autoGainControl, echoCancellation, noiseSuppression, sampleRate };
  }

  // Call this from a tap: browsers start sound only then.
  async start() {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("unsupported");
    if (!this.#context) await this.#listen();
    await this.#open(null);
    const wished = recall("mic");
    if (wished) {
      const found = this.#find(wished);
      if (!found) this.on.notice("mic_missing");
      else if (found.deviceId !== this.id) await this.#open(found.deviceId).catch(() => this.on.notice("mic_missing"));
    }
    this.on.change();
  }

  async #listen() {
    this.#context = new AudioContext({ latencyHint: "interactive" });
    this.#context.resume();
    await this.#context.audioWorklet.addModule("/static/join/capture-worklet.js");
    this.#node = new AudioWorkletNode(this.#context, "capture", { numberOfOutputs: 1 });
    this.#node.port.onmessage = ({ data }) => this.on.frame(data);
    this.#node.connect(this.#context.destination); // it stays silent; some browsers only run what is connected
  }

  // Some browsers give a microphone a new ID each time, so look for its name too.
  #find(wished) {
    return this.devices.find((d) => d.deviceId === wished.id) ?? this.devices.find((d) => d.label && d.label === wished.label);
  }

  async #open(id) {
    if (navigator.audioSession) navigator.audioSession.type = "auto"; // it can't record otherwise
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { ...SOUND, ...(id && { deviceId: { exact: id } }) } });
    if (!this.#context) await this.#listen(); // after the microphone: then no tap is needed
    const source = this.#context.createMediaStreamSource(stream);
    source.connect(this.#node);
    this.#source?.disconnect();
    for (const track of this.#stream?.getTracks() ?? []) { track.onended = null; track.stop(); }
    this.#stream = stream;
    this.#source = source;
    this.track.onended = () => this.#lost();
    await this.#list();
  }

  async #list() {
    const all = await navigator.mediaDevices.enumerateDevices();
    const inputs = all.filter((d) => d.kind === "audioinput" && d.deviceId);
    // Chrome lists the default microphone twice
    this.devices = inputs.filter((d) => !["default", "communications"].includes(d.deviceId) || inputs.length === 1);
  }

  // One change at a time, in order
  #queue(work) {
    return (this.#busy = this.#busy.then(work, work));
  }

  choose(device) {
    return this.#queue(async () => {
      try {
        await this.#open(device.deviceId);
        remember("mic", { id: device.deviceId, label: device.label });
      } catch {
        this.on.notice("mic_failed");
      }
      this.on.change();
    });
  }

  // While the phone speaks: an iPhone with an open microphone plays like in a phone call, much quieter and often through the earpiece.
  // Measured on a real one: it stays quiet until the microphone AND every AudioContext from that time are closed.
  rest(on) {
    return this.#queue(async () => {
      const session = navigator.audioSession; // only Safari has it
      if (on && !this.on_air && session) session.type = "playback"; // no microphone to close, but the loudspeaker is still wanted
      if (on === this.resting || (on && !this.on_air)) return;
      if (on) {
        this.#id = this.id;
        this.resting = true;
        for (const track of this.#stream.getTracks()) { track.onended = null; track.stop(); }
        this.#source = null;
        await this.#context?.close();
        this.#context = null;
        if (session) session.type = "playback";
        await new Promise((done) => setTimeout(done, 400)); // until the phone has changed to its loudspeaker
        return;
      }
      this.resting = false;
      try { await this.#open(this.#id); } catch { await this.#open(null).catch(() => this.on.notice("mic_failed")); }
      if (!this.on_air) this.on.change();
    });
  }

  // Everything new, as after joining: after the phone has spoken aloud
  async again() {
    await this.rest(true);
    await this.rest(false);
  }

  #lost() {
    return this.#queue(async () => {
      if (this.on_air || document.hidden) return;
      try {
        await this.#open(null);
        this.on.notice("mic_gone");
      } catch { /* on.change() shows that there is none */ }
      this.on.change();
    });
  }

  #devicesChanged() {
    return this.#queue(async () => {
      if (!this.#stream || this.resting) return; // without an open microphone, the list has no names
      await this.#list();
      this.on.change();
    });
  }

  // After the phone was locked or another app used the microphone
  async #wake() {
    if (!this.#stream || document.hidden) return;
    if (this.#context && this.#context.state !== "running") this.#context.resume().catch(() => {});
    if (!this.on_air) this.#lost();
  }

  stop() {
    for (const track of this.#stream?.getTracks() ?? []) { track.onended = null; track.stop(); }
    this.#stream = null;
    this.resting = false;
    this.#context?.close();
    this.#context = null;
  }
}

export function loudness(frame) {
  const samples = new Int16Array(frame);
  let power = 0;
  for (const s of samples) power += s * s;
  return 10 * Math.log10(Math.max(power / samples.length, 1e-3) / 32768 ** 2);
}
