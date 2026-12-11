@echo off
rem Double-click to install PeerSwap on Windows (uses WSL 2). See install.ps1 for options,
rem for example:  Install-PeerSwap.cmd -AutoStart     or     Install-PeerSwap.cmd -Uninstall
title PeerSwap installer
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
