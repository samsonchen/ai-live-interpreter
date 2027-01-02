# AI Live Interpreter Console

Settings, start and stop of [ai-live-interpreter](../README.md) on a page in the browser, without a terminal. For macOS and Windows, in
English and Traditional Chinese.

- [Quick start with pictures](https://samsonchen.github.io/ai-live-interpreter/quick-start.html)
  ([繁體中文](https://samsonchen.github.io/ai-live-interpreter/zh-tw/quick-start.html))
- [Quick start](docs/quick-start.md) ([繁體中文](docs/quick-start.zh-TW.md))

From the source code:

```bash
uv run --project console ai-live-interpreter-console
```

`--data-dir FOLDER` uses another folder for settings and keys, `--port` another port for the page (normally 8400), and `--no-browser`
doesn't open it.

Settings and keys are kept in `~/Library/Application Support/ai-live-interpreter-console` on macOS and
`%APPDATA%\ai-live-interpreter-console` on Windows. The page never shows a saved key again, and it answers only on this computer.
The Mac app copies the program into its data folder and runs it there. The start file for Windows installs the packages in `%LOCALAPPDATA%\ai-live-interpreter-console`, because paths there stay short.

## Development

```bash
uv run --directory console pytest
uv run --directory console --with playwright tools/ui_check.py --shots /tmp/shots   # the page in a real Chrome
uv run --directory console python tools/release.py --build-only                       # the zips, from the last commit
```

Console starts the interpreter as a separate process and reads its [status lines](../docs/for-ai-agents.md). It contains no interpreting
logic, and nothing outside this folder depends on it.
