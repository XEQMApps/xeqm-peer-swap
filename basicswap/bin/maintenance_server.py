# -*- coding: utf-8 -*-

# Copyright (c) 2026 PeerLabX
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""Holding page served on PeerSwap's UI address while a Coin Manager job has
PeerSwap stopped (adding a coin, switching storage, updating).

Without it the browser shows "Unable to connect" for the whole job, and a form
submitted in that window is lost.  Every page shows the job's progress and
reloads into PeerSwap once it is back; POSTs are refused with the same page,
so nothing a user submits meanwhile is half-applied.

It exposes only the job's state, action and coin name: no logs, no settings.
"""

import html
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from basicswap.brand import FAVICON_LINK, LOGO_SVG

MAINTENANCE_HEADER = "X-BSX-Maintenance"

STATE_TEXT = {
    "queued": "Starting…",
    "waiting_for_shutdown": "Waiting for PeerSwap to stop…",
    "updating": "Installing the update…",
    "running_prepare": "Downloading and setting up the coin. This can take a few minutes.",
    "restarting": "Starting PeerSwap again…",
    "done": "Starting PeerSwap again…",
    "failed": "The change failed. PeerSwap is starting again; see Settings → Coin Manager for the log.",
}

ACTION_TEXT = {
    "addcoin": "Adding {coin}",
    "prepare_bin": "Setting up {coin}'s node",
    "restart": "Applying {coin} settings",
    "update": "Updating PeerSwap",
    "tor": "Changing Tor settings",
}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PeerSwap is busy</title>
{favicon}
<style>
 :root {{ color-scheme: light dark; }}
 body {{ font-family: system-ui, sans-serif; margin: 0; min-height: 100vh; display: flex;
        align-items: center; justify-content: center; background: #f3f4f6; color: #111827; }}
 @media (prefers-color-scheme: dark) {{ body {{ background: #111827; color: #e5e7eb; }}
   .card {{ background: #1f2937 !important; border-color: #374151 !important; }} .muted {{ color: #9ca3af !important; }} }}
 .card {{ background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 2rem; max-width: 30rem;
         box-shadow: 0 4px 16px rgba(0,0,0,.06); }}
 h1 {{ font-size: 1.15rem; margin: 0 0 .5rem; display: flex; align-items: center; gap: .6rem; }}
 .muted {{ color: #6b7280; font-size: .9rem; line-height: 1.45; }}
 .spin {{ width: 1rem; height: 1rem; border: 2px solid #9ca3af; border-top-color: #2563eb; border-radius: 50%;
         animation: s 0.9s linear infinite; flex: none; }}
 @keyframes s {{ to {{ transform: rotate(360deg); }} }}
 .brand {{ margin: 0 0 1rem; }} .brand svg {{ height: 30px; width: auto; display: block; }}
 .note {{ margin-top: 1rem; padding: .6rem .8rem; border-radius: 8px; background: rgba(234,179,8,.15); font-size: .9rem; }}
</style></head>
<body><div class="card" role="status" aria-live="polite">
 <div class="brand">{logo}</div>
 <h1><span class="spin" aria-hidden="true"></span><span id="title">{title}</span></h1>
 <p class="muted" id="state">{state}</p>
 <p class="muted">Elapsed: <span id="elapsed">{elapsed}</span>. This page reloads into PeerSwap when it's back.</p>
 {note}
</div>
<script>
(function () {{
  var started = Date.now() - {elapsed_s} * 1000, back = false;
  function fmt(s) {{ var m = Math.floor(s / 60); return (m ? m + 'm ' : '') + (s % 60) + 's'; }}
  setInterval(function () {{
    document.getElementById('elapsed').textContent = fmt(Math.floor((Date.now() - started) / 1000));
  }}, 1000);
  function poll() {{
    fetch('/json/coinmanager_status', {{ cache: 'no-store' }}).then(function (r) {{
      if (!r.headers.get('{header}')) {{ back = true; throw 0; }}
      return r.json();
    }}).then(function (d) {{
      document.getElementById('title').textContent = d.title;
      document.getElementById('state').textContent = d.state_text;
      setTimeout(poll, 2000);
    }}).catch(function () {{
      if (back) {{ window.location.replace({return_to}); return; }}
      // Between this page closing and PeerSwap answering: keep trying.
      setTimeout(function () {{
        fetch('/json/help', {{ cache: 'no-store' }}).then(function (r) {{
          if (r.ok && !r.headers.get('{header}')) window.location.replace({return_to});
          else setTimeout(poll, 2000);
        }}).catch(function () {{ setTimeout(poll, 2000); }});
      }}, 2000);
    }});
  }}
  setTimeout(poll, 2000);
}})();
</script>
</body></html>
"""


class MaintenanceServer:
    def __init__(self, host: str, port: int, read_status):
        self._read_status = read_status
        self._started = time.time()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, code, body: bytes, ctype: str):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Retry-After", "5")
                self.send_header(MAINTENANCE_HEADER, "1")
                self.send_header("X-Frame-Options", "DENY")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def _page(self, posted: bool):
                info = owner.info()
                note = ""
                if posted:
                    note = (
                        '<p class="note">Nothing was changed: PeerSwap is busy with the '
                        "change above. Try again once it's back.</p>"
                    )
                path = self.path.split("?", 1)[0]
                # Return to the same page afterwards; Settings for form posts.
                if posted or not path.startswith("/") or path.startswith("//"):
                    path = "/settings"
                body = PAGE.format(
                    title=html.escape(info["title"]),
                    state=html.escape(info["state_text"]),
                    elapsed=html.escape(info["elapsed"]),
                    elapsed_s=info["elapsed_s"],
                    note=note,
                    logo=LOGO_SVG,
                    favicon=FAVICON_LINK,
                    header=MAINTENANCE_HEADER,
                    return_to=json.dumps(path + "?r=" + str(int(time.time()))),
                )
                self._send(503, body.encode("utf-8"), "text/html; charset=utf-8")

            def do_GET(self):
                if self.path.startswith("/json/"):
                    body = json.dumps(dict(owner.info(), maintenance=True)).encode()
                    self._send(503, body, "application/json")
                else:
                    self._page(posted=False)

            do_HEAD = do_GET

            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    if 0 < n <= 1 << 20:
                        self.rfile.read(n)  # drain; the body is discarded
                except Exception:
                    pass
                if self.path.startswith("/json/"):
                    body = json.dumps(
                        dict(owner.info(), maintenance=True, error="PeerSwap is busy.")
                    ).encode()
                    self._send(503, body, "application/json")
                else:
                    self._page(posted=True)

        ThreadingHTTPServer.allow_reuse_address = True
        self._httpd = ThreadingHTTPServer((host, port), Handler)
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def info(self) -> dict:
        try:
            st = self._read_status() or {}
        except Exception:
            st = {}
        coin = str(st.get("coin_display") or st.get("coin") or "the coin")
        action = str(st.get("action") or "")
        title = ACTION_TEXT.get(action, "Applying a change").format(coin=coin)
        secs = int(time.time() - self._started)
        return {
            "title": title,
            "state": st.get("state", ""),
            "state_text": STATE_TEXT.get(st.get("state", ""), "Working…"),
            "elapsed": (f"{secs // 60}m " if secs >= 60 else "") + f"{secs % 60}s",
            "elapsed_s": secs,
        }

    def start(self):
        self._thread.start()

    def stop(self):
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)
