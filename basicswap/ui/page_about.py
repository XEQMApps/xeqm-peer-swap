# -*- coding: utf-8 -*-

# Copyright (c) 2026 The BasicSwap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""Settings → About: version info, update check and self-update."""

import re

from basicswap import __version__ as bsx_version
from basicswap.app_info import buildUpdateJob, checkForUpdate, localInfo
from basicswap.coin_manager import (
    _checkNoActiveJob,
    isJobActive,
    jobPaths,
    launchJob,
    readJobStatus,
)
from .page_coins import _checkNoSwaps, _dockerMode
from .util import get_data_entry, have_data_entry

ABOUT_ACTIONS = ("about_check", "about_update")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def isAboutForm(form_data) -> bool:
    return any(have_data_entry(form_data, k) for k in ABOUT_ACTIONS)


def handleAboutForm(swap_client, form_data, messages, err_messages) -> tuple:
    """Returns (shutting_down, check_result)."""
    try:
        if have_data_entry(form_data, "about_check"):
            result = checkForUpdate()
            if not result["ok"]:
                err_messages.append(result["error"])
            elif not result["update_available"]:
                messages.append("You're running the latest version.")
            return False, result

        _checkNoActiveJob(swap_client.data_dir)
        target = get_data_entry(form_data, "about_update").strip().lower()
        if not COMMIT_RE.match(target):
            raise ValueError("Invalid update target.")
        if _dockerMode():
            raise ValueError("Running in Docker: update by rebuilding the image.")
        _checkNoSwaps(swap_client)
        # Fetch again so the update applies exactly what was checked, and only
        # when it is still a clean fast-forward.
        result = checkForUpdate()
        if not result["ok"]:
            raise ValueError(result["error"])
        if result.get("target") != target:
            raise ValueError(
                "A newer update was published since you checked. Review it and try again."
            )
        if not result["can_update"]:
            raise ValueError(result.get("blocked") or "Nothing to update.")
        launchJob(swap_client, buildUpdateJob(target), restart=True)
        messages.append(
            "Updating to {}: BasicSwap is shutting down, will update and start again. "
            "This page will reconnect when it's back.".format(result["latest_version"])
        )
        return True, None
    except Exception as e:
        err_messages.append(str(e))
        return False, None


def getAboutContext(swap_client, shutting_down: bool, check_result) -> dict:
    status = readJobStatus(swap_client.data_dir)
    last_update = status if status and status.get("action") == "update" else None
    return {
        "info": localInfo(),
        "bsx_version": bsx_version,
        "check": check_result,
        "shutting_down": shutting_down or isJobActive(swap_client.data_dir),
        "last_update": last_update,
        "log_path": jobPaths(swap_client.data_dir)["log"],
    }
