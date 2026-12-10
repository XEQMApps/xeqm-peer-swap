#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""XEQM interface tests that run without an xeqm-d node."""

import base64
import json
import logging
import os
import tempfile
import threading
import unittest
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer

from basicswap.chainparams import (
    Coins,
    getCoinIdFromName,
    getCoinIdFromTicker,
    scriptless_coins,
    xmr_based_coins,
)
from basicswap.interface.prepare_util import PrepareContext
from basicswap.interface.xeqm.core import prepare_module as xeqm_prepare
from basicswap.interface.xeqm.xeqm import (
    LOCK_TX_WEIGHT,
    TX_PRIORITY_UNIMPORTANT,
    XEQMInterface,
    calculate_fee,
    estimate_tx_weight,
)
from basicswap.rpc_xmr import callrpc_xmr
from basicswap.util_xmr import decode_address
from tests.basicswap.util.common import REQUIRED_SETTINGS

# Made by xeqm-rpc v1.1.4 generate_from_keys on mainnet.
MAINNET_ADDRESS = "XEQMaPhU6567w4xAHi8Hgm2GLHXEG5EUbGVakhkTgsP3VWBMnN112S8b1dwvLCiNePAp27YG5rH5653ye2Vzwr9x6X2dZs4aAv"
# Mainnet get_fee_estimate: fee_per_byte, fee_per_output, quantization_mask
MAINNET_FEE_ESTIMATE = {
    "fee_per_byte": 137,
    "fee_per_output": 5000000,
    "quantization_mask": 10,
    "status": "OK",
}


def ci_xeqm(network: str = "mainnet") -> XEQMInterface:
    coin_settings = {"rpcport": 0, "walletrpcport": 0, "walletrpcauth": "none"}
    coin_settings.update(REQUIRED_SETTINGS)
    return XEQMInterface(coin_settings, network)


class Test(unittest.TestCase):
    def test_coin_registered(self):
        assert getCoinIdFromName("xeqm") == Coins.XEQM
        assert getCoinIdFromTicker("XEQM") == Coins.XEQM
        assert Coins.XEQM in xmr_based_coins
        assert Coins.XEQM in scriptless_coins

    def test_address(self):
        ci = ci_xeqm()
        assert ci.isValidAddress(MAINNET_ADDRESS)
        Ks, Kv = decode_address(MAINNET_ADDRESS, ci._addr_prefix)
        assert ci.encodeSharedAddress(Kv, Ks) == MAINNET_ADDRESS

        k_view = ci.getNewRandomKey()
        k_spend = ci.getNewRandomKey()
        addr = ci.getAddressFromKeys(k_view, k_spend)
        assert addr.startswith("XEQM")
        assert ci.isValidAddress(addr)

        # Testnet uses other prefixes
        assert not ci_xeqm("testnet").isValidAddress(MAINNET_ADDRESS)

    def test_tx_weight(self):
        # estimate_tx_weight(1, 11, 2, 44, clsag) in xeqm-core wallet2.cpp
        assert estimate_tx_weight(1, 2) == 1494
        assert LOCK_TX_WEIGHT == 1494
        # Each extra input: vin entry, CLSAG and pseudo out
        assert estimate_tx_weight(2, 2) - estimate_tx_weight(1, 2) == 543
        assert estimate_tx_weight(1, 16) > estimate_tx_weight(1, 2)

    def test_fee(self):
        # Matches the fee xeqm-rpc computes at the unimportant priority
        assert calculate_fee(1494, 2, 137, 5000000, 10) == 10204680
        # Rounds up to the quantization mask
        assert calculate_fee(1, 0, 1, 0, 10) == 10
        assert calculate_fee(1, 0, 1, 0, 0) == 1

        ci = ci_xeqm()
        calls = []

        def rpc(method, params=None, wallet=None, timeout=None):
            calls.append((method, params))
            return MAINNET_FEE_ESTIMATE

        ci.rpc = rpc
        assert ci.getLockTxFee() == 10204680
        rate: int = ci.getLockTxFeeRate()
        assert ci.feeForVSize(rate, ci.est_lock_tx_vsize()) >= 10204680
        assert ci.getRedeemFeeRate() == rate
        fee_rate, src = ci.get_fee_rate()
        assert src == "get_fee_estimate"
        assert ci.make_int(fee_rate) == rate
        assert all(method == "get_fee_estimate" for method, _ in calls)

    def test_daemon_rpc_never_sends_null_params(self):
        sent = []

        def make_rpc_func(*args, **kwargs):
            def rpc(method, params=None, wallet=None, timeout=None):
                sent.append((method, params, timeout))
                return {}

            return rpc

        with mock.patch("basicswap.interface.xmr.xmr.make_xmr_rpc_func", make_rpc_func):
            ci = ci_xeqm()
        ci.rpc("get_fee_estimate")
        ci.rpc("get_block_count", timeout=5)
        ci.rpc("get_block", {"height": 1})
        # The daemon rejects "params": null for calls that take parameters
        assert sent[-3:] == [
            ("get_fee_estimate", {}, None),
            ("get_block_count", {}, 5),
            ("get_block", {"height": 1}, None),
        ]

    def test_fee_priority_never_blink(self):
        ci = ci_xeqm()
        for priority in range(4):
            ci.setFeePriority(priority)
            assert ci._fee_priority == TX_PRIORITY_UNIMPORTANT

    def test_oxen_responses(self):
        ci = ci_xeqm()
        ci.getChainHeight = lambda full_output=False: 1000

        # get_transactions omits in_pool for a mined tx
        ci.getTransaction = lambda txid: {
            "txs": [{"block_height": 990}],
            "status": "OK",
        }
        assert ci.getTxDepthAndHeight(bytes(32)) == (10, 990)
        ci.getTransaction = lambda txid: {"txs": [{"in_pool": True}]}
        assert ci.getTxDepthAndHeight(bytes(32)) == (0, None)
        ci.getTransaction = lambda txid: {"txs": [], "missed_tx": [bytes(32).hex()]}
        assert ci.getTxDepthAndHeight(bytes(32)) == (None, None)

        # get_info has no height_without_bootstrap / untrusted
        ci.rpc2 = lambda method, params=None, timeout=None: {"target_height": 4000}
        info = ci.getBlockchainInfo()
        assert info["blocks"] == 1000
        assert info["known_block_count"] == 4000
        assert info["verificationprogress"] == 0.25
        ci.rpc2 = lambda method, params=None, timeout=None: {"target_height": 0}
        assert ci.getBlockchainInfo()["verificationprogress"] == 1.0

        assert ci.isTxDoubleSpendError("Double spend TX, ")

    def test_lock_fee_model(self):
        ci = ci_xeqm()

        class FakeLock:
            def __enter__(self):
                pass

            def __exit__(self, *args):
                pass

        ci._mx_wallet = FakeLock()
        ci.openWallet = lambda filename: None
        ci.isChainSynced = lambda: True
        ci.rpc = lambda method, params=None, wallet=None, timeout=None: (
            MAINNET_FEE_ESTIMATE
        )
        ci.rpc_wallet = lambda method, params=None, timeout=None: {
            "transfers": [
                {"amount": 10, "unlocked": True},  # dust, worth less than its input fee
                {"amount": 5 * 10**9, "unlocked": True},
                {"amount": 7 * 10**9, "unlocked": False},
            ]
        }
        values, fee_for = ci._lockTxFeeModel()
        assert values == [5 * 10**9]
        assert fee_for(1) == 10204680
        assert fee_for(2) > fee_for(1)
        assert ci.estLockTxsFee(10**9, 1) == fee_for(2)
        assert ci.estMaxLockAmount(1) == 5 * 10**9 - fee_for(2)

    def test_prepare_config(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            ctx = PrepareContext(
                data_dir=tmp_dir,
                bin_dir=os.path.join(tmp_dir, "bin"),
                port_offset=0,
                should_manage_daemon=lambda x: True,
                logger=logging.getLogger(),
            )
            settings = {"chainclients": {"xeqm": xeqm_prepare.getConfigSegment(ctx)}}
            xeqm_prepare.prepareDataDir(ctx, settings, "mainnet", {})
            cs = settings["chainclients"]["xeqm"]
            with open(os.path.join(cs["datadir"], "xeqmd.conf")) as fp:
                core_conf = fp.read()
            with open(os.path.join(cs["datadir"], "xeqm-wallet-rpc.conf")) as fp:
                wallet_conf = fp.read()

        # xeqm-d exits on an option it does not know
        for opt in ("prune-blockchain", "bootstrap-daemon-address", "zmq-rpc", "proxy"):
            assert opt not in core_conf, opt
        assert f"rpc-public=127.0.0.1:{cs['rpcport']}\n" in core_conf
        assert "rpc-admin=none\n" in core_conf
        for opt in ("no-dns", "allow-mismatched-daemon-version"):
            assert opt not in wallet_conf, opt
        assert f"rpc-bind-port={cs['walletrpcport']}\n" in wallet_conf
        assert xeqm_prepare.getExtractBins() == ["xeqm-d", "xeqm-rpc"]


class BasicAuthHandler(BaseHTTPRequestHandler):
    expected = "Basic " + base64.b64encode(b"user:pass").decode("ascii")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.headers.get("Authorization") != self.expected:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="oxend", charset="UTF-8"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        request = json.loads(body)
        out = json.dumps(
            {"jsonrpc": "2.0", "id": request["id"], "result": {"ok": True}}
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):
        pass


class TestBasicAuth(unittest.TestCase):
    def test_basic_auth(self):
        server = HTTPServer(("127.0.0.1", 0), BasicAuthHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port: int = server.server_address[1]
            rv = callrpc_xmr(port, "get_version", {}, auth=("user", "pass"))
            assert rv == {"ok": True}
            with self.assertRaises(ValueError):
                callrpc_xmr(port, "get_version", {}, auth=("user", "wrong"))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
