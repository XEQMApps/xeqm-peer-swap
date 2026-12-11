#!/usr/bin/env python
# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""Runs a coin manager job while BasicSwap is stopped.

Started by the web UI (basicswap/coin_manager.py).  Waits for the BasicSwap
process to exit, applies a software update or runs basicswap-prepare if the job
needs it, applies storage settings, then starts BasicSwap again with its original
arguments.

Private keys that prepare prints are redacted from the log.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

from basicswap.app_info import INSTALL_STAMP, dependencyStamp
from basicswap.bin.maintenance_server import MaintenanceServer
from basicswap.coin_manager import (
    getDisplayName,
    coreConfPath,
    jobPaths,
    writeConfValue,
    PRUNABLE_BTC_FAMILY,
    PRUNABLE_XMR_FAMILY,
)

WAIT_FOR_EXIT_SECONDS = 15 * 60

KEY_HEADER_RE = re.compile(r"(private key|mnemonic|seed words|zprv|xprv)", re.I)
LONG_SECRET_RE = re.compile(
    r"\b(0x[0-9a-fA-F]{64}|[1-9A-HJ-NP-Za-km-z]{50,}|[0-9a-fA-F]{64})\b"
)


class Redactor:
    """Drops values printed under a key header until the next blank line."""

    def __init__(self):
        self.in_key_block = False

    def __call__(self, line: str) -> str:
        if self.in_key_block:
            if line.strip() == "":
                self.in_key_block = False
                return line
            if ":" in line:
                return line.split(":", 1)[0] + ": [redacted]\n"
            return "[redacted]\n"
        if KEY_HEADER_RE.search(line):
            self.in_key_block = line.rstrip().endswith(":")
        return LONG_SECRET_RE.sub("[redacted]", line)


def applyUpdate(upd: dict, say) -> tuple:
    """Fast-forward the checkout to upd["target"], reinstall deps if they changed.

    On a dependency install failure the checkout is put back, so the restart
    runs the old version with the dependencies it was installed with."""
    repo = upd["repo"]
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")

    def run(cmd, timeout=900):
        say("Running: " + " ".join(cmd))
        rv = subprocess.run(
            cmd, cwd=repo, env=env, capture_output=True, text=True, timeout=timeout
        )
        out = (rv.stdout + rv.stderr).strip()
        if out:
            say(out[-4000:])
        if rv.returncode != 0:
            raise RuntimeError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''} failed")
        return rv.stdout.strip()

    try:
        old_head = run(["git", "rev-parse", "HEAD"])
    except Exception as e:
        return False, f"Update failed: {e}"
    try:
        run(["git", "merge", "--ff-only", upd["target"]])
        say(f"Updated {old_head[:10]} -> {upd['target'][:10]}.")
    except Exception as e:
        return False, f"Update failed, nothing was changed: {e}"

    stamp_path = os.path.join(sys.prefix, INSTALL_STAMP)
    try:
        with open(stamp_path) as fp:
            have = fp.read().strip()
    except OSError:
        have = ""
    want = dependencyStamp(repo)
    if have == want:
        say("Python dependencies unchanged.")
        return True, ""
    try:
        py = sys.executable
        run(
            [
                py,
                "-m",
                "pip",
                "install",
                "--quiet",
                "--require-hashes",
                "-r",
                "requirements.txt",
            ]
        )
        run([py, "-m", "pip", "install", "--quiet", "--no-deps", "-e", repo])
        with open(stamp_path, "w") as fp:
            fp.write(want + "\n")
        say("Python dependencies updated.")
        return True, ""
    except Exception as e:
        try:
            run(["git", "reset", "--keep", old_head])
            say(f"Rolled back to {old_head[:10]}.")
        except Exception as e2:
            say(f"Could not roll back: {e2}")
        return False, f"Dependency install failed, kept the previous version: {e}"


def readJson(path):
    with open(path) as fp:
        return json.load(fp)


def main():
    job_path = sys.argv[1]
    with open(job_path) as fp:
        job = json.load(fp)
    # The job file carries no secrets, but remove it so it can't run twice.
    os.remove(job_path)

    data_dir = job["data_dir"]
    paths = jobPaths(data_dir)
    log_fd = os.open(paths["log"], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    log = os.fdopen(log_fd, "a", buffering=1)

    def say(msg):
        log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")

    def setStatus(state, **extra):
        status = {
            "state": state,
            "coin": job.get("coin"),
            "coin_display": getDisplayName(job["coin"]) if job.get("coin") else None,
            "action": job.get("action"),
            "time": int(time.time()),
        }
        status.update(extra)
        with open(paths["status"], "w") as fp:
            json.dump(status, fp)

    say(f"Coin manager job: {job.get('action')} {job.get('coin', '')}")
    setStatus("waiting_for_shutdown")

    pid = job["wait_pid"]
    start = time.time()
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        except PermissionError:
            pass
        if time.time() - start > WAIT_FOR_EXIT_SECONDS:
            say("BasicSwap did not stop in time, giving up.")
            setStatus("failed", error="BasicSwap did not stop in time.")
            return 1
        time.sleep(1)
    say("BasicSwap has stopped.")
    time.sleep(2)

    # Answer on BasicSwap's address while it's down: a progress page instead of
    # "Unable to connect", and forms posted meanwhile are refused, not lost.
    holding = None
    try:
        with open(os.path.join(data_dir, "basicswap.json")) as fp:
            ui = json.load(fp)
        holding = MaintenanceServer(
            ui.get("htmlhost", "127.0.0.1"),
            int(ui.get("htmlport", 12700)),
            lambda: readJson(paths["status"]),
        )
        holding.start()
    except Exception as e:
        holding = None
        say(f"Holding page not started: {e}")

    def stopHolding():
        nonlocal holding
        if holding:
            try:
                holding.stop()
            except Exception as e:
                say(f"Holding page did not stop cleanly: {e}")
            holding = None

    ok = True
    error = ""
    if job.get("update"):
        setStatus("updating")
        ok, error = applyUpdate(job["update"], say)

    if job.get("prepare_args"):
        setStatus("running_prepare")
        env = dict(os.environ)
        env.update(job.get("env", {}))
        cmd = [
            job["python"],
            "-m",
            "basicswap.bin.prepare",
            f"--datadir={data_dir}",
        ] + job["prepare_args"]
        say("Running: " + " ".join(cmd[2:]))
        redact = Redactor()
        proc = subprocess.Popen(
            cmd,
            cwd=job["cwd"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for line in proc.stdout:
            log.write(redact(line))
        rv = proc.wait()
        if rv != 0:
            ok = False
            error = f"basicswap-prepare exited with code {rv}, see {paths['log']}"
            say(error)
        else:
            say("basicswap-prepare finished.")

    if ok and "prune" in job.get("post", {}):
        coin = job["coin"]
        try:
            with open(os.path.join(data_dir, "basicswap.json")) as fp:
                settings = json.load(fp)
            coin_settings = settings["chainclients"][coin]
            conf_path = coreConfPath(coin, coin_settings)
            value = job["post"]["prune"]
            if coin in PRUNABLE_BTC_FAMILY:
                writeConfValue(conf_path, "prune", int(value))
            elif coin in PRUNABLE_XMR_FAMILY:
                writeConfValue(conf_path, "prune-blockchain", 1 if value else None)
            say(f"Storage setting applied to {conf_path}.")
        except Exception as e:
            say(f"Could not apply storage setting: {e}")

    db_dir = job.get("post", {}).get("delete_chain_dir")
    if ok and db_dir:
        # Only ever the node's lmdb folder inside the coin's datadir: wallets live elsewhere.
        coin = job.get("coin")
        try:
            with open(os.path.join(data_dir, "basicswap.json")) as fp:
                settings = json.load(fp)
            datadir = os.path.realpath(settings["chainclients"][coin]["datadir"])
            target = os.path.realpath(db_dir)
            if os.path.basename(target) != "lmdb" or os.path.dirname(target) != datadir:
                raise ValueError(f"refusing to delete unexpected path {target}")
            shutil.rmtree(target)
            say(f"Deleted the local blockchain at {target}.")
        except Exception as e:
            say(f"Could not delete the local blockchain: {e}")

    # BasicSwap's own Tor must be up before BasicSwap starts if this install
    # uses it (e.g. just turned on in Settings -> Tor), and is stopped when off.
    try:
        with open(os.path.join(data_dir, "basicswap.json")) as fp:
            use_tor = json.load(fp).get("use_tor", False)
        tor_cmd = [job["python"], "-m", "basicswap.bin.tor_launcher", f"--datadir={data_dir}"]
        if not use_tor:
            tor_cmd.append("--stop")
        tor = subprocess.run(
            tor_cmd, cwd=job["cwd"], capture_output=True, text=True, timeout=240
        )
        for line in (tor.stdout + tor.stderr).splitlines():
            say(line)
    except Exception as e:
        say(f"Tor check failed: {e}")

    if job.get("restart", True):
        setStatus("restarting", ok=ok, error=error)
        stopHolding()  # free the UI port for BasicSwap
        cmd = [job["python"], "-m", "basicswap.bin.run"] + job.get("run_args", [])
        console = open(os.path.join(data_dir, "run-console.log"), "a")
        subprocess.Popen(
            cmd,
            cwd=job["cwd"],
            stdin=subprocess.DEVNULL,
            stdout=console,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
            env={k: v for k, v in os.environ.items() if k != "WALLET_ENCRYPTION_PWD"},
        )
        say("BasicSwap restarted.")
    stopHolding()
    setStatus("done" if ok else "failed", error=error)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
