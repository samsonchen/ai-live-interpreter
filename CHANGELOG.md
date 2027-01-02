# Changelog

What changed for people who run AI Live Interpreter. Newest first. `tools/release.py` writes each version's section from the
commits since the last release. [The console](console/CHANGELOG.md) has its own.

## Unreleased

## 1.0.0 — 2027-01-02

### New

- People join from their phone's browser by scanning a QR code. They enter a name, choose a language, and can talk or mute at any time.
- Speech is recognized by ElevenLabs and translated by Claude, live and in both directions. Captions revise themselves, and Chinese is always shown in Traditional characters.
- The session looks like a conversation. Your sentences are on the right, and others' translated sentences are on the left. A sentence in another language that belongs to nobody appears in the middle, with the original and its translation.
- Several phones can hear the same conversation. The program uses the sentence's language and which phone is closest to work out who spoke, so sentences are not shown twice.
- Phones on the same network can read and speak. The program makes its own HTTPS certificate, and browsers warn about it once.
- Phones can also join from anywhere through a temporary public address from Cloudflare, or through your own fixed address with `--cloudflare-tunnel-config`.
- You can run speech recognition and translation on your own servers with `--stt local` and `--translator local`. You can set a key for each server.
- A console for macOS and Windows lets you change settings, enter keys, and start and stop the program on a page, without a terminal. It opens in your computer's language and comes as a Mac app or a Windows zip.
- Other programs can start, test, and stop the interpreter using status lines with fixed codes, `--check`, and `--stop-when-stdin-closes`.
- A website offers a quick start in English and Traditional Chinese.

<details>
<summary>All commits (59)</summary>

- Initial commit (45dacc0)
- Add the first-version design, decisions and implementation plan (f60fa5b)
- Cover local speech recognition, Core-only saving, and the answered questions (23f49b0)
- Rule out direct audio-to-translation (9168388)
- Add CLAUDE.md with the project rules, adapted from simple-ars (9bdca63)
- Summarize changelogs with claude -p, and let builder sessions push to main (9d80045)
- Choose the cheapest cloud speech recognition, and add a guide for running Qwen3-ASR locally (b5b51bc)
- Start with ElevenLabs and Qwen3-ASR, and measure both before choosing (6a6a8c0)
- Record the first speech recognition measurements, and correct the Qwen3-ASR guide after testing it (be14d15)
- Record the first speech-to-translation measurements, in the cloud and on one DGX Spark (723bc39)
- Record that local Qwen3-ASR with Claude meets every delay target (aac7dac)
- Always let people set a key for local speech and translation servers, even when the server needs none (36e957f)
- Update the DGX Spark results with times that include the wait for silence (ad321dd)
- People can join from a browser, choose a language, mute, and read captions that revise themselves (scripted speech for now) (18c3cb2)
- Speech is recognized by ElevenLabs and translated by Claude, live and in both directions (e718671)
- Record the faster local translation models (666ad86)
- Stopping while somebody is speaking no longer causes an error when times are being recorded (f48da8d)
- Record the faster local translation in containers (cced31a)
- The log no longer has a line for every translation request; record the first real run (e4e445d)
- Document what an hour of speech costs, from the first real charges (79f9ffe)
- Correct the cost calculation with the exact charges (91b1e54)
- The QR code works for devices on the same network; they can read, and the page says why they can't speak (e89daa9)
- The ElevenLabs key is now called AI_INTERPRETER_ELEVENLABS_STT_API_KEY (891432b)
- Phones on the same network can speak: the program makes its own HTTPS certificate, and browsers warn about it once (2492fff)
- Phones can join from anywhere through a temporary public address from Cloudflare (c9471c5)
- Chinese is always shown in Traditional characters, also on phones set to another language (80b03a7)
- Phones show only what others say, in your own language; your own words appear briefly in one small line (5e87bb9)
- When several phones hear the same person, only the closest one counts (4eb8329)
- Plan: the temporary public address carried 30 minutes of sound from three simulated phones without a fault (8a3cfc5)
- A louder device set to another language no longer takes over what you say (1a4f5df)
- The session looks like a conversation: your sentences on the right, the others' translated ones on the left (41c893e)
- Short sentences heard by two phones appear only once, and text already in the reader's language is not translated (f5ff552)
- Everybody enters a name before joining (ec3f531)
- A sentence in another language belongs to nobody: it appears in the middle, with the original and its translation (4828d0c)
- With background noise, a sentence no longer appears twice; short Chinese sentences are recognized as Chinese on a Japanese phone (8a36deb)
- The cost estimate uses the charges of the first real sessions, and says that noise and overheard speech cost extra (04a44b4)
- A Chinese sentence with a long English name in it is no longer taken for the English device's own (ba5238e)
- Scripted speech stops at once when the microphone is muted or the language changes (58158eb)
- English, Spanish, German, Vietnamese and Indonesian are told apart by their words, so a sentence stays with the person who said it (7b557ae)
- Phones can join through your own fixed address, with a Cloudflare named tunnel (--cloudflare-tunnel-config) (adace40)
- Speech recognition and translation can each run on your own server (--stt local, --translator local) (ffb90cd)
- With local speech recognition, noise no longer brings up invented words, and it writes what was really said (bf4c6da)
- With local speech recognition, noise no longer appears as 嗯 or "Um" (8e0c02d)
- The language of a sentence decides who said it, whichever phone heard it (e67e13f)
- Update the status in CLAUDE.md (9185a9a)
- Other programs can start, test and stop the interpreter: status lines with fixed codes, --check, and --stop-when-stdin-closes (8a4e694)
- The browser and tunnel checks also work on Windows, and leave nothing running when they fail (34364fa)
- On Windows, phones get the goodbye when the program's window is closed (040d5a5)
- The console: settings, keys, start and stop on a page, without a terminal, for macOS and Windows (d13a160)
- Say how far the console is in the project notes (e99b299)
- Say so when Cloudflare refuses a temporary address because of too many requests (edf0b23)
- On Windows, starting the console a second time opens the one that is running, also from another folder (1575ecf)
- The console opens in the computer's language instead of asking first (c13a795)
- The phone and host pages say which program this is, with a link to its website (76eb805)
- Release scripts for the program and the console, with a Mac app and a Windows zip (450a0d4)
- A website with a quick start, in English and Traditional Chinese (dc4b3be)
- The changelog of the first release says what the program can do (503ff27)
- Old messages no longer stay beside new ones in the console, and its Windows file dialog closes with it (feecd69)
- The program's name and website are also on the phone during a session (0302733)

</details>

