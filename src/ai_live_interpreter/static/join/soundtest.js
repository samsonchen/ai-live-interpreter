// EXPERIMENT: the same sentence, played in different ways. An iPhone's loudness depends on what the microphone does.
import sample from "./soundtest-data.js";
import { Microphone } from "./mic.js";
import { Voice } from "./voice.js";
const data = Uint8Array.from(atob(sample), (c) => c.charCodeAt(0)).buffer;
const session = navigator.audioSession, log = (text) => { document.getElementById("log").textContent += text + "\n"; };
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
let context = null, stream = null;
const element = new Audio(URL.createObjectURL(new Blob([data], { type: "audio/wav" })));

async function openMic(echo) {
  closeMic();
  if (session) session.type = "auto";
  stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: echo, autoGainControl: false, noiseSuppression: true, channelCount: 1 } });
}
function closeMic() { for (const track of stream?.getTracks() ?? []) track.stop(); stream = null; }
async function play(on) {
  const source = new AudioBufferSourceNode(on, { buffer: await on.decodeAudioData(data.slice(0)) });
  const gain = new GainNode(on, { gain: 2 });
  source.connect(gain).connect(on.destination);
  source.start();
  await new Promise((done) => { source.onended = done; });
}
function closed() { closeMic(); if (session) session.type = "playback"; return sleep(400); }

const tests = {
  "1. Microphone never opened": async () => play(context),
  "2. Microphone open, no echo cancellation": async () => { await openMic(false); await sleep(300); await play(context); },
  "3. Microphone open, with echo cancellation": async () => { await openMic(true); await sleep(300); await play(context); },
  "4. Microphone just closed (what the program does now)": async () => { await openMic(false); await sleep(1000); await closed(); await context.resume(); await play(context); },
  "5. Closed, and a fresh sound output": async () => {
    await openMic(false); await sleep(1000); await closed();
    await context.close(); context = new AudioContext(); await context.resume(); await play(context);
  },
  "6. Closed, and played like a music file": async () => {
    element.muted = true; await element.play(); element.pause();
    await openMic(false); await sleep(1000); await closed();
    element.muted = false; element.currentTime = 0; await element.play();
    await new Promise((done) => { element.onended = done; });
  },
  "7. Exactly what the program does": async () => {
    await context.close(); context = null;
    const mic = new Microphone({ frame() {}, change() {}, notice: (code) => log("notice " + code) });
    const voice = new Voice((on) => mic.rest(on));
    voice.turn();
    await mic.start();
    await sleep(2500);
    const pcm = new Uint8Array(4 + data.byteLength - 44);
    pcm.set(new Uint8Array(data, 44), 4);
    for (let i = 0; i < 2; i++) { // the second time without a fresh tap, like in a conversation
      voice.play(pcm.buffer);
      await sleep(5500);
    }
    voice.stop(); mic.stop();
  },
};
for (const [name, run] of Object.entries(tests)) {
  const button = document.createElement("button");
  button.textContent = name;
  button.onclick = async () => {
    context ??= new AudioContext();
    context.resume();
    for (const b of document.querySelectorAll("button")) b.disabled = true;
    try { await run(); log(`${name[0]}: ok, sound ${context?.state} ${context?.sampleRate}, session ${session?.type ?? "none"}`); } catch (error) { log(`${name[0]}: ${error.name} ${error.message}`); }
    closeMic();
    for (const b of document.querySelectorAll("button")) b.disabled = false;
  };
  document.getElementById("tests").append(button);
}
log(navigator.userAgent);
