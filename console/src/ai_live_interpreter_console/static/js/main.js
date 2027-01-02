// The frame: sidebar, language, asking for the state again and again.
import { REPO, S, SITE, api, el, header, loadTexts, notice, post, t, toast } from "./core.js";
import { icon } from "./icons.js";
import * as session from "./session.js";
import * as settings from "./settings.js";

const LANGUAGES = [["en", "English"], ["zh-TW", "繁體中文"]];
let drawn = "", timer = 0, main = null, lost = false;

function about() {
  const fact = (name, value) => [el("dt", {}, t(name)), el("dd", {}, value)];
  const link = (href) => el("a", { href, target: "_blank", rel: "noopener" }, href.replace("https://", "").replace(/\/$/, ""));
  return el("div", { class: "area-doc" }, header(t("nav.about"), t("about.description")),
    el("div", { class: "panel" }, el("div", { class: "about-text" }, el("p", {}, t("about.what")), el("p", {}, t("about.console_is"))),
      el("dl", { class: "about-facts" }, fact("about.console", S.state.version), fact("about.core", S.state.core_version), fact("about.author", "Samson Chen"),
        fact("about.license", t("about.license_text")), fact("about.site", link(SITE())), fact("about.guide", link(`${SITE()}quick-start.html`)),
        fact("about.source", link(REPO)), fact("about.issues", link(`${REPO}/issues`)))),
    notice("info", t("about.privacy")), el("p", { class: "hint" }, t("about.issues_hint")));
}

const AREAS = { session: [session.draw, "mic"], settings: [settings.draw, "settings"], about: [about, "about"] };

function tabs() {
  const tab = (name) => el("button", { type: "button", class: `tab${S.area === name ? " active" : ""}`, "data-area": name, "aria-current": S.area === name ? "page" : null, onclick: () => S.show(name) },
    icon(AREAS[name][1]), el("span", { class: "tab-label" }, t(`nav.${name}`)),
    name === "session" && S.state.session.state === "running" && el("span", { class: "live" }, el("span", { class: "dot" }), t("running")));
  return [tab("session"), el("div", { class: "tab-sep" }), tab("settings"), tab("about")];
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
  main = el("main", { class: "content-inner" }, AREAS[S.area][0]());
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
  if (S.area === "session") S.draw();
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
await loadTexts(S.state.settings.language || S.state.system_language);
S.draw();
poll();
