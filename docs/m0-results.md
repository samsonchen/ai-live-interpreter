# M0 results

Measured on 2027-01-01. M0 is not finished: only the recognition parts of G2, G6 and G7 are here. The tools are on the
branch `spike/m0`.

## Recognition: ElevenLabs and Qwen3-ASR

**Recordings:** the same 150 for both, 50 each in Chinese, Japanese and English, from Google's FLEURS test set. One
person reads clearly, and the Chinese is mainland Mandarin with Simplified text. Nothing here says how either does with
faint voices, several people, noise, real phones or Taiwanese speakers.

**Setups:** ElevenLabs `scribe_v3_live`, language fixed, our program ending each sentence, 6 streams. Qwen3-ASR on a DGX
Spark with vLLM 0.36.0, language fixed, sending the sentence so far every 0.5 s (design.md §7.3). That computer also held
a 120B model in memory, which was **idle**.

### Delay in seconds

| | First text, median / 95% | Final text, median / 95% | Sentences |
|---|---|---|---|
| ElevenLabs | 0.63 / 2.52 | 0.25 / 0.30 | 150 |
| Qwen3-ASR-1.7B, 1 microphone | 0.60 / 0.62 | 0.85 / 1.73 | 8 |
| Qwen3-ASR-1.7B, 6 microphones | 0.62 / 0.66 | 0.81 / 1.30 | 45 |
| Qwen3-ASR-0.6B, 1 microphone | 0.55 / 0.56 | 0.37 / 0.49 | 8 |
| Qwen3-ASR-0.6B, 6 microphones | 0.56 / 0.59 | 0.28 / 0.60 | 45 |

- **Final text** is counted from the end of speech and leaves out the time needed to notice that the sentence ended.
- **First text is any text.** Qwen3-ASR answers from half a second of sound, and nobody has checked whether those words
  are right. ElevenLabs' 95% figure is too high: in many recordings, noise started the timer early. With a better guess
  of when speech starts, 95% is 0.9 s for Chinese, 1.1 s for Japanese and 1.3 s for English.
- With 8 sentences, the 95% figure is simply the slowest one.
- There was no clear slowdown from 1 to 6 microphones, so the limit for the local server is still unknown.

### How ElevenLabs ends a sentence (15 recordings each)

| Setting | Final text, median | Sentences split |
|---|---|---|
| `vad`, default 1.5 s of silence | 1.94 | 0 |
| `vad`, 0.5 s of silence | 0.93 | 3 |
| `manual`, ended by our program | 0.26, plus our own wait for silence | 0 |

The manual test knew exactly where speech ended. `stt/endpoint.py` won't.

### Errors (characters for Chinese and Japanese, words for English)

| | Chinese | Japanese | English |
|---|---|---|---|
| ElevenLabs | 9.7% | 5.6% | 5.0% |
| Qwen3-ASR-1.7B | 7.6% | 6.1% | 3.6% |
| Qwen3-ASR-0.6B | 8.2% | 9.4% | 4.2% |

All figures are too high, because they count "十五" for "15" and names in brackets that were not in the output. The
differences between ElevenLabs and the 1.7B model are too small to name a winner. Both make real mistakes that would spoil
a translation, such as 地殻 (the earth's crust) heard as 近く (near). Both return Simplified Chinese.

### Memory on the DGX Spark

Starting the 1.7B server lowered available memory by 11 to 12 GiB, and the 0.6B server by about 9 GiB.

## Settled so far

- Our program ends each sentence, for both providers.
- Local recognition repeats ordinary transcription calls. The 1.7B model is the normal choice.

## Still to measure

- Local recognition **while a local model is translating** on the same GPU.
- Whether the first words are right, and how often they change.
- G1, G3, G4, G5, translation in G2, and the other five languages in G6.
