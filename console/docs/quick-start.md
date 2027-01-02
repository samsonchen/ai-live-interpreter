# Quick start

With pictures: [samsonchen.github.io/ai-live-interpreter](https://samsonchen.github.io/ai-live-interpreter/quick-start.html)

## What you need

- A Mac or a Windows PC with an internet connection.
- An [ElevenLabs API key](https://elevenlabs.io/app/settings/api-keys) for speech recognition and a
  [Claude API key](https://platform.claude.com/settings/keys) for translation. Both services cost money while people talk. You don't need a
  key for a part that runs on your own server.
- A phone for each person. Each chooses a language and talks.

## 1. Start the console

Unzip the file and open the folder.

- **Mac:** double-click **AI Live Interpreter**, and choose **Open** if macOS asks.
- **Windows:** double-click **Start AI Live Interpreter.bat**. If Windows says that it protected your PC, choose **More info**, then
  **Run anyway**.

The first start installs what it needs and takes a few minutes. Then a page opens in your browser. Keep the other window open.

## 2. Write in your keys

On the page, choose **Settings**. Paste each key and choose **Save and test**.

## 3. Start a session

1. Choose **Session**. If it asks for cloudflared, choose **Download cloudflared**.
2. Choose **Start session**. On Windows, if a firewall window appears, choose **Allow**.
3. Wait until the link for phones is ready, then choose **Open host page**.
4. People scan the QR code, choose their language, write their name, and turn on the microphone.

When you are done, choose **Stop session**, then close the other window.

## How phones join

You choose this in **Settings**:

- **Temporary address:** works on any network. The address is new each time. For trying out.
- **My own address:** always the same, and phones come back by themselves after an interruption. Needs a domain on Cloudflare:
  [how to set it up](https://samsonchen.github.io/ai-live-interpreter/quick-start.html#own-address). Got it as a zip? Choose **Import zip…**.
- **Same network only:** needs no tunnel, but each phone's browser shows a warning first.

## If something doesn't work

- The page says what is wrong and what to do.
- **Mute phones that nobody is using.** Background noise costs money, too.
- **Phones on the same network can't open the link (Windows):** the firewall blocks Python on this network. Use the temporary address, or
  allow Python in **Windows Security > Firewall & network protection > Allow an app through firewall**.
- **It stops unexpectedly:** **Settings > Open data folder**, then `logs`. `core.log` says why. It contains no keys, names or spoken words.
