# M0 results

Measured on 2027-01-01. M0 is not finished: G2, G6 and G7 are partly done; the others have not started. The tools are on the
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

## From speech to translated text

Same recordings, three microphones at once, each sentence translated into the other two languages as in design.md §7.5,
without earlier sentences as context. Median / 95%, in seconds.

| | ElevenLabs + Claude Haiku 5.5 | Qwen3-ASR-1.7B + Gemma 4 26B, both on one DGX Spark | Target |
|---|---|---|---|
| First own text | 0.52 / 1.11 | 0.66 / 0.73 | 0.8 / 1.5 |
| First translated word | 1.08 / 1.64 | 0.89 / 1.04 | 1.5 / 3.0 |
| First **right** translated word | 1.76 / 4.01 | 0.93 / 1.77 | 1.5 / 3.0 |
| Final translation after speech ends | 1.51 / 2.06 | 3.24 / 6.06, **plus** the wait below | 2.0 / 4.0 |
| Sentences | 36 | 15 | |

- **The final times are not counted the same way.** The ElevenLabs figure includes 0.5 s of waiting for silence. The
  local one was measured earlier, without it, and with some quiet sentence endings cut off.
- **Right** means that the first two characters or words are also how the final text starts. ElevenLabs often begins
  with a guess such as "嗯" or "Yeah" and corrects it: the first words stayed unchanged in 6 of 36 sentences, against
  12 of 15 with Qwen3-ASR.
- **Gemma 4 is the slow part** of the local setup. It writes about 50 to 60 tokens a second in total, shared by all calls.
  Final translation took 2.02 / 3.02 with 1 microphone and 4.19 / 7.09 with 6. Starting interim calls at most every 1.2 s
  instead of 0.6 s didn't help.
- **Quality**, read by Claude and not by native speakers: both translate well. Neither answered the speaker or added
  notes. Gemma 4 left out or invented a few details. Most wrong translations came from wrong recognition.
- **Simplified Chinese:** Claude wrote one Simplified character (勋) in the first 24 Chinese translations.
- **Claude's thinking** can be turned off. In 18 sentences each way, that made no clear difference to speed.
- **Cost:** Claude about $0.30 for an hour of continuous speech with two target languages, without context and without
  counting cancelled calls.
- **Memory:** both local servers together left about 75 GB of the DGX Spark's memory available.

### Qwen3-ASR on the DGX Spark with Claude Haiku 5.5

The recognizer was reached through an SSH tunnel on the local network. Gemma 4 was loaded but idle. The final times include
0.5 s of waiting for silence.

| | 3 microphones | 6 microphones | Target |
|---|---|---|---|
| First own text | 0.52 / 0.57 | 0.52 / 0.56 | 0.8 / 1.5 |
| First translated word | 1.01 / 1.26 | 1.08 / 1.33 | 1.5 / 3.0 |
| First **right** translated word | 1.21 / 2.04 | 1.12 / 2.44 | 1.5 / 3.0 |
| Final translation after speech ends | 1.95 / 2.47 | 1.89 / 2.53 | 2.0 / 4.0 |
| Sentences | 11 | 16 | |

**This is the only setup that met every target**, the final translation only just. The first words stayed unchanged in 20 of 27
sentences. With so few sentences, 95% is close to the slowest one.

## Settled so far

- Our program ends each sentence, for both providers.
- Local recognition repeats ordinary transcription calls. The 1.7B model is the normal choice.

## Still to measure

- A faster local translation model, or fewer interim translations.
- When to show the first words, since they are often a wrong guess.
- G1, G3, G4, G5, G2 between two phones, and the other five languages in G6.
