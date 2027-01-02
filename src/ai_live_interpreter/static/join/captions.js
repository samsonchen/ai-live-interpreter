// A conversation in this phone's language: what others say on the left, the person's own finished sentences on the right.
// A line only ever moves to a newer revision. While the person speaks, their words appear in one small line below.
// A sentence that isn't in the phone's language has no speaker: it stands in the middle, with its translation.
import { t } from "./i18n.js";

const MOST = 200;
const OWN_FADES_AFTER = 6000;

export class Captions {
  #lines = new Map(); // id -> { rev, article, name, text, note }

  #own = null; #ownTimer = 0;

  constructor(box, empty, newest, own) {
    Object.assign(this, { box, empty, newest, own });
    this.follow = true;
    box.addEventListener("scroll", () => {
      this.follow = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
      if (this.follow) newest.hidden = true;
    });
    newest.addEventListener("click", () => this.toNewest());
    new ResizeObserver(() => { if (this.follow) this.toNewest(); }).observe(box);
  }

  toNewest() {
    this.follow = true;
    this.newest.hidden = true;
    this.box.scrollTop = this.box.scrollHeight;
  }

  show(segment, { myId, language }) {
    const mine = segment.speaker?.id === myId;
    if (mine) this.#showOwn(segment, language);
    else this.#forgetOwn(segment.id);
    if (mine && segment.state !== "committed") return this.#drop(segment.id);
    let line = this.#lines.get(segment.id);
    if (line && line.rev >= segment.rev) return;
    if (!line) line = this.#add(segment.id, language);
    line.rev = segment.rev;
    line.article.className = `${segment.state}${mine ? " mine" : segment.speaker ? "" : " foreign"}`;
    line.article.dataset.speaker = segment.speaker?.id ?? "";
    line.who = segment.speaker;
    line.untranslated = segment.untranslated;
    if (segment.speaker) {
      if (line.text.textContent !== segment.text || line.text.children.length) line.text.textContent = segment.text;
      line.text.lang = segment.untranslated ? segment.lang : language;
    } else {
      const source = document.createElement("span"), meaning = document.createElement("span");
      source.textContent = segment.source;
      source.lang = "";
      meaning.textContent = segment.text;
      meaning.hidden = !segment.text;
      line.text.replaceChildren(source, meaning);
      line.text.lang = language;
    }
    this.#label(line);
    this.#names();
    if (this.follow) this.toNewest();
    else this.newest.hidden = false;
  }

  #label(line) {
    line.name.textContent = line.who?.name ?? "";
    line.note.hidden = !line.untranslated;
    line.note.textContent = t("untranslated");
  }

  #showOwn(segment, language) {
    const same = this.#own?.id === segment.id;
    if (!same && this.#own && Number(segment.id.slice(1)) < Number(this.#own.id.slice(1))) return;
    if (same && this.#own.rev >= segment.rev) return;
    this.#own = { id: segment.id, rev: segment.rev };
    this.own.textContent = `${t("you")}${["zh-TW", "ja"].includes(language) ? "：" : ": "}${segment.text}`;
    this.own.classList.remove("old");
    this.own.scrollLeft = this.own.scrollWidth; // the newest words
    clearTimeout(this.#ownTimer);
    this.#ownTimer = setTimeout(() => this.own.classList.add("old"), OWN_FADES_AFTER);
  }

  // Show a name only where somebody else was speaking before
  #names() {
    let before = null;
    for (const article of this.box.querySelectorAll("article")) {
      article.firstElementChild.hidden = article.dataset.speaker === before || !article.dataset.speaker || article.classList.contains("mine");
      before = article.dataset.speaker;
    }
  }

  #add(id, language) {
    const line = { rev: 0 };
    line.article = document.createElement("article");
    line.name = line.article.appendChild(document.createElement("h3"));
    line.text = line.article.appendChild(document.createElement("p"));
    line.note = line.article.appendChild(document.createElement("div"));
    line.note.className = "note";
    const number = Number(id.slice(1));
    line.article.dataset.number = number;
    // people overlap, so a line can arrive after one that started later
    let after = this.box.lastElementChild;
    while (after !== this.empty && Number(after.dataset.number) > number) after = after.previousElementSibling;
    after.after(line.article);
    this.empty.hidden = true;
    this.#lines.set(id, line);
    if (this.#lines.size > MOST) this.remove(this.#lines.keys().next().value);
    return line;
  }

  #forgetOwn(id) {
    if (this.#own?.id === id) { this.#own = null; this.own.classList.add("old"); }
  }

  remove(id) {
    this.#forgetOwn(id);
    this.#drop(id);
  }

  #drop(id) {
    if (!this.#lines.has(id)) return;
    this.#lines.get(id).article.remove();
    this.#lines.delete(id);
    this.#names();
    this.empty.hidden = this.#lines.size > 0;
  }

  clear() {
    for (const id of [...this.#lines.keys()]) this.remove(id);
    if (this.#own) this.remove(this.#own.id);
  }

  relabel() {
    for (const line of this.#lines.values()) this.#label(line);
  }
}
