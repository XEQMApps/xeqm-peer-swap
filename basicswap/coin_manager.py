# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""Coin manager: add coins and adjust blockchain storage from the web UI.

Adding a coin needs basicswap-prepare, which can only run while BasicSwap is
stopped.  The UI writes a job file and launches basicswap/bin/coin_manager_job.py
in its own session; that helper waits for BasicSwap to exit, runs prepare,
applies any storage settings and starts BasicSwap again.
"""

import json
import os
import re
import subprocess
import sys
import time

from basicswap.chainparams import chainparams
from basicswap.ui.util import getCoinName

JOB_FILENAME = "coin_manager_job.json"
LOG_FILENAME = "coin_manager.log"
STATUS_FILENAME = "coin_manager_status.json"

# Smallest prune target Bitcoin Core derived nodes accept, in MiB.
MIN_PRUNE_MB = 550

# Full nodes that write "prune=N" to their .conf.
PRUNABLE_BTC_FAMILY = {
    "bitcoin": 2000,
    "litecoin": 4000,
    "namecoin": 2000,
    "dogecoin": 4000,
    "bitcoincash": 4000,
    "dash": 4000,
    "firo": 4000,
}

# Monero-family daemons: "prune-blockchain=1" in <name>d.conf.
PRUNABLE_XMR_FAMILY = ("monero", "wownero")

ELECTRUM_COINS = {"bitcoin": "btc", "litecoin": "ltc"}

# Monero-family coins that can use a remote node; env prefix used by prepare.
REMOTE_NODE_COINS = {"monero": "XMR", "wownero": "WOW", "xeqm": "XEQM"}
REMOTE_NODE_DEFAULT_PORTS = {"monero": 18081, "wownero": 34568, "xeqm": 9231}
RESTORE_HEIGHT_ARGS = {
    "monero": "xmrrestoreheight",
    "wownero": "wowrestoreheight",
    "xeqm": "xeqmrestoreheight",
}

# Rough on-disk sizes, for guidance only.  Pruned sizes assume the default target.
DISK_ESTIMATES = {
    "particl": {"full": "~ 15 GB"},
    "bitcoin": {
        "full": "~ 750 GB",
        "pruned": "~ 14 GB",
        "electrum": "< 100 MB",
    },
    "litecoin": {
        "full": "~ 200 GB",
        "pruned": "~ 10 GB",
        "electrum": "< 100 MB",
    },
    "monero": {"full": "~ 250 GB", "pruned": "~ 100 GB", "remote": "< 100 MB"},
    "wownero": {"full": "~ 40 GB", "pruned": "~ 15 GB", "remote": "< 100 MB"},
    "xeqm": {"full": "~ 5 GB", "remote": "< 100 MB"},
    "namecoin": {"full": "~ 10 GB", "pruned": "~ 4 GB"},
    "dogecoin": {"full": "~ 200 GB", "pruned": "~ 10 GB"},
    "bitcoincash": {"full": "~ 250 GB", "pruned": "~ 10 GB"},
    "dash": {"full": "~ 50 GB", "pruned": "~ 10 GB"},
    "firo": {"full": "~ 30 GB", "pruned": "~ 10 GB"},
    "pivx": {"full": "~ 25 GB"},
    "decred": {"full": "~ 15 GB"},
}

MODE_LABELS = {
    "electrum": "Light wallet (Electrum)",
    "pruned": "Pruned full node",
    "full": "Full node (no pruning)",
    "remote": "Remote node",
    "web3": "Public RPC (web3)",
}


def getCoinIdByName(name: str):
    for coin_id, params in chainparams.items():
        if params.get("name") == name:
            return coin_id
    return None


def getDisplayName(name: str) -> str:
    coin_id = getCoinIdByName(name)
    if coin_id is None:
        return name.capitalize()
    try:
        return getCoinName(coin_id)
    except Exception:
        return name.capitalize()


def getSupportedCoins():
    # Imported lazily: prepare pulls in every coin's prepare module.
    from basicswap.bin.prepare import known_coins, disabled_coins, evm_coins

    coins = [c for c in known_coins.keys() if c not in disabled_coins]
    coins += [c for c in evm_coins if c not in coins]
    return coins


def availableAddModes(name: str, evm_coins) -> list:
    if name in evm_coins:
        return ["web3"]
    modes = []
    if name in ELECTRUM_COINS:
        modes.append("electrum")
    if name in REMOTE_NODE_COINS:
        modes.append("remote")
    if name in PRUNABLE_BTC_FAMILY or name in PRUNABLE_XMR_FAMILY:
        modes.append("pruned")
    modes.append("full")
    return modes


def coreConfPath(name: str, coin_settings: dict):
    datadir = coin_settings.get("datadir")
    if not datadir:
        return None
    if name in PRUNABLE_XMR_FAMILY or name == "xeqm":
        default = name + "d.conf"
    else:
        default = name + ".conf"
    return os.path.join(datadir, coin_settings.get("config_filename", default))


def readConfValue(conf_path: str, key: str):
    if not conf_path or not os.path.isfile(conf_path):
        return None
    value = None
    with open(conf_path) as fp:
        for line in fp:
            line = line.strip()
            if line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                value = v.strip()
    return value


def writeConfValue(conf_path: str, key: str, value) -> None:
    """Set key=value in a daemon .conf, replacing every existing entry for key.

    value None removes the key."""
    lines = []
    if os.path.isfile(conf_path):
        with open(conf_path) as fp:
            lines = fp.read().splitlines()
    out = []
    written = False
    for line in lines:
        stripped = line.strip()
        if not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k == key:
                if value is not None and not written:
                    out.append(f"{key}={value}")
                    written = True
                continue
        out.append(line)
    if value is not None and not written:
        out.append(f"{key}={value}")
    tmp_path = conf_path + ".tmp"
    with open(tmp_path, "w") as fp:
        fp.write("\n".join(out) + "\n")
    os.replace(tmp_path, conf_path)


def dirSize(path: str, time_limit: float = 2.0):
    """Bytes used under path, or None if the walk took too long."""
    if not path or not os.path.isdir(path):
        return 0
    total = 0
    start = time.time()
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
        if time.time() - start > time_limit:
            return None
    return total


def formatBytes(num) -> str:
    if num is None:
        return "large"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024 or unit == "TB":
            if unit in ("B", "KB"):
                return f"{num:.0f} {unit}"
            return f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} TB"


def describeInstalledCoin(name: str, coin_settings: dict) -> dict:
    """Current storage mode and pruning state of an installed coin."""
    info = {
        "connection_type": coin_settings.get("connection_type", ""),
        "enabled": coin_settings.get("connection_type") not in ("none", None),
        "manage_daemon": coin_settings.get("manage_daemon", False),
        "prune_kind": None,
        "prune_mb": None,
        "prune_on": None,
        "remote_host": None,
    }
    conn = info["connection_type"]
    if not info["enabled"]:
        conn = coin_settings.get("connection_type_prev", "")
        info["manage_daemon"] = coin_settings.get("manage_daemon_prev", False)

    if conn == "electrum":
        info["mode"] = "electrum"
    elif conn == "web3":
        info["mode"] = "web3"
    elif conn == "rpc" and info["manage_daemon"] is False:
        info["mode"] = "remote"
        info["remote_host"] = "{}:{}".format(
            coin_settings.get("rpchost", ""), coin_settings.get("rpcport", "")
        )
    else:
        conf_path = coreConfPath(name, coin_settings)
        if name in PRUNABLE_BTC_FAMILY:
            info["prune_kind"] = "mb"
            raw = readConfValue(conf_path, "prune")
            try:
                prune_mb = int(raw) if raw is not None else 0
            except ValueError:
                prune_mb = 0
            info["prune_mb"] = prune_mb
            info["mode"] = "pruned" if prune_mb > 1 else "full"
        elif name in PRUNABLE_XMR_FAMILY:
            info["prune_kind"] = "flag"
            raw = readConfValue(conf_path, "prune-blockchain")
            info["prune_on"] = raw is not None and raw.strip() not in ("0", "false")
            info["mode"] = "pruned" if info["prune_on"] else "full"
        else:
            info["mode"] = "full"

    info["mode_label"] = MODE_LABELS.get(info["mode"], info["mode"])
    if info["mode"] == "remote" and info["remote_host"]:
        info["mode_label"] += " · " + info["remote_host"]
    return info


def setPrune(name: str, coin_settings: dict, prune_value) -> str:
    """Apply a storage change to an installed full node's .conf.

    Returns a message; raises ValueError on an invalid request."""
    conf_path = coreConfPath(name, coin_settings)
    if not conf_path or not os.path.isfile(conf_path):
        raise ValueError(f"No config file found for {name}.")
    current = describeInstalledCoin(name, coin_settings)

    if name in PRUNABLE_BTC_FAMILY:
        new_mb = int(prune_value)
        if new_mb != 0 and new_mb < MIN_PRUNE_MB:
            raise ValueError(
                f"Prune target must be at least {MIN_PRUNE_MB} MB, or 0 to keep the full chain."
            )
        if new_mb == 0 and current["mode"] == "pruned":
            raise ValueError(
                "A pruned node can't be switched back to a full chain in place; it would need a full re-download."
            )
        writeConfValue(conf_path, "prune", new_mb)
        if new_mb == 0:
            return "Pruning turned off."
        return f"Prune target set to {new_mb} MB."

    if name in PRUNABLE_XMR_FAMILY:
        turn_on = str(prune_value).lower() in ("1", "true", "on")
        if not turn_on and current["prune_on"]:
            raise ValueError(
                "A pruned blockchain can't be un-pruned in place; it would need a full re-download."
            )
        writeConfValue(conf_path, "prune-blockchain", 1 if turn_on else None)
        return "Blockchain pruning turned on." if turn_on else "Blockchain pruning off."

    raise ValueError(f"{getDisplayName(name)} doesn't support pruning.")


def jobPaths(data_dir: str) -> dict:
    return {
        "job": os.path.join(data_dir, JOB_FILENAME),
        "log": os.path.join(data_dir, LOG_FILENAME),
        "status": os.path.join(data_dir, STATUS_FILENAME),
    }


def readJobStatus(data_dir: str):
    path = jobPaths(data_dir)["status"]
    if not os.path.isfile(path):
        return None
    try:
        with open(path) as fp:
            return json.load(fp)
    except Exception:
        return None


def buildAddCoinJob(
    swap_client,
    name: str,
    mode: str,
    prune_mb=None,
    remote_host=None,
    remote_port=None,
    trust_remote=False,
    restore_height=None,
) -> dict:
    """Validated description of an add-coin job for the helper."""
    from basicswap.bin.prepare import evm_coins

    if name not in getSupportedCoins():
        raise ValueError("Unknown coin.")
    if name in swap_client.settings.get("chainclients", {}):
        raise ValueError(f"{getDisplayName(name)} is already installed.")
    if mode not in availableAddModes(name, evm_coins):
        raise ValueError("That storage mode isn't available for this coin.")

    prepare_args = [f"--addcoin={name}"]
    env = {}
    post = {}

    if mode == "electrum":
        prepare_args.append(f"--{ELECTRUM_COINS[name]}-mode=electrum")
    elif name in ELECTRUM_COINS:
        prepare_args.append(f"--{ELECTRUM_COINS[name]}-mode=rpc")

    if mode == "remote":
        host = (remote_host or "").strip()
        if not re.match(r"^[A-Za-z0-9.\-\[\]:]+$", host):
            raise ValueError("Enter a remote node host, such as node.example.com.")
        try:
            port = int(remote_port)
            assert 0 < port < 65536
        except Exception:
            raise ValueError("Enter a valid remote node port.")
        prefix = REMOTE_NODE_COINS[name]
        env[prefix + "_RPC_HOST"] = host
        env[prefix + "_RPC_PORT"] = str(port)
        prepare_args.append(
            "--trustremotenode" if trust_remote else "--trustremotenode=false"
        )

    if name in RESTORE_HEIGHT_ARGS and restore_height not in (None, ""):
        try:
            height = int(restore_height)
            assert height >= 0
        except Exception:
            raise ValueError("Restore height must be a whole number.")
        prepare_args.append(f"--{RESTORE_HEIGHT_ARGS[name]}={height}")

    if name in PRUNABLE_BTC_FAMILY and mode in ("pruned", "full"):
        if mode == "full":
            post["prune"] = 0
        else:
            try:
                mb = (
                    int(prune_mb)
                    if prune_mb not in (None, "")
                    else PRUNABLE_BTC_FAMILY[name]
                )
            except ValueError:
                raise ValueError("Prune target must be a number of MB.")
            if mb < MIN_PRUNE_MB:
                raise ValueError(f"Prune target must be at least {MIN_PRUNE_MB} MB.")
            post["prune"] = mb
    elif name in PRUNABLE_XMR_FAMILY and mode in ("pruned", "full"):
        post["prune"] = 1 if mode == "pruned" else 0

    chain = swap_client.chain
    if chain in ("testnet", "regtest"):
        prepare_args.append(f"--{chain}")

    return {
        "action": "addcoin",
        "coin": name,
        "mode": mode,
        "prepare_args": prepare_args,
        "env": env,
        "post": post,
    }


def launchJob(
    swap_client, job: dict, restart: bool = True, wallet_password: str = ""
) -> None:
    """Write the job file and start the helper in its own session.

    The caller stops BasicSwap afterwards; the helper waits for it to exit."""
    data_dir = swap_client.data_dir
    paths = jobPaths(data_dir)
    job = dict(job)
    job["data_dir"] = data_dir
    job["wait_pid"] = os.getpid()
    job["restart"] = bool(restart)
    job["python"] = sys.executable
    job["run_args"] = sys.argv[1:]
    job["cwd"] = os.getcwd()
    job["created"] = int(time.time())

    fd = os.open(paths["job"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fp:
        json.dump(job, fp, indent=2)

    with open(paths["status"], "w") as fp:
        json.dump(
            {
                "state": "queued",
                "coin": job.get("coin"),
                "action": job.get("action"),
                "time": int(time.time()),
            },
            fp,
        )

    env = dict(os.environ)
    if wallet_password:
        # Passed through the environment, never written to disk or argv.
        env["WALLET_ENCRYPTION_PWD"] = wallet_password
    package_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env["PYTHONPATH"] = package_root + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    subprocess.Popen(
        [sys.executable, "-m", "basicswap.bin.coin_manager_job", paths["job"]],
        cwd=job["cwd"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
