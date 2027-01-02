#!/bin/bash
# Messages follow the system language: any Chinese setting shows Traditional Chinese, anything else English.
cd "$(dirname "$0")" || exit 1
case "$(defaults read -g AppleLanguages 2>/dev/null | sed -n '2p' | tr -d ' ",')" in
  zh*)
    export AI_LIVE_INTERPRETER_CONSOLE_LANG="zh-TW"
    M_INSTALL="正在為這個使用者安裝 uv。只有第一次需要，而且要連上網路。"
    M_NO_UV="無法安裝 uv。請檢查網路連線，再重新啟動。"
    M_START="啟動中。第一次啟動會安裝 Python 和套件，需要幾分鐘。"
    M_FAILED="程式因錯誤而停止。請看上面的訊息，再按 Enter 關閉。"
    ;;
  *)
    export AI_LIVE_INTERPRETER_CONSOLE_LANG="en"
    M_INSTALL="Installing uv for this user. This happens only once and needs the internet."
    M_NO_UV="uv could not be installed. Check the internet connection, then start again."
    M_START="Starting. The first start installs Python and the packages and takes a few minutes."
    M_FAILED="It stopped with an error. Read the messages above, then press Enter to close."
    ;;
esac

UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
if [ ! -x "$UV" ]; then
  echo "$M_INSTALL"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  if [ ! -x "$UV" ]; then
    echo
    read -r -p "$M_NO_UV "
    exit 1
  fi
fi

echo "$M_START"
echo
"$UV" run --python 3.13 --frozen --no-dev --project app/console ai-live-interpreter-console "$@"
status=$?
if [ "$status" -ne 0 ]; then
  echo
  read -r -p "$M_FAILED "
fi
exit "$status"
