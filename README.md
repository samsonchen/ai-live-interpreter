# AI Live Interpreter

**Website, with pictures and a quick start: https://samsonchen.github.io/ai-live-interpreter/** ([中文](https://samsonchen.github.io/ai-live-interpreter/zh-tw/))

Live captions between languages. People open a page on their phones, choose their language and talk. Everyone reads what
the others say in their own language. No app to install, no account to make.

<img src="site/img/phone-en.png" width="250" alt="A conversation on a phone set to English"> <img src="site/img/phone-ja.png" width="250" alt="The same conversation in Japanese"> <img src="site/img/phone-zh-TW.png" width="250" alt="The same conversation in Traditional Chinese">

English, Traditional Chinese, Japanese, Korean, Indonesian, Vietnamese, Spanish and German, in any combination. The program runs
on the host's own computer. It uses ElevenLabs for speech recognition and the Claude API for translation, or
[your own servers](#your-own-models).

## Quick start

For macOS and Windows, without a terminal:

1. Download the newest zip for your computer from the [Releases page](https://github.com/samsonchen/ai-live-interpreter/releases)
   and unzip it.
2. Double-click **AI Live Interpreter** (Mac) or **Start AI Live Interpreter.bat** (Windows). The first start takes a few minutes.
3. Write your keys into **Settings**, choose **Session**, then **Start session**, and show people the QR code.

Each step with pictures: [quick start](https://samsonchen.github.io/ai-live-interpreter/quick-start.html)
([中文](https://samsonchen.github.io/ai-live-interpreter/zh-tw/quick-start.html)). About this page for settings, start and stop:
[the console](console/README.md).

## With a terminal

On macOS, Windows and Linux. You need [uv](https://docs.astral.sh/uv/), an ElevenLabs API key and a Claude API key.

```bash
cp .env.example .env     # then write your keys into .env
uv run ai-live-interpreter
```

The host page opens in your browser. Choose **Open the join page** in two windows, and a different language in each.

Without keys, this plays a script instead:

```bash
uv run ai-live-interpreter --stt fake --translator fake
```

Phones can join in three ways:

- **On the same network**, as above. Their browser first warns that the connection isn't private, because the program makes its own
  certificate. Choose to continue.
- **Through a temporary public address** from Cloudflare, without a warning. Install
  [cloudflared](https://developers.cloudflare.com/tunnel/downloads/) and add `--tunnel quick`. Anyone who has the address can
  join while the program runs. The address is new at every start. Cloudflare offers this for testing only.
- **Through your own fixed address**, with a Cloudflare named tunnel: see [below](#your-own-address).

To start it from your own program or an AI agent, see [docs/for-ai-agents.md](docs/for-ai-agents.md).

## Your own address

You need a domain whose DNS is on Cloudflare; a free account is enough. Set it up once, with your own names:

```bash
cloudflared tunnel login
cloudflared tunnel create my-tunnel                          # prints the tunnel's ID
cloudflared tunnel route dns my-tunnel talk.example.com
```

Then write `~/.cloudflared/my-tunnel.yml`. Any name works except `config.yml` and `config.yaml`.

```yaml
tunnel: <the tunnel's ID>
credentials-file: /Users/<you>/.cloudflared/<the tunnel's ID>.json
ingress:
  - hostname: talk.example.com
    service: http://127.0.0.1:8000
  - service: http_status:404
```

From then on:

```bash
uv run ai-live-interpreter --cloudflare-tunnel-config ~/.cloudflared/my-tunnel.yml
```

The program starts and stops the tunnel. If the tunnel breaks, phones come back by themselves. The link has a new code at the end at
every start, so people scan the QR code each time. Use the tunnel on one computer at a time, and keep the `.json` file secret:
whoever has it can use your address.

## Your own models

Speech recognition and translation can each run on your own server instead of in the cloud. Any server with the
OpenAI-compatible interface works, such as vLLM: `/v1/audio/transcriptions` for speech, `/v1/chat/completions` for translation.

Write the addresses into `.env`:

```
AI_INTERPRETER_LOCAL_STT_BASE_URL=http://192.168.1.20:8001/v1
AI_INTERPRETER_LOCAL_LLM_BASE_URL=http://192.168.1.20:8002/v1
```

Then choose which part is local:

```bash
uv run ai-live-interpreter --stt local --translator local   # both
uv run ai-live-interpreter --stt local                      # only speech recognition; Claude translates
uv run ai-live-interpreter --translator local               # only translation; ElevenLabs recognizes speech
```

If a server has several models, add `AI_INTERPRETER_LOCAL_STT_MODEL` or `AI_INTERPRETER_LOCAL_LLM_MODEL`. If it needs a key, add
`AI_INTERPRETER_LOCAL_STT_API_KEY` or `AI_INTERPRETER_LOCAL_LLM_API_KEY`. The program checks both servers at the start and says
what is wrong. The connection to them isn't encrypted unless the address starts with `https://`, so use a network you trust.

## What it costs

About $0.40 to $0.70 for an hour of speech with three languages, paid to ElevenLabs and Anthropic. Each further language adds
about $0.10 to $0.23. Silence is not sent, but background noise and speech that two phones hear are, and they cost extra. So
mute a phone that nobody is using. This is an estimate from short tests, so check your accounts after the first sessions.

## Privacy

Connections from phones are encrypted. With a tunnel they pass through Cloudflare. Without one, the phone can't check that it
really talks to your computer, so use a network you trust.

What people say is sent to ElevenLabs and Anthropic, or to your own servers if you choose them. The program never saves sound, and
keeps text only in memory until it stops.

## More

- [Setting up local speech recognition with Qwen3-ASR](docs/local-qwen3-asr.md)
  ([繁體中文](docs/local-qwen3-asr.zh-TW.md))
- What changed: [the program](CHANGELOG.md), [the console](console/CHANGELOG.md)
- [Design](docs/design.md), [decisions](docs/decisions.md) and [plan](docs/plan.md)
- [Measurements](docs/m0-results.md)
- The word table that tells similar languages apart is made from the sentences of [Tatoeba](https://tatoeba.org) (CC BY 2.0)

## License

[MIT](LICENSE), by Samson Chen.
