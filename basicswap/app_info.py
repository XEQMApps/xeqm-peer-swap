# -*- coding: utf-8 -*-

# Copyright (c) 2026 The BasicSwap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""Release info from the top-level config.json, and git-based software updates.

The install is a git checkout of the repository named in config.json. Checking for
an update fetches the configured remote/branch and compares commits; updating
fast-forwards the checkout (run by the coin manager helper while BasicSwap is
stopped), reinstalls Python dependencies if they changed, and restarts."""

import hashlib
import json
import os
import shutil
import subprocess

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(REPO_DIR, "config.json")
INSTALL_STAMP = ".bsx-install-stamp"  # also written by init.sh
GIT_TIMEOUT = 60

DEFAULT_CONFIG = {
    "name": "BasicSwap XEQM",
    "version": "unknown",
    "maintainer": "PeerLabX",
    "repository": "",
    "update": {"remote": "origin", "branch": "main"},
}


def loadAppConfig() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_PATH) as fp:
            data = json.load(fp)
        update = data.pop("update", {}) or {}
        cfg.update(data)
        cfg["update"].update(update)
    except (OSError, ValueError):
        pass
    return cfg


def _git(*args, timeout=GIT_TIMEOUT) -> str:
    rv = subprocess.run(
        ["git", "-C", REPO_DIR] + list(args),
        capture_output=True,
        text=True,
        timeout=timeout,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C"),
    )
    if rv.returncode != 0:
        raise RuntimeError(
            (rv.stderr or rv.stdout).strip() or "git {} failed".format(args[0])
        )
    return rv.stdout.strip()


def isGitCheckout() -> bool:
    return shutil.which("git") is not None and os.path.exists(
        os.path.join(REPO_DIR, ".git")
    )


def localInfo() -> dict:
    """Version and checkout details for the About tab. Never raises."""
    cfg = loadAppConfig()
    info = {
        "name": cfg["name"],
        "version": cfg["version"],
        "maintainer": cfg["maintainer"],
        "repository": cfg["repository"],
        "remote": cfg["update"]["remote"],
        "branch": cfg["update"]["branch"],
        "is_git": isGitCheckout(),
        "local_branch": "",
        "commit": "",
        "commit_date": "",
        "dirty": False,
    }
    if not info["is_git"]:
        return info
    try:
        info["local_branch"] = _git("rev-parse", "--abbrev-ref", "HEAD")
        info["commit"] = _git("rev-parse", "--short=10", "HEAD")
        info["commit_date"] = _git("log", "-1", "--format=%cs", "HEAD")
        # Tracked-file changes only; untracked files don't block a fast-forward.
        info["dirty"] = bool(_git("status", "--porcelain", "--untracked-files=no"))
    except Exception:
        pass
    return info


def checkForUpdate() -> dict:
    """Fetch the configured branch and report how far behind this install is."""
    info = localInfo()
    result = {"ok": False, "error": "", "info": info}
    if not info["is_git"]:
        result["error"] = (
            "This install isn't a git checkout, so it can't update itself. "
            "Download the latest version from the repository."
        )
        return result
    remote, branch = info["remote"], info["branch"]
    try:
        _git("fetch", "--quiet", remote, branch)
        target = _git("rev-parse", "FETCH_HEAD")
        behind = int(_git("rev-list", "--count", "HEAD.." + target))
        ahead = int(_git("rev-list", "--count", target + "..HEAD"))
        log = _git("log", "--format=%h%x09%cs%x09%s", "-n", "30", "HEAD.." + target)
        commits = []
        for line in log.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                commits.append(
                    {"hash": parts[0], "date": parts[1], "subject": parts[2]}
                )
        latest_version = ""
        try:
            latest_version = json.loads(_git("show", target + ":config.json")).get(
                "version", ""
            )
        except Exception:
            pass
    except Exception as e:
        result["error"] = "Couldn't reach {} ({}): {}".format(remote, branch, e)
        return result

    result.update(
        {
            "ok": True,
            "target": target,
            "target_short": target[:10],
            "behind": behind,
            "ahead": ahead,
            "commits": commits,
            "latest_version": latest_version or info["version"],
            "update_available": behind > 0,
            "can_update": behind > 0 and ahead == 0 and not info["dirty"],
        }
    )
    if behind > 0 and ahead > 0:
        result["blocked"] = (
            "This checkout has {} local commit(s) not on {}/{}, so it can't be "
            "updated automatically.".format(ahead, remote, branch)
        )
    elif behind > 0 and info["dirty"]:
        result["blocked"] = (
            "This checkout has uncommitted changes to tracked files, so it can't be "
            "updated automatically."
        )
    return result


def dependencyStamp(repo_dir: str = REPO_DIR) -> str:
    h = hashlib.sha256()
    for name in ("requirements.txt", "pyproject.toml"):
        with open(os.path.join(repo_dir, name), "rb") as fp:
            h.update(fp.read())
    return h.hexdigest()


def buildUpdateJob(target: str) -> dict:
    """Job for basicswap.bin.coin_manager_job: fast-forward to target, then restart."""
    cfg = loadAppConfig()
    return {
        "action": "update",
        "coin": None,
        "update": {
            "repo": REPO_DIR,
            "target": target,
            "remote": cfg["update"]["remote"],
            "branch": cfg["update"]["branch"],
        },
    }
