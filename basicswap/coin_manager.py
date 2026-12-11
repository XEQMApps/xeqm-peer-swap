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
import threading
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
# XEQM remote wallets use 9232 (public restricted RPC); 9231 is admin-only.
REMOTE_NODE_DEFAULT_PORTS = {"monero": 18081, "wownero": 34568, "xeqm": 9232}

# Public nodes offered in the remote node dropdowns.  Third-party nodes see the
# wallet's IP and lookups, so they are never marked trusted.  Checked 2026-12-11.
REMOTE_NODE_PRESETS = {
    "monero": [
        {"label": "Cake Wallet", "host": "xmr-node.cakewallet.com", "port": 18081},
        {"label": "Seth for Privacy", "host": "node.sethforprivacy.com", "port": 18089},
        {"label": "MoneroDevs", "host": "node.monerodevs.org", "port": 18089},
        {"label": "HashVault", "host": "nodes.hashvault.pro", "port": 18081},
        {"label": "Stack Wallet", "host": "monero.stackwallet.com", "port": 18081},
        {"label": "Mullvad", "host": "monero.mullvad.net", "port": 18081},
    ],
    "wownero": [
        {"label": "spippolatori.it", "host": "spippolatori.it", "port": 34568},
    ],
    # Same list as xeqm-cake-wallet assets/xeqm_node_list.yml (pn-2 is its default).
    "xeqm": [
        {"label": "XEQMLabs US Central (pn-2)", "host": "pn-2.xeqmlabs.com", "port": 9232},
        {"label": "XEQMLabs US Central (pn-1)", "host": "pn-1.xeqmlabs.com", "port": 9232},
        {"label": "XEQMLabs EU (pn-3)", "host": "pn-3.xeqmlabs.com", "port": 9232},
        {"label": "XEQMLabs EU (pn-4)", "host": "pn-4.xeqmlabs.com", "port": 9232},
        {"label": "XEQMLabs Sydney (pn-5)", "host": "pn-5.xeqmlabs.com", "port": 9232},
    ],
}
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


ACTIVE_JOB_STATES = (
    "queued",
    "waiting_for_shutdown",
    "updating",
    "running_prepare",
    "restarting",
)
# A job still "active" after this long is assumed to have died.
ACTIVE_JOB_MAX_AGE = 30 * 60


# One job per BasicSwap process: once a job is launched this process is about
# to stop, so every later request is refused.  The lock makes check-and-launch
# atomic, as the HTTP server handles requests on parallel threads.
_job_lock = threading.Lock()
_job_launched = False


def isJobActive(data_dir: str) -> bool:
    """True while a Coin Manager job / update is pending or running."""
    if _job_launched:
        return True
    paths = jobPaths(data_dir)
    now = time.time()
    busy = False
    try:
        busy = now - os.path.getmtime(paths["job"]) < ACTIVE_JOB_MAX_AGE
    except OSError:
        pass
    if not busy:
        try:
            with open(paths["status"]) as fp:
                st = json.load(fp)
            busy = (
                st.get("state") in ACTIVE_JOB_STATES
                and now - int(st.get("time", 0)) < ACTIVE_JOB_MAX_AGE
            )
        except (OSError, ValueError):
            pass
    return busy


def _checkNoActiveJob(data_dir: str) -> None:
    """Refuse a second job while one is pending: BasicSwap keeps serving pages
    for a few seconds while it shuts down, and a second post would overwrite
    the first job before its helper reads it."""
    if isJobActive(data_dir):
        raise ValueError(
            "Another change is already being applied and BasicSwap is about to "
            "restart. Wait for it to finish, then try again."
        )


def launchJob(
    swap_client, job: dict, restart: bool = True, wallet_password: str = ""
) -> None:
    """Write the job file and start the helper in its own session.

    The caller stops BasicSwap afterwards; the helper waits for it to exit."""
    global _job_launched
    with _job_lock:
        _checkNoActiveJob(swap_client.data_dir)
        _launchJob(swap_client, job, restart, wallet_password)
        _job_launched = True


def _launchJob(swap_client, job: dict, restart: bool, wallet_password: str) -> None:
    from basicswap.bin.tor_launcher import LOCAL_TOR_ENV

    data_dir = swap_client.data_dir
    paths = jobPaths(data_dir)
    job = dict(job)
    # prepare writes Tor proxy settings into coin configs: point them at
    # BasicSwap's own Tor instance (bin/tor_launcher.py).
    job["env"] = {**LOCAL_TOR_ENV, **job.get("env", {})}
    job["data_dir"] = data_dir
    job["wait_pid"] = os.getpid()
    job["restart"] = bool(restart)
    job["python"] = sys.executable
    job["run_args"] = sys.argv[1:]
    job["cwd"] = os.getcwd()
    job["created"] = int(time.time())

    try:
        os.remove(paths["job"])  # stale: isJobActive() already ruled out a live one
    except FileNotFoundError:
        pass
    # O_EXCL: fails rather than overwrite if another process got here first.
    fd = os.open(paths["job"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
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


# ---------- Connection / peer info for the coin manager's "Peers" panel ----------

PEER_LIST_LIMIT = 50


def _configuredSeeds(name: str, coin_settings: dict) -> list:
    """Seed / added nodes written in the coin's .conf, if any."""
    conf_path = coreConfPath(name, coin_settings)
    if not conf_path or not os.path.isfile(conf_path):
        return []
    keys = (
        "addnode",
        "seednode",
        "connect",
        "add-peer",
        "add-priority-node",
        "add-exclusive-node",
        "seed-node",
    )
    seeds = []
    with open(conf_path) as fp:
        for line in fp:
            line = line.strip()
            if line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() in keys:
                seeds.append({"type": k.strip(), "address": v.strip()})
    return seeds


def _xeqmAdminRequest(datadir: str, command: str, timeout_ms: int = 4000) -> dict:
    """Query xeqm-d over its local OxenMQ admin socket (<datadir>/lokid.sock).

    The public RPC port BasicSwap uses refuses admin calls like
    get_connections; the unix socket is only reachable by this user."""
    import zmq

    sock_path = os.path.join(datadir, "lokid.sock")
    if not os.path.exists(sock_path):
        raise ValueError("XEQM admin socket not found.")
    ctx = zmq.Context.instance()
    s = ctx.socket(zmq.DEALER)
    s.setsockopt(zmq.LINGER, 0)
    s.setsockopt(zmq.RCVTIMEO, timeout_ms)
    try:
        s.connect("ipc://" + sock_path)
        s.send_multipart([command.encode(), b"cm", b"{}"])
        parts = s.recv_multipart()
    finally:
        s.close()
    if len(parts) < 4 or parts[0] != b"REPLY" or parts[2] != b"200":
        raise ValueError("Unexpected reply from the XEQM node.")
    return json.loads(parts[3])


def _btcPeers(ci) -> list:
    peers = []
    for p in ci.rpc("getpeerinfo"):
        peers.append(
            {
                "address": p.get("addr", ""),
                "direction": "inbound" if p.get("inbound") else "outbound",
                "type": p.get("connection_type", ""),
                "version": p.get("subver", ""),
                "height": p.get("synced_blocks", p.get("startingheight")),
                "ping_ms": (
                    round(p["pingtime"] * 1000)
                    if p.get("pingtime") is not None
                    else None
                ),
                "connected_s": max(
                    0, int(time.time()) - int(p.get("conntime", time.time()))
                ),
            }
        )
    return peers


def _xmrFamilyPeers(conns: list) -> list:
    peers = []
    for c in conns:
        peers.append(
            {
                "address": "{}:{}".format(
                    c.get("ip", c.get("address", "")), c.get("port", "")
                ),
                "direction": "inbound" if c.get("incoming") else "outbound",
                "type": c.get("state", ""),
                "version": "",
                "height": c.get("height"),
                "ping_ms": None,
                "connected_s": (
                    int(c.get("live_ms", 0) / 1000)
                    if c.get("live_ms") is not None
                    else c.get("live_time")
                ),
            }
        )
    return peers


def getCoinConnections(swap_client, name: str) -> dict:
    """What an installed coin is connected to, for display in the UI."""
    chainclients = swap_client.settings.get("chainclients", {})
    if name not in chainclients:
        raise ValueError("Coin not installed.")
    coin_settings = chainclients[name]
    info = describeInstalledCoin(name, coin_settings)
    out = {
        "coin": name,
        "display_name": getDisplayName(name),
        "mode": info["mode"],
        "mode_label": info["mode_label"],
        "kind": "",
        "server": None,
        "peers": [],
        "peer_count": None,
        "seeds": [],
        "note": "",
    }
    if not info["enabled"]:
        out["note"] = "This coin is disabled, so it isn't connected to anything."
        return out

    coin_id = getCoinIdByName(name)
    ci = swap_client.ci(coin_id)

    if info["mode"] == "electrum":
        out["kind"] = "electrum"
        server = ci.getElectrumServer() if hasattr(ci, "getElectrumServer") else None
        out["server"] = server
        out["note"] = (
            "Light wallet: connected to one Electrum server instead of peer nodes."
            if server
            else "Light wallet: not connected to an Electrum server right now."
        )
        return out

    if info["mode"] == "web3":
        out["kind"] = "rpc_endpoint"
        out["server"] = getattr(ci, "_rpc_url", None) or coin_settings.get("rpc_url")
        out["note"] = "Uses a public JSON-RPC endpoint, not peer nodes."
        return out

    if info["mode"] == "remote":
        out["kind"] = "remote_node"
        out["server"] = "{}:{}".format(
            coin_settings.get("rpchost", ""), coin_settings.get("rpcport", "")
        )
        out["note"] = (
            "Remote node: your wallet talks only to this node; it handles the peer connections."
        )
        return out

    out["kind"] = "peers"
    out["seeds"] = _configuredSeeds(name, coin_settings)
    if name == "xeqm":
        data = _xeqmAdminRequest(coin_settings["datadir"], "admin.get_connections")
        out["peers"] = _xmrFamilyPeers(data.get("connections", []))
    elif name in PRUNABLE_XMR_FAMILY:
        try:
            out["peers"] = _xmrFamilyPeers(
                ci.rpc("get_connections").get("connections", [])
            )
        except Exception:
            nfo = ci.rpc("get_info")
            out["peer_count"] = (nfo.get("outgoing_connections_count") or 0) + (
                nfo.get("incoming_connections_count") or 0
            )
            out["note"] = (
                "The node's restricted RPC hides individual peers; showing the count only."
            )
    else:
        out["peers"] = _btcPeers(ci)
    if out["peer_count"] is None:
        out["peer_count"] = len(out["peers"])
    out["peers"] = sorted(out["peers"], key=lambda p: p["direction"] != "outbound")[
        :PEER_LIST_LIMIT
    ]
    if out["peer_count"] == 0 and not out["note"]:
        out["note"] = (
            "No peers connected. The node finds peers through DNS seeds and its saved peer list; "
            "adding seed nodes to its config can help."
        )
    return out


# ---------- Switching storage mode on an installed Monero-family coin ----------

XMR_FAMILY_SWITCHABLE = ("monero", "wownero", "xeqm")


def switchableModes(name: str) -> list:
    """Storage modes an installed coin can be switched between from the UI."""
    if name in PRUNABLE_XMR_FAMILY:
        return ["remote", "pruned", "full"]
    if name == "xeqm":
        return ["remote", "full"]
    return []


def _localRpcPort(name: str, conf_path: str):
    if name == "xeqm":
        v = readConfValue(conf_path, "rpc-public")
        return int(v.rsplit(":", 1)[1]) if v and ":" in v else None
    v = readConfValue(conf_path, "rpc-bind-port")
    return int(v) if v else None


def _coreBinPath(name: str, coin_settings: dict) -> str:
    coin_id = getCoinIdByName(name)
    binname = coin_settings.get(
        "core_binname", chainparams[coin_id].get("core_binname", name + "d")
    ) + (".exe" if os.name == "nt" else "")
    return os.path.join(coin_settings.get("bindir", ""), binname)


def chainDbPath(name: str, coin_settings: dict):
    """The blockchain database folder of a Monero-family node (not the wallets)."""
    datadir = coin_settings.get("datadir")
    if name not in XMR_FAMILY_SWITCHABLE or not datadir:
        return None
    return os.path.join(datadir, "lmdb")


def hasPrunedChain(name: str, coin_settings: dict) -> bool:
    """True if a pruned blockchain database is already on disk."""
    if name not in PRUNABLE_XMR_FAMILY:
        return False
    conf_path = coreConfPath(name, coin_settings)
    datadir = coin_settings.get("datadir", "")
    db_exists = os.path.isfile(os.path.join(datadir, "lmdb", "data.mdb"))
    return db_exists and readConfValue(conf_path, "prune-blockchain") not in (None, "0")


def saveSettings(swap_client) -> None:
    import shutil

    settings_path = os.path.join(swap_client.data_dir, "basicswap.json")
    shutil.copyfile(settings_path, settings_path + ".last")
    tmp_path = settings_path + ".tmp"
    with open(tmp_path, "w") as fp:
        json.dump(swap_client.settings, fp, indent=4)
    os.replace(tmp_path, settings_path)


def switchCoinMode(
    swap_client,
    name,
    new_mode,
    remote_host=None,
    remote_port=None,
    trust_remote=False,
    delete_chain=False,
):
    """Switch an installed Monero-family coin between remote node, pruned local
    node and full local node.

    Updates basicswap.json and the daemon .conf.  Returns (message, job): job is
    the helper job that must run while BasicSwap restarts."""
    if name not in XMR_FAMILY_SWITCHABLE:
        raise ValueError(f"{getDisplayName(name)} can't be switched here.")
    if new_mode not in switchableModes(name):
        raise ValueError("That storage mode isn't available for this coin.")
    cs = swap_client.settings["chainclients"][name]
    cur = describeInstalledCoin(name, cs)
    if not cur["enabled"]:
        raise ValueError("Enable the coin before changing its storage mode.")
    if new_mode == cur["mode"]:
        raise ValueError(f"{getDisplayName(name)} is already using that mode.")
    if new_mode == "full" and (cur["mode"] == "pruned" or hasPrunedChain(name, cs)):
        raise ValueError(
            "A pruned blockchain can't become a full one in place; it would need a full re-download."
        )

    display = getDisplayName(name)
    conf_path = coreConfPath(name, cs)
    job = {"action": "restart", "coin": name}

    if new_mode in ("pruned", "full"):
        if not conf_path or not os.path.isfile(conf_path):
            raise ValueError(
                f"{display}'s node config is missing ({conf_path}); the local node can't be started."
            )
        local_port = _localRpcPort(name, conf_path)
        if not local_port:
            raise ValueError(f"Couldn't read the local RPC port from {conf_path}.")
        if not os.path.isfile(_coreBinPath(name, cs)):
            # Download just the node program; settings are left alone.
            job = {
                "action": "prepare_bin",
                "coin": name,
                "prepare_args": ["--preparebinonly", f"--withcoin={name}"],
            }
        if cur["mode"] == "remote":
            # Remembered so switching back to remote restores the same node.
            cs["cm_remote_rpchost"] = cs.get("rpchost")
            cs["cm_remote_rpcport"] = cs.get("rpcport")
            cs["cm_remote_trusted"] = cs.get("trusted_daemon", False)
            cs["cm_remote_autoselect"] = cs.get("automatically_select_daemon", False)
        cs["manage_daemon"] = True
        cs["rpchost"] = "127.0.0.1"
        cs["rpcport"] = local_port
        cs["trusted_daemon"] = True
        cs["automatically_select_daemon"] = False
        if name in PRUNABLE_XMR_FAMILY:
            writeConfValue(
                conf_path, "prune-blockchain", 1 if new_mode == "pruned" else None
            )
        msg = (
            f"{display} will run its own {'pruned' if new_mode == 'pruned' else 'full'} node. "
            "It has to download the blockchain first; until it catches up the node uses a "
            "bootstrap node, so the wallet keeps working but swaps should wait for the sync."
        )
    else:  # remote
        host = (remote_host or "").strip() or cs.get("cm_remote_rpchost") or ""
        port = remote_port or cs.get("cm_remote_rpcport")
        if not re.match(r"^[A-Za-z0-9.\-\[\]:]+$", host):
            raise ValueError("Enter a remote node host, such as node.example.com.")
        try:
            port = int(port)
            assert 0 < port < 65536
        except Exception:
            raise ValueError("Enter a valid remote node port.")
        cs["manage_daemon"] = False
        cs["rpchost"] = host
        cs["rpcport"] = port
        cs["trusted_daemon"] = bool(trust_remote)
        cs["automatically_select_daemon"] = bool(
            cs.get("cm_remote_autoselect", False)
        ) and bool(cs.get("remote_daemon_urls"))
        msg = f"{display} will use the remote node {host}:{port}. "
        db_path = chainDbPath(name, cs)
        if delete_chain and db_path and os.path.isdir(db_path):
            freed = formatBytes(dirSize(db_path, time_limit=10))
            job["post"] = {"delete_chain_dir": db_path}
            msg += f"The local blockchain ({freed}) will be deleted after BasicSwap stops; wallets are kept."
        else:
            msg += "The local blockchain data stays on disk, so you can switch back without re-downloading."

    saveSettings(swap_client)
    return msg, job
