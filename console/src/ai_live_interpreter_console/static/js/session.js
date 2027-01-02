// The first area: start, progress, the links, stop.
import { S, api, busy, button, el, header, notice, post, problemText, t, toast } from "./core.js";
import { icon } from "./icons.js";

const PART = { elevenlabs_key: "services", anthropic_key: "services", stt_url: "services", llm_url: "services", tunnel_config: "tunnel" };

const clock = (s) => `${s >= 3600 ? `${Math.floor(s / 3600)}:` : ""}${String(Math.floor(s / 60) % 60).padStart(s >= 3600 ? 2 : 1, "0")}:${String(s % 60).padStart(2, "0")}`;
export const tunnelIcon = { quick: "cloud", named: "link", none: "wifi" };

// What changes this area. The time is written separately, so that nothing else is drawn again every second.
export function signature() {
  const { seconds, ...session } = S.state.session;
  return JSON.stringify([session, S.state.settings, S.state.missing, S.state.cloudflared]);
}

export function tick() {
  const node = document.getElementById("elapsed");
  if (node) node.textContent = clock(S.state.session.seconds ?? 0);
}

function change(to) {
  return button(t("change"), { class: "link", onclick: () => S.show("settings", to) });
}

function line(name, text, missing, to) {
  return el("div", { class: `line${missing ? " bad" : ""}` }, icon(missing ? "alert" : name),
    el("span", { class: "line-text" }, text, missing && el("span", { class: "line-note" }, ` ${t(`missing.${missing}`)}`)), change(to));
}

function cloudflaredPanel() {
  const { state, done, total, error } = S.state.cloudflared;
  const mb = (n) => (n / 1e6).toFixed(0);
  return el("div", { class: "panel", id: "cloudflared" },
    el("div", { class: "panel-head" }, el("div", {}, el("h3", {}, t("cloudflared.title")), el("p", { class: "hint" }, t("cloudflared.why")))),
    state === "busy"
      ? el("div", { role: "status" }, el("p", { class: "status-line busy" }, total ? t("cloudflared.busy", { done: mb(done), total: mb(total) }) : t("cloudflared.starting")),
        el("progress", { value: total ? done : null, max: total || 1, "aria-label": t("cloudflared.title") }))
      : el("div", { class: "actions" }, button(t("cloudflared.get"), { class: "primary", id: "get-cloudflared", icon: "download", onclick: (e) => busy(e.currentTarget, () => S.update(post("/api/cloudflared"))) })),
    state === "failed" && notice("error", t("cloudflared.failed"), el("p", { class: "hint" }, error)));
}

function startPanel() {
  const { settings, missing } = S.state;
  const lacks = (...names) => names.find((n) => missing.includes(n));
  const blocked = missing.length > 0;
  return el("div", { class: "panel" },
    el("div", { class: "panel-head" }, el("h3", {}, t("session.start_title"))),
    el("div", { class: "lines" },
      line("mic", t(`session.stt_${settings.stt}`), lacks("elevenlabs_key", "stt_url"), "services"),
      line("translate", t(`session.translator_${settings.translator}`), lacks("anthropic_key", "llm_url"), "services"),
      line(tunnelIcon[settings.tunnel], t(`session.tunnel_${settings.tunnel}`, { address: settings.tunnel_address.replace("https://", "") }), lacks("tunnel_config"), "tunnel")),
    el("div", { class: "foot" },
      blocked && el("div", { class: "blocked", id: "blocked" }, icon("alert"), t(missing.length === 1 && missing[0] === "cloudflared" ? "session.blocked_cloudflared" : "session.blocked")),
      button(t("session.start"), { class: "primary big", id: "start", icon: "play", disabled: blocked, onclick: (e) => busy(e.currentTarget, () => S.update(post("/api/start"))) })));
}

function tunnelNotice(session) {
  const { tunnel, tunnel_state: state, progress, tunnel_problem: code } = session;
  if (state === "starting") {
    const step = progress ? t(`stage.${progress.stage}`, progress) : t("stage.tunnel_starting");
    return el("div", { class: "notice info", role: "status", id: "tunnel-state" }, el("div", { class: "grow" },
      el("p", { class: "status-line busy" }, step, progress?.attempt > 1 ? ` ${t("stage.attempt", progress)}` : ""), el("p", { class: "hint" }, t("stage.wait"))));
  }
  if (state === "down") return notice("warn", t("tunnel.down"));
  if (state === "failed") return notice("error", t(tunnel === "named" ? "tunnel.failed_named" : "tunnel.failed_quick"), el("p", { class: "hint" }, t(`problem.${code}`)));
  return null;
}

function copyButton(text) {
  return button(t("copy"), { icon: "copy", onclick: async (e) => {
    const node = e.currentTarget;
    try { await navigator.clipboard.writeText(text); } catch { return toast("error", t("copy_failed")); }
    node.replaceChildren(icon("check"), t("copied"));
    setTimeout(() => node.replaceChildren(icon("copy"), t("copy")), 2000);
  } });
}

function runningPanels() {
  const { session, settings } = S.state;
  const stopping = session.state === "stopping";
  const ready = session.tunnel_state === "ready" || session.tunnel_state === "none";
  return [
    el("div", { class: "panel", id: "running" },
      el("div", { class: "running-head" },
        el("div", {},
          el("div", { class: "running-state" }, el("span", { class: "dot live", "aria-hidden": "true" }), t("running")),
          el("div", { class: "facts" },
            el("span", {}, `${t("session.elapsed")} `, el("strong", { id: "elapsed" })),
            el("span", {}, `${t("services.stt")} `, el("strong", {}, t(`short.${settings.stt}`))),
            el("span", {}, `${t("services.translator")} `, el("strong", {}, t(`short.${settings.translator}`))))),
        button(t("session.stop"), { class: `danger${stopping ? " busy" : ""}`, id: "stop", icon: "stop", disabled: stopping, onclick: (e) => busy(e.currentTarget, () => S.update(post("/api/stop"))) })),
      el("div", { class: "running-open" },
        button(t("session.open_host"), { class: "primary", id: "open-host", icon: "external", onclick: () => window.open(session.host_url, "_blank", "noopener") }),
        el("p", { class: "hint" }, t("session.open_hint")))),
    tunnelNotice(session),
    el("div", { class: "panel" },
      el("div", { class: "panel-head" }, el("h3", {}, t("session.links"))),
      el("div", { class: "link-row" }, el("label", { class: "field-label", for: "join-url" }, t("session.join")),
        el("input", { id: "join-url", type: "text", readOnly: true, value: session.join_url ?? "", onfocus: (e) => e.target.select() }), copyButton(session.join_url ?? "")),
      el("p", { class: "hint" }, t(ready && session.tunnel !== "none" ? "session.join_public" : "session.join_network"))),
  ];
}

export function draw() {
  const { session, missing } = S.state;
  const area = (...children) => el("div", { class: "area-doc" }, ...children);
  if (session.state === "running" || (session.state === "stopping" && session.host_url)) return area(header(t("nav.session")), ...runningPanels());
  const head = header(t("nav.session"), t("session.description"));
  if (session.state !== "idle") {
    return area(head, el("div", { class: "panel" }, el("div", { class: "running-head" },
      el("p", { class: "status-line busy", role: "status" }, t(session.state === "stopping" ? "session.stopping" : "session.starting")),
      button(t("session.stop"), { class: "danger", id: "stop", icon: "stop", disabled: session.state === "stopping", onclick: (e) => busy(e.currentTarget, () => S.update(post("/api/stop"))) }))));
  }
  return area(head,
    session.problem && el("div", { id: "problem" }, notice("error", problemText(session.problem), session.problem.code === "stopped" && el("p", { class: "hint" }, t("problem.log")))),
    (missing.includes("cloudflared") || S.state.cloudflared.state === "busy") && cloudflaredPanel(), startPanel());
}
