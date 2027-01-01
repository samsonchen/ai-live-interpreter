// The list of lines. A line only ever moves to a newer revision.
import { t } from "./i18n.js";

const MOST = 200;

export class Captions {
  #lines = new Map(); // id -> { rev, article, name, text, note }

  constructor(box, empty, newest) {
    Object.assign(this, { box, empty, newest });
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

  show(segment, { myId, language, languages }) {
    let line = this.#lines.get(segment.id);
    if (line && line.rev >= segment.rev) return;
    if (!line) line = this.#add(segment.id, language);
    line.rev = segment.rev;
    const mine = segment.speaker.id === myId;
    line.article.className = `${segment.state} ${mine ? "mine" : ""}`;
    line.who = { ...segment.speaker, mine, language: languages[segment.lang] };
    line.untranslated = segment.untranslated;
    if (line.text.textContent !== segment.text) line.text.textContent = segment.text;
    if (segment.untranslated) line.text.lang = segment.lang;
    this.#label(line);
    if (this.follow) this.toNewest();
    else this.newest.hidden = false;
  }

  #label(line) {
    const name = line.who.mine ? t("you") : line.who.name || t("guest", { n: line.who.number });
    line.name.textContent = line.who.mine ? name : `${name} (${line.who.language})`;
    line.note.hidden = !line.untranslated;
    line.note.textContent = t("untranslated");
  }

  #add(id, language) {
    const line = { rev: 0 };
    line.article = document.createElement("article");
    line.name = line.article.appendChild(document.createElement("h3"));
    line.text = line.article.appendChild(document.createElement("p"));
    line.note = line.article.appendChild(document.createElement("div"));
    line.note.className = "note";
    line.text.lang = language;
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

  remove(id) {
    this.#lines.get(id)?.article.remove();
    this.#lines.delete(id);
    this.empty.hidden = this.#lines.size > 0;
  }

  clear() {
    for (const id of [...this.#lines.keys()]) this.remove(id);
  }

  relabel() {
    for (const line of this.#lines.values()) this.#label(line);
  }
}
