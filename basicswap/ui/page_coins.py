# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

import os

from basicswap.coin_manager import (
    DISK_ESTIMATES,
    MIN_PRUNE_MB,
    MODE_LABELS,
    PRUNABLE_BTC_FAMILY,
    REMOTE_NODE_COINS,
    REMOTE_NODE_DEFAULT_PORTS,
    REMOTE_NODE_PRESETS,
    RESTORE_HEIGHT_ARGS,
    availableAddModes,
    chainDbPath,
    buildAddCoinJob,
    describeInstalledCoin,
    dirSize,
    formatBytes,
    getDisplayName,
    getSupportedCoins,
    isJobActive,
    _checkNoActiveJob,
    hasPrunedChain,
    jobPaths,
    launchJob,
    readJobStatus,
    setPrune,
    switchableModes,
    switchCoinMode,
)
from basicswap.util import toBool
from .util import get_data_entry, get_data_entry_or, have_data_entry


def _checkNoSwaps(swap_client) -> None:
    if len(swap_client.swaps_in_progress) > 0:
        raise ValueError(
            "Swaps are in progress. Wait for them to finish before restarting BasicSwap."
        )


COIN_MANAGER_ACTIONS = (
    "add_coin",
    "set_prune",
    "set_mode",
    "enable_coin",
    "disable_coin",
    "restart_now",
)


def _dockerMode() -> bool:
    return os.getenv("BSX_DOCKER_MODE", "false").lower() in ("1", "true")


def isCoinManagerForm(form_data) -> bool:
    return any(have_data_entry(form_data, k) for k in COIN_MANAGER_ACTIONS)


def handleTorForm(swap_client, form_data, messages, err_messages) -> bool:
    """Settings -> Tor on/off.  Runs basicswap-prepare --enabletor/--disabletor
    as a Coin Manager job (BasicSwap must be stopped to rewrite coin configs);
    the job starts BasicSwap's own Tor before restarting.  Returns True when
    BasicSwap must stop."""
    try:
        want = toBool(get_data_entry_or(form_data, "usetorproxy", "false"))
        have = bool(swap_client.settings.get("use_tor", False))
        if want == have:
            messages.append("Tor is already {}.".format("on" if have else "off"))
            return False
        if _dockerMode():
            raise ValueError("Running in Docker: see doc/tor.md to turn Tor on or off.")
        _checkNoActiveJob(swap_client.data_dir)
        _checkNoSwaps(swap_client)
        launchJob(
            swap_client,
            {
                "action": "tor",
                "coin": None,
                "prepare_args": ["--enabletor" if want else "--disabletor"],
                "env": {},
            },
            restart=True,
        )
        messages.append(
            "Turning Tor {}. BasicSwap will restart; this page reloads when it's back.".format(
                "on" if want else "off"
            )
        )
        return True
    except Exception as e:
        err_messages.append(str(e))
        return False


def handleCoinManagerForm(swap_client, form_data, messages, err_messages) -> bool:
    """Process a Coin Manager action posted from the Settings page.

    Returns True when BasicSwap must stop; the caller does that after rendering
    is prepared, so the helper started by launchJob can take over."""
    shutting_down = False
    docker_mode = _dockerMode()
    try:
        _checkNoActiveJob(swap_client.data_dir)
        restart = not docker_mode and toBool(
            get_data_entry_or(form_data, "auto_restart", "false")
        )
        if have_data_entry(form_data, "add_coin"):
            name = get_data_entry(form_data, "add_coin")
            if docker_mode:
                raise ValueError(
                    "Coins can't be added from the UI in docker mode, use basicswap-prepare --addcoin."
                )
            _checkNoSwaps(swap_client)
            job = buildAddCoinJob(
                swap_client,
                name,
                get_data_entry_or(form_data, "mode_" + name, ""),
                prune_mb=get_data_entry_or(form_data, "prunemb_" + name, ""),
                remote_host=get_data_entry_or(form_data, "remotehost_" + name, ""),
                remote_port=get_data_entry_or(form_data, "remoteport_" + name, ""),
                trust_remote=toBool(
                    get_data_entry_or(form_data, "trustremote_" + name, "false")
                ),
                restore_height=get_data_entry_or(
                    form_data, "restoreheight_" + name, ""
                ),
            )
            wallet_password = get_data_entry_or(form_data, "wallet_password", "")
            is_encrypted, _ = swap_client.getLockedState()
            if is_encrypted and wallet_password == "":
                raise ValueError(
                    "Your wallets are encrypted: enter the wallet password to add a coin."
                )
            launchJob(swap_client, job, restart=True, wallet_password=wallet_password)
            messages.append(
                f"Adding {getDisplayName(name)}: BasicSwap is shutting down, will download and set up the coin, then start again. "
                "This page will reconnect when it's back."
            )
            shutting_down = True
        elif have_data_entry(form_data, "set_mode"):
            name = get_data_entry(form_data, "set_mode")
            if docker_mode:
                raise ValueError(
                    "Storage mode can't be changed from the UI in docker mode."
                )
            _checkNoSwaps(swap_client)
            msg, job = switchCoinMode(
                swap_client,
                name,
                get_data_entry_or(form_data, "newmode_" + name, ""),
                remote_host=get_data_entry_or(form_data, "swremotehost_" + name, ""),
                remote_port=get_data_entry_or(form_data, "swremoteport_" + name, ""),
                trust_remote=toBool(
                    get_data_entry_or(form_data, "swtrustremote_" + name, "false")
                ),
                delete_chain=toBool(
                    get_data_entry_or(form_data, "swdeletechain_" + name, "false")
                ),
            )
            messages.append(msg)
            launchJob(swap_client, job, restart=True)
            messages.append("Restarting BasicSwap to apply it.")
            shutting_down = True
        elif have_data_entry(form_data, "set_prune"):
            name = get_data_entry(form_data, "set_prune")
            coin_settings = swap_client.settings["chainclients"][name]
            if name in PRUNABLE_BTC_FAMILY:
                value = get_data_entry_or(form_data, "prunemb_" + name, "")
                if value == "":
                    raise ValueError("Enter a prune target in MB.")
            else:
                value = get_data_entry_or(form_data, "pruneon_" + name, "false")
            msg = setPrune(name, coin_settings, value)
            messages.append(
                f"{getDisplayName(name)}: {msg} Takes effect after a restart."
            )
            if restart:
                _checkNoSwaps(swap_client)
                launchJob(
                    swap_client, {"action": "restart", "coin": name}, restart=True
                )
                messages.append("Restarting BasicSwap.")
                shutting_down = True
        elif have_data_entry(form_data, "disable_coin") or have_data_entry(
            form_data, "enable_coin"
        ):
            enabling = have_data_entry(form_data, "enable_coin")
            name = get_data_entry(
                form_data, "enable_coin" if enabling else "disable_coin"
            )
            _checkNoSwaps(swap_client)
            if enabling:
                swap_client.enableCoin(name)
            else:
                swap_client.disableCoin(name)
            messages.append(
                f"{getDisplayName(name)} {'enabled' if enabling else 'disabled'}."
            )
            if restart:
                launchJob(
                    swap_client, {"action": "restart", "coin": name}, restart=True
                )
                messages.append("Restarting BasicSwap.")
            else:
                messages.append("BasicSwap is shutting down; start it again to apply.")
            shutting_down = True
        elif have_data_entry(form_data, "restart_now"):
            _checkNoSwaps(swap_client)
            launchJob(swap_client, {"action": "restart"}, restart=True)
            messages.append("Restarting BasicSwap.")
            shutting_down = True
    except Exception as e:
        if swap_client.debug is True:
            swap_client.log.error(str(e))
        err_messages.append(str(e))
    return shutting_down


def getCoinManagerContext(swap_client, shutting_down: bool = False) -> dict:
    from basicswap.bin.prepare import evm_coins

    docker_mode = _dockerMode()
    chainclients = swap_client.settings.get("chainclients", {})
    coins = []
    for name in getSupportedCoins():
        entry = {
            "name": name,
            "display_name": getDisplayName(name),
            "installed": name in chainclients,
            "required": name == "particl",
            "estimates": DISK_ESTIMATES.get(name, {}),
            "is_evm": name in evm_coins,
            "remote_capable": name in REMOTE_NODE_COINS,
            "remote_port_hint": REMOTE_NODE_DEFAULT_PORTS.get(name, ""),
            "remote_presets": REMOTE_NODE_PRESETS.get(name, []),
            "has_restore_height": name in RESTORE_HEIGHT_ARGS,
            "default_prune_mb": PRUNABLE_BTC_FAMILY.get(name),
        }
        if entry["installed"]:
            coin_settings = chainclients[name]
            entry.update(describeInstalledCoin(name, coin_settings))
            entry["switch_modes"] = [
                {
                    "value": m,
                    "label": MODE_LABELS[m],
                    "estimate": entry["estimates"].get(m, ""),
                    "blocked": m == "full"
                    and (
                        entry["mode"] == "pruned" or hasPrunedChain(name, coin_settings)
                    ),
                }
                for m in switchableModes(name)
            ]
            db_path = chainDbPath(name, coin_settings)
            entry["chain_db_size"] = (
                formatBytes(dirSize(db_path))
                if db_path and os.path.isdir(db_path)
                else None
            )
            entry["remote_host_saved"] = coin_settings.get(
                "cm_remote_rpchost",
                (
                    coin_settings.get("rpchost")
                    if coin_settings.get("manage_daemon") is False
                    else ""
                ),
            )
            entry["remote_port_saved"] = coin_settings.get(
                "cm_remote_rpcport",
                (
                    coin_settings.get("rpcport")
                    if coin_settings.get("manage_daemon") is False
                    else ""
                ),
            )
            datadir = coin_settings.get("datadir")
            entry["disk_used"] = (
                formatBytes(dirSize(datadir))
                if datadir and not entry["is_evm"]
                else "—"
            )
        else:
            entry["add_modes"] = [
                {
                    "value": m,
                    "label": MODE_LABELS[m],
                    "estimate": entry["estimates"].get(m, ""),
                }
                for m in availableAddModes(name, evm_coins)
            ]
        coins.append(entry)

    # Installed first, Particl leading, then by name.
    coins.sort(
        key=lambda c: (not c["installed"], not c["required"], c["display_name"].lower())
    )

    summary_counts = {
        "installed": sum(1 for c in coins if c["installed"]),
        "active": sum(1 for c in coins if c["installed"] and c.get("enabled")),
        "available": sum(1 for c in coins if not c["installed"]),
    }
    is_encrypted, _ = swap_client.getLockedState()
    return {
        "coins": coins,
        "counts": summary_counts,
        "min_prune_mb": MIN_PRUNE_MB,
        "wallets_encrypted": is_encrypted,
        "docker_mode": docker_mode,
        "swaps_in_progress": len(swap_client.swaps_in_progress),
        "job_status": readJobStatus(swap_client.data_dir),
        "job_log": jobPaths(swap_client.data_dir)["log"],
        "shutting_down": shutting_down,
        # Pending job from this or another tab: lock every Coin Manager action.
        "job_active": shutting_down or isJobActive(swap_client.data_dir),
    }


def page_coins(self, url_split, post_string):
    # The Coin Manager lives in a Settings tab; keep /coins as a shortcut.
    self.send_response(302)
    self.send_header("Location", "/settings#coinmanager")
    self.end_headers()
    return b""
