# ai-live-interpreter

Live captions between languages. People open a page on their phones, choose their language and talk. Everyone reads what
the others say in their own language.

The program runs on the host's own computer. It uses ElevenLabs for speech recognition and the Claude API for translation.
Chinese is always Traditional Chinese.

**It is still being built.** Phones can join in two ways:

- **On the same network.** Their browser first warns that the connection isn't private, because the program makes its own
  certificate. Choose to continue.
- **Through a temporary public address** from Cloudflare, without a warning. Install
  [cloudflared](https://developers.cloudflare.com/tunnel/downloads/) and add `--tunnel quick`. Anyone who has the address can
  join while the program runs. The address is new at every start. Cloudflare offers this for testing only.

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

About $0.40 to $0.70 for an hour of speech with three languages, paid to ElevenLabs and Anthropic. Each further language adds
about $0.10 to $0.23. Silence is not sent, but background noise and speech that two phones hear are, and they cost extra. So
mute a phone that nobody is using. This is an estimate from short tests, so check your accounts after the first sessions.

## Privacy

Connections from phones are encrypted. With `--tunnel quick` they pass through Cloudflare. Without it, the phone can't check that it really talks to your computer. So use a network
you trust.

What people say is sent to ElevenLabs and Anthropic. The program never saves sound, and keeps text only in memory until it
stops.

## More

- [Design](docs/design.md), [decisions](docs/decisions.md) and [plan](docs/plan.md)
- [Measurements](docs/m0-results.md)
- [Setting up local speech recognition with Qwen3-ASR](docs/local-qwen3-asr.md)
  ([繁體中文](docs/local-qwen3-asr.zh-TW.md)); the program can't use it yet
- The word table that tells similar languages apart is made from the sentences of [Tatoeba](https://tatoeba.org) (CC BY 2.0)
