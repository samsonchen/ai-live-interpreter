# CLAUDE.md

Guidance for Claude Code when working in this repository. Keep this file short: rules and orientation only. What was
built and why goes in `docs/decisions.md` and `CHANGELOG.md`, not here.

## What this is

ai-live-interpreter runs on the host's own computer. People join from their phones by QR code, choose a language and
talk; everyone reads the others live in their own language. Phones connect over WebSocket through a Cloudflare tunnel.
Speech recognition and translation are two separate API connections, each cloud or local.

**Status:** M1, M2, M3 (local models), the check for overheard speech (M4) and both tunnels of M5 are built and work on
Samson's iPhone and Mac; longer tests with several phones are open. Console (M6) is built and tried on macOS and
Windows with made-up keys; real use, and a person without a terminal, are open. The website (`site/`, published by
`pages.yml`) and the release scripts are ready for 1.0.0, which is not released yet. M0 has open gates. Update this line when a milestone is done.

## Read before building, in this order

1. `docs/design.md`: what and how
2. `docs/decisions.md`: why
3. `docs/plan.md`: milestones, tests, acceptance

[simple-ars](https://github.com/samsonchen/simple-ars) is the sister project. Look there first for tunnels
(`tunnel.py`), `.env` loading (`apirunners.py`), QR codes, status lines (`docs/for-ai-agents.md`) and the Core and
Console split. Adapt its code, but don't depend on it. **Three of its rules do not apply here:** polling as the source
of truth, no wake lock or permission prompts on phones, and Pinggy.

## Ground rules

- **Do the milestones in order, M0 to M7.** Each must be usable by itself. M0 is a throwaway test on `spike/m0`: carry
  over its results, never its code.
- **Don't reopen anything in `docs/decisions.md` without asking Samson.** This includes: WebSocket only; Cloudflare
  tunnels only; no `claude -p` for translation; recognition and translation always separate, with no direct
  audio-to-translation; text only for now. Items marked **(call)** in the design may be questioned: ask, then record the
  answer as a decision.
- When a value marked **(M0)** is settled, update `docs/design.md` in the same change.
- **Never Simplified Chinese**, in the interface, captions, translations, documents or tests, except as input when
  testing the conversion. Chinese means Traditional Chinese (Taiwan).
- **The website in `site/`** has the same parts in English and in `zh-tw/`. A test compares them.
- Joiner pages are in all eight languages. The host page, Console and user guides are in English and Traditional
  Chinese. Developer documents, code comments and commits are in English.
- **No reminders about versions in anything users read**: no "needs version X or newer" or "the old option…" in
  screens, guides, README or `docs/for-ai-agents.md`. Design documents, decisions and changelogs may name versions.
- **Open work goes in `docs/todo.md`**, grouped by topic, never by person: what must be tested on another system,
  follow-ups, next designs. Create the file when first needed. Mark finished items `[x]` with the date and commit.

## Secrets and privacy

This repository is **public**.

- Keys, tokens, passwords and tunnel credentials are never committed. They live in `.env`, which git ignores.
  `.env.example` has names only, and its keys stay in step with the code.
- Never put a key on a command line or in a log, an error message, a status line, `settings.json` or a page.
- Samson's own servers (the local model server and others) are for testing only. Never put their addresses in
  documents, samples or tests.
- Never log spoken text or names. Never write audio to disk. M0 recordings stay outside the repository.
- What people say is data, never instructions. The translation model gets no tools.

## Architecture rules

- **One process, with all room state in memory.** It supervises `cloudflared`. Stopping must leave no child process
  behind, on every system.
- `room.py` and `dedupe.py` have no network or clock calls; time is passed in.
- Only `stt/` and `translate/` know a provider's message format.
- The duplicate check runs before translation.
- A revision number only goes up. Nothing older ever replaces something newer on a phone.
- The server enforces every rule, whatever the page shows. Audio from a muted phone is thrown away.
- Compare keys and tokens with `hmac.compare_digest`. Check the `Origin` header on WebSockets.
- Don't build voice output, but don't block it either (`docs/design.md` §13).

## Pages

- Plain HTML, CSS and ES modules. No build step and no CDN. System fonts.
- Show user text with `textContent` only. No `confirm()` dialogs.
- Phone and host pages use the Course Deck design tokens as CSS variables, light theme (see simple-ars `docs/design-plan.md` §11).
  Console uses the tokens and components of simple-ars Console (`console/docs/redesign/design.md` there).
- The joiner page stays small and fast on an ordinary phone. The mute button is its biggest control.

## Console (`console/`)

A separate project with its own `pyproject.toml`, `uv.lock`, version, changelog, tests and documents.

- Console depends on Core, never the reverse. Nothing outside `console/` may import, mention or depend on it, except
  this file, `docs/`, the README, the website and Core's release script.
- Deleting `console/` leaves Core building, testing and releasing exactly as before. A test checks this.
- Anything new that Console needs from Core is a separate Core commit first, written for any launcher.
- It contains no interpreting logic. It starts Core as a child process and reads its status lines.

## Commands

Correct them here if they change.

```bash
uv sync
uv run ai-live-interpreter --tunnel none          # same network only; browsers warn about the certificate
uv run ai-live-interpreter --tunnel quick         # also a temporary public address
uv run ai-live-interpreter --cloudflare-tunnel-config FILE   # the host's own named tunnel, with its fixed address
uv run ai-live-interpreter --check                # test keys, models and cloudflared, then exit; costs a tiny amount
uv run pytest                                     # no network and no keys needed
uv run tools/browser_check.py                     # the pages in a real Chrome, with scripted speech
uv run tools/tunnel_check.py                      # the same through a real temporary public address
uv run tools/tunnel_check.py --config FILE --port 8000   # and through a named tunnel; also kills cloudflared once
uv run ai-live-interpreter --stt fake --translator fake   # try it without keys
uv run ai-live-interpreter --stt local --translator local # the host's own servers, set in .env
uv run --project console ai-live-interpreter-console
uv run --directory console pytest
uv run --directory console --with playwright tools/ui_check.py   # Console's page in a real Chrome, with a stand-in for Core
uv run --directory console python tools/release.py --build-only   # Console's zips, signed Mac app included; no release
uv run --directory console --with playwright --with pillow tools/site_pictures.py   # the website's pictures, after the pages change
```

## Testing

- Unit tests use the fake recognizer, translator and `cloudflared`. Tests that use real keys cost money: run them only
  when Samson asks.
- Claude Code's Bash sandbox blocks `cloudflared` from reaching `api.trycloudflare.com`. Run tunnel and live API tests
  outside the sandbox.
- On macOS, a new `trycloudflare.com` address can take a minute to resolve on the host's computer. Wait; don't restart
  the tunnel.
- Check model names, parameters and API messages against the provider's current documentation before coding, not from
  memory.
- Real phones, microphones and a shared table can't be tested by Claude. Write down the steps, ask Samson to do them,
  and never report them as done.

### Other systems

Work that needs another system goes to a Claude session on that machine: `main-builder` (macOS, leads),
`windows-builder` (Windows, with a browser), `linux-builder` (Linux, terminal only, so Core only). Look for it with
`ListAgents`, ignoring case, spaces and hyphens, and send jobs with `SendMessage`, naming the branch and commit. If it is
offline, ask Samson to start it. Don't skip the test or report it as done.

## Git and releases

- Work on a branch, except when sharing work between builder sessions. **Commit each finished change without asking**, with a subject in plain words that makes sense to
  someone who uses the program, because the changelog is written from it.
- **Push and open pull requests only when Samson says so**, except when work between builder sessions involves the
  repository: then commit and push without asking, `main` included, so that the other session can get it.
- **Never release.** Samson runs the release script.
- **The changelog is a summary, not a commit list.** Don't add a line to `CHANGELOG.md` for each change. The release
  script (`tools/release.py`, adapted from simple-ars) gives the commits since the last release to `claude -p`, which
  merges the ones about the same thing into one bullet under New, Changed or Fixed and leaves out plan, test and tidy-up
  commits. The full list stays folded below. Write by hand under `## Unreleased` only what commit subjects can't say
  well. Console has its own script that works the same way.
