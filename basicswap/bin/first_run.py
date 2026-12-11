#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Copyright (c) 2026 The PeerSwap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""First-run setup page, started by init.sh when no basicswap.json exists yet.

Serves a local page where the user either creates a new wallet (a newly generated
Particl recovery phrase, shown once) or restores from an existing phrase. After the
user confirms they saved it (or enters a valid one), the phrase is piped to basicswap-prepare
over stdin (never argv, never disk), a Particl-only install is created, PeerSwap
is started and the browser is sent to it. Other coins are added later from the
Coin Manager.

The phrase lives only in this process's memory. Reloading the page before Launch
discards it and shows a new one, so the phrase that gets used is always the one
the user saw last. After Launch it is dropped.
"""

import html
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

from basicswap.bin.tor_launcher import LOCAL_TOR_ENV
from basicswap.brand import FAVICON_LINK, LOGO_SVG
from basicswap.contrib.mnemonic import Mnemonic

REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETUP_PATH = "/setup/"
LOG_KEEP_LINES = 400
STARTUP_TIMEOUT = 300


class SetupState:
    def __init__(self, data_dir: str, prepare_args: list, use_tor: bool = True):
        self.data_dir = data_dir
        self.prepare_args = prepare_args
        self.use_tor = use_tor
        self.lock = threading.Lock()
        self.state = "idle"  # idle -> preparing -> starting -> done | failed
        self.pending = {}  # form nonce -> phrase shown with it (latest only)
        self.phrase = None  # phrase committed by Launch, kept until success
        self.restoring = False
        self.log = []
        self.error = ""
        self.ui_url = ""
        self.run_pid = None

    def addLog(self, line: str) -> None:
        line = line.rstrip("\n")
        if self.phrase and self.phrase in line:
            line = line.replace(self.phrase, "[recovery phrase]")
        with self.lock:
            self.log.append(line)
            del self.log[:-LOG_KEEP_LINES]

    def newPhrase(self) -> tuple:
        phrase = Mnemonic("english").generate(strength=256)
        nonce = secrets.token_urlsafe(16)
        with self.lock:
            self.pending = {nonce: phrase}
        return nonce, phrase


def readUiUrl(data_dir: str) -> str:
    with open(os.path.join(data_dir, "basicswap.json")) as fp:
        settings = json.load(fp)
    host = settings.get("htmlhost", "127.0.0.1")
    if host in ("0.0.0.0", "::", ""):
        host = "127.0.0.1"
    return "http://{}:{}/".format(host, settings.get("htmlport", 12700))


def writePrivate(path: str, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fp:
        fp.write(text)


def startupFailure(console: str) -> str:
    msg = "PeerSwap exited during startup, see {}".format(console)
    try:
        with open(console, errors="replace") as fp:
            tail = fp.read()[-20000:]
    except OSError:
        return msg
    for line in tail.splitlines():
        if "Unable to bind" in line:
            return (
                line.split("Error:", 1)[-1].strip()
                + " Another node or PeerSwap is using that port; stop it and try again."
            )
    return msg


def prepareParticl(st: SetupState, env: dict) -> None:
    st.addLog("Setting up Particl (downloads and verifies the Particl Core release)…")
    cmd = [
        sys.executable,
        "-m",
        "basicswap.bin.prepare",
        "--datadir=" + st.data_dir,
        "--particl_mnemonic",
    ] + st.prepare_args
    proc = subprocess.Popen(
        cmd,
        cwd=REPO_DIR,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    proc.stdin.write(st.phrase + "\n")
    proc.stdin.close()
    for line in proc.stdout:
        st.addLog(line)
    rv = proc.wait()
    if rv != 0 or not os.path.exists(os.path.join(st.data_dir, "basicswap.json")):
        raise RuntimeError("basicswap-prepare failed (exit code {}).".format(rv))


def runLogged(st: SetupState, cmd: list, env: dict, what: str) -> None:
    proc = subprocess.Popen(
        cmd,
        cwd=REPO_DIR,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    for line in proc.stdout:
        st.addLog(line)
    rv = proc.wait()
    if rv != 0:
        raise RuntimeError("{} failed (exit code {}).".format(what, rv))


def setupTor(st: SetupState, env: dict) -> None:
    """Turn on Tor for the new install and start PeerSwap's Tor instance."""
    with open(os.path.join(st.data_dir, "basicswap.json")) as fp:
        enabled = json.load(fp).get("use_tor", False)
    if not enabled:
        st.addLog("Turning on Tor…")
        runLogged(
            st,
            [
                sys.executable,
                "-m",
                "basicswap.bin.prepare",
                "--datadir=" + st.data_dir,
                "--enabletor",
            ],
            env,
            "Enabling Tor",
        )
    runLogged(
        st,
        [
            sys.executable,
            "-m",
            "basicswap.bin.tor_launcher",
            "--datadir=" + st.data_dir,
        ],
        env,
        "Starting Tor",
    )


def runSetup(st: SetupState) -> None:
    try:
        env = dict(os.environ)
        env.pop("WALLET_ENCRYPTION_PWD", None)
        env.update(LOCAL_TOR_ENV)
        if os.path.exists(os.path.join(st.data_dir, "basicswap.json")):
            # A retry after prepare already finished: the wallet exists, just start.
            st.addLog("Particl is already set up, skipping to start.")
        else:
            prepareParticl(st, env)
        if st.use_tor:
            setupTor(st, env)

        with st.lock:
            st.state = "starting"
        st.ui_url = readUiUrl(st.data_dir)
        st.addLog("Starting PeerSwap…")
        console = os.path.join(st.data_dir, "run-console.log")
        fd = os.open(console, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        run = subprocess.Popen(
            [sys.executable, "-m", "basicswap.bin.run", "--datadir=" + st.data_dir],
            cwd=REPO_DIR,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=fd,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        os.close(fd)
        st.run_pid = run.pid

        deadline = time.time() + STARTUP_TIMEOUT
        while time.time() < deadline:
            if run.poll() is not None:
                raise RuntimeError(startupFailure(console))
            try:
                with urllib.request.urlopen(st.ui_url, timeout=3):
                    break
            except Exception:
                time.sleep(2)
        else:
            raise RuntimeError("PeerSwap did not answer at {}".format(st.ui_url))

        st.addLog("PeerSwap is running at {}".format(st.ui_url))
        with st.lock:
            st.phrase = None
            st.state = "done"
    except Exception as e:
        st.addLog("ERROR: {}".format(e))
        with st.lock:
            st.error = str(e)
            st.state = "failed"
    finally:
        try:
            if os.path.isdir(st.data_dir):
                writePrivate(
                    os.path.join(st.data_dir, "setup.log"), "\n".join(st.log) + "\n"
                )
        except Exception:
            pass


PAGE_CSS = """
:root{color-scheme:dark;--bg:#12161f;--card:#1a202c;--card2:#212938;--border:#2b3445;--text:#e8edf5;--muted:#94a3b8;--accent:#4f8cff;--warn:#fbbf24;--good:#4ade80;--bad:#f87171}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:760px;margin:3rem auto;padding:0 1.25rem}
h1{font-size:1.5rem;margin:0 0 .25rem}p{margin:.4rem 0}.muted{color:var(--muted)}
.card{background:var(--card);border:1px solid var(--border);border-radius:14px;padding:1.25rem 1.4rem;margin-top:1.25rem}
.title{font-size:.7rem;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);margin-bottom:.75rem}
.words{display:grid;grid-template-columns:repeat(4,1fr);gap:.5rem;counter-reset:w;user-select:all}
.words span{background:var(--card2);border:1px solid var(--border);border-radius:8px;padding:.45rem .6rem;font:500 .95rem ui-monospace,SFMono-Regular,Menlo,monospace}
.words span::before{counter-increment:w;content:counter(w);color:var(--muted);font-size:.72rem;margin-right:.45rem;display:inline-block;min-width:1.1rem;text-align:right}
.row{display:flex;align-items:center;gap:.75rem;flex-wrap:wrap;margin-top:1rem}
.btn{border:1px solid var(--border);background:var(--card2);color:var(--text);border-radius:10px;padding:.55rem 1rem;font:600 .9rem inherit;cursor:pointer}
.btn:hover{border-color:var(--accent)}.btn-primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn[disabled]{opacity:.45;cursor:not-allowed}
.warn{border-color:rgba(251,191,36,.45);background:rgba(251,191,36,.08)}.warn li{margin:.25rem 0}
label.check{display:flex;gap:.6rem;align-items:flex-start;cursor:pointer}label.check input{margin-top:.25rem;width:1.05rem;height:1.05rem}
pre{background:#0d1118;border:1px solid var(--border);border-radius:10px;padding:.75rem;max-height:360px;overflow:auto;font-size:.75rem;white-space:pre-wrap;color:#cbd5e1}
.ok{color:var(--good)}.bad{color:var(--bad)}
a{color:var(--accent)}h2{font-size:1.1rem;margin:.1rem 0 .3rem}
a.choice{display:block;color:inherit;text-decoration:none;transition:border-color .15s}a.choice:hover{border-color:var(--accent)}
textarea{width:100%;background:var(--card2);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:.7rem;font:.95rem ui-monospace,SFMono-Regular,Menlo,monospace;resize:vertical}
textarea:focus{outline:none;border-color:var(--accent)}
@media(max-width:600px){.words{grid-template-columns:repeat(2,1fr)}}
.brand{margin:0 0 1.2rem}.brand svg{height:34px;width:auto;display:block}
"""


def page(title: str, body: str, script: str = "") -> bytes:
    return (
        (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>{}</title>{}<style>{}</style></head><body><main>"
            "<div class='brand'>{}</div>{}</main>{}</body></html>"
        )
        .format(
            html.escape(title),
            FAVICON_LINK,
            PAGE_CSS,
            LOGO_SVG,
            body,
            "<script>{}</script>".format(script) if script else "",
        )
        .encode()
    )


def normalizePhrase(text: str) -> str:
    return " ".join(text.lower().split())


def validatePhrase(phrase: str) -> str:
    """Return an error message, or "" when the phrase is a valid BIP39 mnemonic."""
    words = phrase.split()
    if len(words) not in (12, 15, 18, 21, 24):
        return (
            "A recovery phrase has 12, 15, 18, 21 or 24 words; you entered {}.".format(
                len(words)
            )
        )
    try:
        language = Mnemonic.detect_language(phrase)
    except Exception:
        for w in words:
            if not any(
                w in m.wordlist
                for m in (Mnemonic(lang) for lang in Mnemonic.list_languages())
            ):
                return "\u201c{}\u201d isn't a recovery-phrase word. Check the spelling.".format(
                    w
                )
        return "The words are from different word lists. Check the spelling."
    if not Mnemonic(language).check(phrase):
        return (
            "The phrase doesn't check out. One or more words are wrong or out of order."
        )
    return ""


def choicePage(base: str) -> bytes:
    body = """
<h1>Set up PeerSwap</h1>
<p class="muted">PeerSwap's wallets all come from one Particl recovery phrase. Start a new one, or restore the phrase you already have.</p>

<a class="card choice" href="{base}new">
 <div class="title">New install</div>
 <h2>Create a new wallet</h2>
 <p class="muted">Generates a new 24-word recovery phrase. You'll write it down, then PeerSwap starts.</p>
</a>

<a class="card choice" href="{base}restore">
 <div class="title">Existing phrase</div>
 <h2>Restore from Particl recovery phrase</h2>
 <p class="muted">Enter the phrase from an earlier PeerSwap, BasicSwap or Particl wallet. Your Particl funds reappear after the wallet rescans; other coins come back when you add them in Coin Manager.</p>
</a>
""".format(base=html.escape(base))
    return page("Set up PeerSwap", body)


def restorePage(base: str, error: str = "", phrase: str = "") -> bytes:
    body = """
<h1>Restore from recovery phrase</h1>
<p class="muted"><a href="{base}">← Back</a></p>

<form class="card" method="post" action="{base}restore" autocomplete="off">
 <div class="title">Particl recovery phrase</div>
 <textarea name="phrase" id="phrase" rows="4" spellcheck="false" autocapitalize="off" autocorrect="off"
  placeholder="word1 word2 word3 …" required>{phrase}</textarea>
 {error}
 <p class="muted">12 to 24 words, separated by spaces, in order. It stays on this computer: it's passed straight to the Particl wallet and isn't saved to disk.</p>
 <div class="row">
  <button type="submit" class="btn btn-primary" id="restore">Restore and launch</button>
  <span class="muted">Sets up the Particl wallet only. Add other coins afterwards in Settings → Coin Manager.</span>
 </div>
</form>

<div class="card warn">
 <div class="title">Before you restore</div>
 <ul>
  <li>Don't run the same phrase in two PeerSwap installs at the same time; swaps from both would clash.</li>
  <li>The Particl balance can take a while to appear while the wallet rescans the chain.</li>
 </ul>
</div>
""".format(
        base=html.escape(base),
        phrase=html.escape(phrase),
        error='<p class="bad">{}</p>'.format(html.escape(error)) if error else "",
    )
    script = """
document.querySelector('form').addEventListener('submit',function(){var b=document.getElementById('restore');b.disabled=true;b.textContent='Restoring…';});
"""
    return page("Restore PeerSwap", body, script)


def phrasePage(base: str, nonce: str, phrase: str) -> bytes:
    words = "".join("<span>{}</span>".format(html.escape(w)) for w in phrase.split())
    body = """
<h1>Your new recovery phrase</h1>
<p class="muted">This is shown once. Write it down before you continue. · <a href="{base}">← Back</a></p>

<div class="card">
 <div class="title">Particl recovery phrase · 24 words</div>
 <div class="words" id="words">{words}</div>
 <div class="row">
  <button type="button" class="btn" id="copy">Copy phrase</button>
  <span class="muted" id="copied"></span>
 </div>
</div>

<div class="card warn">
 <div class="title">Why this matters</div>
 <ul>
  <li>This phrase is the master key for <strong>every</strong> wallet PeerSwap creates; all other coins you add later are derived from it.</li>
  <li>It is the only way to recover your funds. PeerSwap does not store it and cannot show it again.</li>
  <li>Keep it offline (on paper is best). Anyone who has it can take your funds.</li>
  <li>If you copied it, paste it somewhere safe now, then clear your clipboard.</li>
 </ul>
</div>

<form class="card" method="post" action="{base}launch">
 <input type="hidden" name="nonce" value="{nonce}">
 <label class="check"><input type="checkbox" name="confirm" value="1" id="confirm">
  <span>I have written down or safely stored all 24 words, in order. I understand this phrase will not be shown again.</span></label>
 <div class="row">
  <button type="submit" class="btn btn-primary" id="launch" disabled>Launch PeerSwap</button>
  <span class="muted">Sets up the Particl wallet only. Add other coins afterwards in Settings → Coin Manager.</span>
 </div>
</form>
""".format(words=words, base=html.escape(base), nonce=html.escape(nonce))
    script = """
var c=document.getElementById('confirm'),l=document.getElementById('launch');
c.addEventListener('change',function(){l.disabled=!c.checked;});
document.getElementById('copy').addEventListener('click',function(){
 var t=[].map.call(document.querySelectorAll('#words span'),function(s){return s.textContent;}).join(' ');
 var done=function(){document.getElementById('copied').textContent='Copied. Store it safely, then clear your clipboard.';};
 if(navigator.clipboard){navigator.clipboard.writeText(t).then(done);}else{var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove();done();}
});
document.querySelector('form').addEventListener('submit',function(){l.disabled=true;l.textContent='Launching…';});
"""
    return page("Set up PeerSwap", body, script)


def progressPage(base: str) -> bytes:
    body = """
<h1>Setting up PeerSwap</h1>
<p class="muted" id="status">Working…</p>
<div class="card"><div class="title">Progress</div><pre id="log"></pre></div>
<div class="row" id="actions"></div>
"""
    script = """
var base=%s;
function tick(){fetch(base+'status',{cache:'no-store'}).then(function(r){return r.json();}).then(function(s){
 var log=document.getElementById('log');var atEnd=log.scrollTop+log.clientHeight>=log.scrollHeight-4;
 log.textContent=s.log.join('\\n');if(atEnd)log.scrollTop=log.scrollHeight;
 var st=document.getElementById('status'),act=document.getElementById('actions');
 if(s.state==='preparing'){st.textContent=(s.restoring?'Restoring':'Setting up')+' the Particl wallet (downloads Particl Core first). This can take a few minutes…';}
 else if(s.state==='starting'){st.textContent='Starting PeerSwap…';}
 else if(s.state==='done'){st.innerHTML='<span class="ok">PeerSwap is running.</span> Opening it now…';setTimeout(function(){location.href=s.ui_url;},1200);return;}
 else if(s.state==='failed'){st.innerHTML='<span class="bad">Setup failed:</span> '+s.error.replace(/[<>&]/g,'');
  act.innerHTML='<form method="post" action="'+base+'retry"><button class="btn btn-primary">Try again</button></form><span class="muted">Retrying uses the same recovery phrase you saved.</span>';return;}
 setTimeout(tick,1500);}).catch(function(){setTimeout(tick,2000);});}
tick();
""" % json.dumps(base)
    return page("Setting up PeerSwap", body, script)


class Handler(BaseHTTPRequestHandler):
    server_version = "PeerSwapSetup"
    sys_version = ""

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    @property
    def st(self) -> SetupState:
        return self.server.setup_state

    def hostAllowed(self) -> bool:
        # Reject DNS-rebinding style requests for other hostnames.
        port = self.server.server_address[1]
        host = (self.headers.get("Host") or "").lower()
        return host in ("127.0.0.1:{}".format(port), "localhost:{}".format(port))

    def send(
        self, code: int, body: bytes, ctype="text/html; charset=utf-8", extra=None
    ):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        # "same-origin" (not "no-referrer"): with no-referrer Firefox sends
        # "Origin: null" on this page's own form posts, which originOk rejects.
        self.send_header("Referrer-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location: str):
        self.send(303, b"", extra={"Location": location})

    def route(self):
        base = SETUP_PATH
        path = self.path.split("?")[0]
        if not self.hostAllowed():
            self.send(404, b"Not found", "text/plain")
            return None, base
        if path in ("/", base.rstrip("/")):
            self.redirect(base)
            return None, base
        if not path.startswith(base):
            self.send(404, b"Not found", "text/plain")
            return None, base
        return path[len(base) :], base

    def originOk(self) -> bool:
        port = self.server.server_address[1]
        allowed = (
            "http://127.0.0.1:{}".format(port),
            "http://localhost:{}".format(port),
        )
        origin = self.headers.get("Origin")
        if origin and origin != "null":
            return origin in allowed
        # No usable Origin (absent, or "null" under strict privacy settings):
        # fall back to the Referer, which same-origin policy still sends here.
        referer = self.headers.get("Referer") or ""
        return any(referer.startswith(a + "/") for a in allowed)

    def do_GET(self):
        sub, base = self.route()
        if sub is None:
            return
        st = self.st
        if sub == "status":
            with st.lock:
                data = {
                    "state": st.state,
                    "log": list(st.log),
                    "error": st.error,
                    "ui_url": st.ui_url,
                    "restoring": st.restoring,
                }
            self.send(200, json.dumps(data).encode(), "application/json")
            return
        if sub not in ("", "new", "restore"):
            self.send(404, b"Not found", "text/plain")
            return
        if st.state == "idle":
            if sub == "new":
                nonce, phrase = st.newPhrase()
                self.send(200, phrasePage(base, nonce, phrase))
            elif sub == "restore":
                self.send(200, restorePage(base))
            else:
                self.send(200, choicePage(base))
        elif st.state == "done":
            self.redirect(st.ui_url)
        else:
            self.send(200, progressPage(base))

    def do_POST(self):
        sub, base = self.route()
        if sub is None:
            return
        st = self.st
        # Forms must come from this page: stops other websites in the same
        # browser from submitting e.g. a restore with an attacker's phrase.
        if not self.originOk():
            self.send(403, b"Forbidden", "text/plain")
            return
        length = min(int(self.headers.get("Content-Length") or 0), 4096)
        form = parse_qs(self.rfile.read(length).decode(errors="replace"))
        if sub == "launch":
            nonce = (form.get("nonce") or [""])[0]
            with st.lock:
                phrase = st.pending.pop(nonce, None) if st.state == "idle" else None
                ok = phrase is not None and (form.get("confirm") or [""])[0] == "1"
                if ok:
                    st.pending = {}
                    st.phrase = phrase
                    st.state = "preparing"
            if ok:
                threading.Thread(target=runSetup, args=(st,), daemon=True).start()
            # A stale or unconfirmed form gets a fresh phrase page.
            self.redirect(base if ok else base + "new")
            return
        if sub == "restore":
            phrase = normalizePhrase((form.get("phrase") or [""])[0])
            error = validatePhrase(phrase)
            if error:
                self.send(200, restorePage(base, error, phrase))
                return
            with st.lock:
                ok = st.state == "idle"
                if ok:
                    st.pending = {}
                    st.phrase = phrase
                    st.restoring = True
                    st.state = "preparing"
            if ok:
                threading.Thread(target=runSetup, args=(st,), daemon=True).start()
            self.redirect(base)
            return
        if sub == "retry":
            with st.lock:
                retry = st.state == "failed" and st.phrase is not None
                if retry:
                    st.state = "preparing"
                    st.error = ""
            if retry:
                threading.Thread(target=runSetup, args=(st,), daemon=True).start()
            self.redirect(base)
            return
        self.send(404, b"Not found", "text/plain")


def openBrowser(url: str) -> None:
    """Best effort; the printed link is what users rely on."""
    opener = shutil.which("xdg-open")
    if os.environ.get("WSL_DISTRO_NAME"):  # WSL: open the Windows browser
        opener = shutil.which("wslview") or shutil.which("explorer.exe")
        if not opener and os.path.exists("/mnt/c/Windows/explorer.exe"):
            opener = "/mnt/c/Windows/explorer.exe"
        if not opener:
            return
    try:
        if opener:
            proc = subprocess.Popen(
                [opener, url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            threading.Thread(target=proc.wait, daemon=True).start()
        else:
            webbrowser.open(url)
    except Exception:
        pass


def printLink(title: str, url: str, notes: list) -> None:
    rule = "=" * 72
    print("")
    print(rule)
    print("  " + title)
    print("")
    print(url)
    print("")
    for note in notes:
        print("  " + note)
    print(rule)
    print("")


def printUsage():
    print("Usage: python -m basicswap.bin.first_run --datadir=DIR [options]")
    print("  --port=N             Setup page port (default 12699)")
    print("  --no-browser         Don't open a browser, just print the URL")
    print("  --prepare-arg=ARG    Extra argument for basicswap-prepare (repeatable)")


def main():
    data_dir = None
    port = 12699
    open_browser = True
    prepare_args = []
    use_tor = True
    for v in sys.argv[1:]:
        if v in ("-h", "--help"):
            printUsage()
            return 0
        if v.startswith("--datadir="):
            data_dir = os.path.abspath(os.path.expanduser(v.split("=", 1)[1]))
        elif v.startswith("--port="):
            port = int(v.split("=", 1)[1])
        elif v == "--no-tor":
            use_tor = False
        elif v == "--no-browser":
            open_browser = False
        elif v.startswith("--prepare-arg="):
            prepare_args.append(v.split("=", 1)[1])
        else:
            print("Unknown argument: " + v)
            printUsage()
            return 1
    if data_dir is None:
        printUsage()
        return 1
    if os.path.exists(os.path.join(data_dir, "basicswap.json")):
        print("PeerSwap is already set up in {}; nothing to do.".format(data_dir))
        return 0

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.setup_state = SetupState(data_dir, prepare_args, use_tor)
    url = "http://127.0.0.1:{}{}".format(port, SETUP_PATH)

    if open_browser:
        openBrowser(url)
    printLink(
        "Open this link in your browser to set up PeerSwap:",
        url,
        [
            "If a browser opened already, you're on the right page.",
            "Keep this terminal open until PeerSwap has started.",
        ],
    )

    def watchDone():
        st = server.setup_state
        while st.state != "done":
            time.sleep(1)
        time.sleep(20)  # let the browser pick up the redirect
        server.shutdown()

    threading.Thread(target=watchDone, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSetup cancelled.")
        return 130
    finally:
        server.server_close()
    st = server.setup_state
    printLink(
        "PeerSwap is running. Open it here:",
        st.ui_url,
        [
            "Logs: {}".format(os.path.join(data_dir, "run-console.log")),
            "Start it again later with ./install/linux/init.sh",
        ],
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
