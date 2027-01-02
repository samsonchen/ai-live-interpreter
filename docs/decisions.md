# Decisions

Don't reopen a settled decision without asking Samson. Add new ones at the end with a date.

## Settled (Samson, 2027-01-01)

| # | Decision | Why |
|---|---|---|
| D1 | WebSocket, not WebRTC | The AI steps take most of the time. WebSocket passes through the tunnel; WebRTC media would need a relay outside it. Trade-off: on a weak network, captions stall briefly and then catch up. |
| D2 | Translation by the Claude API or a local model API; no `claude -p` | `claude -p` adds too much delay for live captions. |
| D3 | Cloudflare only: named tunnel, and Quick Tunnel if the test passes; no Pinggy | The program runs on the host's own computer, so Pinggy's reason for being in simple-ars (agent VMs that block Cloudflare) doesn't apply. |
| D4 | Many-to-many; each person chooses a language, which is both what they speak and what they read | |
| D5 | Mute, controlled by each person, is the main remedy when several phones hear one person; an automatic duplicate check is the safety net | It is familiar from conference calls and more predictable than matching alone. |
| D6 | The duplicate check runs before translation and keeps one copy | No double lines and no double cost. |
| D7 | Text only in the first version | |
| D8 | Voice output may come later and must not be designed out | On one table without earphones, a phone hears its own spoken translation, and two translated voices compete with two real ones. Fixes such as pausing the microphone or waiting for silence are not natural. Start from earphones. |
| D9 | Core and Console are separate, as in simple-ars; Linux gets Core only | |
| D10 | Agent support is limited to switches and machine-readable status | |
| D11 | Joiners can choose their microphone, and the phone remembers it | Built-in, earphones, USB. Lasts between sessions only with a fixed address (named tunnel). |
| D12 | No secrets in the repository | It is public. |
| D13 | The local model API covers both speech recognition and translation, chosen separately. Which local models to use is decided later. | The first version must have the connection and one working setup, not the best model. Normally two models (design.md §7.3). |
| D14 | Saving a session's text is a Core option, off by default. Console doesn't offer it for now. | |
| D15 | The first Console release is a zip with a start file; a signed Mac app can come later | |
| D16 | Recognition and translation are always two separate API connections, even when one model serves both. No direct audio-to-translation. | More flexible to configure. The recognized text is needed for the speaker's own captions and the duplicate check, and one recognition serves every language. |
| D17 | The release script uses `claude -p` to summarize the commits into the changelog | One readable entry for each change, instead of many fragments about the same thing. D2 is only about live translation. |
| D18 | Start with ElevenLabs (cloud) and Qwen3-ASR (local), and measure both in M0. Not OpenAI. | Measure before choosing by price. List prices an hour: Soniox $0.12, ElevenLabs $0.22, OpenAI's live model $1.02. Soniox is the next to try. If languages ever block a cheaper choice, starting with Chinese, English and Japanese is acceptable. |
| D19 | Local recognition repeats ordinary transcription calls on the sentence so far, instead of using vLLM's realtime WebSocket. Proposed by Claude; measured on 2027-01-01 (m0-results.md). | For Qwen3-ASR, that WebSocket waits for 5 seconds of audio before giving any text (design.md §7.3). With repeated calls, the first text came after about 0.6 s. |
| D20 | Everybody gives a name before joining; no "Guest 1" | The session looks like a conversation, and that needs to show who is speaking. |
| D21 | A sentence in a language that nobody in the room uses, or that several others use, belongs to nobody (changed by D23). It is shown without a name, as original and translation. | The program knows phones, not voices, so no phone may claim it. In such conversations some things are said in another language, mostly English, and the original wording matters. |
| D22 | The named tunnel is chosen with `--cloudflare-tunnel-config FILE`, not `--tunnel named` | The same option as in simple-ars. |
| D23 | The language of the words decides who said them and into which languages they go, not the phone that heard them. If it isn't the phone's language and exactly one other person uses it, the sentence is theirs. | Phones close together pick up each other's people, and a device may not hear its own user, for example because of echo cancellation. Accepted: if somebody speaks another person's language, it appears under that person's name. |
| D24 | Console looks and works like simple-ars Console: its design tokens, sidebar, one panel to start, settings in sections, areas named for the task. Only pages for phones and the host use Course Deck. | Samson asked for the same design concept (2027-01-02). |
| D25 | The first release has a signed Mac app, a website in English and Traditional Chinese on GitHub Pages, and no visitor statistics. Replaces the second half of D15. | Samson asked for the website and for version 1 (2027-01-02). The signing of simple-ars could be used as it was. Without an app, macOS makes people approve the file in System Settings. |
| D26 | Console changes settings in one place only, the Settings page. The Session page shows them without links. | Samson's request (2027-01-02). |

## Open

None. O1 to O3 from the first draft were answered on 2027-01-01 and became D13 to D15.

## Proposed by the author

The items marked **(call)** in [design.md](design.md) were decided by the author of the draft, not by Samson. Those that most
affect what people see: the host can mute but not unmute others; old lines stay in the old language after a switch;
joiner pages are in all eight languages, while the host page and Console are in English and Traditional Chinese.
