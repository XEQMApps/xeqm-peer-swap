# -*- coding: utf-8 -*-

# Copyright (c) 2026 The Basicswap developers
# Distributed under the MIT software license, see the accompanying
# file LICENSE or http://www.opensource.org/licenses/mit-license.php.

# XEQM (XEQMLabs/xeqm-core) is a CryptoNote coin descended from Monero -> Loki/Oxen.
# Values below come from xeqm-core src/network_config/*.h and src/oxen_economy.h.

XEQM_COIN = 10**9


params = {
    "name": "xeqm",
    "display_name": "XEQM",
    "ticker": "XEQM",
    "rate_ids": {
        # Listed on CoinGecko as "XEQM Labs"; the only rate source BasicSwap queries that carries it.
        "coingecko.com": "xeqm-labs",
    },
    "client": "xeqm",
    "core_binname": "xeqm-d",
    "wallet_binname": "xeqm-rpc",
    "blocks_target": 60,
    "decimal_places": 9,
    "mainnet": {
        "rpcport": 9231,
        "walletrpcport": 9233,
        "min_amount": 1000000,
        "max_amount": 10000000 * XEQM_COIN,
        "address_prefix": 0x191EB4,
        "subaddress_prefix": 0x191EB2,
    },
    "testnet": {
        "rpcport": 38157,
        "walletrpcport": 38158,
        "min_amount": 1000000,
        "max_amount": 10000000 * XEQM_COIN,
        "address_prefix": 0x1C1EB4,
        "subaddress_prefix": 0x0F1EB4,
    },
    "regtest": {
        # Fakechain uses the mainnet address prefixes.
        "rpcport": 9231,
        "walletrpcport": 9233,
        "min_amount": 1000000,
        "max_amount": 10000000 * XEQM_COIN,
        "address_prefix": 0x191EB4,
        "subaddress_prefix": 0x191EB2,
    },
}
