# 快速入門

有圖片的版本：[samsonchen.github.io/ai-live-interpreter/zh-tw](https://samsonchen.github.io/ai-live-interpreter/zh-tw/quick-start.html)

## 需要準備

- 一台可以上網的 Mac 或 Windows 電腦。
- 語音辨識用的 [ElevenLabs API 金鑰](https://elevenlabs.io/app/settings/api-keys)，和翻譯用的
  [Claude API 金鑰](https://platform.claude.com/settings/keys)。大家說話時，這兩項服務都會產生費用。在您自己的伺服器上執行的部分不需要金鑰。
- 每個人一支手機。每個人選擇自己的語言，然後說話。

## 1. 啟動主控台

解壓縮檔案，然後開啟資料夾。

- **Mac：** 按兩下 **AI Live Interpreter**，如果 macOS 詢問，請選擇 **打開**。
- **Windows：** 按兩下 **Start AI Live Interpreter.bat**。如果 Windows 表示已保護您的電腦，請選擇 **其他資訊**，再選擇 **仍要執行**。

第一次啟動會安裝需要的程式，要花幾分鐘。接著瀏覽器會開啟一個頁面。請讓另一個視窗保持開啟。

## 2. 填入金鑰

在頁面上選擇 **設定**，貼上每一把金鑰，然後選擇 **儲存並測試**。

## 3. 開始活動

1. 選擇 **活動**。如果需要 cloudflared，請選擇 **下載 cloudflared**。
2. 選擇 **開始活動**。在 Windows 上，如果出現防火牆視窗，請選擇 **允許**。
3. 等到手機用的連結準備好，再選擇 **開啟主持頁面**。
4. 請大家掃描 QR code、選擇語言、輸入名字，然後開啟麥克風。

結束時，選擇 **停止活動**，再關閉另一個視窗。

## 手機如何加入

在 **設定** 中選擇：

- **臨時網址：** 任何網路都能用，每次的網址都不同。供試用。
- **我自己的網址：** 網址固定不變，中斷後手機會自動重新連線。需要在 Cloudflare 上有網域：
  [設定方式](https://samsonchen.github.io/ai-live-interpreter/zh-tw/quick-start.html#own-address)。拿到的是 zip 檔？請按 **匯入 zip 檔…**。
- **只在同一個網路：** 不需要 tunnel，但每支手機的瀏覽器會先顯示警告。

## 如果無法使用

- 頁面會說明問題和處理方式。
- **沒有人使用的手機請靜音。** 背景噪音也會產生費用。
- **同一個網路上的手機無法開啟連結（Windows）：** 防火牆在這個網路上封鎖了 Python。請改用臨時網址，或在 **Windows 安全性 > 防火牆與網路保護 >
  允許應用程式通過防火牆** 中允許 Python。
- **意外停止：** 選擇 **設定 > 開啟資料夾**，再開啟 `logs`。`core.log` 會說明原因，裡面沒有金鑰、姓名或說話內容。
