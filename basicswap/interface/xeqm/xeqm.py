# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

"""XEQM, an Oxen derived CryptoNote coin.

Swaps work as for Monero; the overrides cover where the Oxen RPC differs:
- get_fee_estimate returns fee_per_byte and fee_per_output, not a fees list.
- get_height has no "untrusted" field, get_transactions omits "in_pool" for
  mined txs and transfer/sweep_all return no weight.
- There is no estimate_tx_size_and_weight wallet call.
- Any priority but 1 (unimportant) makes a blink tx, so 1 is always sent.
- A null "params" fails on the daemon for calls that take parameters.
"""

from math import ceil

from basicswap.chainparams import Coins
from basicswap.interface.xeqm.chainparams import XEQM_COIN
from basicswap.interface.xmr.xmr import XMRInterface
from basicswap.util import ensure, TemporaryError

# xeqm-core src/cryptonote_config.h
TX_OUTPUT_DECOYS: int = 11
TX_PRIORITY_UNIMPORTANT: int = 1
# Tx pubkey plus room for an encrypted payment id.
TX_EXTRA_SIZE: int = 44


def estimate_tx_weight(n_inputs: int, n_outputs: int) -> int:
    """Port of estimate_tx_weight() in xeqm-core src/wallet/wallet2.cpp, CLSAG."""
    mixin: int = TX_OUTPUT_DECOYS
    size: int = 1 + 6
    size += n_inputs * (1 + 6 + (mixin + 1) * 2 + 32)
    size += n_outputs * (6 + 32)
    size += TX_EXTRA_SIZE
    size += 1
    log_padded_outputs: int = 0
    while (1 << log_padded_outputs) < n_outputs:
        log_padded_outputs += 1
    size += (2 * (6 + log_padded_outputs) + 4 + 5) * 32 + 3
    size += n_inputs * (32 * (mixin + 1) + 64)
    size += 32 * n_inputs
    size += 8 * n_outputs
    size += 32 * n_outputs
    size += 4
    if n_outputs > 2:
        bp_base: int = 368
        log_padded_outputs = 2
        while (1 << log_padded_outputs) < n_outputs:
            log_padded_outputs += 1
        nlr: int = 2 * (6 + log_padded_outputs)
        bp_size: int = 32 * (9 + nlr)
        size += (bp_base * (1 << log_padded_outputs) - bp_size) * 4 // 5
    return size


def calculate_fee(
    weight: int, n_outputs: int, fee_per_byte: int, fee_per_output: int, mask: int
) -> int:
    """Fee at the unimportant priority (100%), see calculate_fee_from_weight()."""
    fee: int = weight * fee_per_byte + n_outputs * fee_per_output
    mask = max(1, mask)
    return (fee + mask - 1) // mask * mask


# One input, a destination and change; a sweep also makes two outputs.
LOCK_TX_WEIGHT: int = estimate_tx_weight(1, 2)


class XEQMInterface(XMRInterface):
    @staticmethod
    def coin_type():
        return Coins.XEQM

    @staticmethod
    def ticker_str() -> int:
        return Coins.XEQM.name

    @staticmethod
    def COIN():
        return XEQM_COIN

    @staticmethod
    def exp() -> int:
        return 9

    @staticmethod
    def depth_spendable() -> int:
        # CRYPTONOTE_DEFAULT_TX_SPENDABLE_AGE
        return 20

    @staticmethod
    def est_lock_tx_vsize() -> int:
        return LOCK_TX_WEIGHT

    @staticmethod
    def xmr_swap_b_lock_spend_tx_vsize() -> int:
        return LOCK_TX_WEIGHT

    def __init__(self, coin_settings, network, swap_client=None, **kwargs):
        super().__init__(coin_settings, network, swap_client, **kwargs)

        daemon_rpc = self.rpc

        def rpc_with_params(method, params=None, wallet=None, timeout=None):
            kwargs = {} if timeout is None else {"timeout": timeout}
            return daemon_rpc(method, {} if params is None else params, **kwargs)

        self.rpc = rpc_with_params

    def setFeePriority(self, new_priority):
        ensure(new_priority >= 0 and new_priority < 4, "Invalid fee_priority value")
        # Priority 0 would let the wallet default to blink, always use unimportant.
        self._fee_priority = TX_PRIORITY_UNIMPORTANT

    def is_transient_error(self, ex) -> bool:
        if "not enough outputs" in str(ex).lower():
            return True
        return super().is_transient_error(ex)

    def getFeeEstimate(self) -> tuple[int, int, int]:
        """(fee per byte, fee per output, quantization mask)"""
        fee_est = self.rpc("get_fee_estimate")
        return (
            fee_est["fee_per_byte"],
            fee_est["fee_per_output"],
            fee_est.get("quantization_mask", 1),
        )

    def getLockTxFee(self) -> int:
        fee_per_byte, fee_per_output, mask = self.getFeeEstimate()
        return calculate_fee(LOCK_TX_WEIGHT, 2, fee_per_byte, fee_per_output, mask)

    def getLockTxFeeRate(self) -> int:
        """Per 1000 bytes of weight, folding in the per output fee."""
        return ceil(self.getLockTxFee() * 1000 / LOCK_TX_WEIGHT)

    def get_fee_rate(self, conf_target: int = 2):
        return float(self.format_amount(self.getLockTxFeeRate())), "get_fee_estimate"

    def getSendFeeEstimate(self) -> tuple[int, int, int]:
        fee_per_byte, fee_per_output, mask = self.getFeeEstimate()
        return fee_per_byte, fee_per_byte, mask

    def getRedeemFeeRate(self) -> int:
        return self.getLockTxFeeRate()

    def _lockTxFeeModel(self):
        with self._mx_wallet:
            self.openWallet(self._wallet_filename)
            if not self.isChainSynced():
                raise TemporaryError(f"{self.coin_name()} wallet is syncing")
            transfers = self.rpc_wallet(
                "incoming_transfers", {"transfer_type": "available"}
            ).get("transfers", [])
        fee_per_byte, fee_per_output, mask = self.getFeeEstimate()
        input_weight: int = estimate_tx_weight(2, 2) - estimate_tx_weight(1, 2)

        def fee(n_inputs: int) -> int:
            return calculate_fee(
                estimate_tx_weight(n_inputs, 2),
                2,
                fee_per_byte,
                fee_per_output,
                mask,
            )

        values = sorted(
            t["amount"]
            for t in transfers
            if t["unlocked"] and t["amount"] >= input_weight * fee_per_byte
        )
        return values, fee

    def getBlockchainInfo(self):
        blocks: int = self.getChainHeight()
        rv = {
            "blocks": blocks,
            "known_block_count": blocks,
            "verificationprogress": 1.0,
        }
        try:
            get_info = self.rpc2("get_info", timeout=self._rpctimeout)
            target_height: int = get_info.get("target_height", 0)
            if target_height > blocks:
                rv["known_block_count"] = target_height
                rv["verificationprogress"] = blocks / target_height
        except Exception as e:
            self._log.warning(f"{self.ticker_str()} get_info failed with: {e}")
            rv["verificationprogress"] = 0.0
        return rv

    def getTxDepthAndHeight(self, txid: bytes) -> tuple[int | None, int | None]:
        rv = self.getTransaction(txid)
        if txid.hex() in rv.get("missed_tx", []) or len(rv.get("txs", [])) < 1:
            return None, None
        tx = rv["txs"][0]
        if tx.get("in_pool", False):
            return 0, None
        return self.getChainHeight() - tx["block_height"], tx["block_height"]

    def estimateFee(self, value: int, addr_to: str, sweepall: bool) -> str:
        rv = super().estimateFee(value, addr_to, sweepall)
        if rv.get("sum_weight", 0) == 0:
            # The wallet returns no weight, the ui divides by it.
            rv["sum_weight"] = rv["num_txns"] * LOCK_TX_WEIGHT
        return rv

    def isTxDoubleSpendError(self, err_str: str) -> bool:
        return "double spend" in err_str.lower()
