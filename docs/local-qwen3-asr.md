# Set up local speech recognition with Qwen3-ASR

[繁體中文](local-qwen3-asr.zh-TW.md)

This guide turns a computer with an NVIDIA GPU into a speech recognition server. Speech is then recognized on your own
computer, with no cloud recognition service and no cost per hour.

> **Status:** written from the vLLM and Qwen documentation and source code. Nobody has run these steps on a GPU computer
> for this project yet. ai-live-interpreter itself is not built yet either, so step 7 is for later.

## What you need

- A computer with an **NVIDIA GPU**, running **Linux**, or **Windows with WSL**. vLLM, the server program, doesn't run
  directly on Windows, and this guide doesn't cover running the server on a Mac.
- **GPU memory:** the 1.7B model is about 4 GB before working memory. 8 GB free is our estimate, not a published
  requirement.
- About 30 GB of free disk space (also an estimate) and an internet connection for the first start.

ai-live-interpreter can run on this computer or on another one in the same network, such as a Mac.

| Model | Choose it when |
|---|---|
| `Qwen/Qwen3-ASR-1.7B` | Normal choice. More accurate. |
| `Qwen/Qwen3-ASR-0.6B` | The GPU is small, or must also run the translation model. |

Both list Chinese, Japanese, English, Korean, Indonesian, Vietnamese, Spanish and German.

## 1. Prepare the computer

**Linux:** install the current NVIDIA driver from your distribution, then restart.

**Windows:** install the current NVIDIA driver in Windows, not inside WSL. Then open PowerShell as administrator:

```powershell
wsl --install -d Ubuntu
```

Restart if asked, then open **Ubuntu** from the Start menu. Do all the following steps in that window.

Check that the GPU is visible:

```bash
nvidia-smi
```

You should see the GPU's name and its memory. If not, fix the driver before going on.

## 2. Install vLLM

```bash
sudo apt update && sudo apt install -y curl openssl
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Close the terminal and open it again, so that `uv` is found. Then:

```bash
mkdir -p ~/qwen3-asr && cd ~/qwen3-asr
uv venv --python 3.12 --seed --managed-python
source .venv/bin/activate
uv pip install "vllm[audio]" --torch-backend=auto
vllm download-kernels
```

`[audio]` is needed. Without it, the server can't read sound.

## 3. Create a key

The key stops other people on your network from using the server. This makes one and stores it in files that only you
can read, without showing it:

```bash
cd ~/qwen3-asr
(umask 077; KEY=$(openssl rand -hex 32); echo "VLLM_API_KEY=$KEY" > server.env; echo "Authorization: Bearer $KEY" > auth-header.txt)
```

Don't put these files in a Git repository, and don't type the key into a command.

## 4. Start the server

Create the start file:

```bash
cat > ~/qwen3-asr/start.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
cd ~/qwen3-asr
source .venv/bin/activate
set -a; source server.env; set +a
exec vllm serve Qwen/Qwen3-ASR-1.7B \
  --host "${ASR_HOST:-127.0.0.1}" \
  --port 8001 \
  --gpu-memory-utilization 0.5
EOF
chmod +x ~/qwen3-asr/start.sh
```

Start it:

```bash
~/qwen3-asr/start.sh
```

The first start downloads the model, so it takes longer. The server is ready when you see `Application startup complete`.
Leave this window open. To stop the server, press **Ctrl+C**.

`0.5` lets vLLM use half of the GPU's memory and leaves the rest for a translation model. On a GPU with 8 GB, use `0.8`.

## 5. Test it on the same computer

Open a second terminal (on Windows, a second Ubuntu window).

```bash
cd ~/qwen3-asr
curl -sS -H @auth-header.txt http://127.0.0.1:8001/v1/models
```

The answer should contain `Qwen/Qwen3-ASR-1.7B`. Now try Qwen's English sample:

```bash
curl -fL -o sample.wav https://qianwen-res.oss-cn-beijing.aliyuncs.com/Qwen3-ASR-Repo/asr_en.wav
time curl -sS -H @auth-header.txt \
  -F file=@sample.wav -F model=Qwen/Qwen3-ASR-1.7B -F language=en \
  http://127.0.0.1:8001/v1/audio/transcriptions
```

You should get the spoken words as `text`. Run it twice: the first call is often slower. Then try a WAV recording of your
own with `language=zh` or `language=ja`. Chinese may come back in Simplified characters. That is expected:
ai-live-interpreter will convert it to Traditional Chinese.

## 6. Let another computer use it

Skip this step if ai-live-interpreter will run on the same computer.

**Only do this on a network you trust.** The connection is not encrypted, so sound and the key could be read by someone
on the same network. Never open this port to the internet.

1. Stop the server and start it so that it accepts other computers:

   ```bash
   ASR_HOST=0.0.0.0 ~/qwen3-asr/start.sh
   ```

2. Allow the port, only for the computer that runs ai-live-interpreter. Replace `192.168.1.10` with its address.

   **Linux with ufw:**

   ```bash
   sudo ufw allow from 192.168.1.10 to any port 8001 proto tcp
   ```

   **Windows:** create or edit the file `.wslconfig` in your Windows user folder:

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

   Then, in PowerShell as administrator:

   ```powershell
   wsl --shutdown
   New-NetFirewallHyperVRule -Name "Qwen3ASR" -DisplayName "Qwen3-ASR" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8001 -RemoteAddresses 192.168.1.10
   ```

   Open Ubuntu again and repeat the start command above.

3. Find the GPU computer's address: `hostname -I` on Linux, or `ipconfig` on Windows.

4. On the other computer, replace `192.168.1.20` with that address:

   ```bash
   curl -sS -o /dev/null -w "%{http_code}\n" http://192.168.1.20:8001/v1/models
   ```

   `401` is the right answer here: the server was reached, and it refuses calls without the key.

## 7. Connect ai-live-interpreter

Put these lines in the `.env` file of ai-live-interpreter. Use `127.0.0.1` if it runs on the same computer.

```
AI_INTERPRETER_LOCAL_STT_BASE_URL=http://192.168.1.20:8001/v1
AI_INTERPRETER_LOCAL_STT_MODEL=Qwen/Qwen3-ASR-1.7B
AI_INTERPRETER_LOCAL_STT_API_KEY=
```

For the last line, open `server.env` in an editor on the GPU computer and copy the part after `VLLM_API_KEY=`. Git
ignores `.env`, so the key is not published.

Then start ai-live-interpreter with `--stt local`.

## When something goes wrong

| Problem | What to do |
|---|---|
| `nvidia-smi` is not found or shows no GPU | Install the NVIDIA driver again and restart. On Windows, install it in Windows, then run `wsl --shutdown`. |
| The server says the NVIDIA driver is too old | Install the current driver. |
| `CUDA out of memory`, or not enough memory for the cache | Close other programs that use the GPU. Then raise `0.5` in `start.sh` if memory is free, or use `Qwen/Qwen3-ASR-0.6B`. |
| An error about a missing sound library | Run `uv pip install "vllm[audio]" --torch-backend=auto` again, with the environment active. |
| `401` or `Unauthorized` in step 5 | Run the command inside `~/qwen3-asr`. If you made a new key, restart the server. |
| `The model ... does not exist` | The model name must match `start.sh` exactly. |
| Step 5 works, but another computer can't connect | Check that the server was started with `ASR_HOST=0.0.0.0`, then the firewall and the address. |
| Text appears when nobody is speaking | Recognizers can invent words for silence. ai-live-interpreter is designed not to send silence. |

## Sources

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR)
- [vLLM installation](https://docs.vllm.ai/en/latest/getting_started/installation/gpu.html)
- [vLLM speech to text](https://docs.vllm.ai/en/latest/serving/online_serving/speech_to_text/)
- [WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking)
