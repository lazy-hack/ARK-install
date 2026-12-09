# ARK

Mac と Windows で動く、あなた専用の AI アシスタントです。声や文字で話しかけると、AI が考えて答え、調べものをしたり、決めたフォルダの中で資料や作業の仕組みを作ったりします。

- 考える AI は、**無料の AI**（Google などの無料枠。ARK が設定します）か、**Claude**（Claude の Pro 以上のプラン）から選べます。
- 声の聞き取りと読み上げは PC の中で行います。音声は外に送りません（Apple シリコンの Mac と Windows。Windows の声には、Microsoft の「Visual C++ 再頒布可能パッケージ」が要ります）。
- 手を2回たたく・指を鳴らす・名前で呼ぶと話しかけられます（声を使えるとき）。「スワイプ」と言うと画面が切り替わります。
- カメラで両手を使って操作できます（つまむとクリック。何もないところを長くつまむと小さなウィンドウを開け、両手で大きさを変えられます）。
- ARK が作業フォルダに作ったファイルは、画面の「ファイル」から中身を見られます（文字のファイル・画像・PDF）。

## 必要なもの

- 販売元から届いた**アクティベートコード**（`ARK-` で始まるもの）
- macOS 13 以降の Mac（声の聞き取りは Apple シリコンの Mac のみ）、または Windows 10（1809 以降）／11 の Intel・AMD の PC
- 無料の AI を使う人：Google のアカウント（Gmail を使っていれば、それで大丈夫です）
- Claude を使う人：Claude の Pro 以上のプラン

## インストール

1. Mac：キーボードの「⌘（command）」と「スペース」を一緒に押し、「ターミナル」と打って Enter を押します。
   Windows：キーボードの「Windows」キーを押し、「PowerShell」と打って Enter を押します（「管理者として実行」は選ばない）。
2. 次の1行をコピーして貼り（Mac は ⌘V、Windows は Ctrl＋V か右クリック）、Enter を押します。

Mac：
```
curl -fsSL https://raw.githubusercontent.com/lazy-hack/ARK-install/main/install.sh | bash
```
Windows：
```
irm https://raw.githubusercontent.com/lazy-hack/ARK-install/main/install.ps1 | iex
```

3. 画面の質問に答えます。
   - 「続けますか？」→ `y` を押して Enter
   - 「アクティベートコードを貼って Enter」→ 販売元からのメールのコードを貼って Enter
   - 「1 か 2 を入れて Enter」→ 無料の AI なら `1`、Claude なら `2`（`2` のときはブラウザで Claude にログインして「承認」）
4. 10〜15分待つと、ブラウザで ARK の画面が開きます。名前などを選んでください。無料の AI を選んだ人は、画面の手順で Google のキーを1つ入れます。

PC のパスワードは聞かれません。無料の AI では、送った内容が学習に使われることがあります。秘密や個人情報は話さないでください。

## アクティベート

- 1つのコードは1台の PC でだけ使えます。PC を買い替えたときは販売元に連絡してください。
- 月に1回、インターネットで有効か確認します。つながらなくても、その月の7日までは使えます。
- 確認のときに送るのは、コードとこの PC の識別番号（元に戻せない形にしたもの）だけです。
- 止まったときは、新しいコードを受け取って、設定画面で入れ直してください。作業フォルダや記憶は消えません。

## 使い方

- 起動：Mac は Launchpad（または Finder の「アプリケーション」）の「ARK」、Windows はスタートメニューかデスクトップの「ARK」を開く
- 止める・更新する：Mac はターミナルで `~/ARK/scripts/ark.sh stop`・`~/ARK/scripts/ark.sh update`、Windows は PowerShell で `~\ARK\scripts\ark.cmd stop`・`~\ARK\scripts\ark.cmd update`（Claude Code がある人は「ARK を止めて」「ARK を更新して」と頼めます）
