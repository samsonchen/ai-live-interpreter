import { Awake } from "./awake.js";
import { Captions } from "./captions.js";
import { load, t } from "./i18n.js";
import { Microphone, loudness } from "./mic.js";
import { Socket } from "./socket.js";
import { Voice } from "./voice.js";
import { keep, kept, recall, remember } from "./store.js";

const $ = (id) => document.getElementById(id);
const room = location.pathname.split("/").pop();
const resumeKey = `resume:${room}`;
const captions = new Captions($("captions"), $("empty"), $("newest"), $("own"));
const awake = new Awake((refused) => { state.sleepy = refused; draw(); });

const state = {
  info: null, language: "en", name: "", me: null, lastEvent: 0, resume: kept(resumeKey), fresh: true,
  connected: false, weak: false, sttDown: false, sleepy: false,
  muted: true, asking: false, // asking: waiting for the host to confirm "unmute"; sound is kept meanwhile
};
const voice = new Voice((on) => microphone.rest(on), (info) => socket?.send({ type: "voice_info", info: {
  ...info, session: navigator.audioSession?.type ?? "none", mic: microphone.state, contexts: microphone.contexts,
  safari: navigator.userAgent.match(/Version\/([\d.]+)/)?.[1] ?? "no" } }));
let socket = null, notice = null, noticeTimer = 0;

// Join page

function guessLanguage(languages) {
  const saved = recall("language");
  if (saved in languages) return saved;
  for (const wanted of navigator.languages) {
    const found = Object.keys(languages).find((code) => code.split("-")[0] === wanted.split("-")[0].toLowerCase());
    if (found) return found;
  }
  return "en";
}

function languageButtons(box, choose) {
  box.replaceChildren(...Object.entries(state.info.languages).map(([code, shown]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = shown;
    button.lang = code;
    button.setAttribute("aria-pressed", code === state.language);
    button.onclick = () => choose(code);
    return button;
  }));
}

async function setLanguage(code) {
  await load(code);
  state.language = code;
  remember("language", code);
  languageButtons($("languages"), setLanguage);
  $("privacy").textContent = t("privacy", { stt: state.info.stt, translator: state.info.translator });
  captions.relabel();
  if (!$("name-missing").hidden) nameMissing(true);
  draw();
}

function nameMissing(missing) {
  $("name-missing").hidden = !missing;
  $("name-missing").textContent = missing ? t("name_missing") : ""; // filled in late, so that screen readers say it
  $("name").setAttribute("aria-invalid", missing);
}
$("name").addEventListener("input", () => nameMissing(false));

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if ($("join").disabled) return;
  state.name = $("name").value.replace(/[\p{C}\s]+/gu, " ").trim();
  nameMissing(!state.name);
  if (!state.name) return $("name").focus();
  $("join").disabled = true;
  remember("name", state.name);
  awake.start(); // don't wait for this one: some browsers never answer
  await microphone.start().catch(() => {}); // the permission question; whatever the answer, the person can read
  $("enter").hidden = true;
  $("session").hidden = false;
  draw();
  socket = new Socket(hello, { message, voice: (data) => voice.play(data), state: connection, weak: (weak) => { if (weak !== state.weak) { state.weak = weak; draw(); } } });
  socket.open();
});

// Connection

function hello() {
  const first = { type: "hello", protocol: 1, room_token: room, lang: state.language, name: state.name, last_event: state.lastEvent };
  return state.resume ? { ...first, resume_token: state.resume } : first;
}

function connection(now) {
  state.connected = now === "open";
  draw();
}

function message(m) {
  if (m.event > state.lastEvent) state.lastEvent = m.event;
  const view = { myId: state.me?.id, language: state.language };
  switch (m.type) {
    case "welcome": {
      const same = state.resume === m.resume_token;
      if (state.me && !same) captions.clear();
      state.me = m.you;
      state.resume = m.resume_token;
      state.sttDown = m.stt_down;
      keep(resumeKey, m.resume_token);
      for (const segment of m.segments) captions.show(segment, { ...view, myId: m.you.id });
      micInfo();
      if (voice.mode !== "off") socket.send({ type: "listen", on: true, whole: voice.mode === "loud" });
      if (!same && state.fresh) askMute(!microphone.on_air);
      else if (!same && !state.muted) askMute(false);
      // Coming back never turns the microphone on: muted here or muted by the host both count.
      else if (state.muted && !state.fresh || !microphone.on_air) askMute(true);
      else { state.muted = m.you.muted; state.asking = false; if (state.muted) socket.forgetSound(); }
      state.fresh = false;
      break;
    }
    case "segment": captions.show(m, view); break;
    case "segment_retracted": captions.remove(m.id); break;
    case "voice": voice.sentence(m.wait); break;
    case "mute_changed":
      if (m.muted && !state.muted && m.by === "host") tell("host_muted");
      if (m.by === "you" && !m.muted && state.muted && !state.asking) break; // muted again before the answer came
      state.asking = false;
      state.muted = m.muted;
      if (m.muted) socket.forgetSound();
      break;
    case "notice":
      if (m.code === "stt_down") state.sttDown = true;
      else if (m.code === "stt_up") state.sttDown = false;
      else if (["mic_limit", "wrong_language"].includes(m.code)) tell(m.code);
      break;
    case "ended": over("session_ended"); break;
    case "error": problem(m.code); break;
  }
  draw();
}

function problem(code) {
  if (code === "bad_room") over("bad_room");
  else if (code === "room_full") over("room_full", true);
  else if (code === "replaced") over("replaced", true);
  // anything else: the socket closes and connects again
}

function over(key, again = false) {
  socket?.stop();
  voice.stop();
  microphone.stop();
  awake.stop();
  if (!again) keep(resumeKey, null);
  for (const id of ["enter", "session"]) $(id).hidden = true;
  if ($("picker").open) $("picker").close();
  $("over").hidden = false;
  $("over-text").textContent = t(key);
  $("again").hidden = !again;
}
$("again").onclick = () => location.reload();

// Microphone

const microphone = new Microphone({
  frame(frame) {
    const level = loudness(frame);
    $("level").value = Math.max(0, Math.min(1, (level + 65) / 50));
    if (!state.muted || state.asking) socket?.sound(frame);
    else talkingWhileMuted(level);
  },
  change() {
    if (!microphone.on_air && !state.muted) askMute(true);
    micInfo();
    draw();
  },
  notice: (code) => tell(code),
});

function micInfo() {
  if (microphone.on_air) socket?.send({ type: "mic_info", label_kind: microphone.devices.length > 1 ? "several" : "one", settings: microphone.settings });
}

// The phone never listens while it speaks aloud. Silence instead, so that the sentence before it can end.
setInterval(() => { if (microphone.resting && !state.muted) socket?.sound(new ArrayBuffer(3200)); }, 100);

$("voice").onclick = () => {
  const aloud = voice.mode === "loud";
  voice.turn();
  // The microphone may be louder or softer now; the host has to learn that again.
  if (aloud) microphone.again().then(micInfo);
  socket.send({ type: "listen", on: voice.mode !== "off", whole: voice.mode === "loud" });
  draw();
};

// Muting works at once, whatever the connection does. Unmuting waits for the host's answer.
function askMute(muted) {
  state.asking = !muted;
  if (muted) { state.muted = true; socket?.forgetSound(); }
  socket?.send({ type: "set_mute", muted });
  draw();
}

$("mute").onclick = async () => {
  if (!microphone.on_air) {
    try { await microphone.start(); } catch { tell("mic_refused"); return; }
  }
  askMute(!(state.muted && !state.asking));
};

// "You're muted": decided here; nothing is sent.
let quiet = -60, loudFrames = 0;
function talkingWhileMuted(level) {
  quiet = Math.min(level, quiet + 0.15, -35);
  loudFrames = level > Math.max(quiet + 15, -50) ? loudFrames + 1 : Math.max(0, loudFrames - 0.5);
  if (loudFrames >= 8) { loudFrames = 0; tell("you_are_muted", 4000); }
}

function pick(title, fill) {
  $("picker-title").textContent = title;
  fill($("picker-list"));
  $("picker").showModal();
}
$("picker-close").onclick = () => $("picker").close();
$("picker").onclick = (event) => { if (event.target === $("picker")) $("picker").close(); };

$("language").onclick = () => pick(t("choose_language"), (box) => languageButtons(box, async (code) => {
  $("picker").close();
  if (code === state.language) return;
  await setLanguage(code);
  socket.send({ type: "set_lang", lang: code });
}));

$("mic").onclick = () => pick(t("choose_mic"), (box) => box.replaceChildren(...microphone.devices.map((device, i) => {
  const button = document.createElement("button");
  button.textContent = device.label || t("mic_number", { n: i + 1 });
  button.setAttribute("aria-pressed", device.deviceId === microphone.id || device.label === microphone.label);
  button.onclick = () => { $("picker").close(); microphone.choose(device); };
  return button;
})));

// Drawing

function tell(code, time = 8000) {
  notice = code;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => { notice = null; draw(); }, time);
  draw();
}

function line(element, text) {
  element.hidden = !text;
  if (element.textContent !== text) element.textContent = text;
}

function draw() {
  if ($("session").hidden) return;
  const live = !state.muted;
  $("session").classList.toggle("muted", !live);
  $("language-name").textContent = state.info.languages[state.language];
  $("connection").textContent = state.connected ? t("connected") : t("reconnecting");
  $("connection").classList.toggle("off", !state.connected);
  line($("banner"), state.sttDown ? t("captions_paused") : state.weak ? t("weak_connection") : state.sleepy ? t("screen_may_sleep") : "");
  line($("hint"), notice ? t(notice, { language: state.info.languages[state.language] }) : isSecureContext ? "" : t("mic_insecure"));
  const has = microphone.on_air;
  $("mic-row").hidden = !has;
  $("mic-name").textContent = microphone.label || t("microphone");
  $("mic").classList.toggle("alone", microphone.devices.length < 2);
  $("mic").tabIndex = microphone.devices.length < 2 ? -1 : 0;
  $("voice").hidden = !state.info.features.voice_output;
  $("voice").textContent = { off: "🔇 Voice off", ear: "🎧 Earphones", loud: "🔊 Speaker 3" }[voice.mode];
  $("voice").setAttribute("aria-pressed", voice.mode !== "off");
  $("mute-state").textContent = !has ? t("no_mic") : live ? t("mic_on") : t("muted");
  $("mute").disabled = !isSecureContext; // the hint says why
  $("mute-action").textContent = !isSecureContext ? "" : !has ? t("turn_on_mic") : state.asking ? t("one_moment") : live ? t("tap_to_mute") : t("tap_to_speak");
  $("mute").setAttribute("aria-pressed", live);
}

addEventListener("pagehide", (event) => { if (!event.persisted) socket?.stop(); });

// Start

try {
  const answer = await fetch(`/api/room/${encodeURIComponent(room)}`);
  if (answer.ok) {
    state.info = await answer.json();
    await setLanguage(guessLanguage(state.info.languages));
    $("name").value = recall("name") ?? "";
    $("enter").hidden = false;
  } else {
    await load("en");
    const known = ["zh-TW", "ja", "en", "ko", "id", "vi", "es", "de"];
    await load(guessLanguage(Object.fromEntries(known.map((code) => [code, ""]))));
    over("bad_room");
  }
} catch {
  setTimeout(() => location.reload(), 3000); // the host isn't reachable
}
