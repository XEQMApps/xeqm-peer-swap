#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""Run the tests and build tests/dashboard/index.html.

Usage, from the repository root:
  .venv/bin/python tests/dashboard/run_tests.py                 # unit suite, ~4 min
  .venv/bin/python tests/dashboard/run_tests.py --suite xeqm    # XEQM tests only
  .venv/bin/python tests/dashboard/run_tests.py --suite all     # needs coin daemons
  .venv/bin/python tests/dashboard/run_tests.py --no-run        # rebuild the page only
  .venv/bin/python tests/dashboard/run_tests.py -- tests/basicswap/test_other.py -k fee

Each run is appended to tests/dashboard/history.json, then index.html is
rewritten with the data embedded, so it opens straight from disk.
"""

import argparse
import datetime
import glob
import json
import os
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HISTORY_PATH = os.path.join(HERE, "history.json")
OUTPUT_PATH = os.path.join(HERE, "index.html")
TEMPLATE_PATH = os.path.join(HERE, "template.html")
CHECKS_PATH = os.path.join(HERE, "manual_checks.json")

MAX_RUNS = 200  # Run totals kept for the trend
MAX_DETAILED_RUNS = 30  # Runs that keep per-test results
MAX_MESSAGE_LEN = 4000

# Test files that start coin daemons or need test binaries (DEFAULT_TEST_BINDIR).
INTEGRATION_FILES = {
    "test_bch_xmr.py",
    "test_btc_xmr.py",
    "test_coins.py",
    "test_electrum.py",
    "test_evm_xmr_p2p.py",
    "test_ltc_xmr.py",
    "test_partblind_xmr.py",
    "test_persistent.py",
    "test_reload.py",
    "test_run.py",
    "test_xmr.py",
    "test_xmr_bids_offline.py",
    "test_xmr_reload.py",
}
INTEGRATION_DIRS = ("tests/basicswap/extended/", "tests/basicswap/selenium/")
SCOPE_PATH = os.path.join(HERE, "scope.json")


def pytest_cmd() -> list:
    # Ignore tox.ini addopts (-v -s) so output stays short and parseable.
    return [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider"]


def file_category(path: str) -> str:
    if path.startswith(INTEGRATION_DIRS) or os.path.basename(path) in INTEGRATION_FILES:
        return "integration"
    return "unit"


def suite_paths(suite: str) -> list:
    if suite == "xeqm":
        return ["tests/basicswap/test_xeqm.py"]
    if suite == "all":
        return ["tests"]
    return [
        os.path.relpath(p, REPO)
        for p in sorted(glob.glob(os.path.join(REPO, "tests/basicswap/test_*.py")))
        if file_category(os.path.relpath(p, REPO)) == "unit"
    ]


def collect_inventory() -> tuple[list, list]:
    """Every test pytest can find, and the files it could not import."""
    # tox.ini skips extended/ and selenium/ even when named, so they go separately.
    collections = (
        ["tests"],
        [
            "-o",
            "norecursedirs=",
            "tests/basicswap/extended",
            "tests/basicswap/selenium",
        ],
    )
    inventory = {}
    errors = {}
    for paths in collections:
        rv = subprocess.run(
            pytest_cmd()
            + ["--collect-only", "-q", "--continue-on-collection-errors"]
            + paths,
            cwd=REPO,
            capture_output=True,
            text=True,
        )
        for line in rv.stdout.splitlines():
            line = line.strip()
            if line.startswith("ERROR "):
                parts = line[len("ERROR ") :].split(" - ", 1)
                path = parts[0].strip()
                errors[path] = {
                    "file": path,
                    "category": file_category(path),
                    "message": parts[1].strip() if len(parts) > 1 else "",
                }
            elif "::" in line:
                path = line.split("::", 1)[0]
                inventory[line] = {
                    "id": line,
                    "file": path,
                    "category": file_category(path),
                }
    return list(inventory.values()), list(errors.values())


def upstream_files() -> list:
    """Test files in the committed tree, written by the BasicSwap developers."""
    rv = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD", "tests"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    return [p for p in rv.stdout.splitlines() if p.endswith(".py")]


def git_info() -> dict:
    def git(*args) -> str:
        try:
            return subprocess.run(
                ["git"] + list(args), cwd=REPO, capture_output=True, text=True
            ).stdout.strip()
        except OSError:
            return ""

    return {
        "commit": git("rev-parse", "--short", "HEAD"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": git("status", "--porcelain", "--untracked-files=no") != "",
    }


def node_id(case) -> str:
    path = case.get("file", "")
    classname = case.get("classname", "")
    module = path[:-3].replace("/", ".") if path.endswith(".py") else ""
    parts = [path]
    if module and classname.startswith(module + "."):
        parts.extend(classname[len(module) + 1 :].split("."))
    elif not path:
        parts = [classname]
    parts.append(case.get("name", ""))
    return "::".join(p for p in parts if p)


def parse_junit(xml_path: str) -> dict:
    results = {}
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        status, message = "passed", ""
        for tag in ("error", "failure", "skipped"):
            el = case.find(tag)
            if el is not None:
                status = {"error": "error", "failure": "failed"}.get(tag, "skipped")
                text = (el.get("message") or "") + "\n" + (el.text or "")
                message = text.strip()[:MAX_MESSAGE_LEN]
                break
        results[node_id(case)] = [status, round(float(case.get("time", 0)), 3), message]
    return results


def run_tests(suite: str, extra_args: list) -> dict:
    paths = extra_args if extra_args else suite_paths(suite)
    with tempfile.TemporaryDirectory() as tmp_dir:
        xml_path = os.path.join(tmp_dir, "junit.xml")
        cmd = pytest_cmd() + [
            "-q",
            "-o",
            "junit_family=xunit1",
            f"--junitxml={xml_path}",
        ]
        started = datetime.datetime.now().astimezone()
        t0 = time.monotonic()
        exit_code = subprocess.run(cmd + paths, cwd=REPO).returncode
        duration = time.monotonic() - t0
        results = parse_junit(xml_path) if os.path.exists(xml_path) else {}

    totals = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for status, _, _ in results.values():
        totals[status] += 1
    run = {
        "started": started.isoformat(timespec="seconds"),
        "duration": round(duration, 1),
        "suite": "custom" if extra_args else suite,
        "args": paths,
        "exit_code": exit_code,
        "totals": totals,
        "results": results,
    }
    run.update(git_info())
    return run


def load_history() -> list:
    if not os.path.exists(HISTORY_PATH):
        return []
    with open(HISTORY_PATH) as fp:
        return json.load(fp)


def save_history(runs: list) -> None:
    runs = runs[-MAX_RUNS:]
    for run in runs[:-MAX_DETAILED_RUNS]:
        run.pop("results", None)
    with open(HISTORY_PATH, "w") as fp:
        json.dump(runs, fp, indent=1)


def build_page(runs: list) -> None:
    inventory, collection_errors = collect_inventory()
    checks = []
    if os.path.exists(CHECKS_PATH):
        with open(CHECKS_PATH) as fp:
            checks = json.load(fp)
    scope = {"areas": [], "files": {}}
    if os.path.exists(SCOPE_PATH):
        with open(SCOPE_PATH) as fp:
            scope = json.load(fp)
    data = {
        "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "inventory": inventory,
        "collection_errors": collection_errors,
        "upstream_files": upstream_files(),
        "scope": scope,
        "runs": runs,
        "checks": checks,
    }
    # Keep "</script>" inside a string from closing the data block.
    data_json = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    with open(TEMPLATE_PATH) as fp:
        page = fp.read().replace("__DASHBOARD_DATA__", data_json)
    with open(OUTPUT_PATH, "w") as fp:
        fp.write(page)
    print(
        f"Dashboard: {OUTPUT_PATH} ({len(inventory)} tests, {len(runs)} runs recorded)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--suite",
        choices=("unit", "xeqm", "all"),
        default="unit",
        help="unit: tests without coin daemons (default), all: tests/ incl. integration",
    )
    parser.add_argument(
        "--no-run", action="store_true", help="rebuild the page from history only"
    )
    parser.add_argument(
        "pytest_args", nargs="*", help="paths or pytest options, after --"
    )
    args = parser.parse_args()

    runs = load_history()
    exit_code = 0
    if not args.no_run:
        run = run_tests(args.suite, args.pytest_args)
        exit_code = run["exit_code"]
        runs.append(run)
        save_history(runs)
    build_page(runs)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
