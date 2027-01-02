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
| First own text | 0.52 / 1.11 | 0.66 / 0.82 | 0.8 / 1.5 |
| First translated word | 1.08 / 1.64 | 0.94 / 1.04 | 1.5 / 3.0 |
| First **right** translated word | 1.76 / 4.01 | 0.97 / 1.78 | 1.5 / 3.0 |
| Final translation after speech ends | 1.51 / 2.06 | 3.89 / 6.99 | 2.0 / 4.0 |
| Sentences | 36 | 13 | |

- The final times include 0.5 s of waiting for silence. A second set of 14 sentences on the DGX Spark gave 4.21 / 6.16.
- **Right** means that the first two characters or words are also how the final text starts. ElevenLabs often begins
  with a guess such as "嗯" or "Yeah" and corrects it: the first words stayed unchanged in 6 of 36 sentences, against
  12 of 15 with Qwen3-ASR in an earlier run.
- **Gemma 4 is the slow part** of the local setup. It writes about 50 to 60 tokens a second in total, shared by all calls.
  In an earlier run, without the 0.5 s wait, final translation took 2.02 / 3.02 with 1 microphone, 3.24 / 6.06 with 3 and
  4.19 / 7.09 with 6. Starting interim calls at most every 1.2 s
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

### Faster local translation on the DGX Spark

vLLM 0.36.0, thinking off. Seconds, median / 95%. "One sentence" is translation only, 40 outputs, while Qwen3-ASR served 3
microphones. "Whole path" is from the end of speech to the final translation with 3 microphones, 0.5 s of silence
included, in two runs of 13 to 16 sentences.

| Model | One sentence | Whole path, run 1 | Whole path, run 2 |
|---|---|---|---|
| Gemma 4 26B, NVIDIA's NVFP4 | 1.78 / 3.93 | 3.88 / 6.99 | 4.11 / 6.16 |
| The same on SGLang | 1.81 / 3.79 | | |
| Gemma 4 26B, Unsloth's NVFP4 | 1.24 / 2.43 | | |
| The same with Google's draft model, 2 tokens | 0.89 / 1.87 | 3.05 / 5.27 | 3.07 / 4.87 |
| Hy-MT3-1.8B | 1.16 / 2.45 | 2.79 / 4.39 | 2.82 / 4.19 |
| Target | | 2.0 / 4.0 | 2.0 / 4.0 |

- **No fully local setup meets the target.** The speaker's own final text already takes about 1.7 s of the 2.0.
- Gemma 4 with the draft model, run again in containers: 3.24 / 5.32 for the whole path (15 sentences).
- vLLM does use FP4. NVIDIA's version keeps 152 layers in 16-bit, which makes it slow.
- Speech recognition on the same GPU halves the speed of every translation model.
- **Quality**, a first impression from 20 sentences: Gemma 4 is better with hard words and writes spoken Japanese. Hy-MT3
  is weaker there. Its FP8 version sometimes wrote Simplified Chinese or the wrong language.

### Local servers in the real program

2027-01-02, Qwen3-ASR-1.7B and Gemma 4 26B with the draft model, both on one DGX Spark.

- **Invented words:** for silence, hiss and clicks, Qwen3-ASR wrote "Okay.", "I'm not sure.", 嗯 or はい, depending on the language it
  was told. Leaving out the language didn't stop that. So Core looks for the pitch of a voice first (`stt/voicing.py`). In 53
  pieces of speech, the fewest steps with a pitch were 9; made-up noise had at most 2 in a second. Some real
  room noise passes: in Samson's first session it became 嗯 four times. Such sounds alone are now dropped.
- **Speech in another language:** told the phone's language, the recognizer sometimes translated. Of 20 English recordings told to
  be Japanese, only 4 came back in English. Without a language, all 60 full recordings and all 21 short phrases came back in the
  language spoken. Short unfinished sound is worse without it: 2 of 20 for the first 1.5 s of Japanese recordings.
- **Whole program**, two simulated phones (Chinese and Japanese) that both heard 8 short phrases in Chinese, Japanese or English,
  one 10 dB fainter, then noise: every phrase appeared once, with the right person or with nobody, and the noise didn't appear.
  After the sentence had ended: final text 0.20 s (slowest 0.26), final translation 0.39 s (slowest 0.49). Add the 0.6 s of
  quiet that ends a sentence. These were computer voices, one at a time; long sentences and several speakers take longer, as above.

### What the tests cost

From the usage exports of both accounts:

| Service and tests | Charged | Speech | An hour of speech |
|---|---|---|---|
| ElevenLabs, M0, 2027-01-01 | 451 credits | about 36 minutes | about 750 credits |
| ElevenLabs, first run of the real program, 2027-01-02 | 10 credits | 40 seconds | about 890 credits |
| ElevenLabs, all real sessions, 2027-01-02 | 160 credits | 12.9 minutes sent | about 750 credits |
| Claude Haiku 5.5, M0, 2027-01-01 | $0.0637 ($0.0347 input, $0.0290 output) | 12.4 minutes into two languages | $0.31 |
| Claude Haiku 5.5, all real sessions, 2027-01-02 | $0.0097 ($0.0080 input, $0.0017 output) | 6.3 minutes, counted once for each target language | $0.09 for one target language, $0.18 for two |

- **Cancelled calls cost little.** Finished calls used tokens worth $0.0594, so at most 7% went to cancelled calls and other tests.
- **An open but silent ElevenLabs connection seems to cost nothing, or little.** In the real program, connections were open for
  about 99 seconds in total. That would have been about 21 credits if all of it were charged, not 10.
- **The real sessions** of 2027-01-02 are the first run below and Samson's tests until 12:05, with an iPhone and a
  speakerphone in one room. Seconds come from the session logs, plus the 0.5 s sent from before each sentence. The exports
  were made less than a minute after the last test. If its charges were still missing, the numbers are about 860 credits and
  $0.11 for one target language.
- **Claude cost less than estimated in these sessions**, although it also gets up to 6 earlier sentences with each call. But
  they had short sentences with pauses. Continuous speech has more words and longer context: for that, the estimate stays M0's
  $0.31 plus about $0.15 for the context, for two target languages. That hasn't been measured.
- **Much of what ElevenLabs got was not useful.** Of the 12.2 minutes in Samson's tests, 36% became captions, 44% was sound
  without words and 20% was speech that the other device had heard too. So an hour of captions would have cost about 2,000
  credits, not 750. This was a small test in one room, with the microphones left open.
- The M0 minutes are the length of the recordings, without the silence sent after some of them. The second ElevenLabs row
  is rough, because 10 credits is a small, rounded number. What a credit costs depends on the plan.

### First run of the real program

2027-01-02, macOS. ElevenLabs and Claude, three pages in Chrome, simulated microphones playing 7 recordings, in turn and
then all three at once. 5 recordings became 7 captions, and every caption was translated into the other two languages.
Seconds, median / 95%, from a small sample:

| Step | Time |
|---|---|
| Speech starts to own text | 0.89 / 4.21 |
| Speech starts to first translated words | 1.71 / 5.20 |
| Speech ends to own final text | 0.82 / 0.83 |
| Speech ends to final translation | 1.69 / 2.35 |

The other 2 recordings gave no caption: their speech (about -60 dB) was quieter than the noise of the simulated microphones
(-55 dB).

## Quick Tunnel for 30 minutes (G1, 2027-01-02)

Three simulated phones on the host's own computer, one WebSocket each, 3.2 KB every 100 ms, sent back by the server.
**Passed for simulated phones.** Real phones, mobile data and a named tunnel have not been tried.

| | |
|---|---|
| Messages sent / returned | 53,998 / 53,998, none out of order |
| Connections cut | none |
| There and back, median / 95% / 99% / longest | 27 / 30 / 34 / 652 ms (limit: 95% within 500 ms) |

## Several phones on one table, simulated (2027-01-02)

The program's own check (design.md §7.4), fed with 42 of the recordings as two phones would hear them: the far phone gets a
fainter copy with a room's echo, noise and up to 0.3 s of delay. **This is a calculation, not a real table** (gate G3).

| Situation | The far phone's copy dropped | A real sentence lost |
|---|---|---|
| One speaker, copy 14 or 20 dB fainter | 90 to 100% | none |
| One speaker, copy 8 dB fainter, similar microphones or normal levels known | 85 to 96% | none |
| One speaker, copy 8 dB fainter, far microphone 5 dB more sensitive, levels not known yet | none | 1 of 47 |
| Two people at once, each phone hears the other 14 or 20 dB fainter | | 0 to 1 of about 90 |
| Two people at once, 8 dB, similar microphones or normal levels known | | 1 of 85 |
| Two people at once, 8 dB, microphones 5 dB apart, levels not known yet | | 4 to 5 of 85 |

Of the copies that were dropped, between 2% and about half had been visible for a moment while the person was speaking.

## Settled so far

- Our program ends each sentence, for both providers.
- Local recognition repeats ordinary transcription calls. The 1.7B model is the normal choice.

## Still to measure

- Faster local recognition of the final text: fewer interim calls, cancelling a running one, or the 0.6B model.
- When to show the first words, since they are often a wrong guess.
- G1 with real phones, on mobile data and through a named tunnel.
- G3, G4, G5, G2 between two phones, and the other five languages in G6.
