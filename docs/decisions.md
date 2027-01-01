# Decisions

Don't reopen a settled decision without asking Samson. Add new ones at the end with a date.

## Settled (Samson, 2027-01-01)

| # | Decision | Why |
|---|---|---|
| D1 | WebSocket, not WebRTC | The AI steps take most of the time. WebSocket passes through the tunnel; WebRTC media would need a relay outside it. Trade-off: on a weak network, captions stall briefly and then catch up. |
| D2 | Claude API or a local model API for translation; no `claude -p` | `claude -p` adds too much delay for live captions. |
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

## Open: please answer when reviewing

| # | Question | If there is no answer, the plan does this |
|---|---|---|
| O1 | Does "local model API" also have to cover **speech recognition**, or only translation? | Translation only. Recognition uses ElevenLabs, so audio leaves the computer even when translation is local. Local recognition is the optional milestone M8. |
| O2 | May a session's text be saved? | Off by default; the host can turn it on, and phones show that it is on. |
| O3 | Is a start-file zip enough for the first Console release, without a signed Mac app? | Yes. |

The items marked **(call)** in [design.md](design.md) were also decided by the author of the draft. Those that most
affect what people see: the host can mute but not unmute others; old lines stay in the old language after a switch;
joiner pages are in all eight languages, while the host page and Console are in English and Traditional Chinese.
