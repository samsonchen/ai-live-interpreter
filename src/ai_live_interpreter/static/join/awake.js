// Keeps the screen on while the page is visible. The browser lets go whenever the page is hidden, so ask again.
export class Awake {
  #lock = null; #wanted = false;

  constructor(onRefused) {
    this.onRefused = onRefused;
    document.addEventListener("visibilitychange", () => this.#ask());
    document.addEventListener("click", () => this.#ask());
  }

  start() {
    this.#wanted = true;
    return this.#ask();
  }

  stop() {
    this.#wanted = false;
    this.#lock?.release();
    this.#lock = null;
  }

  async #ask() {
    if (!this.#wanted || document.hidden || (this.#lock && !this.#lock.released)) return;
    try {
      this.#lock = await navigator.wakeLock.request("screen");
      this.onRefused(false);
    } catch {
      if (!document.hidden) this.onRefused(true);
    }
  }
}
