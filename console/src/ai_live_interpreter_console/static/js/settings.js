// Settings: who recognizes and translates, how phones join, the rest. Each section is saved by itself.
import { S, SITE, busy, button, el, header, notice, post, problemText, t, toast } from "./core.js";
import { icon } from "./icons.js";
import { tunnelIcon } from "./session.js";

function section(id, title, hint, ...body) {
  return el("section", { class: "section", id }, el("div", { class: "section-info" }, el("h3", {}, title), hint && el("p", {}, hint)), el("div", { class: "section-body" }, body));
}

function field(name, attrs = {}, hint = null) {
  return el("label", { class: "field" }, el("span", { class: "field-label" }, t(`field.${name}`)),
    el("input", { name, type: "text", value: S.state.values[name] ?? "", autocomplete: "off", spellcheck: "false", ...attrs }), hint && el("span", { class: "hint" }, hint));
}

// A key can be written and replaced, never read again.
function keyField(name, hint) {
  const saved = S.state.values[name];
  const input = el("input", { name, type: "password", autocomplete: "off", "data-key": true, placeholder: saved ? t("key.saved") : t(name === "stt_key" || name === "llm_key" ? "key.optional" : "key.empty") });
  return el("div", { class: "field" }, el("label", { class: "field-label", for: `f-${name}` }, t(`field.${name}`)),
    el("div", { class: "key-row" }, Object.assign(input, { id: `f-${name}` }),
      saved && button(t("key.remove"), { class: "ghost", onclick: (e) => busy(e.currentTarget, async () => { await S.update(post("/api/settings", { values: { [name]: "" } })); S.draw(); }) })),
    hint && el("span", { class: "hint" }, hint));
}

function choices(name, options) {
  return el("div", { class: "choices", role: "radiogroup" }, options.map(({ value, icon: mark, badge, body }) => el("div", { class: "choice" },
    el("label", { class: "radio" }, el("input", { type: "radio", name, value, checked: S.state.settings[name] === value }), icon(mark),
      el("span", {}, el("strong", {}, t(`${name}.${value}`)), el("span", { class: "hint" }, t(`${name}.${value}_hint`))), badge),
    body && el("div", { class: "choice-body" }, body))));
}

const ready = (has, no = "badge.no_key") => el("span", { class: `badge ${has ? "success" : ""}` }, t(has ? "badge.set" : no));

// What is written in a section, without the choices not taken: {settings, values}. An empty key field means "leave it as it is".
function written(form) {
  const settings = {}, values = {};
  for (const input of form.querySelectorAll("input")) {
    if (input.closest(".choice-body") && !input.closest(".choice").querySelector("input[type=radio]").checked) continue;  // not in sight
    if (input.type === "radio") { if (input.checked) settings[input.name] = input.value; }
    else if (input.type === "number") settings[input.name] = Number(input.value);
    else if ("key" in input.dataset) { if (input.value.trim()) values[input.name] = input.value; }
    else if (input.name) values[input.name] = input.value;
  }
  return { settings, values };
}

function form(id, part, ...body) {
  const result = el("div", { class: "result", role: "status" });
  const save = () => S.update(post("/api/settings", written(node)));
  const again = (kind, text) => {  // the saved keys must leave the page; the result stays
    S.draw();
    const now = document.querySelector(`#form-${id} .result`);
    if (kind === "saved") now.replaceChildren(el("span", { class: "status-line ok" }, text));
    else now.parentElement.before(notice(kind, text));
  };
  const node = el("form", { class: "section-body", id: `form-${id}`, onsubmit: (e) => {
    e.preventDefault();
    busy(e.submitter ?? node.querySelector(".primary"), async () => { await save(); again("saved", t("saved")); });
  } }, body, el("div", { class: "section-foot" }, result,
    part && button(t("test"), { class: "test", onclick: (e) => busy(e.currentTarget, async () => {
      result.replaceChildren(el("span", { class: "status-line busy" }, t("testing")));
      try {
        await save();
        const answer = await post(`/api/check/${part}`);
        await S.update();
        again(answer.ok ? "ok" : "error", answer.ok ? t("works", { label: answer.label || t(`short.${S.state.settings.tunnel}`) }) : problemText(answer));
      } finally { result.replaceChildren(); }
    }) }),
    el("button", { class: "primary", type: "submit" }, t("save"))));
  return node;
}

const link = (href, text) => el("a", { href, target: "_blank", rel: "noopener" }, text);

function local(prefix) {
  return [field(`${prefix}_url`, { placeholder: `http://192.168.1.20:${prefix === "stt" ? 8001 : 8002}/v1` }, t("field.url_hint")), field(`${prefix}_model`, { placeholder: t("field.model_empty") }), keyField(`${prefix}_key`)];
}

// The file is chosen: does its address lead here?
async function checkFile() {
  const answer = await post("/api/check/tunnel");
  await S.update();
  S.draw();
  if (!answer.ok) say(notice("error", problemText(answer)));
}
function say(node) {
  document.querySelector("#form-tunnel .section-foot").before(node);
  node.scrollIntoView({ block: "nearest" });
}

async function chooseFile() {
  const chosen = await post("/api/choose-config", { title: t("tunnel.choose_title") });
  if (chosen.error) throw new Error(t("tunnel.no_dialog"));
  if (!chosen.path) return;
  await S.update(post("/api/settings", { settings: { tunnel: "named", tunnel_config: chosen.path, tunnel_address: "" } }));
  await checkFile();
}

async function imported(answer) {
  document.getElementById("replace")?.remove();
  if (answer.error) throw new Error(t(answer.error === "no_dialog" ? "tunnel.no_dialog" : `zip.${answer.error}`));
  if (answer.replace) {
    return say(el("div", { id: "replace" }, notice("warn", t("zip.replace", { files: answer.replace.join(", ") }), el("div", { class: "actions" },
      button(t("zip.replace_yes"), { class: "small", id: "replace-yes", onclick: (e) => busy(e.currentTarget, async () => imported(await post("/api/import-tunnel/replace"))) }),
      button(t("zip.replace_no"), { class: "small ghost", onclick: () => document.getElementById("replace").remove() })))));
  }
  if (answer.path) await checkFile();
}

function tunnelFile() {
  const { tunnel_config: file, tunnel_address: address } = S.state.settings;
  return [
    file ? el("p", { class: "path" }, file) : el("p", { class: "hint" }, t("tunnel.no_file")),
    address && el("p", { class: "status-line ok" }, t("tunnel.address", { address: address.replace("https://", "") })),
    el("div", { class: "actions" }, button(t("tunnel.choose"), { id: "choose-file", icon: "file", onclick: (e) => busy(e.currentTarget, chooseFile) }),
      button(t("tunnel.import"), { id: "import-zip", icon: "upload", onclick: (e) => busy(e.currentTarget, async () => imported(await post("/api/import-tunnel", { title: t("tunnel.import_title") }))) })),
    el("p", { class: "hint" }, t("tunnel.import_hint"), " ", link(`${SITE()}quick-start.html#own-address`, t("tunnel.how"))),
  ];
}

export function draw() {
  const { values, settings, session } = S.state;
  return el("div", {}, header(t("nav.settings"), t("settings.description")),
    session.state !== "idle" && el("div", { style: "margin-bottom: var(--sp-6)" }, notice("info", t("settings.next_time"))),
    el("div", { class: "sections" },
      section("services", t("services.stt"), t("stt.hint"), form("stt", "stt", choices("stt", [
        { value: "elevenlabs", icon: "cloud", badge: ready(values.elevenlabs_key), body: keyField("elevenlabs_key", [t("key.where"), " ", link("https://elevenlabs.io/app/settings/api-keys", "elevenlabs.io")]) },
        { value: "local", icon: "mic", badge: ready(values.stt_url, "badge.no_address"), body: local("stt") }]))),
      section("translation", t("services.translator"), t("translator.hint"), form("translator", "translator", choices("translator", [
        { value: "anthropic", icon: "cloud", badge: ready(values.anthropic_key), body: keyField("anthropic_key", [t("key.where"), " ", link("https://platform.claude.com/settings/keys", "platform.claude.com")]) },
        { value: "local", icon: "translate", badge: ready(values.llm_url, "badge.no_address"), body: local("llm") }]), el("p", { class: "hint" }, t("translator.test_hint")))),
      section("tunnel", t("tunnel.title"), t("tunnel.hint"), form("tunnel", "tunnel", choices("tunnel", [
        { value: "quick", icon: tunnelIcon.quick }, { value: "named", icon: tunnelIcon.named, badge: ready(settings.tunnel_config, "badge.no_file"), body: tunnelFile() },
        { value: "none", icon: tunnelIcon.none }]))),
      section("other", t("other.title"), null, form("other", null,
        el("label", { class: "field" }, el("span", { class: "field-label" }, t("field.port")), el("input", { name: "port", class: "narrow", type: "number", min: 1024, max: 65535, required: true, value: settings.port }),
          el("span", { class: "hint" }, t("field.port_hint")))),
        el("div", { class: "setting-line" }, el("p", { class: "hint" }, t("other.folder_hint")),
          button(t("other.folder"), { icon: "folder", onclick: (e) => busy(e.currentTarget, () => post("/api/open-folder")) })))));
}
