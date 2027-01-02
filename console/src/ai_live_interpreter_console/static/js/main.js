// The frame: sidebar, language, asking for the state again and again.
import { S, api, button, el, header, loadTexts, notice, post, t, toast } from "./core.js";
import { icon } from "./icons.js";
import * as session from "./session.js";
import * as settings from "./settings.js";

const LANGUAGES = [["en", "English"], ["zh-TW", "繁體中文"]];
let drawn = "", timer = 0, main = null, lost = false;

function about() {
  const row = (name, value) => el("div", { class: "setting-line" }, el("span", {}, name), el("span", { class: "hint" }, value));
  return el("div", { class: "area-doc" }, header(t("nav.about"), t("about.description")),
    el("div", { class: "panel" }, el("div", { class: "lines" }, row(t("about.console"), S.state.version), row(t("about.core"), S.state.core_version),
      el("a", { href: "https://github.com/samsonchen/ai-live-interpreter", target: "_blank", rel: "noopener" }, "github.com/samsonchen/ai-live-interpreter"))),
    notice("info", t("about.privacy")));
}

const AREAS = { session: [session.draw, "mic"], settings: [settings.draw, "settings"], about: [about, "about"] };

function tabs() {
  const tab = (name) => el("button", { type: "button", class: `tab${S.area === name ? " active" : ""}`, "data-area": name, "aria-current": S.area === name ? "page" : null, onclick: () => S.show(name) },
    icon(AREAS[name][1]), el("span", { class: "tab-label" }, t(`nav.${name}`)),
    name === "session" && S.state.session.state === "running" && el("span", { class: "live" }, el("span", { class: "dot" }), t("running")));
  return [tab("session"), el("div", { class: "tab-sep" }), tab("settings"), tab("about")];
}

function welcome() {
  return el("div", { class: "area-doc" }, el("div", { class: "panel welcome", id: "welcome" }, el("div", { class: "mark" }, icon("globe", 20)),
    el("h2", {}, "Welcome · 歡迎"), el("p", { class: "hint" }, "Which language do you want here? · 您想使用哪一種語言？"),
    el("div", { class: "actions" }, LANGUAGES.map(([code, name]) => button(name, { class: code === S.lang ? "primary big" : "big", "data-lang": code, onclick: () => speak(code) })))));
}

async function speak(lang) {
  try {
    await S.update(post("/api/settings", { settings: { language: lang } }));
    await loadTexts(lang);
  } catch (error) { toast("error", error.message); }
  S.draw();
}

S.draw = () => {
  drawn = session.signature();
  main = el("main", { class: "content-inner" }, S.state.settings.language ? AREAS[S.area][0]() : welcome());
  const language = el("select", { "aria-label": t("language"), onchange: (e) => speak(e.target.value) }, LANGUAGES.map(([code, name]) => el("option", { value: code }, name)));
  language.value = S.lang;
  document.getElementById("app").replaceChildren(el("div", { class: "frame" },
    el("aside", { class: "sidebar" }, el("div", { class: "brand" }, el("span", { class: "brand-mark" }, icon("mic", 15)), el("h1", {}, t("title"))),
      el("nav", { class: "tabs" }, tabs()),
      el("div", { class: "sidebar-foot" }, el("div", { class: "lang" }, icon("globe"), language), el("div", { class: "version" }, t("versions", { console: S.state.version, core: S.state.core_version })))),
    el("div", { class: "content" }, main)));
  session.tick();
};

S.show = (area, part) => {
  S.area = area;
  S.draw();
  if (part) document.getElementById(part)?.scrollIntoView({ block: "start" });
  else window.scrollTo(0, 0);
};

// Takes over a new state: the answer of a call, or asks for it.
S.update = async (answer = api("GET", "/api/state")) => {
  S.state = await answer;
  redraw();
};

function redraw() {
  // Settings are never drawn again under somebody who is typing; only the sidebar follows.
  if (drawn === session.signature()) return session.tick();
  if (S.area === "session" && S.state.settings.language) S.draw();
  else document.querySelector(".tabs")?.replaceChildren(...tabs());
}

async function poll() {
  clearTimeout(timer);
  try {
    await S.update();
    if (lost) { lost = false; S.draw(); document.getElementById("page-message").replaceChildren(); }
  } catch (error) {
    if (!lost) toast("error", error.message);
    lost = true;
  }
  const quiet = S.state.session.state === "idle" && S.state.cloudflared.state !== "busy";
  timer = setTimeout(poll, quiet || lost ? 3000 : 1000);
}

S.state = await api("GET", "/api/state");
await loadTexts(S.state.settings.language || (navigator.language.toLowerCase().startsWith("zh") ? "zh-TW" : "en"));
S.draw();
poll();
