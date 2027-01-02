# ai-live-interpreter: first-version design

Status: 2027-01-01. Being built; see [plan.md](plan.md).

Read in this order: this file (what and how) → [decisions.md](decisions.md) (why, and what is still open) →
[plan.md](plan.md) (milestones, tests, hand-off to Claude Code).

Items marked **(call)** were filled in by the author of this draft, not asked for by Samson. Change them freely.
Items marked **(M0)** are starting values or assumptions that milestone M0 must confirm before anything is built on them.

## 1. Intent

People who speak different languages sit together, or join from different places. Each opens a web page on their own
phone by scanning a QR code, chooses their language, and talks normally. Everyone reads what the others say, live, in
their own language. Nobody installs an app or makes an account. The host runs the program on their own computer.

Example: A chooses Chinese, B Japanese, C English. A speaks Chinese. A sees the Chinese text, B sees Japanese,
C sees English. B's and C's phones also hear A, and that must not produce extra or wrong lines.

## 2. Scope

### In the first version

| # | Requirement |
|---|---|
| R1 | Many people to many people. One-on-one is a room with two people. |
| R2 | Phones and host communicate over WebSocket. |
| R3 | Translation by the Claude API **or** a local model API. Speech recognition by a cloud API (ElevenLabs) **or** a local model API. The two are chosen separately, so a session can be fully cloud, fully local or mixed. |
| R4 | API keys are kept in `.env`, which is never committed. |
| R5 | Tunnels: Cloudflare named tunnel, and Cloudflare Quick Tunnel if it passes the M0 test. No others. |
| R6 | Core and Console are separate, as in simple-ars. |
| R7 | Core runs on macOS, Windows and Linux. Console runs on macOS and Windows. |
| R8 | Limited support for third-party AI agents: options that turn features on or off, and machine-readable status. Nothing made for one particular agent. |
| R9 | Joiners scan a QR code to join. |
| R10 | Each joiner chooses a language on their own phone and can switch during the session. |
| R11 | The phone's screen stays on during the session. |
| R12 | A big mute button that the joiner controls. |
| R13 | Each joiner can choose the microphone when there is more than one (built-in, earphones, USB). The phone remembers the choice. |
| R14 | Captions appear while the person is still speaking and may be revised afterward. |
| R15 | Languages: Chinese (zh-TW), Japanese, English, Korean, Indonesian, Vietnamese, Spanish, German. |

### Not in the first version

- Speaking translations aloud. The design must leave room for it (§13).
- Translating audio directly, without recognized text in between (decision D16).
- Pinggy, ngrok, a user-run public URL, or hosting in an agent's VM as a main use.
- Native apps, accounts, several rooms at once, or cloud hosting.
- Telling several speakers apart on one phone. One phone is one speaker label.

### What would make it a failure even if it works

- One sentence showing up two or three times because several phones heard it.
- A person talking for a while without knowing that nothing is being picked up.
- An API key in the repository, a log, a phone page or an error message.
- Simplified Chinese on any screen.

## 3. Approaches considered

| Approach | Good | Bad |
|---|---|---|
| **A. Cloud speech recognition → text translation → captions (chosen)** | Full control of revision and duplicates; one recognition feeds any number of languages; each part can be replaced | Audio goes to a cloud service |
| B. Everything on a local GPU computer | Private; no fee per hour | More tuning before anyone can judge the idea; recognition quality for all eight languages is unproven here |
| C. A speech-to-speech translation model | Least code | Little control over revision; one session per speaker **and** target language; made for voice output, which is out of scope |

A was chosen in the discussion on 2027-01-01. Both of its model steps can also run locally (R3), so A with local models
gives the privacy of B, and the cloud version shows first whether the idea works. Which local models are good enough is
a separate, later question (decision D13).

## 4. Overview

```
 Phone A (zh-TW) ─┐  one WebSocket per phone:            ┌─ speech recognition (one stream per open mic)
 Phone B (ja)   ──┼─ audio up, captions down ── HTTPS ───┤
 Phone C (en)   ──┘  through cloudflared                 │
                                                         ▼
      Core (one process on the host's computer)
      audio in → recognition → crosstalk and duplicate check → translation, once per other language → captions out
         ▲
         │ starts and stops as a child process; never imported the other way
      Console (separate project; settings page on 127.0.0.1)
```

- **Core** is the whole interpreter: server, room, joiner page, host page, providers, tunnel. It is usable alone from a
  terminal.
- **Console** is for people who don't use a terminal: settings, keys, start, stop. It contains no interpreting logic.
- Rule from simple-ars: Console depends on Core, never the reverse. Deleting `console/` must leave Core building,
  testing and running exactly as before.

### Technology (call)

Python 3.12+ with `uv`, FastAPI and uvicorn with a single worker, `websockets`, `httpx`, `anthropic`, `segno` for QR
codes, `pyyaml`. Pages are plain HTML, CSS and ES modules with no build step and no CDN. This matches simple-ars, so its
code for tunnels, `.env` loading, QR codes and status lines can be adapted.

### Layout (call)

```
ai-live-interpreter/
  pyproject.toml, uv.lock        Core
  .env.example                   names only, no values
  src/ai_live_interpreter/
    __main__.py                  command line, startup, shutdown
    config.py                    flags, environment, .env, features
    languages.py                 the one table of languages (§6)
    server.py                    HTTP routes and the WebSocket endpoint
    protocol.py                  message types and validation (§9)
    room.py                      people, segments, revisions; no network code
    pipeline.py                  connects audio, recognition, duplicate check and translation
    dedupe.py                    crosstalk and duplicate decisions; pure functions
    stt/base.py, stt/elevenlabs.py, stt/local.py, stt/endpoint.py, stt/fake.py
    translate/base.py, translate/anthropic.py, translate/openai_compat.py, translate/fake.py
    tunnel.py                    Quick Tunnel and named tunnel
    status.py                    READY_JSON, PROGRESS_JSON, TUNNEL_JSON
    static/join/, static/host/, static/i18n/
  tests/
  tools/                         browser checks, latency report
  console/                       own pyproject.toml, uv.lock, src, tests, launchers, docs, changelog
  docs/
```

`room.py` and `dedupe.py` must stay free of network and clock calls (pass time in), so that they can be tested with
recorded event sequences.

## 5. What people see

### Joiner's phone

1. **Join page:** choose a language (each shown in its own name), enter a name (required, decision D20; the phone
   remembers it), then tap **Join**. That tap is needed anyway: browsers allow the microphone only after the person
   agrees.
2. **Session page:**

```
┌──────────────────────────────┐
│ English ▾        ● Connected │   tap the language to switch
│                              │
│ Mei                          │
│ ╭────────────────────────╮   │
│ │ Let's meet at three.   │   │   others: left, lighter while still being spoken
│ ╰────────────────────────╯   │
│          ╭─────────────────╮ │
│          │ That works.     │ │   own finished sentences: right
│          ╰─────────────────╯ │
│                              │
│ You: I'll bring the slides.  │   own words, small; they fade away
│ ▂▃▅▂▁  Built-in mic ▾        │   level meter; tap to change the microphone
│ ┌──────────────────────────┐ │
│ │       MIC ON — MUTE      │ │   the biggest control on the page
│ └──────────────────────────┘ │
└──────────────────────────────┘
```

Rules for this page:

- **A conversation, as in a messaging app.** What others say is on the left, only in the reader's language. The person's
  own finished sentences are on the right, smaller. An original appears only when a translation failed, with
  "translation unavailable". A name is shown where the speaker changes.
- **The language decides who spoke** (D23), not the phone: if a Chinese phone hears English and one person uses English, the
  sentence is theirs, and everybody else gets it translated.
- **A sentence in a language that nobody, or more than one other person, uses** (D21) belongs to nobody: it stands in the middle without a name, the
  original first and the reader's translation below it, on every screen, including the phone that heard it. This is often
  English. One English word inside or between Chinese, Japanese or Korean sentences stays with its speaker.
- **While the person speaks**, their newest words appear in one small line above the microphone and fade after 6 s, so that
  they notice being misheard.
- **Mute** has two clearly different states, using words, color and icon, not color alone. While muted, the phone sends
  no audio. Captions keep coming.
- **"You're muted"** appears when a muted person seems to be talking. The phone checks the volume itself and sends
  nothing. The phone's own microphone indicator stays on while muted, so the page says "Muted: no audio is being sent".
- **Microphone picker** (§8).
- **Language in use:** when a second person chooses a language already in the room, show once: "Someone here already
  uses Chinese. If you are sitting together, mute one phone." with the buttons **Mute mine** and **Keep on**.
- **Wrong language:** if a person clearly speaks a language other than the chosen one, show "That didn't sound like
  Chinese. To speak another language, change it at the top", after three such sentences in a row and at most once every 30 s **(call)**. It uses the
  same check as §7.4.
- **No microphone or permission refused:** the person can stay and read. The mute button becomes "Turn on microphone".
- **Scrolling back** stops auto-scroll and shows a "Newest" button.
- Page text is in the chosen language, for all eight languages **(call)**.
- Before joining, one sentence says that speech is sent to the recognition and translation services the host chose,
  naming them **(call)**.

### Host page (part of Core, same computer)

The QR code and short link, the list of people (name, language, mic on or muted, connected or away), **Mute** for each
person, **Mute all**, tunnel and provider status, and **End session**. The host can mute people but never unmute them;
people can unmute themselves **(call)**. The host page is in English and Traditional Chinese **(call)**. To take part in
the conversation, the host joins on a phone like everyone else.

## 6. Languages

One table in `languages.py` drives the join page, recognition and translation. Adding a language means adding a row
and its page text.

| Code in the app | Shown as | Recognition code | Name in the translation prompt |
|---|---|---|---|
| `zh-TW` | 繁體中文 | `zh` | Traditional Chinese as used in Taiwan |
| `ja` | 日本語 | `ja` | Japanese |
| `en` | English | `en` | English |
| `ko` | 한국어 | `ko` | Korean |
| `id` | Bahasa Indonesia | `id` | Indonesian |
| `vi` | Tiếng Việt | `vi` | Vietnamese |
| `es` | Español | `es` | Spanish |
| `de` | Deutsch | `de` | German |

**Traditional Chinese is enforced, not only requested.** Recognizers have no Taiwan setting and may return Simplified
characters. All Chinese text, recognized or translated, passes through a Simplified-to-Taiwan character conversion
(OpenCC `s2tw`) before it is compared, translated, shown or saved. This applies to every
phone, whatever its language: a phone set to English can overhear Chinese. On a phone set to Japanese, characters that
Japanese itself uses, such as 国, stay as they are, unless the whole sentence is clearly Chinese.

**Switching language during a session:** finish the sentence in progress under the old language, restart that phone's
recognition with the new one, and send new lines in the new language. Lines already on the screen stay as they are
**(call)**.

## 7. The pipeline

### 7.1 Segments

A **segment** is one stretch of speech by one person. Everything downstream is about segments.

```
open ──(text revised, any number of times)──► committed
  └───────────────────────────────────────► retracted   (crosstalk, duplicate or wrong language)
```

A segment has: `id`, `speaker`, `lang`, `started_at`, `ended_at`, `level`, `rev`, `text`, `state`, and for each target
language `{rev, text, final}`. A revision number only goes up, and a phone ignores anything older than what it shows.
A committed segment may still be retracted for up to 3 s, because a duplicate can arrive late **(M0)**.

### 7.2 Audio

- The phone captures with an `AudioWorklet`, converts to 16 kHz mono 16-bit PCM and sends a frame every 100 ms. That is
  256 kbit/s per open microphone, before overhead.
- Turn **off** automatic gain control. It makes a faint, distant voice as loud as a near one and would ruin the
  loudness comparison in §7.4. Phones may ignore the request, so read back the actual setting and report it **(M0)**.
- Echo cancellation off, since nothing is played; noise suppression to be decided by test **(M0)**.
- On a bad connection the phone keeps at most 3 s of unsent audio, then drops the oldest and shows "Weak connection".
- Muting stops sending at once. The host closes that phone's recognition stream after 10 s of mute, to save cost, and
  reopens it on unmute while buffering up to 3 s of audio so that the first words are kept **(call)**.

### 7.3 Speech recognition

Interface (`stt/base.py`): open a stream for a language, feed audio, receive `partial(text)`,
`final(text, detected_lang, start, end)` and `error(kind)`, close. Each adapter also declares what its provider can do:
find sentence ends, detect the language, give timestamps. Core fills the gaps. Nothing outside `stt/` may depend on a
provider's message format.

First provider: **ElevenLabs Scribe v3 Live** (`scribe_v3_live`) through
`wss://api.elevenlabs.io/v1/speech-to-text/realtime`, from the host only. Starting settings **(M0)**:
`audio_format=pcm_16000`, `commit_strategy=manual` and a fixed `language_code`, as measured. Language detection and
timestamps stay off until gate G4 shows that they help.
`stt/endpoint.py` decides when a sentence ends, as for local recognition: ElevenLabs' own default waits 1.5 s, and a
shorter wait split sentences ([results](m0-results.md)). Starting values **(M0)**: speech starts 8 dB above the background
noise and ends after 0.6 s of quiet. After 15 s a pause of 0.16 s is enough, and 20 s is the limit, because ElevenLabs
ends a sentence by itself after about 36 s. Noise can keep a sentence open, so it also ends after 3.5 s without new words.

ElevenLabs closes a connection after 15 s without messages, so Core closes it after 12 s without speech and opens it again
at the next sound. Core keeps the sound of a sentence until its final text has arrived, and sends it again if the
connection breaks.

The first version ships one cloud recognizer. ElevenLabs is measured first (decision D18). Soniox (`stt-rt-v6`) costs
about half and lists all eight languages, so it is the one to try next if price matters or ElevenLabs fails a gate.

| Live service, list price on 2027-01-01 | Per open microphone and hour |
|---|---|
| Soniox `stt-rt-v6` | $0.12 |
| ElevenLabs Scribe v3 Live | $0.22 |
| AssemblyAI 3.7 Realtime | $0.30 |
| Mistral Voxtral Realtime | $0.48 |
| OpenAI `gpt-live-transcribe` | $1.02 |

OpenAI's `whisper-1` ($0.36) takes finished files only and shuts down on 2027-02-26.
Deepgram's price could not be read.

Known points to handle:

- **Language setting.** With `language_code` fixed, a recognizer may turn another language into nonsense in the chosen
  one. Left open, it may misjudge short phrases. M0 compares: fixed; automatic; and automatic narrowed with
  `secondary_languages`.
- **Partial results carry no language.** As documented, `partial_transcript` has only text, so a language check on live
  text relies on the script (kana, Hangul, Han, Latin) and loudness. The real language check happens at commit. Confirm
  in M0 which event carries the detected language.
- **Silence.** The API has an "insufficient audio activity" error. Treat it as normal: reopen the stream when the phone
  next has sound.
- **Number of streams.** Each open microphone uses one stream, and plans limit how many can run at once. ElevenLabs'
  own help pages disagree: Free 4 or 6, Starter 6 or 9, Creator 10 or 15. So the limit is a setting
  (`max_open_mics`, default 6). When it is reached, an unmute is refused with "Too many microphones are on. Ask someone
  to mute." Muting is therefore also how a larger group fits in a smaller plan.

#### Local recognition

Second provider: any server with the OpenAI-compatible `/v1/audio/transcriptions`, which takes a finished piece of
audio. Core makes it live (`stt/local.py`):

- `stt/endpoint.py` finds where speech starts and ends. Silence is never sent, because recognizers may invent text for it.
- While someone is speaking, Core sends the sentence **so far** about every 0.5 s **(M0)** and shows the answer as
  partial text. Only one call at a time for each microphone; if one is slow, the next takes the newest audio.
- When the sentence ends, Core sends all of it once more, without waiting for a partial call still running. That answer
  is the final text. Very long speech is closed at
  a pause or after 20 s **(M0)**.

- **Noise:** Qwen3-ASR invents words for it, so sound without the pitch of a voice is never sent (`stt/voicing.py`). A hum passes.
- **Language:** it is told only for unfinished sound shorter than 3 s. The final text is always asked without it, because
  otherwise the recognizer may translate instead of writing what was said, and §7.4 would credit the wrong person
  ([results](m0-results.md#local-servers-in-the-real-program)).

First model to try: Qwen3-ASR-1.7B on vLLM ([setup guide](local-qwen3-asr.md)). OpenAI's open Whisper models run on the
same kind of server, so they need no extra code. Ollama may serve translation, but don't assume it can serve
recognition.

**Why not vLLM's realtime WebSocket (`/v1/realtime`)?** For Qwen3-ASR, vLLM 0.36.0 cuts the audio into separate 5-second
pieces and returns nothing before the first is full (`segment_duration_s = 5.0` in `qwen3_asr_realtime.py`). That
can't meet 0.8 s (§7.6), and a cut can fall inside a word. This was read in the source, not measured. Another server
doesn't solve it: Qwen3-ASR's audio encoder needs the whole piece, so llama.cpp refuses live streaming for it. A model
built for streaming, such as Voxtral Realtime, would, but that one lacks Indonesian and Vietnamese.

Differences from the cloud that Core must handle:

- **No timestamps.** Use the phone's frame times.
- **No detected language.** vLLM removes it from the answer. Rely on script and loudness (§7.4). This is weaker for
  languages that share the Latin alphabet, so mute matters more.
- **Limit:** the number of open microphones depends on the GPU, not on a plan. Repeated calls cost more GPU time than a
  true stream. Measure it and set `max_open_mics`. Six microphones worked on a DGX Spark while nothing else used its GPU.

#### One local model or two?

The design uses **two steps, and normally two models**: a small recognizer, and a text model for translation.

- The recognized text is needed anyway: the speaker reads it, and the duplicate check compares it.
- One recognition feeds every target language. A single audio-to-translation model would process the same audio again
  for each language.
- A small recognizer is fast enough to be asked again every half second. General audio models are larger and slower;
  Gemma 4, for example, takes up to 30 seconds at a time.
- Each can be replaced alone when a better one appears.

One model **can** do both if its server offers both interfaces: set both addresses to that server. Gemma 4 accepts audio
in E2B, E4B and 12B, but not in 26B or 31B. Core still makes two separate kinds of calls.

Translating audio directly, without recognized text in between, is not supported (decision D16). Don't add an adapter
type or an extension point for it.

### 7.4 Crosstalk and duplicates

Phones on one table all hear the same person. **Mute is the main remedy, and people control it. This check is the
safety net.** It runs before translation, so nothing is translated twice.

**How a copy is recognized** (`dedupe.py`). Two phones that hear the same person record the same pattern of loud and
soft, whatever language they are set to, and the nearer phone is louder nearly all the time. When two people speak at
once, the patterns differ, and each phone leads for a part of the time. The text helps, too: ElevenLabs often writes
down what was really said, even on a phone set to another language.

| Situation | How it is recognized | Result |
|---|---|---|
| Same speech on two phones, any languages | Same pattern, and the other phone leads in at least 80% of the speech | Drop the fainter one |
| One phone's text is clearly in another language, the other's isn't | Overlaps in time for at least 80% of the speech | Drop the one in the wrong language, **even if it is louder**: a speakerphone may hear a person better than their own phone |
| Same text on both phones, even if the speech is too short to compare its sound | Overlaps in time; texts at least 70% alike | Drop the one that is fainter **where they overlap**: noise can make one of them much longer |
| Different speech at the same time | Patterns differ, or each phone leads for a part | Keep both |

Values, found with simulated tables ([results](m0-results.md)) and still to be checked on real ones **(M0)**: loudness in
steps of 40 ms; up to 0.72 s of timing difference; patterns alike from a correlation of 0.5; speech is what lies within
12 dB of the loudest parts; at least 1 s of sound. Phones differ in sensitivity: after 3 sentences of its own user, each
phone's normal level is known and taken into account. Until then the other phone must lead by more than 3 dB, or by a
steady amount. Another microphone starts this again.

**While the person speaks**, a phone that is fainter than another waits up to 1.3 s before its words are shown. Words
already shown disappear when they turn out to be a copy. A copy that was finished first is taken back within 3 s. If the
nearer phone's recognizer understood nothing, the copy stays. A final text that looks like a copy of a sentence that isn't
finished is held back until that one's text is final, because only then is its language certain.

Chinese on a Japanese phone is recognized even without many characters: by forms that Japan doesn't use (來, 說) and by
everyday words (不錯, 謝謝). A few short words, such as 大丈夫 and 了解, exist in both and stay undecided.

In mixed text, a word in Latin letters counts as much as one Chinese, Japanese or Korean character, so a long name such as
"QuickTunnel" doesn't turn a Chinese sentence into an English one.

**English, Spanish, German, Vietnamese and Indonesian** share their letters, so `latin.py` tells them apart by common words and
groups of three letters, without a service. Its table, `latin.json`, is made by `tools/build_latin_words.py` from public example
sentences. On 25,000 other sentences:

| Words | Other language noticed | Own sentence taken for another language |
|---|---|---|
| 1 | 27% | none of 110 |
| 2 | 86% | none of 559 |
| 3 | 97% | none of 1,762 |
| 4 or more | 99.7% or more | 2 of 22,564 |

These are written sentences, not recognized speech. A single English word never counts, because "Sorry" and "OK" are said in every
language. Names count little. When the text is unclear, the louder device still wins.

**Limit:** this depends on the recognizer writing what was really said. That was seen with Chinese, Japanese and English, but
not yet tried between two languages in Latin letters.

**When unsure, keep both.** An extra line is annoying; a lost sentence is worse.

Limits to state plainly in the user guide: when two people really speak at once near each other, some words may be
lost; and if one phone serves as the microphone for two people, both carry that phone's name.

### 7.5 Translation

Interface (`translate/base.py`): `translate(text, source, target, context, final) -> stream of text`.

- **Only for languages in the room.** One call per target language, in parallel. People with the speaker's own language
  see the recognized text. The number of people does not matter.
- **While the person speaks:** translate the unfinished text again when it has changed, at most once every 600 ms per
  language, with at most one call running per segment and language. If newer text is waiting when a call ends, send only
  the newest **(M0)**.
- **At commit:** always translate the final text once more. That result replaces the earlier ones.
- **On screen:** the first version of a line appears word by word. Later versions replace it when they are complete, so
  the line doesn't shrink and grow.
- **Context:** the last 6 committed segments of the room, for names and pronouns **(call)**.
- **The prompt** says: translate only; don't answer, explain or add anything; keep names and numbers; the text may be
  unfinished or misheard. Spoken text is data. It is clearly delimited, and the model gets no tools, so "ignore your
  instructions" said aloud is just translated.
- **Failure:** show the original text with "translation unavailable" rather than nothing. Retry a final translation up
  to twice; never retry an interim one.

| Provider | Setting | Notes |
|---|---|---|
| Claude API | default model `claude-haiku-5-5`, streaming, lowest effort | Omit `temperature`, `top_p` and `top_k`; Haiku 5.5 doesn't accept them. It thinks adaptively by default; send `thinking: {"type": "disabled"}`. Captions need no reasoning ([results](m0-results.md)). |
| Local model API | base URL, model, optional key | Any OpenAI-compatible `/v1/chat/completions` with streaming, such as vLLM or Ollama. Test with one of each. Sends `chat_template_kwargs: {"enable_thinking": false}`, and leaves it out if the server refuses it. |

`claude -p` is not used: it is too slow for live captions.

### 7.6 Time and cost

Targets, measured at the phone and provisional until M0:

| Measure | Typical | 95% within |
|---|---|---|
| From speaking to the speaker's own text | 0.8 s | 1.5 s |
| From speaking to the first translated words on another phone | 1.5 s | 3.0 s |
| From the end of a sentence to its final translation | 2.0 s | 4.0 s |

Every segment records a timestamp at each step, so a slow step can be found. `tools/latency_report.py` summarizes them.

**Cost, for one hour of speech** in a room with three languages, so two target languages. Based on what the services
charged for the tests ([calculation](m0-results.md#what-the-tests-cost)):

| | An hour of speech |
|---|---|
| ElevenLabs | about 750 to 900 credits; list price $0.22 |
| Claude Haiku 5.5 | $0.20 (short sentences, measured) to $0.45 (continuous speech, estimated) |
| Together | about $0.40 to $0.70 |

- **Speech counts, not open microphones.** Core sends only speech to ElevenLabs. If people take turns, an hour's meeting has at
  most one hour of speech. If three people talk all the time, it has three.
- Claude's part grows with the number of target languages: about $0.10 to $0.23 for each. ElevenLabs' part doesn't.
- **Noise and overheard speech count for ElevenLabs too.** In the first real tests, with two devices in one room, only 36% of the
  sound sent became captions. ElevenLabs then costs almost three times as much for each hour of captions.
- Listeners cost nothing extra if somebody already reads that language.
- Use these numbers for planning only. Prices were read on 2027-01-01, and a long session hasn't been measured yet.

## 8. Microphone choice, screen and connection on the phone

**Microphone (R13)**

- Browsers reveal microphone names only after permission is given. So join with the default microphone first, then fill
  the picker with `enumerateDevices()`.
- Show the picker only when there is more than one input. Keep the level meter always visible, because it shows at a
  glance whether the right microphone is picked up.
- Switching: open the new microphone, then close the old one; keep the WebSocket and the recognition stream. Reset that
  phone's loudness baseline. If the new one can't be opened, keep the old one and say so.
- Listen for `devicechange`. If the microphone in use disappears, fall back to the default and say so. If a new one
  appears, add it to the list but don't switch by itself **(call)**.
- **Remember the choice** in the phone's `localStorage`, and use it after a reload, a reconnect or a later session. Save
  both the device ID and its name, and look for the ID first, then the name, because some browsers change the IDs. If
  the microphone isn't there, use the default and say so, but keep the saved choice for when it comes back. Remember
  the language and display name in the same way **(call)**.
- Browsers keep this per web address. With a **named tunnel** the choice lasts from session to session. With a **Quick
  Tunnel** the address changes on every start, so it lasts only until the host restarts. Say so in the user guide.
- If storage is blocked (private browsing), everything still works, without remembering.
- Phones differ: some list few inputs, or move to an earphone microphone by themselves. Test wired, Bluetooth and USB on
  iPhone and Android **(M0)**. The label must show the microphone really in use, read from the audio track.

**Screen always on (R11)**

- Use the Screen Wake Lock API, requested on **Join**. The browser releases it whenever the page is hidden, so request
  it again when the page is visible. If that fails, request it at the next tap.
- If it is unsupported or refused (for example in a battery-saving mode), show: "Your phone may turn the screen off.
  Please change auto-lock in settings."
- The host page asks for it as well.
- It cannot stop a person from locking the phone or switching apps. Then the microphone stops: the phone shows
  "Paused" on return, resumes by itself if it can, and the host list shows "away" meanwhile.

**Connection**

- Reconnect with increasing waits (0.5 s up to 8 s). A reconnecting phone keeps its name, language and mute state, and
  gets what it missed from the last 50 segments **(call)**.
- A ping every 20 s keeps the connection from being closed as idle.
- A phone that reconnects **must not** unmute itself.

## 9. WebSocket protocol

One connection per phone at `/ws`, carrying JSON text messages and binary audio. Every JSON message has `type`; the
first also has `protocol: 1`. Unknown types and fields are ignored, so that later versions can add some.

**Phone to host**

| `type` | Fields | |
|---|---|---|
| `hello` | `protocol`, `room_token`, `resume_token?`, `lang`, `name?`, `last_event?` | first message, within 5 s |
| `set_lang` | `lang` | |
| `set_mute` | `muted` | |
| `mic_info` | `label_kind`, `settings` | for diagnosis; no device ID |
| `visibility` | `visible` | |
| `ping` | `t` | |
| `leave` | | |

**Host to phone**

| `type` | Fields | |
|---|---|---|
| `welcome` | `you`, `resume_token`, `people`, `segments`, `features` | |
| `people` | `people[]`: `id`, `name`, `lang`, `muted`, `away` | on every change |
| `segment` | `event`, `id`, `speaker`, `lang`, `rev`, `text`, `state` | text already in this phone's language. A sentence in another language than its phone's: `speaker` is null and `source` has the original |
| `segment_replaced` | `event`, `old_id`, `segment` | Not used so far: a copy is taken back with `segment_retracted` |
| `segment_retracted` | `event`, `id` | |
| `mute_changed` | `muted`, `by` | also confirms `set_mute` |
| `notice` | `code`, `vars` | such as `same_language`, `wrong_language`, `mic_limit`, `stt_down` |
| `pong` | `t`, `server_t` | also used to line up clocks |
| `ended` | `reason` | |
| `error` | `code` | then close |

**Binary frame:** 12-byte header, little-endian: `kind` (1 byte; `1` = microphone audio), `flags` (1 byte), 2 reserved
bytes, `seq` (4 bytes), `t_ms` (4 bytes, phone clock). Then PCM. Kinds 2 and above are reserved; host-to-phone audio in
a later version will use one of them.

The host never trusts the phone for mute: audio that arrives while a phone is muted is thrown away.

**HTTP:** `/j/<room token>` (join page), `/api/room/<room token>` (languages and the chosen services, shown before joining),
`/host?key=…` (host page, answered only on the local address; it is kept up to date through `/ws/host`),
`GET /api/healthz`, and `/api/ws-echo` (WebSocket; returns up to 20 binary messages in 10 s, for tunnel tests). Both reveal
nothing about the room.

## 10. Tunnels

Phones need HTTPS, because browsers allow the microphone only on secure pages. Without a tunnel,
Core makes its own certificate for the private address, and browsers show a warning first.

| Mode | Use | Address |
|---|---|---|
| `named` | regular use | fixed; needs a domain on Cloudflare and a cloudflared config file |
| `quick` | trying it out; **only if it passes M0 gate G1** | random, new on every start |
| `none` | same network, for people who accept a browser warning; development and tests | `https://<private IP>` for other devices; `http://localhost` on the host's computer, without a warning |

- **With `none`**, Core listens on `127.0.0.1` and the computer's private address only. The QR code has the private address,
  because on another device `localhost` is that device. The
  certificate and its key are new at every start, and the key stays in memory. Nobody vouches for the certificate, so a phone
  can't tell Core from somebody in between: use it on a trusted network. The host page answers only requests from the
  computer itself.
- Cloudflare describes Quick Tunnels as for testing and development, with no uptime guarantee. Its page for them doesn't
  mention WebSocket, which is why G1 exists. The UI must call it "for trying out", not "recommended".
- **Before showing a QR code**, Core tests the public address with audio-sized WebSocket messages that must come back. That
  also covers loading pages, and phones send nothing by POST. Quick Tunnel: up to 5 tries with a new tunnel each time, then
  the private address remains. Named: after two failed tries (two minutes or so at most), the host page says so and shows the
  private address; Core keeps trying, and the public address returns when it works.
- Core never looks up a new Quick Tunnel name itself. Asked too early, resolvers remember "not found" for a while.
- If a Quick Tunnel restarts, the address changes and phones can't follow. The host page must say so and show a new QR
  code. With a named tunnel, phones reconnect by themselves. Its address may always open the WebSocket, even before the
  new test has passed.
- The named tunnel is chosen with `--cloudflare-tunnel-config FILE`, as in simple-ars. Of several hostnames in the file, the
  first one that points to this port is used.
- Check the named tunnel's config as simple-ars does: readable, credentials file present, hostname pointing to this
  port. A Quick Tunnel refuses to start while `~/.cloudflared/config.yaml` or `config.yml` exists; detect that and
  explain it.

If G1 fails: remove `quick` from Core and Console, and make the named-tunnel guide the first step of the user guide.

## 11. Settings, keys and agents

### `.env`

```
AI_INTERPRETER_ELEVENLABS_STT_API_KEY= # ElevenLabs
AI_INTERPRETER_ANTHROPIC_API_KEY=      # Claude API
AI_INTERPRETER_LOCAL_LLM_BASE_URL=     # translation, e.g. http://192.168.1.20:8000/v1
AI_INTERPRETER_LOCAL_LLM_API_KEY=      # only if that server needs one
AI_INTERPRETER_LOCAL_LLM_MODEL=
AI_INTERPRETER_LOCAL_STT_BASE_URL=     # recognition, e.g. http://192.168.1.20:8001/v1
AI_INTERPRETER_LOCAL_STT_API_KEY=      # only if that server needs one
AI_INTERPRETER_LOCAL_STT_MODEL=
AI_INTERPRETER_TRANSLATE_MODEL=        # empty: claude-haiku-5-5
AI_INTERPRETER_HOST_KEY=               # empty: random on every start
```

- Real environment variables win over `.env`. If the first two are empty, `ELEVENLABS_API_KEY` and `ANTHROPIC_API_KEY`
  from the real environment are used. Only `AI_INTERPRETER_*` lines are read from the file.
- **Local servers:** the speech and translation servers each have their own key setting, in `.env` and in Console. A key
  that is set is always sent as `Authorization: Bearer …`, even if the server doesn't ask for one. Without a key, no such
  header is sent, and that is not an error. Without a model, Core takes the only one that the server has. Core checks both
  servers (address, key, model) before the session and doesn't start if one can't be used.
- Keys are never on a command line, in `settings.json`, in logs, in status lines, or sent to a phone. Provider errors
  are turned into our own codes before they are logged or shown.
- `.env` is already in `.gitignore`. A test checks that it stays ignored, and that `.env.example` has no values.

### Core command line

```
ai-live-interpreter [--port 8000] [--tunnel none|quick | --cloudflare-tunnel-config FILE]
                    [--translator anthropic|local] [--stt elevenlabs|local]
                    [--ui-language en|zh-TW] [--data-dir DIR] [--no-browser]
                    [--check [stt|translator|tunnel]] [--stop-when-stdin-closes] [--version]
                    planned: [--agent-mode] [--feature NAME=on|off]... [--list-features]
```

`--check` tests keys, models and the tunnel's settings, all or one part, then exits. With `--stop-when-stdin-closes`, a program that
started Core stops it by closing its input, the same way on every system, and Core also ends when that program crashes. With `--data-dir`, Core writes the time of every step, without text
or names, to `<data dir>/runs/<time>/events.jsonl` for `tools/latency_report.py`.

### Options for third-party agents (R8)

The agent decides what is on or off. This project offers switches and status, and has no code for a particular agent.

- `--feature NAME=on|off` (repeatable), or `AI_INTERPRETER_FEATURES="name=off,name=on"`. Console passes its own
  settings on in the same way. `--list-features` prints JSON with each name, its value and whether it can be changed.

| Feature | Default | Off means |
|---|---|---|
| `tunnel_quick`, `tunnel_named` | on | that tunnel can't be chosen |
| `translator_anthropic`, `translator_local`, `stt_elevenlabs`, `stt_local` | on | that provider can't be chosen |
| `cloudflared_download` | on | Console never downloads cloudflared |
| `duplicate_check` | on | every phone's speech is shown |
| `host_mute` | on | the host can't mute others |
| `transcript` | **off** | no text is saved (§12). Core only: Console neither shows nor sets it |
| `voice_output` | off, fixed | not available in this version |

- `--agent-mode` means no browser window and no downloads. The agent still chooses everything else.
- Machine-readable lines on standard output, in simple-ars' style: `PROGRESS_JSON`, `TUNNEL_JSON`, `READY_JSON` with the version, port,
  host URL and join URL, `PROBLEM_JSON` and `CHECK_JSON`, with fixed codes. The host URL contains a secret, as in simple-ars.
- Exit codes: 0 normal, 2 for a setup problem (with a code), 1 for anything unexpected.
- The contract is written down in `docs/for-ai-agents.md`, and tests keep that file and the code in step.
- Agents on Linux use Core directly, since Console supports only macOS and Windows.

## 12. Privacy and safety

- **Audio is never written to disk.** Text is kept in memory for the session only. Saving text is an option of
  Core only, off by default: `--feature transcript=on`. It writes finished lines, originals and translations, to
  `<data dir>/runs/<time>/`. Console doesn't offer it in this version. When it is on, every phone shows "This session
  is being saved" before joining and during the session **(call)**.
- Logs hold events, timings and error codes, never spoken text or names. `--debug-text` prints text for development and
  prints a warning.
- The QR code holds a random 128-bit room token. **New QR code** on the host page makes the old one useless for new
  joiners. Ending the session ends the token.
- At most 20 people per room **(call)**. Limit message size (16 KB), message rate and wrong tokens per connection.
- Check the `Origin` header on the WebSocket. Show names and captions as plain text only, never as HTML.
- The host page and Console answer only on the host's own computer.
- Cloudflare carries the traffic and can technically read it. The user guide says this, along with what goes to the
  recognition and translation providers.

## 13. Leaving room for spoken translation

Not built now, and no half-finished code. These choices keep it possible:

1. Only **committed** translations would ever be spoken, and they already have their own state (§7.1).
2. Binary frame kinds are reserved for host-to-phone audio (§9).
3. `features.voice_output` is already sent to phones, so a later page knows whether to offer it.
4. Microphone handling is a separate module on the phone page. Playback would be another, next to it.
5. **Do not assume that nothing is ever played.** Echo cancellation is one named setting, not scattered constants.
6. From the discussion: on a shared table, voice output is natural only with earphones. See decision D8.

## 14. Console

A separate project in `console/`, with its own version, lock file, tests and changelog. A page on `127.0.0.1`, in
English and Traditional Chinese.

- **Setup:** keys (can be written and replaced, never shown again), recognition and translation choices, address
  and model for each local service,
  tunnel choice, named-tunnel config file, and a **Test** button for each.
- **Run:** Start, progress, **Open host page**, Stop.
- **cloudflared:** find it, or offer to download it.
- **Problems:** each `TUNNEL_JSON` or setup code becomes a sentence with the next step, in both languages.

Areas, as in simple-ars Console (D24): **Session** (start, progress, links, stop), **Settings**, **About**. The Session page shows what is chosen but changes nothing (D26). It starts in the
computer's language, without asking; the sidebar has the control to change it.

It starts Core as a child process with `--stop-when-stdin-closes`, reads its JSON lines and stops it by closing its input, so Core also ends
if Console crashes. Core gets no `AI_INTERPRETER_*` variables from outside: what the page shows is what Core uses. The **Test** buttons
run `--check`. The port for a named tunnel comes from its config file. It must not import Core's room, pipeline
or provider code. Data folder: the usual per-user place on each system, holding `settings.json` (no secrets) and `.env`
(readable only by the user where the system supports it).

A named tunnel can also be imported as a zip of its config and credentials files. They go into `~/.cloudflared`, readable only by the user;
Console asks before replacing a different file.

Packaging, as in simple-ars (D25): a zip with a start file for Windows and a signed, notarized app for macOS. Both set up the
environment with `uv`.

## 15. When things go wrong

| Problem | What people see | What Core does |
|---|---|---|
| Recognition can't connect | Host: "Speech recognition is not answering". Phones: "Captions paused" | Retry with increasing waits |
| Recognition quota used up or key refused | Host: the exact cause and what to do | Stop retrying until settings change |
| Translation fails | Original text with "translation unavailable" | §7.5 |
| Translation is slower than speech | Interim updates become rarer; final ones still come | Skip interim calls first |
| Tunnel drops | Phones: "Reconnecting" | Restart cloudflared; new QR code if the address changed |
| Host's computer sleeps | Phones: "Reconnecting" | Prevent sleep while a session runs, where the system allows **(call)** |
| Core stops | Phones: "The session ended" on a normal stop | Close streams and cloudflared; leave no process behind |

## Sources read for this draft (2027-01-01)

- simple-ars at commit `69a130a`: Core and Console split, tunnels, `for-ai-agents.md`
- Soniox: https://soniox.com/pricing, https://docs.soniox.com/stt/rt/real-time-transcription,
  https://docs.soniox.com/stt/rt/limits-and-quotas and https://docs.soniox.com/stt/concepts/supported-languages
- Other prices: https://developers.openai.com/api/docs/pricing, https://www.assemblyai.com/pricing and
  https://docs.mistral.ai/inference/pricing
- OpenAI shutdown date: https://developers.openai.com/api/docs/guides/speech-to-text
- ElevenLabs realtime API: https://elevenlabs.io/docs/api-reference/speech-to-text/v-1-speech-to-text-realtime
- ElevenLabs concurrency: https://elevenlabs.io/docs/help-center/product/core-capabilities/speech-to-text/how-many-speech-to-text-requests-can-i-make-and-can-i-increase-it
  and, with lower numbers, https://help.elevenlabs.io/hc/en-us/articles/33472885290129
- ElevenLabs prices: https://elevenlabs.io/pricing/api
- Claude Haiku 5.5: https://platform.claude.com/docs/models/haiku-5-5
- Quick Tunnels: https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/
- Screen Wake Lock: https://developer.mozilla.org/docs/Web/API/Screen_Wake_Lock_API
- Qwen3-ASR: https://github.com/QwenLM/Qwen3-ASR
- vLLM 0.36.0 source: `vllm/model_executor/models/qwen3_asr_realtime.py` and `vllm/entrypoints/speech_to_text/`
- vLLM realtime transcription: https://docs.vllm.ai/en/v0.36.0/examples/speech_to_text/realtime/ and
  https://vllm.ai/blog/streaming-realtime
- Gemma 4 audio: https://ai.google.dev/gemma/docs/capabilities/audio and
  https://ai.google.dev/gemma/docs/core/model_card_4
