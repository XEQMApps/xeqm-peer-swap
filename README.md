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

## Install

<table>
<tr>
<td>

### Linux

Ubuntu 24.04+, or another distribution with apt, dnf, pacman or zypper and Python 3.11+.

```bash
git clone https://github.com/XEQMApps/xeqm-peer-swap.git
cd xeqm-peer-swap
./install/linux/init.sh
```

`init.sh` installs what PeerSwap needs (it asks for `sudo` only to install packages), then
opens wallet setup at **http://127.0.0.1:12699/setup/**. Create a new wallet (write down the
24-word recovery phrase it shows once) or restore one, and press **Launch**. PeerSwap then
runs at **http://127.0.0.1:12700/**.

**Scripts** in [`install/linux`](install/linux):

* [`init.sh`](install/linux/init.sh): install, then start PeerSwap
* [`stop.sh`](install/linux/stop.sh): stop PeerSwap, coin daemons and Tor
* [`restart.sh`](install/linux/restart.sh): restart PeerSwap
* [`clean.sh`](install/linux/clean.sh): remove the install (wallets are backed up)

Add `--help` for options. More in [Linux details](#linux-details).

</td>
</tr>
</table>

---

<table>
<tr>
<td>

### Windows: WSL

PeerSwap runs on Windows through **WSL 2** (Windows Subsystem for Linux): it runs PeerSwap's
Linux version in a small Ubuntu system, and you use PeerSwap in your normal Windows browser.
WSL is a free part of Windows, but it isn't turned on by default.

**You need** Windows 10 (version 2004 or newer) or Windows 11, 64-bit; about 2 GB of free disk
space (plus space for the coins you add); virtualization turned on in your PC's BIOS/UEFI
settings (most PCs have it on already); and an administrator password the first time.

**The PeerSwap installer sets WSL up for you** (see [Windows](#windows) below), skipping
whatever is already there:

1. **WSL:** click **Yes** when Windows asks for administrator rights, then restart Windows
   when asked. After you sign in again, the installer opens and carries on by itself.
2. **Ubuntu 24.04:** it downloads (about 500 MB) and asks you to **create a Linux username and
   password**. They're only for Linux, not your Windows account; remember the password, as
   PeerSwap asks for it when it installs packages. If you then see a Linux prompt ending in
   `$`, type `exit` and press Enter.

**Or install WSL by hand** and use the Linux scripts directly:

1. Open PowerShell as administrator, run `wsl --install -d Ubuntu-24.04`, then restart Windows.
2. Open **Ubuntu** from the Start menu and create your Linux username and password.
3. In Ubuntu, run the [Linux](#linux) commands above.
4. Open the printed link (**http://127.0.0.1:12699/setup/**) in your Windows browser.

**Your wallets** are stored inside Ubuntu (`~/.basicswap`), reachable from Windows Explorer at
`\\wsl$\Ubuntu-24.04\home\<user>\.basicswap`. **Removing Ubuntu (`wsl --unregister`) deletes
them**, so keep your recovery phrase safe.

**WSL errors** such as "Virtualization" or "WSL 2 requires an update": turn on virtualization
(Intel VT-x or AMD-V/SVM) in the BIOS/UEFI settings, or run `wsl --update` in PowerShell.

</td>
</tr>
</table>

---

<table>
<tr>
<td>

### Windows

> **Note:** do these steps after WSL is installed (see [Windows: WSL](#windows-wsl) above).
> If it isn't installed yet, the installer in step 2 installs it first.

1. **Get PeerSwap** with [Git for Windows](https://git-scm.com/download/win), so
   **Settings → About** can update it:

   ```bat
   git clone https://github.com/XEQMApps/xeqm-peer-swap.git
   ```

   Or click **Code → Download ZIP** on GitHub and extract it.
2. **Double-click** [`install\windows\Install-PeerSwap.cmd`](install/windows/Install-PeerSwap.cmd).
   If Windows shows "Windows protected your PC", click **More info → Run anyway**.
3. **Follow the window.** It sets up [WSL and Ubuntu](#windows-wsl) if needed, copies
   PeerSwap into Ubuntu (`~/peerswap`) and installs the Linux packages it needs (enter your
   Linux password when asked; this takes a few minutes the first time).
4. **Wallet setup** opens in your browser, as on [Linux](#linux-details). Keep the window
   open until PeerSwap has started at **http://127.0.0.1:12700/**, then close it.

**Shortcuts** it adds:

* **PeerSwap** (desktop, Start menu): start and open it
* **Stop PeerSwap**: stop PeerSwap, coin daemons and Tor
* **Restart PeerSwap**: restart PeerSwap
* **PeerSwap Linux terminal**: open Ubuntu in the PeerSwap folder

PeerSwap keeps running after you close its window, and stops when Windows restarts: start it
again with the **PeerSwap** shortcut. Use **Stop PeerSwap** before shutting down Windows.
If the browser doesn't open, go to **http://127.0.0.1:12700/** yourself (or
**http://127.0.0.1:12699/setup/** during first setup).

**Installer options.** Run them from a Command Prompt in the `install\windows` folder, for
example `Install-PeerSwap.cmd -AutoStart`:

| Option | What it does |
|---|---|
| `-AutoStart` | Also start PeerSwap when you sign in to Windows |
| `-NoTor` | Set PeerSwap up without Tor (change it later in **Settings → Tor**) |
| `-NoStart` | Install, but don't start PeerSwap at the end |
| `-Distro NAME` | Use another WSL distribution (needs Python 3.11+) instead of `Ubuntu-24.04` |
| `-LinuxDir DIR` | Put PeerSwap somewhere else in Linux instead of `~/peerswap` |
| `-Uninstall` | Remove the shortcuts (PeerSwap, wallets and Ubuntu stay) |

**Uninstalling:** open the **PeerSwap Linux terminal** shortcut and run
`./install/linux/clean.sh` (it stops PeerSwap and moves your wallet data to a backup,
`~/.basicswap.backup-<date>`; it doesn't delete it), then run
`Install-PeerSwap.cmd -Uninstall` to remove the shortcuts.

</td>
</tr>
</table>

---

**BasicSwap (upstream):** **[Official Website](https://basicswapdex.com)** | **[News](https://particl.news)** | **[Tutorials](https://academy.particl.io)** | **[Chat]( https://matrix.to/#/#basicswap:matrix.org )**

Table of Contents

* [Install](#install)
* [Linux details](#linux-details)
* [About](#about)
* [Features](#features)
* [Available Assets](#available-assets)
* [Participate](#participate)
* [Tutorials](#tutorials)
* [License](#license)

## Linux details

**Wallet setup.** If no browser opens, go to **http://127.0.0.1:12699/setup/** (the link is
also printed at the end of the output):

* **Create a new wallet:** shows a new 24-word Particl recovery phrase once. Write it
  down, tick the box and press **Launch**.
* **Restore from Particl recovery phrase:** enter an existing phrase.

**Coins and updates.** PeerSwap starts with the Particl wallet only. Add other coins in
**Settings → Coin Manager**, and update the software from **Settings → About**.

**Starting and stopping.** Run `./install/linux/init.sh` again any time to start PeerSwap,
for example after a reboot. `./install/linux/stop.sh` stops PeerSwap and everything it runs
(`--keep-tor` leaves Tor running); `./install/linux/restart.sh` stops it cleanly and starts
it again. `./install/linux/init.sh --help` lists the options (for example `--datadir=`).

**Tor.** Tor is on by default: `init.sh` installs Tor and runs a private Tor instance for
PeerSwap (ports 19050/19051, separate from any system Tor), and new installs use both SMSG
and Nostr for offers. Use `./install/linux/init.sh --no-tor` on first setup to skip Tor, or
switch it in **Settings → Tor** later. An XEQM full node can't use Tor; use an XEQM remote
node for privacy.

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
