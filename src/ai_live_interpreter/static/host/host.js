const $ = (id) => document.getElementById(id);
const address = new URL(location.href);
// The key leaves the address bar at once, but survives a reload of this tab.
if (address.searchParams.has("key")) {
  sessionStorage.setItem("key", address.searchParams.get("key"));
  history.replaceState(null, "", "/host");
}
let texts = {}, language = null, session = null, people = [], problems = {}, ws = null, done = false, pingTimer = 0;

const t = (key, values = {}) => (texts[key] ?? "").replace(/\{(\w+)\}/g, (all, name) => values[name] ?? all);

async function setLanguage(code) {
  texts = await (await fetch(`/static/i18n/host.${code}.json`)).json();
  language = code;
  document.documentElement.lang = code;
  document.title = t("title");
  for (const element of document.querySelectorAll("[data-t]")) element.textContent = t(element.dataset.t);
  document.querySelector(".credit a").href = `https://samsonchen.github.io/ai-live-interpreter/${code === "zh-TW" ? "zh-tw/" : ""}`;
  draw();
}

const send = (message) => ws.readyState === WebSocket.OPEN && ws.send(JSON.stringify(message));

function connect() {
  ws = new WebSocket(`ws://${location.host}/ws/host`);
  ws.onopen = () => {
    send({ type: "hello", key: sessionStorage.getItem("key") ?? "" });
    clearInterval(pingTimer);
    pingTimer = setInterval(() => send({ type: "ping" }), 20000);
  };
  ws.onmessage = async ({ data }) => {
    const message = JSON.parse(data);
    if (message.type === "welcome") {
      session = message;
      ({ people, problems } = message);
      $("connection").hidden = true;
      if (!language || language !== sessionStorage.getItem("language")) await setLanguage(sessionStorage.getItem("language") ?? message.ui_language);
    } else if (message.type === "people") people = message.people;
    else if (message.type === "address") Object.assign(session, message);
    else if (message.type === "status") problems = message.problems;
    else if (message.type === "ended") stop("ended");
    else if (message.type === "error") stop("bad_key");
    draw();
  };
  ws.onclose = () => {
    if (done) return;
    $("connection").hidden = false;
    $("connection").textContent = t("reconnecting");
    setTimeout(connect, 2000);
  };
}

function stop(key) {
  done = true;
  $("page").hidden = true;
  $("message").hidden = false;
  $("message").textContent = t(key);
  $("message").dataset.t = key;
}

function row(person) {
  const li = document.createElement("li");
  const who = li.appendChild(document.createElement("div"));
  who.appendChild(document.createElement("strong")).textContent = person.name;
  const lang = who.appendChild(document.createElement("div"));
  lang.className = "small";
  lang.textContent = session.languages[person.lang];
  const status = li.appendChild(document.createElement("span"));
  status.className = `state ${person.muted || person.away ? "" : "on"}`;
  status.textContent = person.away ? t("away") : person.muted ? t("muted") : t("mic_on");
  const mute = li.appendChild(document.createElement("button"));
  mute.textContent = t("mute");
  mute.disabled = person.muted;
  mute.onclick = () => send({ type: "mute", id: person.id });
  return li;
}

function draw() {
  if (!session || done) return;
  $("page").hidden = false;
  $("qr").hidden = !session.qr;
  if (session.qr && $("qr").src !== session.qr) $("qr").src = session.qr;
  $("url").textContent = session.join_url;
  $("open").href = session.local_join_url;
  $("reach").textContent = { starting: t("reach_starting"), public: t("reach_public"), fixed: t("reach_fixed"), moved: t("reach_moved"), network: t("reach_network"), computer: t("reach_computer") }[session.reach];
  $("failed").hidden = !session.tunnel_failed;
  $("count").textContent = people.length || "";
  $("nobody").hidden = people.length > 0;
  $("people").replaceChildren(...people.map(row));
  $("mute-all").disabled = !people.some((p) => !p.muted);
  const say = { key_refused: t("key_refused"), quota: t("quota"), busy: t("busy"), unavailable: t("unavailable"), refused: t("refused") };
  for (const part of ["stt", "translator"]) {
    $(part).textContent = `${session[part]}: ${problems[part] ? say[problems[part]] : t("ok")}`;
    $(part).classList.toggle("bad", Boolean(problems[part]));
  }
}

$("other").onclick = () => {
  const next = language === "en" ? "zh-TW" : "en";
  sessionStorage.setItem("language", next);
  setLanguage(next);
};
$("mute-all").onclick = () => send({ type: "mute_all" });
const ask = (sure) => { $("sure").hidden = !sure; $("end").hidden = sure; };
$("end").onclick = () => ask(true);
$("no").onclick = () => ask(false);
$("yes").onclick = () => send({ type: "end" });

await setLanguage(sessionStorage.getItem("language") ?? "en");
connect();
