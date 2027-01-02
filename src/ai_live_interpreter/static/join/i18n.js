// Page text in the chosen language. Every text exists in every language; a test checks that.
let texts = {};

export async function load(language) {
  const answer = await fetch(`/static/i18n/${language}.json`);
  if (!answer.ok) throw new Error("text");
  texts = await answer.json();
  document.documentElement.lang = language;
  document.title = texts.title;
  for (const element of document.querySelectorAll("[data-t]")) element.textContent = texts[element.dataset.t];
}

export function t(key, values = {}) {
  return (texts[key] ?? "").replace(/\{(\w+)\}/g, (all, name) => values[name] ?? all);
}
