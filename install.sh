#!/bin/bash
# ARK のインストール（Mac）。Windows は install.ps1。
#
# ターミナルに次の1行を貼って Enter：
#   curl -fsSL https://raw.githubusercontent.com/lazy-hack/ARK-install/main/install.sh | bash
#
# この入口がすることは2つだけです。
#   1. uv（ARK が使う Python の道具）がこの Mac になければ、公式の方法（https://astral.sh/uv）で入れる
#   2. インストーラー本体（同じ場所の ark.py）をダウンロードして動かす
# ark.py は、アクティベートコードを聞き、販売元に確かめてから ARK を ~/ARK にダウンロードして準備し、
# 会話する AI（無料の AI か Claude）を用意して、ブラウザで画面を開きます。
# sudo は使いません。Mac のパスワードも聞きません。
set -euo pipefail

INSTALLER="lazy-hack/ARK-install"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

die() { printf '\nARK: %s\n' "$*" >&2; exit 1; }
[ "$(uname)" = "Darwin" ] || die "この入口は Mac 用です。Windows では install.ps1 を使ってください（INSTALL.md）。"
# The script arrives on stdin (curl | bash): questions are read from the terminal.
[ -r /dev/tty ] || die "ターミナルから実行してください。"

yes_flag=""
if ! command -v uv >/dev/null 2>&1; then
  printf '\nARK: ARK をこの Mac に入れます（10〜15分ほど。最後にブラウザで画面が開きます）。\n'
  echo "  まず、ARK が使う Python の道具（uv）を、公式の方法（https://astral.sh/uv）で入れます。"
  printf '%s ' "続けますか？ [y/N]" > /dev/tty
  read -r answer < /dev/tty || answer=""
  case "$answer" in y|Y|yes|はい) ;; *) die "やめました。" ;; esac
  curl -LsSf https://astral.sh/uv/install.sh | sh
  command -v uv >/dev/null 2>&1 || die "uv を入れられませんでした。"
  yes_flag="--yes"
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
curl -fsSL --proto '=https' "https://raw.githubusercontent.com/$INSTALLER/main/ark.py" -o "$work/ark.py" \
  || die "インストーラーをダウンロードできませんでした。インターネットの接続を確かめて、もう一度試してください。"
cd "$work"
uv run --no-project --quiet --python ">=3.12" python "$work/ark.py" install $yes_flag < /dev/tty
