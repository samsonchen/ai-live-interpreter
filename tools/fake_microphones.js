// Simulated microphones for browser tests: two to begin with. A test can add or remove one, refuse permission, or play a
// recording: fakeMics.play(url) makes every microphone that is on hear it once.
{
  const make = (id, label) => ({ deviceId: id, label, kind: "audioinput", groupId: id, toJSON() { return this; } });
  const events = new EventTarget();
  const open = new Set();
  let allowed = false;
  const fakeMics = (window.fakeMics = {
    devices: [make("built-in", "Built-in microphone"), make("usb", "USB microphone")],
    refuse: false,
    remove(id) {
      this.devices = this.devices.filter((d) => d.deviceId !== id);
      for (const mic of open) if (mic.id === id) { mic.track.stop(); mic.ended = true; mic.track.onended?.(); }
      events.dispatchEvent(new Event("devicechange"));
    },
    add(id, label) { this.devices.push(make(id, label)); events.dispatchEvent(new Event("devicechange")); },
    async play(url) {
      const data = await (await fetch(url)).arrayBuffer();
      return Promise.all([...open].filter((mic) => !mic.ended).map(async (mic) => {
        const source = new AudioBufferSourceNode(mic.context, { buffer: await mic.context.decodeAudioData(data.slice(0)) });
        source.connect(mic.out);
        source.start();
        return new Promise((done) => { source.onended = done; });
      }));
    },
  });
  const media = {
    addEventListener: (...a) => events.addEventListener(...a),
    async enumerateDevices() { return fakeMics.devices.map((d) => (allowed ? d : make("", ""))); },
    async getUserMedia({ audio }) {
      if (fakeMics.refuse) throw new DOMException("refused", "NotAllowedError");
      const id = audio.deviceId?.exact ?? fakeMics.devices[0]?.deviceId;
      const device = fakeMics.devices.find((d) => d.deviceId === id);
      if (!device) throw new DOMException("none", "OverconstrainedError");
      allowed = true;
      const context = new AudioContext();
      const out = context.createMediaStreamDestination();
      const noise = context.createBuffer(1, context.sampleRate * 2, context.sampleRate);
      noise.getChannelData(0).forEach((_, i, all) => { all[i] = (Math.random() - 0.5) * 0.006; });
      const source = new AudioBufferSourceNode(context, { buffer: noise, loop: true });
      source.connect(out);
      source.start();
      const track = out.stream.getAudioTracks()[0];
      const mic = { id, track, context, out, ended: false };
      open.add(mic);
      const stop = track.stop.bind(track);
      Object.defineProperties(track, {
        label: { value: device.label },
        getSettings: { value: () => ({ deviceId: id, autoGainControl: audio.autoGainControl, sampleRate: context.sampleRate }) },
        stop: { value: () => { stop(); mic.ended = true; open.delete(mic); } },
      });
      return out.stream;
    },
  };
  Object.defineProperty(navigator, "mediaDevices", { value: media });
}
