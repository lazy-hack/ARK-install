# ARK のインストール手順（Claude Code 向け）

この文書は、利用者の PC（Mac または Windows）で ARK をインストールする **Claude Code** のための手順書です。
利用者は次のように頼んでいます。

> ARK をこの PC にインストールしてください。https://github.com/lazy-hack/ARK-install の INSTALL.md の手順に従ってください。

ARK は Mac と Windows で動く個人用の AI アシスタントです。考える部分は、無料の AI（FreeLLMAPI）か、この PC の Claude Code（利用者自身の Claude のプラン）を使います。API キーの契約は不要です。

インストールでは、販売元から届いた**アクティベートコード**を入れる・ブラウザでログインする、といった利用者自身の操作が要ります。そのため **Claude Code は自分で入れず、利用者がターミナル（Windows は PowerShell）で1行を実行するのを案内します。**

## 守ること（必ず守る）

- **管理者権限を使わない**：`sudo` や「管理者として実行」を使わない。パスワードを尋ねない。システムの設定を変えない。
- **個人のファイルを見ない**：書類・デスクトップ・写真・メール・ブラウザのデータ・`~/.ssh` などを開いたり一覧したりしない。
- **アクティベートコードを扱わない**：コードを尋ねたり、代わりに入れたり、ファイルに書いたりしない。コードは利用者が自分で貼る。
- **決まった手順だけを実行する**：この手順書にあるコマンドと、ARK の管理コマンド（Mac は `~/ARK/scripts/ark.sh`、Windows は `~\ARK\scripts\ark.cmd`。以下「管理コマンド」）だけを使う。自分でスクリプトを書いて実行しない。ARK のコードを書き換えない。
- **途中の様子を短く伝える**：利用者はパソコンに詳しくないかもしれない。専門用語を避け、次に押すもの・打つものを1つずつ伝える。

## 手順

### 1. この PC の確認（読むだけ）
Mac：
```sh
sw_vers -productVersion; uname -m; ls -d ~/ARK 2>/dev/null || echo "ARK: なし"
```
Windows（PowerShell）：
```powershell
[Environment]::OSVersion.Version; $env:PROCESSOR_ARCHITECTURE; if (Test-Path ~\ARK) { 'ARK: あり' } else { 'ARK: なし' }
```
- Mac は macOS 13 以降、Windows は Windows 10（ビルド 17763 以降）か 11 でなければ、対応していないことを伝えて止まる。
- Intel の Mac（`uname -m` が `arm64` 以外）では、「声の聞き取りはまだ使えないが、文字の会話は使える」と伝える。
- `ARK` のフォルダがすでにあれば、下の「更新するとき」を提案する。

### 2. 利用者に1行を実行してもらう
次のとおり、1つずつ伝える。

**Mac**
1. 販売元からのメールを開き、アクティベートコード（`ARK-` で始まるもの）があることを確かめる。
2. キーボードの「⌘（command）」と「スペース」を一緒に押し、「ターミナル」と打って Enter（黒か白の窓が開く）。
3. 次の1行をコピーしてターミナルに貼り（⌘V）、Enter。
   ```
   curl -fsSL https://raw.githubusercontent.com/lazy-hack/ARK-install/main/install.sh | bash
   ```

**Windows**
1. 販売元からのメールを開き、アクティベートコード（`ARK-` で始まるもの）があることを確かめる。
2. キーボードの「Windows」キーを押し、「PowerShell」と打って Enter（青か黒の窓が開く。「管理者として実行」は選ばない）。
3. 次の1行をコピーして PowerShell の窓で右クリック（または Ctrl＋V）で貼り、Enter。
   ```
   irm https://raw.githubusercontent.com/lazy-hack/ARK-install/main/install.ps1 | iex
   ```

**どちらも**
4. 画面の質問に答える：
   - 「続けますか？」→ `y` を押して Enter
   - 「アクティベートコードを貼って Enter」→ メールのコードを貼って Enter
   - 「1 か 2 を入れて Enter」→ 無料の AI なら `1`、Claude の Pro 以上を契約していれば `2`
   - `2` のとき：ブラウザが開くので、Claude にログインして「承認」
5. 10〜15分待つ。終わるとブラウザで ARK の画面が開く。

### 3. 終わったら利用者に伝えること
- ARK の画面で、名前・性格・作業フォルダを選ぶ。`1`（無料の AI）を選んだ人は、「会話する AI」に出る手順で Google のキーを1つ入れる。
- 声（Apple シリコンの Mac と Windows）：初めて使うときは、ブラウザがマイクの許可を求めるので「許可」する。最初の1回は聞き取りの準備（Mac は約1.6GB、Windows は約0.5GB のダウンロード）で数分かかる。
- Windows で、インストールの最後に「Visual C++ 再頒布可能パッケージ」を入れるよう出た人は、声を使う前に https://aka.ms/vs/17/release/vc_redist.x64.exe を開いてインストールしてもらう（Microsoft 公式。Windows が許可を求めるので「はい」。文字の会話には要らない）。
- 次から起動するとき：Mac は Launchpad（または Finder の「アプリケーション」）の「ARK」、Windows はスタートメニューかデスクトップの「ARK」を開く。
- 止めるとき：Claude Code に「ARK を止めて」と頼むか、管理コマンドの `stop`。
- 困ったとき：Claude Code に「ARK の様子を見て」と頼む（管理コマンドの `status` と `logs`）。

## あとから無料の AI（FreeLLMAPI）を使うとき（利用者が頼んだときだけ）
インストールで `2`（Claude）を選んだ人が、あとから無料の AI も使いたいと頼んだときだけ行う。同じものを2つ入れないよう、管理コマンドが先にこの PC を確かめる。
- FreeLLMAPI がすでに動いていれば（ポート 3001〜3010）、新しくは入れず、そのアドレスを表示する。ほかで入れた FreeLLMAPI があるなら、先に起動しておいてもらう（止まっているものは探さない。個人のファイルを見て回らないため）
- Node.js は、この PC にある FreeLLMAPI に合う版（20.18 以上 25 未満）を使う。なければ ARK の `data` フォルダの中に入れる（管理者権限は使わない。決まった版を、本物か確かめてから入れる）
```sh
~/ARK/scripts/ark.sh freellmapi install      # Mac
~\ARK\scripts\ark.cmd freellmapi install     # Windows（PowerShell）
```
終わったら、ARK の画面の「設定」→「会話する AI」で「無料の AI（FreeLLMAPI）」を選び、「FreeLLMAPI を準備する」を押して、出てくる手順で Google のキーを入れてもらう（FreeLLMAPI の画面は開かなくてよい）。FreeLLMAPI はこれから ARK と一緒に起動・停止する。様子は管理コマンドの `freellmapi status`。やめるときは `freellmapi uninstall`（ARK が入れたものだけを消す。もとからあった Node.js には触らない）。
無料の枠では、送った内容が学習に使われることがある。秘密や個人情報を話さないよう、利用者に伝える。

## 更新するとき
利用者が「ARK を更新して」と頼んだら、管理コマンドの `update` を実行する。データ（`data`）・設定（`.env`）・作業フォルダは残る。この PC のアクティベートコードで販売元に確かめてからダウンロードするので、コードが無効になっていると更新できない（販売元に問い合わせるよう伝える）。
```sh
~/ARK/scripts/ark.sh update      # Mac
~\ARK\scripts\ark.cmd update     # Windows（PowerShell）
```
インストールの1行をもう一度実行しても、同じように更新される。

## うまくいかないとき
- Windows で「スクリプトの実行が無効になっている」と出た：`irm … | iex` はファイルを保存しないので実行ポリシーではふつう止まらない。まず貼った行と PowerShell の窓であることを確かめ、それでも出るときだけ、同じ窓で `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`（その窓だけ。管理者権限なし。窓を閉じると戻る）を実行してもらってから、1行をもう一度実行してもらう。`-Scope CurrentUser`・`LocalMachine` で PC 全体を変えない。グループ ポリシーで止められているときは、PC の管理者に相談するよう伝える。
- Windows で声を使うと「Visual C++ 再頒布可能パッケージが要ります」または「文字起こしに失敗しました（FileNotFoundError）」と出た：聞き取りの部品が使う Microsoft のランタイムがない。https://aka.ms/vs/17/release/vc_redist.x64.exe を開いてインストールしてもらい（Microsoft 公式。Windows が許可を求めるので「はい」）、もう一度話しかけてもらう。Claude Code が自分で入れない。
- `setup` が失敗した：表示されたメッセージを利用者に伝える。ネットワークの問題なら、少し待ってもう一度だけ試す。
- `start` で「ポートを使っています」と出た：ARK のフォルダの `.env` の `PORT=` の数字だけを、空いている番号（例 8001）に変えて、もう一度 `start` する（`.env` のほかの行は変えない）。
- 起動しない：管理コマンドの `logs` の最後の部分を利用者に見せ、何が起きたかを説明する。

## アンインストール
利用者がはっきり頼んだときだけ。まず管理コマンドの `stop` で止め、`ARK` フォルダを消してよいか確認する。作業フォルダ（利用者が選んだ場所）は消さない。Mac は「アプリケーション」の ARK、Windows はスタートメニューとデスクトップの ARK のショートカットも消してよいか確認する。
