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
> **Easy install** with the scripts in the [`install`](install) folder:
> [Linux](#quick-start-linux) or [Windows](#windows-wsl-2).
>
> **Linux** ([`install/linux`](install/linux)):
>
> | Script | What it does |
> |---|---|
> | [`./install/linux/init.sh`](install/linux/init.sh) | Installs everything and opens wallet setup; later runs just start PeerSwap. |
> | [`./install/linux/stop.sh`](install/linux/stop.sh) | Stops PeerSwap and all its services: coin daemons, its Tor and gpg-agent. |
> | [`./install/linux/restart.sh`](install/linux/restart.sh) | Stops PeerSwap cleanly and starts it again. |
> | [`./install/linux/clean.sh`](install/linux/clean.sh) | Removes the install to start over; wallets are backed up, not deleted. |
>
> Run any of them with `--help` for options.
>
> **Windows 10/11** ([`install/windows`](install/windows)): double-click
> [`Install-PeerSwap.cmd`](install/windows/Install-PeerSwap.cmd). It sets up WSL 2 and
> Ubuntu, installs PeerSwap and adds Start menu shortcuts.

**BasicSwap (upstream):** **[Official Website](https://basicswapdex.com)** | **[News](https://particl.news)** | **[Tutorials](https://academy.particl.io)** | **[Chat]( https://matrix.to/#/#basicswap:matrix.org )**

## Quick start (Linux)


```bash
git clone https://github.com/XEQMApps/xeqm-peer-swap.git
cd xeqm-peer-swap
./install/linux/init.sh
```

`init.sh` installs the system packages and Python dependencies it needs (it asks for
`sudo` only to install packages), then opens a one-time setup page. If no browser
opens, go to **http://127.0.0.1:12699/setup/** (it's printed at the end of the output):

* **Create a new wallet:** shows a new 24-word Particl recovery phrase once. Write it
  down, tick the box and press **Launch**.
* **Restore from Particl recovery phrase:** enter an existing phrase.

PeerSwap starts with the Particl wallet only. Add other coins in
**Settings → Coin Manager**, and update the software from **Settings → About**.
Run `./install/linux/init.sh` again any time to start PeerSwap. `./install/linux/init.sh --help` lists the options
(for example `--datadir=`).

Tor is on by default: `init.sh` installs Tor and runs a private Tor instance for
PeerSwap (ports 19050/19051, separate from any system Tor), and new installs use
both SMSG and Nostr for offers. Use `./install/linux/init.sh --no-tor` on first setup to skip Tor,
or switch it in **Settings → Tor** later. An XEQM full node can't use Tor; use an
XEQM remote node for privacy.

Use `./install/linux/stop.sh` to stop PeerSwap and everything it runs (coin daemons,
its Tor instance and gpg-agent; `--keep-tor` leaves Tor running), and
`./install/linux/restart.sh` to stop it cleanly and start it again.

### Windows (WSL 2)

PeerSwap runs on Windows through **WSL 2** (Windows Subsystem for Linux), which is built
into Windows: it runs PeerSwap's Linux version in a small Ubuntu system, and you use
PeerSwap in your normal Windows browser. The installer sets everything up.

**You need:**

* Windows 10 version 2004 (build 19041) or newer, or Windows 11, 64-bit.
* Virtualization turned on in your PC's BIOS/UEFI settings (most PCs have it on already).
* About 2 GB of free disk space, plus space for the coins you add.
* An administrator password, the first time only, to install WSL.

**1. Get PeerSwap**

* **With Git for Windows** (recommended, so **Settings → About** can update PeerSwap):
  open a Command Prompt and run

  ```bat
  git clone https://github.com/XEQMApps/xeqm-peer-swap.git
  ```

* **Or as a zip:** on GitHub, click **Code → Download ZIP**, then right-click the zip and
  choose **Extract All**. Updates then mean downloading a new zip.

**2. Run the installer**

Open the PeerSwap folder, go to `install\windows` and double-click
**`Install-PeerSwap.cmd`**. If Windows shows "Windows protected your PC", click
**More info → Run anyway**.

**3. Follow the steps in the window**

1. **WSL** (only if it isn't installed yet): click **Yes** when Windows asks for
   administrator rights. When asked, restart Windows. After you sign in again, the
   installer opens and carries on by itself.
2. **Ubuntu 24.04** (only if it isn't installed yet): it downloads (about 500 MB) and asks
   you to **create a Linux username and password**. They're only for Linux, not your
   Windows account; remember the password, as PeerSwap asks for it in the next step. If
   you then see a Linux prompt ending in `$`, type `exit` and press Enter.
3. **PeerSwap** is copied into Ubuntu (`~/peerswap`). It installs the Linux packages it
   needs (enter your Linux password when asked), which takes a few minutes the first time.
4. **Wallet setup** opens in your browser at **http://127.0.0.1:12699/setup/**:
   * **Create a new wallet:** shows a new 24-word Particl recovery phrase once. Write it
     down, tick the box and press **Launch**.
   * **Restore from Particl recovery phrase:** enter an existing phrase.

   Keep the installer window open until PeerSwap has started; then PeerSwap opens at
   **http://127.0.0.1:12700/** and you can close the window.

**Everyday use**

| Shortcut | Where | What it does |
|---|---|---|
| **PeerSwap** | Desktop, Start menu | Starts PeerSwap and opens it in your browser |
| **Stop PeerSwap** | Start menu | Stops PeerSwap, its coin daemons and Tor |
| **Restart PeerSwap** | Start menu | Restarts PeerSwap |
| **PeerSwap Linux terminal** | Start menu | Opens Ubuntu in the PeerSwap folder |

* PeerSwap keeps running after you close its window. Use **Stop PeerSwap** before
  shutting down Windows, so the coin daemons close cleanly.
* PeerSwap stops when Windows restarts; start it again with the **PeerSwap** shortcut.
* Add other coins in **Settings → Coin Manager**, as on Linux.

**Installer options.** Run them from a Command Prompt in the `install\windows` folder,
for example `Install-PeerSwap.cmd -AutoStart`:

| Option | What it does |
|---|---|
| `-AutoStart` | Also start PeerSwap when you sign in to Windows |
| `-NoTor` | Set PeerSwap up without Tor (change it later in **Settings → Tor**) |
| `-NoStart` | Install, but don't start PeerSwap at the end |
| `-Distro NAME` | Use another WSL distribution (needs Python 3.11+) instead of `Ubuntu-24.04` |
| `-LinuxDir DIR` | Put PeerSwap somewhere else in Linux instead of `~/peerswap` |
| `-Uninstall` | Remove the shortcuts (PeerSwap, wallets and Ubuntu stay) |

**Your wallets**

* Wallets are stored inside Ubuntu (`~/.basicswap`), reachable from Windows Explorer at
  `\\wsl$\Ubuntu-24.04\home\<user>\.basicswap`.
* **Removing Ubuntu (`wsl --unregister`) deletes them**, so keep your recovery phrase safe.

**Uninstalling**

1. Open the **PeerSwap Linux terminal** shortcut and run `./install/linux/clean.sh`. It stops
   PeerSwap and moves your wallet data to a backup (`~/.basicswap.backup-<date>`); it
   doesn't delete it.
2. Run `Install-PeerSwap.cmd -Uninstall` to remove the shortcuts.

**Troubleshooting**

* *"Virtualization" or "WSL 2 requires an update" errors:* turn on virtualization
  (Intel VT-x or AMD-V/SVM) in the BIOS/UEFI settings, or run `wsl --update` in PowerShell.
* *The browser didn't open:* go to **http://127.0.0.1:12700/** yourself (or
  **http://127.0.0.1:12699/setup/** during first setup).
* *Manual setup:* in PowerShell run `wsl --install -d Ubuntu-24.04`, then follow
  [Quick start](#quick-start-linux) inside Ubuntu.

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
