// Shared by all areas: text in two languages, building elements, and the API. User text goes in with textContent only.
import { icon } from "./icons.js";

export const S = { state: null, lang: "en", texts: {}, area: "session", draw: null };

// The website, in the language of the page.
export const REPO = "https://github.com/samsonchen/ai-live-interpreter";
export const SITE = () => `https://samsonchen.github.io/ai-live-interpreter/${S.lang === "zh-TW" ? "zh-tw/" : ""}`;

export function t(key, values = {}) {
  return (S.texts[key] ?? key).replace(/\{(\w+)\}/g, (all, name) => (name in values ? String(values[name]) : all));
}

export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attrs ?? {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (["value", "checked", "disabled", "readOnly"].includes(name)) node[name] = value;
    else node.setAttribute(name === "class" ? "class" : name, value === true ? "" : String(value));
  }
  node.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export function button(label, options = {}) {
  const { icon: name, ...attrs } = options;
  return el("button", { type: "button", ...attrs }, name && icon(name), label);
}

export function header(title, description) {
  return el("div", { class: "page-head" }, el("div", { class: "page-title" }, el("h2", {}, title), description && el("p", { class: "page-desc" }, description)));
}

const NOTICE = { info: "info", ok: "check-circle", warn: "alert", error: "alert" };
export function notice(kind, ...children) {
  return el("div", { class: `notice ${kind}`, role: kind === "error" ? "alert" : null }, icon(NOTICE[kind]), el("div", { class: "grow" }, children));
}

export function toast(kind, text) {
  const close = button("", { class: "ghost icon-only small toast-close", "aria-label": t("close"), icon: "x", onclick: () => box.remove() });
  const mark = icon(NOTICE[kind]);
  mark.classList.add("toast-icon");
  const box = el("div", { class: `toast ${kind}`, role: kind === "error" ? "alert" : "status" }, mark, el("div", { class: "toast-body" }, text), close);
  document.getElementById("page-message").replaceChildren(box);
  if (kind !== "error") setTimeout(() => box.remove(), 8000);
}

// What a fixed code of the interpreter means, and the next step. Unknown codes show its own English text.
export function problemText(problem) {
  const key = `problem.${problem.code}`;
  const facts = { ...problem, settings: (problem.settings ?? []).join(", "), models: (problem.models ?? []).join(", ") || "-" };
  return key in S.texts ? t(key, facts) : problem.text || t("problem.stopped");
}

export async function api(method, path, body) {
  let answer;
  try {
    answer = await fetch(path, { method, headers: body === undefined ? {} : { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new Error(t("gone"));
  }
  const data = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(data.error === "not_usable" ? t("not_usable", { field: t(`field.${data.field}`) }) : t("failed"));
  return data;
}
export const post = (path, body = {}) => api("POST", path, body);

// Runs `work` while the button shows that it is busy; an error becomes a message.
export async function busy(node, work) {
  document.getElementById("page-message").replaceChildren();  // what an earlier action said
  node.classList.add("busy");
  node.disabled = true;
  try {
    return await work();
  } catch (error) {
    toast("error", error.message);
  } finally {
    node.classList.remove("busy");
    node.disabled = false;
  }
}

export async function loadTexts(lang) {
  S.lang = lang;
  S.texts = await (await fetch(`/static/i18n/${lang}.json`)).json();
  document.documentElement.lang = lang;
  document.title = t("title");
}
