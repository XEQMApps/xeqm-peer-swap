# -*- coding: utf-8 -*-

# Copyright (c) 2026 PeerLabX
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""BasicSwap's own Tor instance for local (non-Docker) installs.

BasicSwap doesn't run Tor itself: it expects a SOCKS proxy and a password-
protected control port.  Upstream's Docker setup provides them with a Tor
container; here init.sh starts this private instance instead, from the torrc
basicswap-prepare --enabletor writes to <datadir>/tor/torrc.

It uses its own ports (LOCAL_TOR_ENV) so it never clashes with a system Tor
service, which distro packages start on 9050, and binds 127.0.0.1 only.

  python -m basicswap.bin.tor_launcher --datadir=DIR [--timeout=SECS]
      Start Tor if this install uses it and it isn't running; wait until it
      has bootstrapped.  Does nothing when Tor is off.
  python -m basicswap.bin.tor_launcher --datadir=DIR --stop
"""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time

# Environment for basicswap-prepare so the configs it writes (torrc, coin
# proxy settings, basicswap.json) point at this instance.  Passed by setup and
# by Coin Manager jobs; harmless when Tor is off.
LOCAL_TOR_ENV = {
    "BSX_LOCAL_TOR": "true",  # bind 127.0.0.1, not 0.0.0.0 as for Docker
    "TOR_PROXY_HOST": "127.0.0.1",
    "TOR_PROXY_PORT": "19050",
    "TOR_CONTROL_PORT": "19051",
    "TOR_DNS_PORT": "19053",
}


def say(msg: str) -> None:
    print(f"[tor] {msg}", flush=True)


def loadSettings(data_dir: str) -> dict:
    with open(os.path.join(data_dir, "basicswap.json")) as fp:
        return json.load(fp)


def torPaths(data_dir: str) -> dict:
    tor_dir = os.path.join(data_dir, "tor")
    return {
        "dir": tor_dir,
        "torrc": os.path.join(tor_dir, "torrc"),
        "data": os.path.join(tor_dir, "data"),
        "log": os.path.join(tor_dir, "tor.log"),
        "pid": os.path.join(tor_dir, "tor.pid"),
    }


def controlQuery(host: str, port: int, password: str, query: str) -> str:
    cmd = f'AUTHENTICATE "{password}"\r\n{query}\r\nQUIT\r\n'.encode()
    with socket.create_connection((host, port), timeout=5) as c:
        c.sendall(cmd)
        out = b""
        while True:
            chunk = c.recv(4096)
            if not chunk:
                break
            out += chunk
    return out.decode(errors="replace")


def bootstrapProgress(settings: dict):
    """Bootstrap percentage, or None if the control port doesn't answer."""
    try:
        r = controlQuery(
            settings.get("tor_proxy_host", "127.0.0.1"),
            int(settings.get("tor_control_port", 9051)),
            settings.get("tor_control_password", ""),
            "GETINFO status/bootstrap-phase",
        )
    except OSError:
        return None
    if "250 OK" not in r.split("\r\n")[0]:
        raise RuntimeError("Tor rejected BasicSwap's control password.")
    for part in r.split():
        if part.startswith("PROGRESS="):
            return int(part.split("=", 1)[1])
    return None


def portOpen(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def ourPid(paths: dict):
    try:
        with open(paths["pid"]) as fp:
            pid = int(fp.read().strip())
        os.kill(pid, 0)
        with open(f"/proc/{pid}/cmdline", "rb") as fp:
            if paths["torrc"].encode() not in fp.read():
                return None
        return pid
    except (OSError, ValueError):
        return None


def start(data_dir: str, timeout: int) -> int:
    settings = loadSettings(data_dir)
    if not settings.get("use_tor", False):
        say("Tor is off for this install.")
        return 0
    paths = torPaths(data_dir)
    if not os.path.isfile(paths["torrc"]):
        say(f"{paths['torrc']} is missing. Re-enable Tor in BasicSwap to recreate it.")
        return 1
    host = settings.get("tor_proxy_host", "127.0.0.1")
    socks_port = int(settings.get("tor_proxy_port", 9050))
    control_port = int(settings.get("tor_control_port", 9051))

    if ourPid(paths) is None:
        busy = [p for p in (socks_port, control_port) if portOpen(host, p)]
        if busy:
            # Something else (e.g. a Tor started by hand) has the ports; use
            # it if it accepts our password, otherwise explain.
            try:
                if bootstrapProgress(settings) is None:
                    raise RuntimeError
            except Exception:
                say(
                    f"Port {busy[0]} is in use by another program, so BasicSwap's Tor "
                    "can't start. Stop that program or change the Tor ports."
                )
                return 1
            say(f"Using the Tor already running on port {control_port}.")
        else:
            tor = shutil.which("tor")
            if not tor:
                say("Tor isn't installed. Run ./install/init.sh to install it.")
                return 1
            os.makedirs(paths["data"], mode=0o700, exist_ok=True)
            cmd = [
                tor,
                "-f", paths["torrc"],
                "DataDirectory", paths["data"],
                "Log", f"notice file {paths['log']}",
                "PidFile", paths["pid"],
                "RunAsDaemon", "0",
            ]
            subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
            say(f"Starting BasicSwap's Tor (SOCKS {host}:{socks_port}).")

    deadline = time.time() + timeout
    last = -1
    while time.time() < deadline:
        try:
            pct = bootstrapProgress(settings)
        except RuntimeError as e:
            say(str(e))
            return 1
        if pct is not None and pct != last:
            say(f"Connecting to the Tor network: {pct}%")
            last = pct
        if pct == 100:
            return 0
        time.sleep(1)
    say(
        f"Tor hasn't finished connecting after {timeout}s; BasicSwap will keep "
        f"waiting for it. Log: {paths['log']}"
    )
    return 0


def stop(data_dir: str) -> int:
    paths = torPaths(data_dir)
    pid = ourPid(paths)
    if pid is None:
        say("BasicSwap's Tor isn't running.")
        return 0
    os.kill(pid, signal.SIGTERM)
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except OSError:
            say("Stopped BasicSwap's Tor.")
            return 0
        time.sleep(0.2)
    say(f"Tor (pid {pid}) is still shutting down.")
    return 0


def main() -> int:
    data_dir = os.path.expanduser("~/.basicswap")
    timeout = 180
    do_stop = False
    for arg in sys.argv[1:]:
        if arg.startswith("--datadir="):
            data_dir = os.path.expanduser(arg.split("=", 1)[1])
        elif arg.startswith("--timeout="):
            timeout = int(arg.split("=", 1)[1])
        elif arg == "--stop":
            do_stop = True
        else:
            print(__doc__)
            return 2
    if not os.path.isfile(os.path.join(data_dir, "basicswap.json")):
        say(f"No BasicSwap install in {data_dir}.")
        return 1
    return stop(data_dir) if do_stop else start(data_dir, timeout)


if __name__ == "__main__":
    sys.exit(main())
