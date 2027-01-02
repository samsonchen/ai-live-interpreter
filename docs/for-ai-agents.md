# ai-live-interpreter for AI agents and launchers

For programs that start ai-live-interpreter, show its state and stop it. The names, codes and fields here are fixed. The wording of
all other output can change. Ignore lines, fields, stages and codes that you don't know.

## Start

```bash
uv run ai-live-interpreter --no-browser --stop-when-stdin-closes [--tunnel quick | --cloudflare-tunnel-config FILE]
```

Keys and the addresses of local servers come from the environment or from `.env` in the folder where the program starts
(`.env.example` lists them). Never put them on a command line. `--stt fake --translator fake` plays a script and needs no keys.

## Lines on standard output

Each is a name, a space and a JSON object, in ASCII. Warnings and errors for people go to standard error.

| Line | When | Fields |
|---|---|---|
| `READY_JSON` | the program accepts phones on this computer's network | `version`, `port`, `host_url`, `join_url` |
| `PROGRESS_JSON` | a tunnel is starting for the first time | `stage`: `tunnel_starting`, then `tunnel_testing`; `tunnel`: `quick` or `named`; `attempt`, `attempts` |
| `TUNNEL_JSON` | the state of the tunnel changed | `tunnel`, `state`, `join_url`; also `code` and `text` unless `state` is `ready` |
| `PROBLEM_JSON` | the program can't start; it then exits with 2 | `code`, `text` and the facts below |
| `CHECK_JSON` | one result of `--check` | `part`, `ok`; `label` if it works, otherwise `code`, `text` and the facts below |

- **`host_url` contains a secret.** Whoever has it controls the session. The host page works only on this computer.
- `join_url` is the link for phones. Without a tunnel it is an address on the local network. Use the newest one: it changes when a tunnel
  becomes ready, and when a Quick Tunnel restarts.
- `READY_JSON` comes before the tunnel is ready. With a tunnel, wait for `TUNNEL_JSON` with `"state": "ready"` before you give out the
  link: by then, test messages have come back through the public address.
- Tunnel states: `ready`; `down` (trying again); `failed`. After `failed`, a Quick Tunnel has given up, while a named tunnel keeps trying and
  can still become `ready`. The local network works all the time.
- `text` is an explanation in English. It may contain file paths and the tunnel's address, never a key.

### Codes of `TUNNEL_JSON`

| Code | Meaning |
|---|---|
| `no_connection` | cloudflared got no connection to Cloudflare within 40 s |
| `test_failed` | there is an address, but test messages don't come back through it |
| `too_many_requests` | Cloudflare refuses a temporary address, because this network asked for too many; try again later |
| `cloudflared_ended` | cloudflared ended by itself |

### Codes of `PROBLEM_JSON` and `CHECK_JSON`

| Code | Meaning | Facts |
|---|---|---|
| `setting_missing` | a key or an address is missing | `settings`: names of the variables |
| `address_invalid` | the address of a local server is not an http address | |
| `no_answer` | the local server doesn't answer | |
| `not_compatible` | it answers, but is no OpenAI-compatible server | |
| `model_choose` | it has several models (or none), and none is set | `models` |
| `model_unknown` | it doesn't have the model that is set | `models` |
| `key_refused` | the service refused the key, or needs one | |
| `quota` | the account has no credits left | |
| `busy` | the service is busy; try again in a moment | |
| `unavailable` | the service doesn't answer as expected | |
| `refused` | the model gave no translation | |
| `cloudflared_missing` | cloudflared is not on the `PATH` | |
| `quick_config_exists` | a Quick Tunnel can't start while this file exists | `file` |
| `config_unreadable` | the tunnel's config file can't be read | `file` |
| `config_invalid` | it isn't valid, or names no tunnel | `file` |
| `config_no_address` | it has no hostname | `file`, `port` |
| `config_port` | its hostname leads to another port | `file`, `service`, `port` |
| `credentials_missing` | the tunnel's credentials file isn't there | `file`, `credentials` |
| `port_in_use` | another program uses the port | `port` |

## Test the settings

`--check` tests everything that the other options choose, prints one `CHECK_JSON` line per part and exits with 0, or with 2 if
something doesn't work. `--check stt`, `--check translator` and `--check tunnel` test one part. The check of a translator translates one
word, which a cloud service charges. For the tunnel, only the settings are checked; nothing becomes public.

## Stop

With `--stop-when-stdin-closes`, close the program's standard input. It says goodbye to the phones, ends cloudflared and exits with 0
within a few seconds. The same happens if your program ends unexpectedly. This works the same on macOS, Windows and Linux; signals don't.
Ctrl-C also stops it, as does SIGTERM on macOS and Linux.

Exit codes: 0 normal, 2 a problem with the settings, 1 anything unexpected.

## Is it running?

`GET <address>/api/healthz` answers `{"ok": true, "version": "<x.y.z>"}`, on this computer and through a tunnel. It reveals nothing about the
session.
