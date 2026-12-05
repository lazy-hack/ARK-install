# ARK のインストール（Windows）。Mac は install.sh。
#
# PowerShell に次の1行を貼って Enter：
#   irm https://raw.githubusercontent.com/lazy-hack/ARK-install/main/install.ps1 | iex
#
# この入口がすることは2つだけです。
#   1. uv（ARK が使う Python の道具）がこの PC になければ、公式の方法（https://astral.sh/uv）で入れる
#   2. インストーラー本体（同じ場所の ark.py）をダウンロードして動かす
# ark.py は、アクティベートコードを聞き、販売元に確かめてから ARK を ユーザーのフォルダ\ARK にダウンロードして
# 準備し、会話する AI（無料の AI か Claude）を用意して、ブラウザで画面を開きます。
# 管理者の権限は使いません。PC のパスワードも聞きません。

& {
    $ErrorActionPreference = 'Stop'
    $installer = 'lazy-hack/ARK-install'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $env:Path = "$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:Path"

    function Stop-Ark([string]$message) {
        Write-Host ""
        Write-Host "ARK: $message" -ForegroundColor Red
        throw 'ARK のインストールを中止しました。'
    }

    $yes = @()
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Write-Host ""
        Write-Host "ARK: ARK をこの PC に入れます（10〜15分ほど。最後にブラウザで画面が開きます）。"
        Write-Host "  まず、ARK が使う Python の道具（uv）を、公式の方法（https://astral.sh/uv）で入れます。"
        $answer = Read-Host '続けますか？ [y/N]'
        if ($answer -notin @('y', 'Y', 'yes', 'はい')) { Stop-Ark 'やめました。' }
        powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
        $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Stop-Ark 'uv を入れられませんでした。' }
        $yes = @('--yes')
    }

    $work = Join-Path ([IO.Path]::GetTempPath()) ("ark-install-" + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    try {
        $script = Join-Path $work 'ark.py'
        try {
            Invoke-WebRequest -UseBasicParsing -Uri "https://raw.githubusercontent.com/$installer/main/ark.py" -OutFile $script
        } catch {
            Stop-Ark 'インストーラーをダウンロードできませんでした。インターネットの接続を確かめて、もう一度試してください。'
        }
        Push-Location $work
        try {
            & uv run --no-project --quiet --python '>=3.12' python $script install @yes
        } finally {
            Pop-Location
        }
    } finally {
        Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
    }
}
