# ai-live-interpreter

Live captions between languages. People open a page on their phones, choose their language and talk. Everyone reads what
the others say in their own language.

The program runs on the host's own computer. It uses ElevenLabs for speech recognition and the Claude API for translation.
Chinese is always Traditional Chinese.

**It is still being built.** At the moment you can speak only in browser windows on the host's own computer. Phones on the
same network can join by QR code and read, but not speak yet, because browsers allow the microphone only on secure pages.

## Try it

You need [uv](https://docs.astral.sh/uv/), an ElevenLabs API key and a Claude API key.

```bash
cp .env.example .env     # then write your keys into .env
uv run ai-live-interpreter
```

The host page opens in your browser. Choose **Open the join page** in two windows, and a different language in each.

Without keys, this plays a script instead:

```bash
uv run ai-live-interpreter --stt fake --translator fake
```

## What it costs

About $0.50 to $0.70 for an hour of speech with three languages, paid to ElevenLabs and Anthropic. Silence is not sent. Each
further language adds about $0.15 to $0.23. This is an estimate from short tests, so check your accounts after the first
sessions.

## Privacy

Without a tunnel, captions and sound travel unencrypted over your local network, so use a network you trust.

What people say is sent to ElevenLabs and Anthropic. The program never saves sound, and keeps text only in memory until it
stops.

## More

- [Design](docs/design.md), [decisions](docs/decisions.md) and [plan](docs/plan.md)
- [Measurements](docs/m0-results.md)
- [Setting up local speech recognition with Qwen3-ASR](docs/local-qwen3-asr.md)
  ([繁體中文](docs/local-qwen3-asr.zh-TW.md)); the program can't use it yet
