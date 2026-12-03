#!/bin/bash
# ARK のインストール。
#
# ターミナルに次の1行を貼って Enter：
#   curl -fsSL https://raw.githubusercontent.com/lazy-hack/ARK-install/main/install.sh | bash
#
# することは次のとおりです。
#   1. この Mac を確認する（macOS 13 以降）
#   2. 販売元から届いたアクティベートコードを聞き、販売元に確かめてから ARK を ~/ARK にダウンロードする
#      （送るのは、コードと、この Mac の識別番号を元に戻せない形にしたものだけ）
#   3. uv（ARK が使う Python の道具）がこの Mac になければ、公式の方法で入れる
#   4. 準備する（scripts/ark.sh setup。「アプリケーション」に ARK を作る）
#   5. 会話する AI を選ぶ：無料の AI（FreeLLMAPI。ARK が入れて設定する）か、Claude（Claude Code を入れてログイン）
#   6. 起動して、アクティベートし、ブラウザで画面を開く
# sudo は使いません。Mac のパスワードも聞きません。
set -euo pipefail

DEST="${ARK_DIR:-$HOME/ARK}"
# 販売元のアクティベートの確認先と、その返事を確かめる公開鍵（配布用の一式を作るときに入る）。
ACTIVATION_URL="https://script.google.com/macros/s/AKfycbyiMGoinDyAgAs0LhBvZWiHO4uxxc8pU10o4YPYOO6Ci1qa4Bz9bdhY1Mur14TUq4_s_w/exec"
ACTIVATION_KEY_B64="LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQklqQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FROEFNSUlCQ2dLQ0FRRUF0d0doVUlpc1JqOHRFL2VvWldiMApoQU5JR3lIOGVxTzN4NzlYWjNveFgvS1RHSXRXSkl5R3dUUGVHdXF0dUlod0x5TWVsZmgzQzJjeG81M3JDTFJYCkNmZHN3blpsdHlJdlRoMVdsOHJjcVZYM0RRYm0rVWNnTTBwQ21kZjcvSG53WEQ5QWdwOEJvL204NjFHV050TjAKdVVyMUZiUEg2TjZZOGNnR3V2UFErb1k4LzNuTjdJVUtXeGhPckU1Q2JobG9tZk9PVWl0bnJuWmVNMnJXeWRaaApZVGNmdWlaSi9xZmJlN3RRYU5rTzhLL0ZhYlVTVDQ0c2FRUUVQU1c1OXkvSmRzTDAvTzhSY29MR1ZBU1A5bk9lCk5pRlFWZXBrbG1ENEttT05ENEl0ODYxWGthL1hJQTVBRWpMMTRVWnorZ3MyUWpqb0w2RzJ4bzFMWDdxUE95OHgKNlFJREFRQUIKLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCgo="
export PATH="$HOME/.local/bin:$PATH"

say() { printf '\n\033[1mARK:\033[0m %s\n' "$*"; }
die() { printf '\nARK: %s\n' "$*" >&2; exit 1; }

# The script arrives on stdin (curl | bash): questions are read from the terminal.
read_tty() {
  local answer=""
  if [ -r /dev/tty ]; then
    printf '%s ' "$1" > /dev/tty
    read -r answer < /dev/tty || answer=""
  fi
  printf '%s' "$answer"
}
ask() {
  local answer
  answer="$(read_tty "$1 [y/N]")"
  [ "$answer" = "y" ] || [ "$answer" = "Y" ] || [ "$answer" = "yes" ] || [ "$answer" = "はい" ]
}

# --- the same as in scripts/ark.sh: download ARK with the activation code -----------------------
device_id() {
  local uuid
  uuid="$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice | sed -n 's/.*"IOPlatformUUID" = "\([0-9A-Fa-f-]\{36\}\)".*/\1/p' | tr 'a-f' 'A-F')"
  [ -n "$uuid" ] || return 1
  printf 'ARK-device:%s' "$uuid" | shasum -a 256 | cut -c1-32
}

normalize_code() {
  local plain
  plain="$(printf '%s' "$1" | tr 'a-z' 'A-Z' | tr -d ' \t\r\n-')"
  plain="${plain#ARK}"
  [[ "$plain" =~ ^[0-9A-Z]{20}$ ]] || return 1
  printf 'ARK-%s-%s-%s-%s' "${plain:0:5}" "${plain:5:5}" "${plain:10:5}" "${plain:15:5}"
}

download_with_code() {
  local url="$1" pub="$2" code="$3" out="$4" tmp device nonce result link
  tmp="$(mktemp -d)"
  device="$(device_id)" || die "この Mac の識別番号を読めませんでした。"
  nonce="$(/usr/bin/openssl rand -hex 16)"
  curl -fsSL --proto '=https' --proto-redir '=https' --max-time 90 -H 'Content-Type: application/json' \
    --data "{\"action\":\"download\",\"code\":\"$code\",\"device\":\"$device\",\"nonce\":\"$nonce\"}" \
    "$url" -o "$tmp/answer.json" \
    || die "販売元の確認先につながりませんでした。インターネットの接続を確かめて、もう一度試してください。"
  printf '%s' "$(plutil -extract payload raw -o - "$tmp/answer.json" 2>/dev/null)" > "$tmp/payload"
  plutil -extract signature raw -o - "$tmp/answer.json" 2>/dev/null | base64 -D > "$tmp/signature" 2>/dev/null || true
  /usr/bin/openssl dgst -sha256 -verify "$pub" -signature "$tmp/signature" "$tmp/payload" >/dev/null 2>&1 \
    || die "販売元の確認先の返事が本物か確かめられませんでした。中止しました。"
  answer() { plutil -extract "$1" raw -o - "$tmp/payload" 2>/dev/null || true; }
  [ "$(answer action)" = "download" ] && [ "$(answer nonce)" = "$nonce" ] && [ "$(answer device)" = "$device" ] \
    && [ "$(answer code_hash)" = "$(printf '%s' "$code" | shasum -a 256 | cut -d' ' -f1)" ] \
    || die "販売元の確認先の返事が、この問い合わせへの返事ではありません。中止しました。"
  result="$(answer result)"
  case "$result" in
    active) ;;
    invalid_code) die "このアクティベートコードは見つかりません。届いたコードをもう一度確かめてください。" ;;
    disabled) die "このアクティベートコードは無効になっています。販売元に問い合わせてください。" ;;
    other_device) die "このアクティベートコードは、ほかの Mac で使われています。1つのコードは1台の Mac でだけ使えます。" ;;
    unavailable) die "今はダウンロードできません。しばらく待ってから試し、直らなければ販売元に問い合わせてください。" ;;
    *) die "ダウンロードできませんでした（$result）。販売元に問い合わせてください。" ;;
  esac
  link="$(answer url)"
  case "$link" in https://codeload.github.com/*) ;; *) die "ダウンロード先が正しくありません。中止しました。" ;; esac
  curl -fsSL --proto '=https' --proto-redir '=https' --max-time 600 "$link" -o "$out" \
    || die "ARK をダウンロードできませんでした。もう一度試してください。"
  rm -rf "$tmp"
}

# ARK's own API on this Mac (after it started).
ark_api() {
  local port
  port="$(grep -E '^PORT=' "$DEST/.env" | tail -1 | cut -d= -f2)"
  curl -fsS --max-time 120 -X "$1" -H 'Content-Type: application/json' ${3:+--data "$3"} "http://127.0.0.1:${port:-8000}$2"
}

# 1. この Mac
[ "$(uname)" = "Darwin" ] || die "ARK は Mac 用です。"
major="$(sw_vers -productVersion | cut -d. -f1)"
[ "$major" -ge 13 ] || die "macOS 13 以降が必要です（この Mac は $(sw_vers -productVersion)）。"
case "$DEST" in
  "$HOME/Documents"*|"$HOME/Desktop"*|"$HOME/Library/Mobile Documents"*)
    die "書類・デスクトップ・iCloud Drive の中には入れられません（同期でファイルが壊れやすいため）。" ;;
esac

if [ -x "$DEST/scripts/ark.sh" ]; then
  say "ARK はすでに入っています。最新版に更新します（データと設定は残ります）。"
  "$DEST/scripts/ark.sh" update
  "$DEST/scripts/ark.sh" start
  exit 0
fi

say "ARK をこの Mac（${DEST}）に入れます。10〜15分ほどかかります。"
echo "  - 販売元から届いたアクティベートコードを使います"
echo "  - 足りない道具があれば、この Mac の中に入れます（Mac のパスワードは聞きません）"
echo "  - 最後にブラウザで ARK の画面が開きます"
if [ "$(uname -m)" != "arm64" ]; then
  echo "  - この Mac（Intel）では、声の聞き取りは使えません。文字の会話は使えます"
fi
ask "続けますか？" || die "やめました。"

# 2. アクティベートコード → ダウンロード
[ ! -e "$DEST" ] || [ -z "$(ls -A "$DEST" 2>/dev/null)" ] || die "$DEST に別のファイルがあります。空にするか、ARK_DIR=別の場所 で指定してください。"
code=""
for _ in 1 2 3; do
  if code="$(normalize_code "$(read_tty "アクティベートコード（ARK- で始まるもの）を貼って Enter：")")"; then break; fi
  echo "  コードの形が違います（例：ARK-ABCDE-12345-FGHIJ-67890）。もう一度貼ってください。"
  code=""
done
[ -n "$code" ] || die "アクティベートコードを確かめられませんでした。販売元からのメールを確かめてください。"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
printf '%s' "$ACTIVATION_KEY_B64" | base64 -D > "$work/public.pem"
say "コードを確かめて、ARK をダウンロードしています…"
download_with_code "$ACTIVATION_URL" "$work/public.pem" "$code" "$work/ark.tar.gz"
mkdir -p "$DEST"
tar -xzf "$work/ark.tar.gz" -C "$DEST" --strip-components=1
[ -f "$DEST/scripts/ark.sh" ] && [ -f "$DEST/pyproject.toml" ] || die "ダウンロードしたものが ARK ではないようです。"

# 3. uv（すでにこの Mac にあれば、それを使う）
for found in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv; do
  if ! command -v uv >/dev/null 2>&1 && [ -x "$found" ]; then export PATH="$(dirname "$found"):$PATH"; fi
done
if ! command -v uv >/dev/null 2>&1; then
  say "ARK が使う Python の道具（uv）を、公式の方法（https://astral.sh/uv）で入れています…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  command -v uv >/dev/null 2>&1 || die "uv を入れられませんでした。"
fi

# 4. 準備
say "ARK の準備をしています（数分かかります）…"
"$DEST/scripts/ark.sh" setup

# 5. 会話する AI
say "ARK で会話する AI を選んでください。"
echo "  1. 無料の AI（おすすめ。Google のアカウントがあれば使えます）"
echo "     話した内容（記憶や、読ませたファイルの中身も）は、無料の AI サービス（Google など）に送られ、学習に使われることがあります。"
echo "     秘密や個人情報は話さないでください。混んでいると、答えに時間がかかることがあります。"
echo "  2. Claude（Claude の Pro 以上のプランを契約している人。答えの質が高く、Web 検索もできます）"
choice=""
while [ "$choice" != "1" ] && [ "$choice" != "2" ]; do
  choice="$(read_tty "1 か 2 を入れて Enter：")"
  [ -r /dev/tty ] || choice=1
done
if [ "$choice" = "2" ]; then
  if ! command -v claude >/dev/null 2>&1; then
    say "Claude Code（Claude を動かす公式の道具）を、公式の方法（https://claude.ai/install.sh）で入れています…"
    curl -fsSL https://claude.ai/install.sh | bash
    command -v claude >/dev/null 2>&1 || die "Claude Code を入れられませんでした。"
  fi
  if ! claude auth status 2>/dev/null | grep -q '"loggedIn": *true'; then
    say "Claude にログインします。ブラウザが開くので、Claude のアカウントでログインして「承認」を押してください。"
    claude auth login --claudeai < /dev/tty || die "Claude にログインできませんでした。もう一度このインストールを実行してください。"
  fi
else
  say "無料の AI につなぐ道具（FreeLLMAPI）を入れています（5〜10分かかります）…"
  "$DEST/scripts/ark.sh" freellmapi install >/dev/null || die "FreeLLMAPI を入れられませんでした。"
fi

# 6. 起動・アクティベート（画面は最後に開く）
ARK_NO_OPEN=1 "$DEST/scripts/ark.sh" start >/dev/null
if ark_api POST /api/activation "{\"code\":\"$code\"}" >/dev/null 2>&1; then
  say "アクティベートしました。"
else
  say "アクティベートは、ARK の画面の「設定」で、もう一度コードを入れてください。"
fi
if [ "$choice" = "1" ]; then
  # The user chose the free AI above, after the explanation (the same consent as in the setup screen).
  if ark_api POST /api/freellmapi/connect "{}" >/dev/null 2>&1 \
    && ark_api PUT /api/profile '{"ai_provider":"freellmapi","ai_provider_consent":true}' >/dev/null 2>&1; then
    say "無料の AI の準備ができました。最後に、ARK の画面で Google のキーを1つ入れます（画面に手順が出ます）。"
  else
    say "無料の AI の準備は、ARK の画面の「設定」→「会話する AI」で続けてください。"
  fi
fi
"$DEST/scripts/ark.sh" start >/dev/null  # ARK is already running: this opens the screen
say "インストールが終わりました。ブラウザで ARK の画面を開きました。"
echo "  - ブラウザの ARK の画面で、名前などを選んでください"
echo "  - 次からは、Launchpad（または Finder の「アプリケーション」）の「ARK」を開くだけです"
