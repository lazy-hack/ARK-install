#!/usr/bin/env python3
"""ARK: install, prepare, start, stop and update ARK, on macOS and Windows.

    ark.py install              download ARK with an activation code and set it up (the installer runs this)
    ark.py setup                install dependencies, create .env and the ARK app / shortcuts
    ark.py start                start in the background and open the screen
    ark.py stop | restart       stop / stop and start
    ark.py status               is it running?
    ark.py logs [N]             the last lines of the log
    ark.py update               download the latest release and keep your data and settings
    ark.py freellmapi install|start|stop|status|uninstall
                                only if you choose FreeLLMAPI as the AI: installs Node.js (only if no fitting
                                one is on this computer) and FreeLLMAPI into data/ (fixed versions, checked
                                against known checksums), then starts and stops it together with ARK

Run it through scripts/ark.sh (macOS) or scripts/ark.cmd (Windows). It uses the Python standard library
only, so it runs before ARK's own libraries are installed. Nothing here needs administrator rights.
Everything stays inside ARK's folder, except uv's own cache, the Whisper model cache and the app shortcuts.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

WINDOWS = os.name == "nt"
MAC = sys.platform == "darwin"
HOME = Path.home()

# Filled in by scripts/make_release.sh for the installer (an installed ARK reads activation.json instead).
ACTIVATION_URL = "https://script.google.com/macros/s/AKfycbyiMGoinDyAgAs0LhBvZWiHO4uxxc8pU10o4YPYOO6Ci1qa4Bz9bdhY1Mur14TUq4_s_w/exec"
ACTIVATION_KEY_B64 = "LS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS0KTUlJQklqQU5CZ2txaGtpRzl3MEJBUUVGQUFPQ0FROEFNSUlCQ2dLQ0FRRUF0d0doVUlpc1JqOHRFL2VvWldiMApoQU5JR3lIOGVxTzN4NzlYWjNveFgvS1RHSXRXSkl5R3dUUGVHdXF0dUlod0x5TWVsZmgzQzJjeG81M3JDTFJYCkNmZHN3blpsdHlJdlRoMVdsOHJjcVZYM0RRYm0rVWNnTTBwQ21kZjcvSG53WEQ5QWdwOEJvL204NjFHV050TjAKdVVyMUZiUEg2TjZZOGNnR3V2UFErb1k4LzNuTjdJVUtXeGhPckU1Q2JobG9tZk9PVWl0bnJuWmVNMnJXeWRaaApZVGNmdWlaSi9xZmJlN3RRYU5rTzhLL0ZhYlVTVDQ0c2FRUUVQU1c1OXkvSmRzTDAvTzhSY29MR1ZBU1A5bk9lCk5pRlFWZXBrbG1ENEttT05ENEl0ODYxWGthL1hJQTVBRWpMMTRVWnorZ3MyUWpqb0w2RzJ4bzFMWDdxUE95OHgKNlFJREFRQUIKLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tCgo="

# FreeLLMAPI (optional): Node.js and FreeLLMAPI at fixed versions, each checked by its SHA-256
# (from https://nodejs.org/dist/v<version>/SHASUMS256.txt).
NODE_VERSION = "24.22.3"
NODE_SHA256 = {
    "darwin-arm64.tar.gz": "ff6e17d4874b76d272212b908cc020d6e815fba5a6c7eaaa06add725840307fd",
    "darwin-x64.tar.gz": "977614af0504c81045e7fd85596dbca0e5f951b96681516dadafedcca8c447f7",
    "win-arm64.zip": "b3cc74a295b39d4f273271e96f58c06dd2b35757ca12abec64c7d0598b434f14",
    "win-x64.zip": "e612af99f626ab415ea225af6bce5c971feb448cb5cae250bb1c3fa50c5f7d9f",
}
FL_VERSION = "0.16.26"
FL_SHA256 = "6ac60aa75f21b2ba8511085668a4a328afd639aedd41a242467d58e370c05eb4"

# What an update keeps (top-level names in ARK's folder): your data, settings and work.
KEEP_ON_UPDATE = {".env", "data", "workspace", ".venv", "ARK.command"}

PC = "Mac" if MAC else "PC"


class Stop(Exception):
    """Stops with a message for the user (exit code 1)."""


def say(text: str) -> None:
    print(f"ARK: {text}", flush=True)


def warn(text: str) -> None:
    if sys.stderr is not None:
        print(f"ARK: {text}", file=sys.stderr, flush=True)


# --- ARK's folder ---------------------------------------------------------------------------------


class Ark:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.data = home / "data"
        self.pidfile = self.data / "ark.pid"
        self.log = self.data / "ark.log"
        self.env_file = home / ".env"
        self.venv_bin = home / ".venv" / ("Scripts" if WINDOWS else "bin")
        self.program = self.venv_bin / ("ark.exe" if WINDOWS else "ark")
        self.fl_home = self.data / "freellmapi"
        self.fl_env = self.fl_home / "env"
        self.fl_pidfile = self.fl_home / "freellmapi.pid"
        self.fl_log = self.fl_home / "freellmapi.log"
        # The Node.js FreeLLMAPI was built with: its folder (line 1) and version (line 2).
        self.fl_node = self.fl_home / "node"

    # .env

    def env_value(self, name: str) -> str:
        """The last NAME=value line in .env, if any."""
        return _env_lines(self.env_file).get(name, "")

    def port(self) -> int:
        value = self.env_value("PORT")
        return int(value) if value.isdigit() else 8000

    def url(self) -> str:
        return f"http://127.0.0.1:{self.port()}/"

    def healthy(self) -> bool:
        return _get(self.url() + "health") is not None

    def running_pid(self) -> int | None:
        # Only our own process: the ark program from this folder's .venv.
        return _owned_pid(self.pidfile, "ark.exe" if WINDOWS else str(self.program))

    def open_screen(self) -> None:
        if os.environ.get("ARK_NO_OPEN") == "1":
            return
        if not webbrowser.open(self.url()):
            print(f"ブラウザで {self.url()} を開いてください。")

    # setup

    def setup(self) -> None:
        uv = find_uv()
        if uv is None:
            raise Stop("uv が見つかりません。INSTALL.md の手順で入れてください。")
        self.data.mkdir(parents=True, exist_ok=True)
        say("必要なライブラリを入れています（初回は数分かかります）…")
        # uv uses a Python already on this computer when it fits, and downloads one only when none does.
        sync = [uv, "sync", "--frozen", "--no-dev"]
        if _run(sync + ["--quiet"], cwd=self.home).returncode != 0 and _run(sync, cwd=self.home).returncode != 0:
            raise Stop("ライブラリを入れられませんでした（上のメッセージを確認してください）。")
        if not (self.home / "frontend" / "dist" / "index.html").is_file():
            npm = shutil.which("npm")
            if npm is None:
                raise Stop("画面のファイル（frontend/dist）がありません。配布用の版をダウンロードしてください。")
            say("画面を作っています…")
            frontend = self.home / "frontend"
            if _run([npm, "ci", "--no-audit", "--no-fund", "--silent"], cwd=frontend).returncode != 0 \
                    or _run([npm, "run", "build", "--silent"], cwd=frontend).returncode != 0:
                raise Stop("画面を作れませんでした。")
        if not self.env_file.exists():
            port = free_port()
            lines = [
                "# ARK の設定（ark.py setup が作成）。名前・作業フォルダなどは画面の「設定」で選びます。",
                "# Claude は、この PC の Claude Code（あなた自身の Claude のプラン）で動きます。API キーは不要です。",
            ]
            if MAC:
                lines.append("VOICE_TTS=say")
            lines.append(f"PORT={port}")
            _write_private(self.env_file, "\n".join(lines) + "\n")
            say(f"設定ファイル（.env）を作りました。ポートは {port} です。")
        _make_private(self.env_file)
        self.make_launchers()
        say("準備ができました。")

    def make_launchers(self) -> None:
        if MAC:
            self._make_mac_app()
        elif WINDOWS:
            self._make_windows_shortcuts()

    def _make_mac_app(self) -> None:
        """"ARK" in the Applications folder (Finder, Launchpad, Spotlight): opening it starts ARK and opens
        the screen. Made on this Mac (not downloaded), so macOS opens it without asking. /Applications when
        this account may write there without a password (an administrator account), else ~/Applications."""
        script = self.home / "scripts" / "ark.sh"
        command = self.home / "ARK.command"
        command.write_text(f'#!/bin/bash\n# ダブルクリックで ARK を起動して、画面を開きます。\nexec "{script}" start\n',
                           encoding="utf-8")
        for path in (command, script):
            path.chmod(0o755)
        if shutil.which("osacompile") is None:
            return
        if os.access("/Applications", os.W_OK):
            app = Path("/Applications/ARK.app")
            shutil.rmtree(HOME / "Applications" / "ARK.app", ignore_errors=True)  # made there by an older ark.sh
        else:
            app = HOME / "Applications" / "ARK.app"
            app.parent.mkdir(exist_ok=True)
        # The path as an AppleScript string (\ and " escaped); "quoted form of" makes it safe for the shell.
        quoted = str(script).replace("\\", "\\\\").replace('"', '\\"')
        shutil.rmtree(app, ignore_errors=True)
        made = _run(["osacompile", "-o", str(app), "-e",
                     f'do shell script (quoted form of "{quoted}") & " start >/dev/null 2>&1 &"'], quiet=True)
        if made.returncode == 0:
            os.utime(app)
            _run(["/usr/bin/mdimport", str(app)], quiet=True)
            say("「アプリケーション」に ARK を作りました（Launchpad から開けます）。")
        else:
            warn(f"「アプリケーション」に ARK を作れませんでした（{command} でも起動できます）。")

    def _make_windows_shortcuts(self) -> None:
        """"ARK" in the Start menu and on the desktop: opening it starts ARK (no window) and opens the screen."""
        pythonw = self.venv_bin / "pythonw.exe"
        if not pythonw.is_file():
            warn("スタートメニューに ARK を作れませんでした（Python が見つかりません）。")
            return
        # The values go in as environment variables, so no quoting of paths is needed.
        script = (
            "$ErrorActionPreference = 'Stop'; $shell = New-Object -ComObject WScript.Shell; "
            "$places = @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')); "
            "foreach ($place in $places) { if (-not $place) { continue }; "
            "$link = $shell.CreateShortcut((Join-Path $place 'ARK.lnk')); "
            "$link.TargetPath = $env:ARK_TARGET; $link.Arguments = $env:ARK_ARGS; "
            "$link.WorkingDirectory = $env:ARK_DIR; $link.Description = 'ARK を起動して、画面を開きます'; "
            "$link.Save() }"
        )
        env = dict(os.environ, ARK_TARGET=str(pythonw), ARK_DIR=str(self.home),
                   ARK_ARGS=f'"{self.home / "scripts" / "ark.py"}" start')
        made = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env, quiet=True)
        if made.returncode == 0:
            say("スタートメニューとデスクトップに ARK を作りました。")
        else:
            warn(f"スタートメニューに ARK を作れませんでした（{self.home / 'scripts' / 'ark.cmd'} start でも起動できます）。")

    # start / stop

    def start(self) -> None:
        if not self.program.exists():
            raise Stop("まだ準備ができていません。先に ark.py setup を実行してください。")
        self.data.mkdir(parents=True, exist_ok=True)
        if self.running_pid():
            say(f"すでに動いています（{self.url()}）。")
            self.open_screen()
            return
        if port_in_use(self.port()):
            raise Stop(f"ポート {self.port()} をほかのアプリが使っています。.env の PORT を空いている番号に変えてください。")
        # FreeLLMAPI, if the customer installed it, starts with ARK (ARK still starts if it does not).
        if self.fl_installed() and not self.fl_start():
            warn("FreeLLMAPI は起動できませんでしたが、ARK は起動します。")
        pid = _spawn([str(self.program)], cwd=self.home, log=self.log)
        self.pidfile.write_text(str(pid), encoding="utf-8")
        for _ in range(60):
            if self.healthy():
                say(f"起動しました（{self.url()}）。")
                self.open_screen()
                return
            if not self.running_pid():
                break
            time.sleep(1)
        warn("起動できませんでした。ログの最後の部分です：")
        _tail(self.log, 30, sys.stderr)
        raise Stop("ARK を起動できませんでした。")

    def stop(self) -> None:
        pid = self.running_pid()
        if pid:
            _kill(pid)
            self.pidfile.unlink(missing_ok=True)
            say("止めました。")
        else:
            say("動いていません。")
        self.fl_stop()

    def status(self) -> int:
        if self.running_pid() and self.healthy():
            say(f"動いています（{self.url()}）。")
        elif self.running_pid():
            say("起動中か、応答がありません。ark.py logs でログを確認してください。")
        else:
            say("動いていません。")
            return 3
        return 0

    def logs(self, lines: int) -> None:
        if self.log.exists():
            _tail(self.log, lines, sys.stdout)
        else:
            say("ログはまだありません。")

    # update

    def update(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ark-update-") as tmp:
            say("最新版をダウンロードしています…")
            archive = Path(tmp) / "ark.tar.gz"
            self.fetch_release(archive)
            new = Path(tmp) / "new"
            extract_tar(archive, new)
            if not (new / "scripts" / "ark.py").is_file() or not (new / "pyproject.toml").is_file():
                raise Stop("ダウンロードしたものが ARK ではないようです。")
            was_running = self.running_pid() is not None
            if was_running:
                self.stop()
            replace_tree(new, self.home, KEEP_ON_UPDATE)
        # The new ark.py prepares the new version (and pins the FreeLLMAPI version it wants).
        after = _run([sys.executable, str(self.home / "scripts" / "ark.py"), "_after_update"], cwd=self.home)
        if after.returncode != 0:
            raise Stop("更新のあとの準備ができませんでした（上のメッセージを確認してください）。")
        say("更新しました。")
        if was_running:
            self.start()

    def after_update(self) -> None:
        self.setup()
        # A new ARK may pin a newer FreeLLMAPI: install it if FreeLLMAPI is in use (keys and settings stay).
        if self.fl_env.exists() and not self.fl_built():
            self.fl_stop()
            self.fl_install()

    def fetch_release(self, out: Path) -> None:
        """Downloads the latest ARK with this computer's activation code (kept by ARK in the Keychain /
        Credential Manager)."""
        config = self.home / "activation.json"
        if not config.is_file():
            raise Stop("アクティベートの設定（activation.json）がありません。")
        settings = json.loads(config.read_text(encoding="utf-8"))
        # Read with ARK's own Python, which saved it (another program would make macOS ask for permission).
        python = self.venv_bin / ("python.exe" if WINDOWS else "python")
        read = _run([str(python), "-c", 'import keyring; print(keyring.get_password("ARK", "activation_code") or "")'],
                    capture=True, quiet=True)
        code = read.stdout.strip() if read.returncode == 0 else ""
        if not code:
            raise Stop(f"この {PC} はまだアクティベートされていません。ARK の設定画面でアクティベートコードを入れてから、"
                       "もう一度更新してください。")
        download_with_code(settings["url"], settings["public_key"], code, out)

    # FreeLLMAPI (only when the customer chooses it)

    def fl_app(self) -> Path:
        return self.fl_home / f"app-{FL_VERSION}"

    def fl_built(self) -> bool:
        return (self.fl_app() / "server" / "dist" / "index.js").is_file()

    def fl_installed(self) -> bool:
        return self.fl_built() and self.fl_env.is_file()

    def fl_port(self) -> int:
        value = _env_lines(self.fl_env).get("PORT", "")
        return int(value) if value.isdigit() else 3001

    def fl_running_pid(self) -> int | None:
        return _owned_pid(self.fl_pidfile, "node.exe" if WINDOWS else str(self.fl_home) + os.sep)

    def node_dir(self) -> Path:
        return self.data / "tools" / f"node-v{NODE_VERSION}-{_node_platform()}"

    def node_bin(self) -> Path | None:
        """The folder of a Node.js FreeLLMAPI can use: the one it was built with, the one ARK installed, or
        one already on this computer (PATH, Homebrew, the official installer, Volta, nvm / nvm-windows: newest first)."""
        candidates: list[Path] = []
        if self.fl_node.is_file():
            first = self.fl_node.read_text(encoding="utf-8").splitlines()[:1]
            candidates += [Path(first[0])] if first and first[0] else []
        own = self.node_dir()
        candidates.append(own if WINDOWS else own / "bin")
        found = shutil.which("node")
        if found:
            candidates.append(Path(found).parent)
        if WINDOWS:
            if os.environ.get("ProgramFiles"):
                candidates.append(Path(os.environ["ProgramFiles"]) / "nodejs")
            nvm = os.environ.get("NVM_HOME")
            if nvm:
                candidates += sorted(Path(nvm).glob("v*"), key=_version_key, reverse=True)
        else:
            candidates += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), HOME / ".volta" / "bin"]
            candidates += sorted((HOME / ".nvm" / "versions" / "node").glob("v*/bin"),
                                 key=lambda p: _version_key(p.parent), reverse=True)
        for folder in candidates:
            if node_fits(folder):
                return folder
        return None

    def other_freellmapi(self) -> int | None:
        """The port of a FreeLLMAPI already running on this computer that ARK did not start, if any."""
        own = self.fl_port() if self.fl_running_pid() else None
        for port in range(3001, 3011):
            if port == own or not port_in_use(port):
                continue
            page = _get(f"http://127.0.0.1:{port}/")
            if page is not None and b"<title>FreeLLMAPI" in page:
                return port
        return None

    def fl_install(self) -> None:
        # One FreeLLMAPI is enough: one already running on this computer is used as it is.
        if not self.fl_env.exists():
            other = self.other_freellmapi()
            if other:
                print(f"ARK: この {PC} では、すでに FreeLLMAPI が動いています（http://127.0.0.1:{other}/）。新しくは入れません。\n"
                      f"  ARK の「設定」→「会話する AI」で FreeLLMAPI を選び、アドレスを http://127.0.0.1:{other}/v1 にして、\n"
                      "  その FreeLLMAPI の画面にある、まとめたキー（freellmapi-…）を貼ってください。\n"
                      "  この FreeLLMAPI は ARK が起動・停止しません。これまでどおりの方法で起動してください。")
                return
        self.fl_home.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="ark-fl-") as tmp:
            # One Node.js is enough: one already on this computer is used when FreeLLMAPI can run on it.
            node = self.node_bin()
            if node is not None:
                say(f"この {PC} の Node.js {_node_version(node)}（{node}）を使います。")
            else:
                own = self.node_dir()
                say(f"FreeLLMAPI に使える Node.js（20.18 以上 25 未満）がないため、Node.js {NODE_VERSION} を入れています"
                    "（ARK のフォルダの中だけ。管理者の権限は使いません）…")
                kind = own.name.split(f"node-v{NODE_VERSION}-", 1)[1] + (".zip" if WINDOWS else ".tar.gz")
                archive = Path(tmp) / f"node-{kind}"
                fetch_checked(f"https://nodejs.org/dist/v{NODE_VERSION}/{own.name}{'.zip' if WINDOWS else '.tar.gz'}",
                              archive, NODE_SHA256[kind])
                (self.data / "tools").mkdir(parents=True, exist_ok=True)
                shutil.rmtree(own, ignore_errors=True)
                extract_archive(archive, own)
                node = own if WINDOWS else own / "bin"
            npm = str(node / ("npm.cmd" if WINDOWS else "npm"))
            env = _with_path(node)
            if not self.fl_built():
                say(f"FreeLLMAPI {FL_VERSION} を入れています（数分かかります）…")
                archive = Path(tmp) / "fl.tar.gz"
                fetch_checked(f"https://github.com/tashfeenahmed/freellmapi/archive/refs/tags/v{FL_VERSION}.tar.gz",
                              archive, FL_SHA256)
                shutil.rmtree(self.fl_app(), ignore_errors=True)
                extract_tar(archive, self.fl_app())
                if _run([npm, "ci", "--no-audit", "--no-fund", "--loglevel=error"], cwd=self.fl_app(), env=env).returncode != 0 \
                        or _run([npm, "run", "build", "--silent"], cwd=self.fl_app(), env=env).returncode != 0:
                    shutil.rmtree(self.fl_app(), ignore_errors=True)
                    raise Stop("FreeLLMAPI を組み立てられませんでした（上のメッセージを確認してください）。")
        if not self.fl_env.exists():
            port = 3001
            while port_in_use(port):
                port += 1
                if port > 3010:
                    raise Stop("FreeLLMAPI 用のポート（3001〜3010）が空いていません。")
            # HOST=127.0.0.1: this computer only (FreeLLMAPI would otherwise listen on every network).
            _write_private(self.fl_env, "\n".join([
                f"ENCRYPTION_KEY={secrets.token_hex(32)}",
                f"PORT={port}",
                "HOST=127.0.0.1",
                "NODE_ENV=production",
                f"FREEAPI_DB_PATH={self.fl_home / 'freeapi.db'}",
                "ALLOWED_HOSTS=localhost,127.0.0.1",
            ]) + "\n")
        _make_private(self.fl_env)
        self.fl_node.write_text(f"{node}\n{_node_version(node)}\n", encoding="utf-8")
        # Older versions are no longer used (the settings and saved keys stay in fl_home).
        for old in self.fl_home.glob("app-*"):
            if old != self.fl_app():
                shutil.rmtree(old, ignore_errors=True)
        say("FreeLLMAPI の準備ができました。")
        self.fl_start()
        port = self.fl_port()
        print(f"""
次にすること：
  1. ブラウザで http://127.0.0.1:{port}/ を開き、最初の画面でメールアドレスとパスワード（8文字以上）を決めて
     「アカウントを作成する」（この {PC} の中だけで使うもの。メールは届きません。パスワードは控えておく）
  2. 「Keys（キー）」の画面で「キーを追加」から、無料の AI サービス（Google AI Studio・Groq など）の
     API キーを入れる（キーは各サービスのサイトで無料で作れます）
  3. 同じ画面の上にある「統合された API キー」（freellmapi-…）をコピーする
  4. ARK の「設定」→「会話する AI」で FreeLLMAPI を選び、アドレスを http://127.0.0.1:{port}/v1 にして、キーを貼る
FreeLLMAPI は、これから ARK と一緒に起動・停止します。""")

    def fl_start(self) -> bool:
        """Only warns and returns False (never stops): ARK itself must still start."""
        if not self.fl_installed():
            warn("FreeLLMAPI はまだ入っていません。ark.py freellmapi install を実行してください。")
            return False
        if self.fl_running_pid():
            say(f"FreeLLMAPI はすでに動いています（http://127.0.0.1:{self.fl_port()}/）。")
            return True
        if port_in_use(self.fl_port()):
            warn(f"FreeLLMAPI のポート {self.fl_port()} をほかのアプリが使っています。")
            return False
        node = self.node_bin()
        if node is None:
            warn("FreeLLMAPI に使える Node.js が見つかりません。ark.py freellmapi install をもう一度実行してください。")
            return False
        # The Node.js on this computer may have been updated (or another one is used): rebuild for it.
        version = _node_version(node)
        built = self.fl_node.read_text(encoding="utf-8").splitlines() if self.fl_node.is_file() else []
        if not built:
            # Installed by an older ark.sh, always with ARK's own Node.js (the first one node_bin finds then).
            self.fl_node.write_text(f"{node}\n{version}\n", encoding="utf-8")
        elif built[:2] != [str(node), version]:
            say("Node.js が変わったため、FreeLLMAPI を合わせ直しています…")
            npm = str(node / ("npm.cmd" if WINDOWS else "npm"))
            if _run([npm, "rebuild", "--silent"], cwd=self.fl_app(), env=_with_path(node)).returncode != 0:
                warn("FreeLLMAPI を合わせ直せませんでした。ark.py freellmapi install をもう一度実行してください。")
                return False
            self.fl_node.write_text(f"{node}\n{version}\n", encoding="utf-8")
        env = _with_path(node)
        env.update(_env_lines(self.fl_env))
        node_exe = node / ("node.exe" if WINDOWS else "node")
        pid = _spawn([str(node_exe), str(self.fl_app() / "server" / "dist" / "index.js")],
                     cwd=self.fl_app(), log=self.fl_log, env=env)
        self.fl_pidfile.write_text(str(pid), encoding="utf-8")
        for _ in range(30):
            if _get(f"http://127.0.0.1:{self.fl_port()}/") is not None:
                say(f"FreeLLMAPI を起動しました（http://127.0.0.1:{self.fl_port()}/）。")
                return True
            if not self.fl_running_pid():
                break
            time.sleep(1)
        warn("FreeLLMAPI を起動できませんでした。ログの最後の部分です：")
        _tail(self.fl_log, 20, sys.stderr)
        return False

    def fl_stop(self) -> None:
        pid = self.fl_running_pid()
        if pid:
            _kill(pid)
            self.fl_pidfile.unlink(missing_ok=True)
            say("FreeLLMAPI を止めました。")

    def fl_status(self) -> int:
        if not self.fl_installed():
            say("FreeLLMAPI は入っていません。")
            return 3
        if self.fl_running_pid():
            say(f"FreeLLMAPI {FL_VERSION} が動いています（http://127.0.0.1:{self.fl_port()}/）。")
            return 0
        say(f"FreeLLMAPI {FL_VERSION} は入っていますが、止まっています。")
        return 3

    def fl_uninstall(self) -> None:
        """Removes only what fl_install put in ARK's folder: FreeLLMAPI (its settings, keys and database) and
        the Node.js it brought. ARK itself and its own data are not touched."""
        if not self.data.is_dir():
            raise Stop("ARK のデータのフォルダが見つかりません。")
        own_nodes = list((self.data / "tools").glob("node-v*-*"))
        if not self.fl_home.exists() and not own_nodes:
            say("ARK が入れた FreeLLMAPI はありません（ARK の外で入れた FreeLLMAPI や Node.js には触りません）。")
            return
        self.fl_stop()
        shutil.rmtree(self.fl_home, ignore_errors=True)
        for folder in own_nodes:
            shutil.rmtree(folder, ignore_errors=True)
        try:
            (self.data / "tools").rmdir()
        except OSError:
            pass
        print("ARK: ARK が入れた FreeLLMAPI を消しました（FreeLLMAPI に入れた無料サービスのキーも消えました）。\n"
              f"  ARK が Node.js も入れていた場合はそれも消しました。もとからこの {PC} にあった Node.js はそのままです。\n"
              "ARK の「設定」→「会話する AI」を Claude に戻してください。")


# --- small helpers --------------------------------------------------------------------------------


def _env_lines(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if match:
            values[match.group(1)] = match.group(2)
    return values


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _make_private(path: Path) -> None:
    if not WINDOWS and path.exists():
        path.chmod(0o600)  # on Windows the file is private to this account inside the user's folder


def _run(args: list[str], cwd: Path | None = None, env: dict[str, str] | None = None,
         capture: bool = False, quiet: bool = False) -> subprocess.CompletedProcess[str]:
    out = subprocess.PIPE if capture else (subprocess.DEVNULL if quiet else None)
    try:
        return subprocess.run(args, cwd=cwd, env=env, stdout=out, stderr=subprocess.DEVNULL if quiet else None,
                              text=True, encoding="utf-8", errors="replace", **_hidden())
    except OSError as exc:
        if not quiet:
            warn(f"{Path(args[0]).name} を実行できませんでした（{exc}）。")
        return subprocess.CompletedProcess(args, 127, "", "")


def _hidden() -> dict[str, int]:
    """No console window for helper programs when started from the ARK shortcut (pythonw) on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS and sys.stdout is None else {}


def _spawn(args: list[str], cwd: Path, log: Path, env: dict[str, str] | None = None) -> int:
    """Starts a program in the background, its output appended to `log`, still running after we exit."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        if WINDOWS:
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            proc = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, creationflags=flags, close_fds=True)
        else:
            proc = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    return proc.pid


def _process_matches(pid: int, mark: str) -> bool:
    """Is `pid` alive and ours? macOS: its command line contains `mark`. Windows: its program name is `mark`."""
    if WINDOWS:
        found = _run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture=True, quiet=True).stdout
        return found.strip().lower().startswith(f'"{mark.lower()}"')
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    command = _run(["ps", "-p", str(pid), "-o", "command="], capture=True, quiet=True).stdout
    return mark in command


def _owned_pid(pidfile: Path, mark: str) -> int | None:
    try:
        pid = int(pidfile.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    if _process_matches(pid, mark):
        return pid
    pidfile.unlink(missing_ok=True)
    return None


def _alive(pid: int) -> bool:
    if WINDOWS:
        return str(pid) in _run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture=True, quiet=True).stdout
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def _kill(pid: int) -> None:
    if WINDOWS:
        # The ark.exe launcher runs Python as a child: stop the whole tree.
        _run(["taskkill", "/PID", str(pid), "/T", "/F"], quiet=True)
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(20):
        if not _alive(pid):
            return
        time.sleep(0.5)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _tail(path: Path, lines: int, out) -> None:
    if out is None:
        return
    try:
        text = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return
    print("\n".join(text[-lines:]), file=out)


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def free_port() -> int:
    for port in (8000, 8001, 8002, 8003, 8004, 8005, 8010, 8020, 8765, 8888):
        if not port_in_use(port):
            return port
    raise Stop("使えるポートが見つかりませんでした（8000〜8888）。ほかのアプリを閉じてから、もう一度試してください。")


def _get(url: str, timeout: float = 2) -> bytes | None:
    """GET on this computer (127.0.0.1) only; None when it does not answer with 2xx."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.read(200_000)
    except (OSError, urllib.error.URLError, ValueError):
        return None


def find_uv() -> str | None:
    """uv already on this computer: the one running us, on PATH, or where its installer or Homebrew puts it."""
    exe = "uv.exe" if WINDOWS else "uv"
    candidates = [os.environ.get("UV"), shutil.which("uv"), str(HOME / ".local" / "bin" / exe),
                  str(HOME / ".cargo" / "bin" / exe)]
    if not WINDOWS:
        candidates += ["/opt/homebrew/bin/uv", "/usr/local/bin/uv"]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def find_claude() -> str | None:
    exe = "claude.exe" if WINDOWS else "claude"
    for candidate in (shutil.which("claude"), str(HOME / ".local" / "bin" / exe)):
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _node_platform() -> str:
    machine = os.environ.get("PROCESSOR_ARCHITECTURE", "") if WINDOWS else os.uname().machine
    machine = machine.lower()
    arch = "arm64" if machine in ("arm64", "aarch64") else "x64" if machine in ("x86_64", "amd64") else ""
    if not arch:
        raise Stop(f"この {PC} の種類（{machine}）には対応していません。")
    return f"{'win' if WINDOWS else 'darwin'}-{arch}"


def _with_path(folder: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = str(folder) + os.pathsep + env.get("PATH", "")
    return env


def _node_version(folder: Path) -> str:
    node = folder / ("node.exe" if WINDOWS else "node")
    return _run([str(node), "-v"], capture=True, quiet=True).stdout.strip()


def _version_key(path: Path) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", path.name)[:3]) or (0,)


def node_fits(folder: Path) -> bool:
    """FreeLLMAPI's requirement (its package.json "engines"): Node.js >=20.18.0 <25, npm >=10."""
    node = folder / ("node.exe" if WINDOWS else "node")
    npm = folder / ("npm.cmd" if WINDOWS else "npm")
    if not node.is_file() or not npm.is_file():
        return False
    found = re.match(r"v(\d+)\.(\d+)", _node_version(folder))
    if not found:
        return False
    major, minor = int(found.group(1)), int(found.group(2))
    if major >= 25 or major < 20 or (major == 20 and minor < 18):
        return False
    npm_version = _run([str(npm), "-v"], env=_with_path(folder), capture=True, quiet=True).stdout.strip()
    return bool(re.match(r"\d+", npm_version)) and int(npm_version.split(".")[0]) >= 10


# --- archives -------------------------------------------------------------------------------------


def extract_tar(archive: Path, dest: Path) -> None:
    """Extracts a .tar.gz into dest without its top folder (like tar --strip-components=1)."""
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tar:
        members = []
        for member in tar.getmembers():
            parts = member.name.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            member.name = parts[1]
            if member.islnk():  # a hard link names its target with the top folder too
                member.linkname = member.linkname.split("/", 1)[-1]
            members.append(member)
        tar.extractall(dest, members=members, filter="data")


def extract_archive(archive: Path, dest: Path) -> None:
    """A Node.js download (.zip on Windows, .tar.gz on macOS) into dest, without its top folder."""
    if archive.name.endswith(".zip"):
        dest.mkdir(parents=True, exist_ok=True)
        root = dest.resolve()
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                parts = info.filename.split("/", 1)
                if len(parts) < 2 or not parts[1]:
                    continue
                target = (dest / parts[1]).resolve()
                if root not in target.parents and target != root:
                    raise Stop("ダウンロードしたファイルの中身が正しくありません。中止しました。")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
    else:
        extract_tar(archive, dest)


def replace_tree(new: Path, home: Path, keep: set[str]) -> None:
    """Makes `home` the same as `new`, except the top-level names in `keep` (like rsync -a --delete)."""
    for path in sorted(home.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        relative = path.relative_to(home)
        if relative.parts[0] in keep:
            continue
        if not (new / relative).exists() or (new / relative).is_dir() != path.is_dir():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
    for path in new.rglob("*"):
        relative = path.relative_to(new)
        if relative.parts[0] in keep:
            continue
        target = home / relative
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


# --- downloads ------------------------------------------------------------------------------------


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if not newurl.startswith("https://"):
            raise urllib.error.URLError("https 以外への転送")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _https(url: str, data: bytes | None = None, timeout: float = 90) -> urllib.request.addinfourl:
    if not url.startswith("https://"):
        raise urllib.error.URLError("https 以外")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    opener = urllib.request.build_opener(_HttpsOnly(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    return opener.open(urllib.request.Request(url, data=data, headers=headers), timeout=timeout)


def _download(url: str, out: Path, timeout: float = 600) -> None:
    with _https(url, timeout=timeout) as response, open(out, "wb") as f:
        shutil.copyfileobj(response, f, 1 << 20)


def fetch_checked(url: str, out: Path, sha256: str) -> None:
    """Downloads url to out and checks its SHA-256 (stops if it differs)."""
    try:
        _download(url, out)
    except (OSError, urllib.error.URLError) as exc:
        raise Stop(f"ダウンロードできませんでした：{url}") from exc
    digest = hashlib.sha256()
    with open(out, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() != sha256:
        out.unlink(missing_ok=True)
        raise Stop(f"ダウンロードしたファイルが本物と一致しません（{url}）。中止しました。")


# --- the activation code --------------------------------------------------------------------------
# The seller's web app (activation.json) checks the code and answers, signed with its private key, with
# an address that works for a few minutes (ARK's private repository). Only the code, this computer's
# hashed id and a random number are sent. The signature is checked here with the standard library.


def device_id() -> str:
    """This computer's id, hashed so the id itself never leaves it (the same as activation/service.py)."""
    if WINDOWS:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                                winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
                raw = str(winreg.QueryValueEx(key, "MachineGuid")[0])
        except OSError as exc:
            raise Stop("この PC の識別番号を読めませんでした。") from exc
    else:
        out = _run(["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"], capture=True, quiet=True).stdout
        found = re.search(r'"IOPlatformUUID"\s*=\s*"([0-9A-Fa-f-]{36})"', out)
        if found is None:
            raise Stop("この Mac の識別番号を読めませんでした。")
        raw = found.group(1)
    if not re.fullmatch(r"[0-9A-Fa-f-]{36}", raw):
        raise Stop(f"この {PC} の識別番号を読めませんでした。")
    return hashlib.sha256(f"ARK-device:{raw.upper()}".encode()).hexdigest()[:32]


def normalize_code(text: str) -> str | None:
    """"ark-abcde 12345…" -> "ARK-ABCDE-12345-…" (as the setup screen does), or None if it cannot be one."""
    plain = re.sub(r"[\s-]", "", text.upper())
    if plain.startswith("ARK"):
        plain = plain[3:]
    if not re.fullmatch(r"[0-9A-Z]{20}", plain):
        return None
    return "ARK-" + "-".join(plain[i:i + 5] for i in range(0, 20, 5))


def _der(data: bytes, pos: int) -> tuple[int, bytes, int]:
    """One DER element at pos: (tag, contents, next position)."""
    tag, length = data[pos], data[pos + 1]
    pos += 2
    if length & 0x80:
        count = length & 0x7F
        length = int.from_bytes(data[pos:pos + count], "big")
        pos += count
    return tag, data[pos:pos + length], pos + length


def rsa_public_key(pem: str) -> tuple[int, int]:
    """(n, e) of an RSA public key in PEM (SubjectPublicKeyInfo)."""
    body = "".join(line for line in pem.strip().splitlines() if not line.startswith("-----"))
    der = base64.b64decode(body)
    _, info, _ = _der(der, 0)
    _, algorithm, pos = _der(info, 0)
    if b"\x2a\x86\x48\x86\xf7\x0d\x01\x01\x01" not in algorithm:  # rsaEncryption
        raise ValueError("not an RSA key")
    _, bits, _ = _der(info, pos)
    _, key, _ = _der(bits[1:], 0)  # skip the BIT STRING's unused-bits byte
    _, n, pos = _der(key, 0)
    _, e, _ = _der(key, pos)
    return int.from_bytes(n, "big"), int.from_bytes(e, "big")


def rsa_verify(pem: str, message: bytes, signature: bytes) -> bool:
    """RSASSA-PKCS1-v1_5 with SHA-256 (what the web app signs with)."""
    try:
        n, e = rsa_public_key(pem)
    except (ValueError, IndexError):
        return False
    size = (n.bit_length() + 7) // 8
    if len(signature) != size:
        return False
    value = int.from_bytes(signature, "big")
    if value >= n:
        return False
    digest_info = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(digest_info) - 3) + b"\x00" + digest_info
    return pow(value, e, n).to_bytes(size, "big") == expected


DOWNLOAD_ERRORS = {
    "invalid_code": "このアクティベートコードは見つかりません。届いたコードをもう一度確かめてください。",
    "disabled": "このアクティベートコードは無効になっています。販売元に問い合わせてください。",
    "other_device": f"このアクティベートコードは、ほかの {PC} で使われています。1つのコードは1台の {PC} でだけ使えます。",
    "unavailable": "今はダウンロードできません。しばらく待ってから試し、直らなければ販売元に問い合わせてください。",
}


def download_with_code(url: str, public_key: str, code: str, out: Path) -> None:
    device = device_id()
    nonce = secrets.token_hex(16)
    body = json.dumps({"action": "download", "code": code, "device": device, "nonce": nonce}).encode()
    try:
        with _https(url, data=body, timeout=90) as response:
            answer = json.loads(response.read(1_000_000))
    except (OSError, urllib.error.URLError, ValueError) as exc:
        raise Stop("販売元の確認先につながりませんでした。インターネットの接続を確かめて、もう一度試してください。") from exc
    payload, signature = (answer.get("payload"), answer.get("signature")) if isinstance(answer, dict) else (None, None)
    try:
        signed = isinstance(payload, str) and isinstance(signature, str) \
            and rsa_verify(public_key, payload.encode(), base64.b64decode(signature, validate=True))
    except ValueError:
        signed = False
    if not signed:
        raise Stop("販売元の確認先の返事が本物か確かめられませんでした。中止しました。")
    data = json.loads(payload)
    if not isinstance(data, dict) or data.get("action") != "download" or data.get("nonce") != nonce \
            or data.get("device") != device or data.get("code_hash") != hashlib.sha256(code.encode()).hexdigest():
        raise Stop("販売元の確認先の返事が、この問い合わせへの返事ではありません。中止しました。")
    result = data.get("result")
    if result != "active":
        raise Stop(DOWNLOAD_ERRORS.get(str(result), f"ダウンロードできませんでした（{result}）。販売元に問い合わせてください。"))
    link = data.get("url")
    if not isinstance(link, str) or not link.startswith("https://codeload.github.com/"):
        raise Stop("ダウンロード先が正しくありません。中止しました。")
    try:
        _download(link, out)
    except (OSError, urllib.error.URLError) as exc:
        raise Stop("ARK をダウンロードできませんでした。もう一度試してください。") from exc


# --- the installer ----------------------------------------------------------------------------------


def _ask(prompt: str) -> str:
    try:
        return input(prompt + " ").strip()
    except EOFError:
        return ""


def _ark_api(ark: Ark, method: str, path: str, body: dict | None = None) -> bool:
    request = urllib.request.Request(f"http://127.0.0.1:{ark.port()}{path}", method=method,
                                     data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=120):
            return True
    except (OSError, urllib.error.URLError):
        return False


def _check_system() -> None:
    if MAC:
        release = subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True).stdout.strip()
        if int(release.split(".")[0] or 0) < 13:
            raise Stop(f"macOS 13 以降が必要です（この Mac は {release}）。")
    elif WINDOWS:
        build = sys.getwindowsversion().build
        if build < 17763:
            raise Stop("Windows 10（バージョン 1809）以降が必要です。")
        if os.environ.get("PROCESSOR_ARCHITECTURE", "").upper() == "ARM64" \
                or os.environ.get("PROCESSOR_ARCHITEW6432", "").upper() == "ARM64":
            # Some of ARK's libraries have no ready-made Windows ARM build yet (they would need a compiler).
            raise Stop("ARM の Windows（Snapdragon など）には、まだ対応していません。Intel か AMD の PC で使ってください。")
    else:
        raise Stop("ARK は Mac と Windows 用です。")


CPP_RUNTIME_URL = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


def cpp_runtime_missing() -> bool:
    """Windows: the Visual C++ runtime (MSVCP140.dll) the voice needs is not on this PC (same as jarvis/system.py)."""
    if not WINDOWS:
        return False
    import ctypes

    try:
        ctypes.WinDLL("msvcp140.dll")
    except OSError:
        return True
    return False


def _synced_folder(dest: Path) -> bool:
    """Documents, Desktop, iCloud Drive and OneDrive break .venv and send .env and the database to the cloud."""
    places = [HOME / "Documents", HOME / "Desktop", HOME / "Library" / "Mobile Documents"]
    places += [Path(os.environ[name]) for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")
               if os.environ.get(name)]
    resolved = dest.expanduser().resolve()
    return any(resolved == p.resolve() or p.resolve() in resolved.parents for p in places)


def install(assume_yes: bool) -> None:
    _check_system()
    dest = Path(os.environ.get("ARK_DIR") or HOME / "ARK").expanduser()
    if _synced_folder(dest):
        raise Stop("書類・デスクトップ・iCloud Drive・OneDrive の中には入れられません（同期でファイルが壊れやすいため）。")
    python = sys.executable
    if (dest / "scripts" / "ark.py").is_file() or (dest / "scripts" / "ark.sh").is_file():
        print(f"\nARK: ARK はすでに入っています。最新版に更新します（データと設定は残ります）。")
        if (dest / "scripts" / "ark.py").is_file():
            done = _run([python, str(dest / "scripts" / "ark.py"), "update"], cwd=dest)
        else:  # installed before ark.py: its ark.sh updates to a version that has it
            done = _run(["/bin/bash", str(dest / "scripts" / "ark.sh"), "update"], cwd=dest)
        if done.returncode != 0:
            raise Stop("更新できませんでした（上のメッセージを確認してください）。")
        _run([python, str(dest / "scripts" / "ark.py"), "start"], cwd=dest)
        return

    print(f"\nARK: ARK をこの {PC}（{dest}）に入れます。10〜15分ほどかかります。")
    print("  - 販売元から届いたアクティベートコードを使います")
    print(f"  - 足りない道具があれば、この {PC} の中に入れます（{PC} のパスワードは聞きません）")
    print("  - 最後にブラウザで ARK の画面が開きます")
    if MAC and os.uname().machine != "arm64":
        print(f"  - この {PC} では、声の聞き取りはまだ使えません。文字の会話は使えます")
    if cpp_runtime_missing():
        print("  - 声で話すには、あとで Microsoft の「Visual C++ 再頒布可能パッケージ」を入れます（文字の会話には要りません）")
    if not assume_yes and _ask("続けますか？ [y/N]").lower() not in ("y", "yes", "はい"):
        raise Stop("やめました。")

    if dest.exists() and any(dest.iterdir()):
        raise Stop(f"{dest} に別のファイルがあります。空にするか、ARK_DIR=別の場所 で指定してください。")
    code = None
    for _ in range(3):
        code = normalize_code(_ask("アクティベートコード（ARK- で始まるもの）を貼って Enter："))
        if code:
            break
        print("  コードの形が違います（例：ARK-ABCDE-12345-FGHIJ-67890）。もう一度貼ってください。")
    if not code:
        raise Stop("アクティベートコードを確かめられませんでした。販売元からのメールを確かめてください。")
    print("\nARK: コードを確かめて、ARK をダウンロードしています…")
    with tempfile.TemporaryDirectory(prefix="ark-install-") as tmp:
        archive = Path(tmp) / "ark.tar.gz"
        download_with_code(ACTIVATION_URL, base64.b64decode(ACTIVATION_KEY_B64).decode(), code, archive)
        extract_tar(archive, dest)
    if not (dest / "scripts" / "ark.py").is_file() or not (dest / "pyproject.toml").is_file():
        raise Stop("ダウンロードしたものが ARK ではないようです。")
    ark_py = [python, str(dest / "scripts" / "ark.py")]

    print("\nARK: ARK の準備をしています（数分かかります）…")
    if _run(ark_py + ["setup"], cwd=dest).returncode != 0:
        raise Stop("ARK の準備ができませんでした（上のメッセージを確認してください）。")

    print("\nARK: ARK で会話する AI を選んでください。")
    print("  1. 無料の AI（おすすめ。Google のアカウントがあれば使えます）")
    print("     話した内容（記憶や、読ませたファイルの中身も）は、無料の AI サービス（Google など）に送られ、学習に使われることがあります。")
    print("     秘密や個人情報は話さないでください。混んでいると、答えに時間がかかることがあります。")
    print("  2. Claude（Claude の Pro 以上のプランを契約している人。答えの質が高く、Web 検索もできます）")
    choice = ""
    while choice not in ("1", "2"):
        choice = _ask("1 か 2 を入れて Enter：") if sys.stdin and sys.stdin.isatty() else "1"
    if choice == "2":
        _install_claude()
    else:
        print("\nARK: 無料の AI につなぐ道具（FreeLLMAPI）を入れています（5〜10分かかります）…")
        if _run(ark_py + ["freellmapi", "install"], cwd=dest, quiet=True).returncode != 0:
            raise Stop("FreeLLMAPI を入れられませんでした。")

    # Start and activate (the screen opens last).
    ark = Ark(dest)
    _run(ark_py + ["start"], cwd=dest, env=dict(os.environ, ARK_NO_OPEN="1"), quiet=True)
    if _ark_api(ark, "POST", "/api/activation", {"code": code}):
        print("\nARK: アクティベートしました。")
    else:
        print("\nARK: アクティベートは、ARK の画面の「設定」で、もう一度コードを入れてください。")
    if choice == "1":
        # The user chose the free AI above, after the explanation (the same consent as in the setup screen).
        if _ark_api(ark, "POST", "/api/freellmapi/connect") \
                and _ark_api(ark, "PUT", "/api/profile", {"ai_provider": "freellmapi", "ai_provider_consent": True}):
            print("\nARK: 無料の AI の準備ができました。最後に、ARK の画面で Google のキーを1つ入れます（画面に手順が出ます）。")
        else:
            print("\nARK: 無料の AI の準備は、ARK の画面の「設定」→「会話する AI」で続けてください。")
    ark.open_screen()
    print("\nARK: インストールが終わりました。ブラウザで ARK の画面を開きました。")
    print("  - ブラウザの ARK の画面で、名前などを選んでください")
    if WINDOWS:
        print("  - 次からは、スタートメニューかデスクトップの「ARK」を開くだけです")
        if cpp_runtime_missing():
            print("  - 声で話すときは、先に Microsoft の「Visual C++ 再頒布可能パッケージ」を入れてください：")
            print(f"    {CPP_RUNTIME_URL} を開いてインストール（Windows が許可を求めたら「はい」）")
    else:
        print("  - 次からは、Launchpad（または Finder の「アプリケーション」）の「ARK」を開くだけです")


def _install_claude() -> None:
    claude = find_claude()
    if claude is None:
        if WINDOWS:
            print("\nARK: Claude Code（Claude を動かす公式の道具）を、公式の方法（https://claude.ai/install.ps1）で入れています…")
            _run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                  "irm https://claude.ai/install.ps1 | iex"])
        else:
            print("\nARK: Claude Code（Claude を動かす公式の道具）を、公式の方法（https://claude.ai/install.sh）で入れています…")
            _run(["/bin/bash", "-c", "curl -fsSL https://claude.ai/install.sh | bash"])
        claude = find_claude()
        if claude is None:
            raise Stop("Claude Code を入れられませんでした。")
    status = _run([claude, "auth", "status"], capture=True, quiet=True).stdout
    if not re.search(r'"loggedIn":\s*true', status):
        print("\nARK: Claude にログインします。ブラウザが開くので、Claude のアカウントでログインして「承認」を押してください。")
        if _run([claude, "auth", "login", "--claudeai"]).returncode != 0:
            raise Stop("Claude にログインできませんでした。もう一度このインストールを実行してください。")


# --- command line ---------------------------------------------------------------------------------


USAGE = "使い方: ark.py {install|setup|start|stop|restart|status|logs|update|freellmapi}"


def main(argv: list[str]) -> int:
    if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    command = argv[0] if argv else ""
    ark = Ark(Path(__file__).resolve().parent.parent)
    try:
        if command == "install":
            install("--yes" in argv[1:])
        elif command == "setup":
            ark.setup()
        elif command == "start":
            ark.start()
        elif command == "stop":
            ark.stop()
        elif command == "restart":
            ark.stop()
            ark.start()
        elif command == "status":
            return ark.status()
        elif command == "logs":
            ark.logs(int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 50)
        elif command == "update":
            ark.update()
        elif command == "_after_update":
            ark.after_update()
        elif command == "freellmapi":
            sub = argv[1] if len(argv) > 1 else ""
            if sub == "install":
                ark.fl_install()
            elif sub == "start":
                return 0 if ark.fl_start() else 1
            elif sub == "stop":
                ark.fl_stop()
            elif sub == "status":
                return ark.fl_status()
            elif sub == "uninstall":
                ark.fl_uninstall()
            else:
                print("使い方: ark.py freellmapi {install|start|stop|status|uninstall}", file=sys.stderr)
                return 2
        else:
            print(USAGE, file=sys.stderr)
            return 2
    except Stop as exc:
        warn(str(exc))
        return 1
    except KeyboardInterrupt:
        warn("やめました。")
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
