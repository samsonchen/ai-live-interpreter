# 用 Qwen3-ASR 架設本機語音辨識

[English](local-qwen3-asr.md)

這份說明會把一台有 NVIDIA 顯示卡的電腦變成語音辨識伺服器。之後語音就在自己的電腦上辨識，不需要雲端辨識服務，也沒有按小時計算的費用。

> **目前狀態：** 步驟 2 到 5 已經在執行 Linux 的 NVIDIA DGX Spark 上測試過。Windows、獨立顯示卡和步驟 6 還沒有測試。

## 需要準備什麼

- 一台有 **NVIDIA 顯示卡**的電腦，系統是 **Linux**，或是 **Windows 加上 WSL**。伺服器程式 vLLM 不能直接在 Windows 上執行；這份說明也不包含在 Mac 上架設伺服器。
- **記憶體：** DGX Spark 的顯示晶片和電腦共用記憶體，1.7B 模型請至少保留 15 GB 可用，0.6B 模型至少 12 GB。獨立顯示卡估計需要 8 GB 可用，這一項我們還沒有測試。
- 約 30 GB 的可用磁碟空間，第一次啟動時需要網路。

ai-live-interpreter 可以在這台電腦上執行，也可以在同一個網路裡的另一台電腦上執行，例如 Mac。

| 模型 | 什麼時候選它 |
|---|---|
| `Qwen/Qwen3-ASR-1.7B` | 一般情況。比較準確。 |
| `Qwen/Qwen3-ASR-0.6B` | 記憶體不足時。速度較快，但在我們的測試中，日文的錯誤明顯較多。 |

兩個模型都支援中文、日文、英文、韓文、印尼文、越南文、西班牙文和德文。

## 1. 準備電腦

**Linux：** 用系統提供的方式安裝目前的 NVIDIA 驅動程式，然後重新開機。

**Windows：** 在 Windows 裡安裝目前的 NVIDIA 驅動程式，不要裝在 WSL 裡。接著以系統管理員身分開啟 PowerShell：

```powershell
wsl --install -d Ubuntu
```

如果系統要求，請重新開機，再從「開始」功能表開啟 **Ubuntu**。接下來的步驟都在這個視窗裡做。

確認系統看得到顯示卡：

```bash
nvidia-smi
```

畫面上應該會有顯示卡的名稱。如果沒有，請先處理好驅動程式再繼續。在 DGX Spark 上，記憶體會顯示 `Not Supported`，這是正常的，請用 `free -g` 查看可用的記憶體。

## 2. 安裝 vLLM

```bash
sudo apt update && sudo apt install -y curl openssl
curl -LsSf https://astral.sh/uv/install.sh | sh
```

關掉終端機再重新開啟，系統才找得到 `uv`。接著執行：

```bash
mkdir -p ~/qwen3-asr && cd ~/qwen3-asr
uv venv --python 3.12 --seed --managed-python
source .venv/bin/activate
uv pip install "vllm[audio]" --torch-backend=auto
vllm download-kernels
```

`[audio]` 不能省略，少了它，伺服器無法讀取聲音。網路速度快的話，這一步大約需要 5 分鐘。

## 3. 建立金鑰

金鑰可以避免網路上的其他人使用這台伺服器。下面的指令會產生一組金鑰，存進只有你能讀取的檔案，而且不會顯示在畫面上：

```bash
cd ~/qwen3-asr
(umask 077; KEY=$(openssl rand -hex 32); echo "VLLM_API_KEY=$KEY" > server.env; echo "Authorization: Bearer $KEY" > auth-header.txt)
```

不要把這兩個檔案放進 Git 儲存庫，也不要把金鑰直接打在指令裡。

## 4. 啟動伺服器

建立啟動檔：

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
  --gpu-memory-utilization "${ASR_MEM:-0.5}" \
  --max-model-len 4096 \
  --max-num-seqs 16
EOF
chmod +x ~/qwen3-asr/start.sh
```

啟動伺服器。

- **獨立顯示卡：**

  ```bash
  ~/qwen3-asr/start.sh
  ```

  這樣 vLLM 會使用顯示卡一半的記憶體，其餘留給翻譯模型。如果顯示卡只有 8 GB，請改用 `ASR_MEM=0.8 ~/qwen3-asr/start.sh` 啟動。

- **DGX Spark，或其他顯示晶片和電腦共用記憶體的機器：**

  ```bash
  ASR_MEM=0.10 ~/qwen3-asr/start.sh
  ```

  這個數字是占**全部**記憶體的比例，包含其他程式已經用掉的部分，所以設得太大可能會讓整台電腦的記憶體不足。請先用 `free -g` 確認。一次只啟動一個模型伺服器，也不要在下載大型檔案時啟動，因為 vLLM 可能會把那些記憶體也算進去。

第一次啟動會下載模型，需要比較久；之後大約一分鐘。看到 `Application startup complete` 就表示準備好了。請讓這個視窗開著。要停止伺服器時，按 **Ctrl+C**。

## 5. 在同一台電腦上測試

開啟第二個終端機（Windows 請開第二個 Ubuntu 視窗）。

```bash
cd ~/qwen3-asr
curl -sS -H @auth-header.txt http://127.0.0.1:8001/v1/models
```

回應裡應該有 `Qwen/Qwen3-ASR-1.7B`。接著用 Qwen 的英文範例試試看：

```bash
curl -fL -o sample.wav https://qianwen-res.oss-cn-beijing.aliyuncs.com/Qwen3-ASR-Repo/asr_en.wav
time curl -sS -H @auth-header.txt \
  -F file=@sample.wav -F model=Qwen/Qwen3-ASR-1.7B -F language=en \
  http://127.0.0.1:8001/v1/audio/transcriptions
```

回應的 `text` 就是錄音裡說的話。請執行兩次，因為第一次通常比較慢。然後用自己的 WAV 錄音，搭配 `language=zh` 或 `language=ja` 試試看。中文結果可能是簡體字，這是正常的，ai-live-interpreter 會轉成繁體中文。

## 6. 讓另一台電腦使用

如果 ai-live-interpreter 就在這台電腦上執行，請跳過這一步。

**只在你信任的網路上這樣做。** 這個連線沒有加密，同一個網路上的人可能讀到聲音和金鑰。絕對不要把這個連接埠開放到網際網路。

1. 先停止伺服器，再用下面的方式啟動，讓它接受其他電腦的連線：

   ```bash
   ASR_HOST=0.0.0.0 ~/qwen3-asr/start.sh
   ```

   如果步驟 4 用了 `ASR_MEM`，這裡也要加在前面。

2. 開放連接埠，而且只開放給執行 ai-live-interpreter 的電腦。請把 `192.168.1.10` 換成那台電腦的位址。

   **使用 ufw 的 Linux：**

   ```bash
   sudo ufw allow from 192.168.1.10 to any port 8001 proto tcp
   ```

   **Windows：** 在你的 Windows 使用者資料夾裡，建立或編輯 `.wslconfig` 檔案：

   ```ini
   [wsl2]
   networkingMode=mirrored
   ```

   然後以系統管理員身分在 PowerShell 執行：

   ```powershell
   wsl --shutdown
   New-NetFirewallHyperVRule -Name "Qwen3ASR" -DisplayName "Qwen3-ASR" -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 8001 -RemoteAddresses 192.168.1.10
   ```

   重新開啟 Ubuntu，再執行一次上面的啟動指令。

3. 查出這台伺服器的位址：Linux 用 `hostname -I`，Windows 用 `ipconfig`。

4. 在另一台電腦上執行，把 `192.168.1.20` 換成剛才查到的位址：

   ```bash
   curl -sS -o /dev/null -w "%{http_code}\n" http://192.168.1.20:8001/v1/models
   ```

   這裡出現 `401` 才是對的：表示連得到伺服器，而且沒有金鑰就會被拒絕。

## 7. 連接 ai-live-interpreter

把下面幾行放進 ai-live-interpreter 的 `.env` 檔案。如果在同一台電腦上執行，位址請用 `127.0.0.1`。

```
AI_INTERPRETER_LOCAL_STT_BASE_URL=http://192.168.1.20:8001/v1
AI_INTERPRETER_LOCAL_STT_MODEL=Qwen/Qwen3-ASR-1.7B
AI_INTERPRETER_LOCAL_STT_API_KEY=
```

最後一行的值，請在伺服器那台電腦上用編輯器開啟 `server.env`，複製 `VLLM_API_KEY=` 後面的內容。Git 會忽略 `.env`，所以金鑰不會被公開。

然後用 `--stt local` 啟動 ai-live-interpreter，翻譯仍由 Claude 負責。如果翻譯也要用自己的伺服器，請看
[Your own models](../README.md#your-own-models)（英文）。

## 遇到問題時

| 問題 | 處理方式 |
|---|---|
| 找不到 `nvidia-smi`，或沒有顯示顯示卡 | 重新安裝 NVIDIA 驅動程式並重新開機。Windows 請裝在 Windows 裡，再執行 `wsl --shutdown`。 |
| 伺服器說 NVIDIA 驅動程式太舊 | 安裝目前的驅動程式。 |
| 出現 `the provided PTX was compiled with an unsupported toolchain` | 在 `start.sh` 的 `--max-num-seqs 16` 後面加上空格和 `\`，再加入這兩行：`--attention-backend FLASHINFER \` 和 `--mm-encoder-attn-backend TORCH_SDPA`。我們的 DGX Spark 需要這樣設定。 |
| 出現 `CUDA out of memory` 或 `No available memory for the cache blocks` | 關掉其他使用顯示卡的程式。如果還有可用記憶體，用稍大的 `ASR_MEM` 啟動；否則改用 `Qwen/Qwen3-ASR-0.6B`。 |
| 出現缺少聲音函式庫的錯誤 | 在環境啟用的狀態下，再執行一次 `uv pip install "vllm[audio]" --torch-backend=auto`。 |
| 步驟 5 出現 `401` 或 `Unauthorized` | 確認是在 `~/qwen3-asr` 裡執行。如果重新產生過金鑰，請重新啟動伺服器。 |
| 出現 `The model ... does not exist` | 模型名稱必須和 `start.sh` 裡的完全相同。 |
| 步驟 5 正常，但另一台電腦連不上 | 確認啟動時有加上 `ASR_HOST=0.0.0.0`，再檢查防火牆和位址。 |
| 沒有人說話卻出現文字 | 辨識模型可能會在安靜時編出文字。ai-live-interpreter 的設計是不送出安靜的片段。 |

## 資料來源

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR)
- [vLLM 安裝說明](https://docs.vllm.ai/en/latest/getting_started/installation/gpu.html)
- [vLLM 語音轉文字](https://docs.vllm.ai/en/latest/serving/online_serving/speech_to_text/)
- [WSL 網路說明](https://learn.microsoft.com/en-us/windows/wsl/networking)
