# Implementation plan

For Claude Code. Read [design.md](design.md) and [decisions.md](decisions.md) first. Section numbers (§) refer to
design.md.

## Before starting

- Do the milestones in order. Each one ends with something a person can try, and with Samson trying it.
- M0 is a throwaway test. **Don't build M1 on M0's code.** Carry over the results, not the code.
- Work on branches and open pull requests to `main`.
- In M1, add a `CLAUDE.md` at the repository root with the ground rules below.

### Ground rules

1. No secrets in the repository. Tests use fake providers; tests with real keys run only when asked for.
2. Any text people read is in the languages of §6. Chinese is always Traditional (Taiwan), never Simplified.
3. Core never imports or mentions `console/`.
4. Nothing outside `stt/` and `translate/` knows a provider's format.
5. `room.py` and `dedupe.py` have no network or clock calls.
6. No build step and no CDN for pages. Show user text with `textContent` only.
7. Never log spoken text or names.
8. When a value marked **(M0)** is settled, update design.md in the same pull request.

## Overview

| | Milestone | Ends with |
|---|---|---|
| M0 | Prove the risky parts | Numbers, and a go or no-go for each gate |
| M1 | Core skeleton | Phones join by QR code and see each other (fake captions) |
| M2 | Microphone and recognition | Each person sees their own speech as text |
| M3 | Translation, and local recognition | Two or more languages, live, with cloud or local models |
| M4 | Several phones on one table | No double lines; language switching; host mute |
| M5 | Tunnels, recovery, agent options | Works by itself from one command |
| M6 | Console | Works without a terminal |
| M7 | Three systems, documents, acceptance | First release |

---

## M0. Prove the risky parts

A small throwaway program on a branch `spike/m0`, never merged. Only `docs/m0-results.md` goes to `main`.

**Needed from Samson:** an ElevenLabs key, a Claude API key, a domain on Cloudflare for the named-tunnel comparison (if
there is one), and at least three phones, including one iPhone and one Android phone.

| Gate | Test | Pass | If it fails |
|---|---|---|---|
| **G1 Quick Tunnel** | Three phones, one WebSocket each through a Quick Tunnel, sending 3.2 KB binary messages every 100 ms for 30 minutes, with an echo. Repeat on mobile data and, if possible, through a named tunnel. | No forced disconnects, no missing or reordered messages, 95% of echoes within 500 ms | Remove `quick` (§10) |
| **G2 Delay** | Real recognition and translation between two phones, zh-TW ↔ en and zh-TW ↔ ja, 50 sentences each | Targets in §7.6 | Find the slow step; try other commit, interval, model and effort settings; agree new targets with Samson |
| **G3 One table** | Three phones 50 cm to 1 m apart, 20 minutes, two languages, then two phones sharing one language. People take turns, then sometimes overlap. | After tuning the check offline on the recordings: at most 1 double line in 50 sentences when taking turns, and no lost sentences | Rely on mute: start muted when a language is already in use |
| **G4 Language setting** | Compare the three settings in §7.3 on faint speech in another language and on short phrases ("好", "OK", "hai") | One setting clearly better | Use the fixed language, plus loudness |
| **G5 Phones** | iPhone Safari, Android Chrome: gain control really off? Microphone list with wired, Bluetooth and USB? Switching during a session? Screen on for 30 minutes, and again after switching apps? | A table of what works on each | Write the limits into §8 and adjust the page |
| **G6 All eight languages** | 20 sentences in each language, recognized and translated to zh-TW and en; a fluent person checks where possible, otherwise recorded speech with known text | No language clearly unusable | Mark that language as "trial" or try another provider |
| **G7 Local models** | On Samson's GPU computer: Qwen3-ASR through vLLM's realtime API plus one local translation model, running together. Repeat G2, and G6 in short form, with 1, 2 and 3 open microphones. | It works from end to end, and there are numbers for delay, quality and how many microphones fit | Doesn't stop M1. Note what failed, and try another recognizer before M3's second part |

Record G3 with everyone's agreement, keep the recordings **outside the repository**, and keep only anonymous event logs
(time, level, similarity) as test data for M4.

Overlapping speech is measured and reported, but it is not a pass condition.

**Done when:** `docs/m0-results.md` has the numbers, the chosen settings and measured cost per hour, and Samson has
decided go or no-go.

## M1. Core skeleton

- Project setup: `pyproject.toml`, `uv.lock`, `CLAUDE.md`, `.env.example`, pytest, and CI on macOS, Windows and Linux.
- `config.py`: flags, environment, `.env`, features (§11). `languages.py` (§6).
- `protocol.py` and `/ws` (§9), including size limits, the `Origin` check, and ignoring unknown types.
- `room.py`: join, leave, resume, language, mute, segments with revisions.
- Join page with language choice; session page with captions, connection state and the mute button; page text in eight
  languages (have translations other than English and zh-TW checked before release).
- Host page with the QR code and list of people.
- `stt/fake.py` and `translate/fake.py`, driven by scripts, so that everything after this can be tested without keys.

**Tests:** room rules; old revisions ignored; resume keeps name, language and mute; bad tokens refused; audio dropped
while muted; `.env` ignored by git; every page text exists in every language.

**Done when:** with `--tunnel none`, two browser windows join, switch language, mute, and show scripted captions that
revise themselves.

## M2. Microphone and recognition

- Phone audio module: capture, conversion to 16 kHz, 100 ms frames, level meter, 3 s limit on unsent audio (§7.2).
- **Microphone picker** with all rules in §8.
- **Mute** for real, with the "You're muted" hint checked on the phone.
- **Screen always on**, requested again when the page returns.
- `stt/elevenlabs.py`: open, feed, partial and final results, closing on mute, reopening with buffered audio, silence
  errors, quota and key errors, `max_open_mics`.
- Traditional Chinese conversion.

**Tests:** adapter against a fake ElevenLabs server, including every error in §15; conversion samples; browser checks
with fake audio devices for switching, removing and adding a microphone, and refused permission;
the remembered microphone after a reload, with a changed device ID, when it is missing, and with storage blocked.

**Done when:** on one iPhone and one Android phone, each person reads their own speech live, changes the microphone
during a sentence without rejoining, finds the same microphone selected after a reload, and the screen stays on for
30 minutes.

## M3. Translation, and local recognition

Two pull requests: translation first, then local recognition.

**Part 1: translation**

- `translate/anthropic.py` and `translate/openai_compat.py`, both streaming, sharing one prompt.
- Scheduler (§7.5): one call per segment and language, newest text wins, final always sent, interim skipped first under
  load.
- Revised lines on the phone: first version word by word, later versions replaced when complete.
- Timestamps for each step, and `tools/latency_report.py`.

**Part 2: local recognition (§7.3)**

- `stt/vllm_realtime.py` and `stt/endpoint.py`, with separate address, key and model settings.
- A short guide for starting a tested recognizer and translation model with vLLM. Say which versions were tested; don't
  call them recommended models.

**Tests:** scheduler with a fake clock (never two calls for one segment and language; an old answer never replaces a
newer one; final always arrives); the prompt with instructions hidden in speech; provider errors; no Simplified Chinese
in any output. For part 2: the adapter against a fake vLLM server; sentence ends on recorded silence, short pauses and
very long speech; a provider without language detection or timestamps.

**Done when:** three phones in Chinese, Japanese and English hold a conversation within the targets with
ElevenLabs and Claude, and the same conversation works with both models local (delay measured and written down; no
target yet).

## M4. Several phones on one table

- `dedupe.py` (§7.4) with the M0 values, tested by replaying M0's event logs.
- `segment_replaced` and `segment_retracted`, changing the line in place.
- "Language already in use", "Heard English, but you chose Chinese" and "Too many microphones" messages.
- Switching language during a session (§6).
- Host: mute one, mute all.

**Tests:** replayed logs against expected lines; same language with small text differences (會/回); two people saying
different things at once are both kept; a late duplicate; clocks that differ between phones; switching language in the
middle of a sentence loses nothing.

**Done when:** gate G3 passes with the real product, including two phones with the same language.

## M5. Tunnels, recovery, agent options

- `tunnel.py`: named and, if G1 passed, quick; the three-part address test before showing a QR code.
- Recovery: phone reconnect, recognition reconnect, tunnel restart, changed address.
- Saving text (`--feature transcript=on`), off by default, with the notice on phones.
- `status.py`, features, `--agent-mode`, `--list-features`, `--check`, exit codes, `docs/for-ai-agents.md`.
- Clean shutdown on all systems, leaving no cloudflared process behind.

**Tests:** nothing is written by default, and the notice appears when saving is on; fake cloudflared for each failure; kill cloudflared during a session; `for-ai-agents.md` matches the code; a
scan showing that no key appears in logs, status lines or pages.

**Done when:** a one-hour session survives a phone losing its network, a phone switching apps, and cloudflared being
killed (named tunnel: phones return by themselves).

## M6. Console

- A separate project in `console/` as in §14, macOS and Windows.
- Settings, keys, **Test** buttons, Start, progress, Open host page, Stop, cloudflared download.
- Start files for both systems. On Windows, force UTF-8 (`PYTHONUTF8=1`).

**Tests:** Console against a fake Core that prints JSON lines; keys never returned by its API; Stop during startup; a
second Console start; Core's tests still pass after deleting `console/`.

**Done when:** someone who doesn't use a terminal goes from the zip to a running session on a Mac and on Windows, using
only the guide.

## M7. Three systems, documents, acceptance

- User guide in English and Traditional Chinese: quick start, named tunnel, where to put the phones, **when to mute**,
  earphone microphones, privacy, costs.
- README, changelog, release steps.

**Acceptance for the first release:**

| # | Check | Covers |
|---|---|---|
| A1 | Three people with three languages talk for 30 minutes at one table; each reads the others in their own language | R1, R14 |
| A2 | Two of four people share a language; no repeated lines with one of them muted, and at most 1 in 50 with both on | R1, R12 |
| A3 | Each of the eight languages is used once as source and once as target | R15 |
| A4 | The same session with ElevenLabs and Claude, with both models local, and with one of each | R3 |
| A5 | Join by QR code in under 30 s on an iPhone and an Android phone, without help | R9 |
| A6 | Switch language during the session; the next sentence follows it | R10 |
| A7 | Screens stay on for 60 minutes untouched | R11 |
| A8 | Change between the built-in and an earphone microphone during the session; reload, and the choice is still there; with a named tunnel, also in the next session | R13 |
| A9 | Core on macOS, Windows and Linux; Console on macOS and Windows | R6, R7 |
| A10 | Named tunnel for 60 minutes; Quick Tunnel too, if kept | R5 |
| A11 | A script starts Core with `--agent-mode`, turns features off, reads `READY_JSON` and stops it | R8 |
| A12 | No key in the repository history, logs, pages or status lines | R4 |

## Main risks

| Risk | Where it is settled |
|---|---|
| Quick Tunnel can't carry constant audio | G1, before anything is built |
| Double or lost lines on one table | G3, then M4 |
| Phones ignore the gain-control setting, so loudness can't be compared | G5; then rely on text similarity and mute |
| Delay feels too long for conversation | G2, with Samson judging by using it |
| The plan's limit on simultaneous streams | `max_open_mics`, mute, or a bigger plan |
| Weak quality in some language | G6 |
| Local models are too slow or weak together on one GPU | G7; the cloud setup doesn't depend on it |
