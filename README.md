<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="basicswap/static/images/logos/peerswap-logo.svg">
    <img src="basicswap/static/images/logos/peerswap-logo-dark.svg" alt="PeerSwap" height="64">
  </picture>
</p>

# PeerSwap

PeerSwap is a decentralized, cross-chain atomic swap exchange with XEQM support, maintained by
PeerLabX. It is built on [BasicSwap](https://github.com/basicswap/basicswap).

**Version:** [v1.0.0_Beta.1](config.json)<!-- keep in sync with "version" in config.json -->

> [!TIP]
> **Easy install (Linux only):** four scripts in the [`install`](install) folder.
> See [Quick start](#quick-start-linux) for details.
>
> | Script | What it does |
> |---|---|
> | [`./install/init.sh`](install/init.sh) | Installs everything and opens wallet setup; later runs just start PeerSwap. |
> | [`./install/stop.sh`](install/stop.sh) | Stops PeerSwap and all its services: coin daemons, its Tor and gpg-agent. |
> | [`./install/restart.sh`](install/restart.sh) | Stops PeerSwap cleanly and starts it again. |
> | [`./install/clean.sh`](install/clean.sh) | Removes the install to start over; wallets are backed up, not deleted. |
>
> Run any of them with `--help` for options.

**BasicSwap (upstream):** **[Official Website](https://basicswapdex.com)** | **[News](https://particl.news)** | **[Tutorials](https://academy.particl.io)** | **[Chat]( https://matrix.to/#/#basicswap:matrix.org )**

## Quick start (Linux)


```bash
git clone https://github.com/XEQMApps/xeqm-basic-swap.git
cd xeqm-basic-swap
./install/init.sh
```

`init.sh` installs the system packages and Python dependencies it needs (it asks for
`sudo` only to install packages), then opens a one-time setup page. If no browser
opens, go to **http://127.0.0.1:12699/setup/** (it's printed at the end of the output):

* **Create a new wallet:** shows a new 24-word Particl recovery phrase once. Write it
  down, tick the box and press **Launch**.
* **Restore from Particl recovery phrase:** enter an existing phrase.

PeerSwap starts with the Particl wallet only. Add other coins in
**Settings → Coin Manager**, and update the software from **Settings → About**.
Run `./install/init.sh` again any time to start PeerSwap. `./install/init.sh --help` lists the options
(for example `--datadir=`).

Tor is on by default: `init.sh` installs Tor and runs a private Tor instance for
PeerSwap (ports 19050/19051, separate from any system Tor), and new installs use
both SMSG and Nostr for offers. Use `./install/init.sh --no-tor` on first setup to skip Tor,
or switch it in **Settings → Tor** later. An XEQM full node can't use Tor; use an
XEQM remote node for privacy.

Use `./install/stop.sh` to stop PeerSwap and everything it runs (coin daemons,
its Tor instance and gpg-agent; `--keep-tor` leaves Tor running), and
`./install/restart.sh` to stop it cleanly and start it again.

### Windows (WSL 2)

The scripts run unchanged in Ubuntu under WSL 2 (Windows Subsystem for Linux):

1. Open PowerShell as administrator, run `wsl --install -d Ubuntu-24.04`, then restart Windows.
2. Open **Ubuntu** from the Start menu and run the [Quick start](#quick-start-linux) commands.
3. Copy the printed link (`http://127.0.0.1:12699/setup/`) into your Windows browser.

Notes:

* Use Ubuntu **24.04** or newer. PeerSwap needs Python 3.11+, which Ubuntu 22.04 doesn't have.
* Wallets are stored inside Ubuntu (`~/.basicswap`), reachable from Windows at
  `\\wsl$\Ubuntu-24.04\home\<user>\.basicswap`. Removing the Ubuntu distribution deletes
  them, so back up your recovery phrase.
* PeerSwap stops when WSL shuts down (for example after a reboot). Open Ubuntu and run
  `./install/init.sh` to start it again.

The version number lives in [`config.json`](config.json).

Table of Contents

* [Quick start (Linux)](#quick-start-linux)
* [Windows (WSL 2)](#windows-wsl-2)
* [About](#about)
* [Features](#features)
* [Available Assets](#available-assets)
* [Participate](#participate)
* [Tutorials](#tutorials)
* [License](#license)

## About

**PeerSwap** is the world’s most secure and decentralized DEX. It facilitates cross-chain atomic swaps by enabling peers to interact directly with each other within a free and open environment without central points of failure.

This DEX is fully non-custodial and features a decentralized order book, letting you create or accept swap offers without any fees, counterparties, or the need for accounts.

Built as a low-friction, highly secure solution to the frequent losses of funds on centralized exchanges (e.g., FTX, BitFinex, MtGox), **PeerSwap** aims to provide more reliable and secure cryptocurrency trading conditions for everyone.

**PeerSwap** is currently in active development by the community. While it already offers some of the essential trading features you'd expect from an exchange, more features and quality-of-life improvements are being worked on with the goal to provide a smoother user experience.

## Features

* **True cross-chain support** — Swap cryptocurrencies that live on entirely different blockchain environments, like Bitcoin and Monero.
* **Decentralized order book** — Make or take swap offers on a completely decentralized order book system.
* **No third-party or middleman** — Trade crypto with no intermediaries, completely eliminating central points of failure.
* **No trading fees** — Only pay the typical cryptocurrency network fee.
* **Superior financial privacy** — Protect your financial information from unauthorized access with PeerSwap’s privacy-conscious technology.
* **Full Monero support** — Swap Monero with a variety of other cryptocurrencies like Bitcoin or Particl. No wrapped assets or layer-2 involved.
* **User-friendly interface** — Enjoy all these features within a user-friendly and intuitive interface that handles all the complicated parts for you.

## Under the Hood

**PeerSwap** can be best understood as the decentralized version of the SWIFT messaging network; providing a decentralized messaging protocol that allows for peers to connect directly with each other with the purpose of executing atomic swaps without central points of failure and using official core wallets (Bitcoin Core, Litecoin Core, etc).

**PeerSwap** does not process, initiate, or execute swaps; it merely enables peers to communicate with each other and exchange the required information to simplify the process of using atomic swaps on the respective blockchains of the coins being swapped.

In essence, **PeerSwap** operates merely as a decentralized messaging protocol supplemented by a user-friendly interface.

## Available Assets

PeerSwap is compatible with the following digital assets.

<table>
  <tr>
   <td><strong>Coin Name</strong>
   </td>
   <td><strong>Ticker</strong>
   </td>
  </tr>
  <tr>
   <td>Bitcoin
   </td>
   <td>BTC
   </td>
  </tr>
  <tr>
   <td>Monero
   </td>
   <td>XMR
   </td>
  </tr>
  <tr>
   <td>Bitcoin Cash
   </td>
   <td>BCH
   </td>
  </tr>
  <tr>
   <td>Dash
   </td>
   <td>DASH
   </td>
  </tr>
  <tr>
   <td>Litecoin
   </td>
   <td>LTC
   </td>
  </tr>
  <tr>
   <td>Firo
   </td>
   <td>FIRO
   </td>
  </tr>
  <tr>
   <td>PIVX
   </td>
   <td>PIVX
   </td>
  </tr>
  <tr>
   <td>Decred
   </td>
   <td>DCR
   </td>
  </tr>
  <tr>
   <td>Wownero
   </td>
   <td>WOW
   </td>
  </tr>
  <tr>
   <td>XEQMLabs
   </td>
   <td>XEQM
   </td>
  </tr>
  <tr>
   <td>Particl
   </td>
   <td>PART
   </td>
  </tr>
  <tr>
   <td>Dogecoin
   </td>
   <td>DOGE
   </td>
  </tr>
  <tr>
   <td>Namecoin
   </td>
   <td>NMC
   </td>
  </tr>
  <tr>
   <td>Ethereum
   </td>
   <td>ETH
   </td>
  </tr>
  <tr>
   <td>USDC (Arc)
   </td>
   <td>USDC
   </td>
  </tr>
  <tr>
   <td>USDT0 (Stable)
   </td>
   <td>USDT0
   </td>
  </tr>
</table>

If you’d like to add a cryptocurrency to PeerSwap, refer to how other cryptocurrencies have been integrated to the DEX by following [this link](https://academy.particl.io/en/latest/basicswap-guides/basicswapguides_apply.html).

# Participate

### Chats

* **For support** Join the community on [#basicswap:matrix.org](https://matrix.to/#/#basicswap:matrix.org) using a Matrix client.

[![Twitter Follow](https://img.shields.io/twitter/follow/BasicSwapDEX?label=follow%20us&style=social)](http://twitter.com/BasicSwapDEX)

### Documentation, installation

Follow the guides on [Particl Academy](https://academy.particl.io) for tutorials and guides on how BasicSwap works.

* [Download BasicSwapDEX](https://github.com/basicswap/basicswap/tree/master/doc)

#### Community chat support

* [Matrix](https://matrix.to/#/#basicswap:matrix.org)

# Tutorials

You can find a wide variety of tutorials and step-by-step guides about BasicSwap on the [Particl Academy](https://academy.particl.io) or on Particl’s Youtube channel.

If you encounter an issue or try to accomplish something not mentioned in any of the tutorials included in the links above, please join the community chat support channel; you’ll be sure to find help and support from current contributors there!

# License

PeerSwap is released under the MIT software license. It is based on BasicSwap, also MIT licensed.
