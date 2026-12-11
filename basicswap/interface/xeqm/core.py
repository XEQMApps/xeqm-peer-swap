# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

import os
import platform
import secrets

from basicswap.interface.xeqm.chainparams import params
from basicswap.interface.xmr.core import XMRPrepare
from basicswap.interface.prepare_util import (
    PrepareContext,
    exitWithError,
    getFileHash,
    getOSDirNames,
)

XEQM_VERSION = os.getenv("XEQM_VERSION", "1.1.4")
XEQM_VERSION_TAG = os.getenv("XEQM_VERSION_TAG", "")
# Release asset names carry the short commit of the release tag.
XEQM_RELEASE_COMMIT = os.getenv("XEQM_RELEASE_COMMIT", "0d87807")

# XEQMLabs releases have no GPG signature, only an unsigned .sha256 beside each
# asset, so the hashes are pinned here and are the trust anchor.  Taken from the
# GitHub release core-v1.1.4.  Update together with XEQM_VERSION.
xeqm_release_hashes = {
    "1.1.4": {
        "ubuntu-22.04-x86_64": "48e4b9e202d988a4e04d4ec841e06f094581537fddb2e33a0a4a62c01a67ccf2",
        "ubuntu-24.04-aarch64": "4ffd64bd364c3ab54d51b8cfdc51770c2472f3618b87f96875382cb36c0727f0",
        "macos-arm64": "7dc627d93da2215e3a50a9294798eee84cfcf7ed2c39d5b7291c23ebe249408c",
        "macos-x86_64": "2c556e23fcf2b2f69ce07e588102688746d9c5ef1b98c23502bd07fb77ab182f",
        "windows-x86_64": "2a644738b7d83a7a1d5e0d10dc84e02478b74c19249712bf5d3f4dee57594324",
    },
}
# Placeholder signer: prepare.py iterates over signers, the hash pin does the check.
xeqm_signers = {"xeqmlabs": ()}

XEQM_RPC_HOST = os.getenv("XEQM_RPC_HOST", "127.0.0.1")
XEQM_RPC_PORT = int(os.getenv("XEQM_RPC_PORT", 39298))
XEQM_P2P_PORT = int(os.getenv("XEQM_P2P_PORT", 0))  # 0 keeps the network default
XEQM_WALLET_RPC_PORT = int(os.getenv("XEQM_WALLET_RPC_PORT", 39498))
XEQM_WALLET_RPC_HOST = os.getenv("XEQM_WALLET_RPC_HOST", "127.0.0.1")

# Mainnet seed nodes written to xeqmd.conf as seed-node= lines.  xeqm-d's
# built-in seed list (src/network_config/mainnet.h) has stale IPs: on
# 2026-12-11 only 2 of its 5 accepted connections, so fresh nodes could sit
# with no peers for many minutes.  IPs, not hostnames: xeqm-d exits if a
# seed-node name doesn't resolve (e.g. starting offline).  Set
# XEQM_SEED_NODES="ip:port,..." to override, or "" to use only the built-ins.
_DEFAULT_XEQM_SEED_NODES = (
    "144.217.7.129:9230",  # seed-1.xeqmlabs.com
    "129.159.176.15:9230",  # seed-2.xeqmlabs.com
    "5.78.221.246:9230",  # seed-3.xeqmlabs.com
    "158.220.116.207:9230",  # seed-4.xeqmlabs.com
    "217.216.108.148:9230",  # seed-5.xeqmlabs.com
    "217.77.5.231:9230",  # pn-2.xeqmlabs.com
    "116.203.197.150:9230",  # pn-4.xeqmlabs.com
    "46.250.241.236:9230",  # pn-5.xeqmlabs.com
)
XEQM_SEED_NODES = [
    n.strip()
    for n in os.getenv("XEQM_SEED_NODES", ",".join(_DEFAULT_XEQM_SEED_NODES)).split(",")
    if n.strip()
]
XEQM_WALLET_RPC_USER = os.getenv("XEQM_WALLET_RPC_USER", "xeqm_wallet_user")
XEQM_WALLET_RPC_PWD = os.getenv("XEQM_WALLET_RPC_PWD", "") or secrets.token_hex(16)
XEQM_RPC_USER = os.getenv("XEQM_RPC_USER", "")
XEQM_RPC_PWD = os.getenv("XEQM_RPC_PWD", "")
# Mainnet tip on 2026-12-10, no BasicSwap XEQM wallet can have funds before it.
DEFAULT_XEQM_RESTORE_HEIGHT = int(os.getenv("DEFAULT_XEQM_RESTORE_HEIGHT", 313000))


class XEQMPrepare(XMRPrepare):
    def getConfigSegment(self, ctx: PrepareContext) -> dict:
        datadir = os.getenv("XEQM_DATA_DIR", os.path.join(ctx.data_dir, self.name))
        config = {
            "connection_type": "rpc",
            "manage_daemon": ctx.should_manage_daemon("XEQM"),
            "manage_wallet_daemon": ctx.should_manage_daemon("XEQM_WALLET"),
            "rpcport": XEQM_RPC_PORT + ctx.port_offset,
            "walletrpcport": XEQM_WALLET_RPC_PORT + ctx.port_offset,
            "rpchost": XEQM_RPC_HOST,
            "walletrpchost": XEQM_WALLET_RPC_HOST,
            "walletrpcuser": XEQM_WALLET_RPC_USER,
            "walletrpcpassword": XEQM_WALLET_RPC_PWD,
            "walletsdir": os.getenv("XEQM_WALLETS_DIR", datadir),
            "datadir": datadir,
            "bindir": os.path.join(ctx.bin_dir, self.name),
            "blocks_confirmed": 10,
            "rpctimeout": 60,
            "walletrpctimeout": 120,
            "walletrpctimeoutlong": 300,
            "core_version_no": self.version + self.version_tag,
            "core_type_group": "xmr",
        }

        if self.rpc_user != "":
            config["rpcuser"] = self.rpc_user
            config["rpcpassword"] = self.rpc_password

        return config

    def getPlatformName(self, ctx: PrepareContext) -> str:
        os_name, _ = getOSDirNames(ctx.bin_arch)
        machine: str = platform.machine().lower()
        if os_name == "osx":
            return "macos-arm64" if machine == "arm64" else "macos-x86_64"
        if os_name == "win":
            return "windows-x86_64"
        if "aarch64" in ctx.bin_arch:
            return "ubuntu-24.04-aarch64"
        if "x86_64" in ctx.bin_arch:
            # Built on the older glibc, so it runs on more distributions.
            return "ubuntu-22.04-x86_64"
        exitWithError(f"No XEQM release build for {ctx.bin_arch}")

    def downloadCore(
        self,
        ctx: PrepareContext,
        bin_dir: str,
        signing_key_name: str,
        extra_opts: dict,
    ) -> tuple:
        platform_name: str = self.getPlatformName(ctx)
        file_ext: str = "zip" if platform_name.startswith("windows") else "tar.gz"

        release_base_url = f"https://github.com/XEQMLabs/xeqm-core/releases/download/core-v{self.version}"
        release_filename = (
            f"XEQM-core-{self.version}-{platform_name}-{XEQM_RELEASE_COMMIT}.{file_ext}"
        )
        release_url = f"{release_base_url}/{release_filename}"
        release_path = os.path.join(bin_dir, release_filename)
        ctx.download_release(release_url, release_path, extra_opts)

        return release_path, platform_name, None

    def verifyCoreHash(
        self, ctx: PrepareContext, release_path: str, assert_path: str
    ) -> str:
        # assert_path carries the platform name from downloadCore.
        platform_name: str = assert_path
        expected_hash = xeqm_release_hashes.get(self.version, {}).get(platform_name)
        if expected_hash is None:
            override = os.getenv("XEQM_RELEASE_SHA256", "")
            if override == "":
                exitWithError(
                    f"No pinned hash for XEQM v{self.version} {platform_name}, set XEQM_RELEASE_SHA256"
                )
            expected_hash = override
        release_hash: str = getFileHash(release_path)
        ctx.logger.info(f"{os.path.basename(release_path)} hash: {release_hash}")
        if release_hash != expected_hash.lower():
            exitWithError(
                f"XEQM release hash mismatch for {release_path}: expected {expected_hash}"
            )
        return release_hash

    def verifyCoreSignature(
        self,
        ctx: PrepareContext,
        gpg,
        release_path: str,
        assert_path: str,
        assert_sig_path: str,
        signing_key_name: str,
        extra_opts: dict,
    ) -> None:
        ctx.logger.warning(
            "XEQM releases are not GPG signed, verified against the pinned SHA256 only."
        )

    def getExtractBins(self) -> list:
        return [params["core_binname"], params["wallet_binname"]]

    def getWalletConfFilename(self) -> str:
        return self.name + "-wallet-rpc.conf"

    def prepareDataDir(
        self,
        ctx: PrepareContext,
        settings: dict,
        chain: str,
        extra_opts: dict,
    ) -> None:
        # xeqm-d rejects unknown options, so this writes only what it accepts.
        core_settings = settings["chainclients"][self.name]
        data_dir = core_settings["datadir"]
        tor_control_password = extra_opts.get("tor_control_password", None)

        if not os.path.exists(data_dir):
            os.makedirs(data_dir)

        conf_filename: str = core_settings.get("config_filename", self.name + "d.conf")
        core_conf_path = os.path.join(data_dir, conf_filename)
        if os.path.exists(core_conf_path):
            exitWithError("{} exists".format(core_conf_path))
        with open(core_conf_path, "w") as fp:
            if chain == "regtest":
                fp.write("regtest=1\n")
                fp.write("keep-fakechain=1\n")
                fp.write("fixed-difficulty=1\n")
            if chain == "testnet":
                fp.write("testnet=1\n")
            config_datadir = data_dir
            if extra_opts.get("use_containers", False) is True:
                config_datadir = "/data"
            fp.write(f"data-dir={config_datadir}\n")
            # Public (restricted) RPC only, the admin listener is not needed.
            fp.write(
                "rpc-public={}:{}\n".format(ctx.rpcbind_ip, core_settings["rpcport"])
            )
            fp.write("rpc-admin=none\n")
            if XEQM_P2P_PORT > 0:
                fp.write(f"p2p-bind-port={XEQM_P2P_PORT + ctx.port_offset}\n")
            if chain == "mainnet":
                for seed in XEQM_SEED_NODES:
                    fp.write(f"seed-node={seed}\n")
            # No prune-blockchain: xeqm-d rejects it in a config file and has pruning disabled.

            if self.rpc_user != "":
                fp.write(f"rpc-login={self.rpc_user}:{self.rpc_password}\n")
            if tor_control_password is not None:
                # xeqm-d has no socks proxy option, see release notes.
                ctx.logger.warning("XEQM daemon p2p traffic does not go through Tor.")

        wallets_dir = core_settings.get("walletsdir", data_dir)
        if not os.path.exists(wallets_dir):
            os.makedirs(wallets_dir)

        wallet_conf_filename: str = core_settings.get(
            "wallet_config_filename", self.getWalletConfFilename()
        )
        wallet_conf_path = os.path.join(wallets_dir, wallet_conf_filename)
        if os.path.exists(wallet_conf_path):
            exitWithError("{} exists".format(wallet_conf_path))
        with open(wallet_conf_path, "w") as fp:
            config_datadir = os.path.join(data_dir, "wallets")
            if extra_opts.get("use_containers", False) is True:
                fp.write(
                    "daemon-address={}:{}\n".format(
                        core_settings["rpchost"], core_settings["rpcport"]
                    )
                )
                config_datadir = "/data"
            if chain == "regtest":
                fp.write("regtest=1\n")
            if chain == "testnet":
                fp.write("testnet=1\n")

            fp.write("rpc-bind-port={}\n".format(core_settings["walletrpcport"]))
            fp.write("rpc-bind-ip={}\n".format(ctx.rpcbind_ip))
            fp.write(f"wallet-dir={config_datadir}\n")
            fp.write("log-file={}\n".format(os.path.join(config_datadir, "wallet.log")))
            fp.write("max-log-files=5\n")
            fp.write(
                "rpc-login={}:{}\n".format(
                    core_settings["walletrpcuser"], core_settings["walletrpcpassword"]
                )
            )
            fp.write(
                "{}={}\n".format(
                    self.getSharedRingDbOpt(),
                    os.path.join(config_datadir, "shared-ringdb"),
                )
            )


prepare_module = XEQMPrepare(
    name=params["name"],
    ticker=params["ticker"],
    version=XEQM_VERSION,
    version_tag=XEQM_VERSION_TAG,
    signers=xeqm_signers,
    rpc_user=XEQM_RPC_USER,
    rpc_password=XEQM_RPC_PWD,
)
