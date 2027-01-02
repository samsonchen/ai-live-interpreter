# Open work

## To try on real phones (Samson)

Start with `--tunnel quick`, or without it on the same network.

- [x] iPhone: join on the same network and read a translation (2027-01-02, e89daa9).
- [x] iPhone, Chrome, same network with our own certificate: the microphone works after accepting the warning (2027-01-02).
- [ ] The same in Safari, which may refuse the WebSocket, and on Android.
- [ ] A speakerphone set to English next to a person who speaks Chinese to their phone: the words must stay with that person.

- [ ] iPhone Safari and Android Chrome: join, read your own speech live, change the microphone during a sentence, reload
  and find the same microphone, screen on for 30 minutes (M2).
- [ ] Is automatic gain really off? The program writes the setting that each phone reports to its log (G5).
- [ ] Lock the phone, or switch apps, and come back: does the microphone start again?
- [ ] Three phones with three languages (M3).
- [ ] A Japanese and a Chinese phone both hear an English sentence: it must appear once on each, in the middle, without a name.
- [ ] The same two phones, short Chinese such as 看起來不錯, with some background noise: it stays with the Chinese phone.
- [ ] Quick Tunnel on mobile data for 30 minutes (G1).
- [ ] Named tunnel with phones, also on mobile data, for an hour. Kill `cloudflared` once: the phones must come back (M5).
- [ ] One table (G3): phones 50 cm to 1 m apart, microphones on. Take turns, then talk at the same time; then two phones
  with the same language. Does anything appear twice, and is anything lost?

## Local models

- [x] Try `--stt local` and `--translator local` on a real server with simulated phones (2027-01-02).
- [ ] The same with real phones, voices and room noise. Does noise still bring up words? Is a quiet or whispering voice lost?
- [ ] Use the check for a voice before ElevenLabs, too: it would save the cost of noise.
- [ ] Ollama for translation.
- [ ] A setup guide for local translation, and a tested value of `max_open_mics` for local recognition.

## To settle by measuring

- [ ] Sentence ends: 0.6 s of quiet and 8 dB over the noise, with real phones, distances and background noise. On the 150
  recordings of M0 no sentence was missed; 32 were divided at a pause.
- [ ] Speech that is quieter than the background noise is not noticed, and the phone doesn't say so. Does that happen on real
  phones, with automatic gain off?
- [ ] Noise suppression in the browser is on. Is off better?
- [ ] Cost of a session of 30 minutes or more: read both accounts before and after, and compare with the
  [estimate](design.md#76-time-and-cost).
- [ ] Send less noise to recognition: in the first real tests, 44% of the sound sent had no words
  ([numbers](m0-results.md#what-the-tests-cost)). Find a way that doesn't lose quiet speech.
- [ ] Language detection (G4).
- [ ] Two languages in Latin letters in one room, such as English and Spanish: does ElevenLabs write what was really said, or force
  it into the language of the phone? The check for the wrong language ([design](design.md#74-crosstalk-and-duplicates)) needs the first.

- [ ] The values of the check for overheard speech ([design](design.md#74-crosstalk-and-duplicates)), on real phones.

## Next (M4)

- [ ] Say "Someone here already uses Chinese" when a second person chooses a language that is in use.

## Other systems

- [x] Windows: unit tests, start, every way of stopping leaves nothing behind (2027-01-02, 8a4e694).
- [ ] Linux: the same.
- [ ] Windows: a second device on the same network, Windows Terminal, a system whose ANSI code page is 950, a named tunnel.

## Agent options (rest of M5)

- [ ] `--feature`, `--list-features` and `--agent-mode` ([design](design.md#options-for-third-party-agents-r8)).
- [ ] Saving the text of a session (`--feature transcript=on`), with the notice on phones.

## Console (M6)

- [x] Windows: zip, start file, sessions, file dialog, cloudflared download, every way of ending (2027-01-02, 64b11b8).
- [ ] Windows: in Chinese, without uv, as a user without administrator rights, with the "Windows protected your PC" warning, and the
      text for too many temporary addresses.
- [ ] Somebody who uses no terminal goes from the zip to a running session, with only the guide: on a Mac and on Windows.
- [x] Windows: the zip of the first release, the import of a tunnel, About (2027-01-02, 503ff27).
- [x] The release scripts and changelogs, a signed Mac app, the import of a tunnel's zip (2027-01-02).
- [ ] The first signed Mac app: opened by double-click from a downloaded zip, on a Mac that has never run it.

## First release

- [ ] Samson: repository **Settings > Pages > Source: GitHub Actions**, once. Without it the website is not published.
- [ ] Samson: `uv run python tools/release.py major`, then `uv run --directory console python tools/release.py major`
  ([guide](releasing.md)).
- [ ] Open the links to the website from a phone, from About, and from the README.
- [ ] The acceptance list in [plan.md](plan.md#m7-three-systems-documents-acceptance): what is not done before the first release.

## Later

- [ ] Have a fluent person check the page text in Japanese, Korean, Indonesian, Vietnamese, Spanish and German.
- [ ] Fully local is too slow: about 3 s to the final translation at best, against 2 s. Recognition is the next part to speed
  up ([results](m0-results.md)).

## Spoken translation (experiment, branch `try/spoken-translation`)

- [ ] Try it in a longer conversation, with three or more real phones, and on Android.
- [ ] Try VoxCPM2 for all eight languages: then one voice model and one setting are enough.
- [ ] Proper labels for the voice button in all eight languages; remove the test page `static/join/soundtest.*` and the `voice_info` report.
- [ ] Tests for `echo.py`, `faster.py` and `speak.py`; the design, and the decision "text only for now".
