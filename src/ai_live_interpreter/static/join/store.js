// What this phone remembers. Everything works without it, for example in private browsing.
function use(storage, action) {
  try { return action(window[storage]); } catch { return null; }
}

export const remember = (key, value) => use("localStorage", (s) => s.setItem(key, JSON.stringify(value)));
export const recall = (key) => use("localStorage", (s) => JSON.parse(s.getItem(key)));
// Only for this tab: lets a reloaded page return as the same person.
export const keep = (key, value) => use("sessionStorage", (s) => (value === null ? s.removeItem(key) : s.setItem(key, value)));
export const kept = (key) => use("sessionStorage", (s) => s.getItem(key));
