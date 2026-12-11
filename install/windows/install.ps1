<#
.SYNOPSIS
  Install PeerSwap on Windows, using WSL 2 (Windows Subsystem for Linux).

.DESCRIPTION
  PeerSwap runs on Linux. This script sets that up on Windows:
    1. Installs WSL 2 if needed (asks for administrator rights, then a restart;
       the installer carries on by itself after you sign in again).
    2. Installs Ubuntu 24.04 in WSL if needed (it asks you to create a Linux
       username and password).
    3. Copies this PeerSwap folder into Ubuntu (~/peerswap).
    4. Creates shortcuts: "PeerSwap" (desktop and Start menu), and
       "Stop PeerSwap" and "Restart PeerSwap" (Start menu).
    5. Starts PeerSwap, which opens wallet setup in your browser.

  Run it by double-clicking Install-PeerSwap.cmd. Running it again is safe:
  finished steps are skipped.

.PARAMETER Distro
  WSL distribution to use (default Ubuntu-24.04; needs Python 3.11 or newer).

.PARAMETER LinuxDir
  Where PeerSwap goes inside Linux (default ~/peerswap).

.PARAMETER NoTor
  First setup only: don't route PeerSwap through Tor.

.PARAMETER AutoStart
  Also start PeerSwap when you sign in to Windows.

.PARAMETER NoStart
  Don't start PeerSwap at the end.

.PARAMETER Uninstall
  Remove the shortcuts and launcher only. PeerSwap, its wallets and Ubuntu stay;
  the script explains how to remove those.
#>
param(
    [string]$Distro = "Ubuntu-24.04",
    [string]$LinuxDir = "~/peerswap",
    [switch]$NoTor,
    [switch]$AutoStart,
    [switch]$NoStart,
    [switch]$Uninstall,
    [switch]$Resumed  # internal: run again after the restart that WSL needs
)

$ErrorActionPreference = "Stop"
$env:WSL_UTF8 = "1"  # plain UTF-8 output from wsl.exe (newer WSL versions)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$StateDir = Join-Path $env:LOCALAPPDATA "PeerSwap"
$StartMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) "PeerSwap"
$DesktopLink = Join-Path ([Environment]::GetFolderPath("Desktop")) "PeerSwap.lnk"
$StartupLink = Join-Path ([Environment]::GetFolderPath("Startup")) "PeerSwap.lnk"
$RunOnceKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce"

function Say($msg)  { Write-Host "==> $msg" -ForegroundColor Cyan }
function Warn($msg) { Write-Host "Warning: $msg" -ForegroundColor Yellow }
function Fail($msg) {
    Write-Host "Error: $msg" -ForegroundColor Red
    Read-Host "Press Enter to close this window" | Out-Null
    exit 1
}

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    return (New-Object Security.Principal.WindowsPrincipal($id)).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
}

# Arguments to run this script again with the same options.
function Get-ScriptArgs([switch]$resumed) {
    $a = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"",
           "-Distro", $Distro, "-LinuxDir", $LinuxDir)
    if ($NoTor) { $a += "-NoTor" }
    if ($AutoStart) { $a += "-AutoStart" }
    if ($NoStart) { $a += "-NoStart" }
    if ($resumed) { $a += "-Resumed" }
    return $a
}

function Invoke-Wsl([string[]]$wslArgs) {
    # Output of wsl.exe, as text without the NULs older versions add (UTF-16).
    # "Continue": in Windows PowerShell, 2>&1 on a native command plus "Stop"
    # turns any stderr line into an exception.
    $ErrorActionPreference = "Continue"
    $out = & wsl.exe @wslArgs 2>&1 | Out-String
    return @{ Code = $LASTEXITCODE; Text = ($out -replace "`0", "").Trim() }
}

function Test-WslReady {
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return $false }
    return ((Invoke-Wsl @("--status")).Code -eq 0)
}

function Get-Distros {
    $r = Invoke-Wsl @("--list", "--quiet")
    if ($r.Code -ne 0) { return @() }
    return @($r.Text -split "`r?`n" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
}

function New-Shortcut([string]$path, [string]$action, [string]$description, [string]$windowStyle = "1") {
    $shell = New-Object -ComObject WScript.Shell
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    $lnk.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$StateDir\launcher.ps1`" -Action $action"
    $lnk.WorkingDirectory = $StateDir
    $lnk.IconLocation = "$StateDir\peerswap.ico,0"
    $lnk.Description = $description
    $lnk.WindowStyle = [int]$windowStyle  # 1 normal, 7 minimized
    $lnk.Save()
}

# ---------------------------------------------------------------- uninstall
if ($Uninstall) {
    Say "Removing PeerSwap shortcuts and launcher..."
    $launcher = Join-Path $StateDir "launcher.ps1"
    if (Test-Path $launcher) {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $launcher -Action Stop -NoPause
    }
    Remove-Item $DesktopLink, $StartupLink -ErrorAction SilentlyContinue
    Remove-Item $StartMenuDir -Recurse -ErrorAction SilentlyContinue
    $cfg = $null
    if (Test-Path "$StateDir\launcher.json") { $cfg = Get-Content -Raw "$StateDir\launcher.json" | ConvertFrom-Json }
    Remove-Item $StateDir -Recurse -ErrorAction SilentlyContinue
    Write-Host ""
    Write-Host "Shortcuts removed. PeerSwap, your wallets and Ubuntu are still there."
    if ($cfg) {
        Write-Host "To remove PeerSwap and back up its data, open Ubuntu and run:"
        Write-Host "    cd $($cfg.linuxDir) && ./install/linux/clean.sh"
        Write-Host "Your wallet data is moved to ~/.basicswap.backup-<date> in Ubuntu; it is not deleted."
    }
    Write-Host "Removing Ubuntu itself (wsl --unregister) deletes everything in it, including wallets."
    Read-Host "Press Enter to close this window" | Out-Null
    exit 0
}

Write-Host ""
Write-Host "PeerSwap installer for Windows (uses WSL 2)" -ForegroundColor White
Write-Host "PeerSwap folder: $RepoRoot"
Write-Host ""

# ---------------------------------------------------------------- 0. checks
if (-not [Environment]::Is64BitOperatingSystem) { Fail "PeerSwap needs 64-bit Windows." }
$build = [Environment]::OSVersion.Version.Build
if ($build -lt 19041) {
    Fail "WSL 2 needs Windows 10 version 2004 (build 19041) or newer, or Windows 11. This is build ${build}; run Windows Update first."
}
if (-not (Test-Path (Join-Path $RepoRoot "install\linux\init.sh"))) {
    Fail "$RepoRoot doesn't look like the PeerSwap folder. Run Install-PeerSwap.cmd from inside it."
}
if ($Resumed) {
    Remove-ItemProperty -Path $RunOnceKey -Name "PeerSwapInstall" -ErrorAction SilentlyContinue
    Say "Carrying on with the PeerSwap install after the restart."
}

# ---------------------------------------------------------------- 1. WSL
if (-not (Test-WslReady)) {
    Say "WSL (Windows Subsystem for Linux) isn't installed yet."
    if (-not (Test-Admin)) {
        Say "Asking for administrator rights to install it..."
        try {
            $p = Start-Process powershell.exe -Verb RunAs -Wait -PassThru -ArgumentList (Get-ScriptArgs)
        } catch {
            Fail "Administrator rights are needed to install WSL (the request was cancelled)."
        }
        exit $p.ExitCode  # the elevated copy carries on from here
    }
    Say "Installing WSL..."
    & wsl.exe --install --no-distribution
    if ($LASTEXITCODE -ne 0) {
        # Older Windows 10 builds: turn on the two Windows features directly.
        Warn "'wsl --install' isn't available here; enabling the Windows features instead."
        & dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
        & dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
    }
    # Carry on automatically at the next sign-in (as the normal user, not admin).
    $cmd = "powershell.exe " + ((Get-ScriptArgs -resumed) -join " ")
    New-ItemProperty -Path $RunOnceKey -Name "PeerSwapInstall" -Value $cmd -PropertyType String -Force | Out-Null
    Write-Host ""
    Write-Host "WSL is installed, but Windows must restart before it can be used." -ForegroundColor Yellow
    Write-Host "After you sign in again, the PeerSwap installer carries on by itself."
    Write-Host "If virtualization is turned off in your PC's BIOS/UEFI settings, WSL 2 won't start: turn it on if asked."
    $ans = Read-Host "Restart Windows now? (y/n)"
    if ($ans -match "^[yY]") { Restart-Computer -Force }
    exit 0
}
& wsl.exe --set-default-version 2 | Out-Null

# ---------------------------------------------------------------- 2. Ubuntu
if ((Get-Distros) -notcontains $Distro) {
    Say "Installing $Distro in WSL (a download of about 500 MB)..."
    Write-Host ""
    Write-Host "  Ubuntu will ask you to create a Linux username and password." -ForegroundColor Yellow
    Write-Host "  They're only for Linux (not your Windows account); PeerSwap's installer"
    Write-Host "  asks for this password when it installs packages, so remember it."
    Write-Host "  If you then see a Linux prompt (ending in $), type  exit  and press Enter."
    Write-Host ""
    & wsl.exe --install -d $Distro
    if ($LASTEXITCODE -ne 0) { Fail "Installing $Distro failed (exit $LASTEXITCODE). Check the message above, then run Install-PeerSwap.cmd again." }
    if ((Get-Distros) -notcontains $Distro) { Fail "$Distro still isn't listed by 'wsl --list'. Run Install-PeerSwap.cmd again." }
}
$uid = Invoke-Wsl @("-d", $Distro, "--exec", "id", "-u")
if ($uid.Code -ne 0) {
    Fail "$Distro doesn't start: $($uid.Text). If it mentions virtualization, turn it on in your PC's BIOS/UEFI settings."
}
if ($uid.Text -eq "0") {
    Fail "$Distro logs in as root. Open Ubuntu from the Start menu, create a user with 'adduser NAME', make it the default ('wsl --manage $Distro --set-default-user NAME' in PowerShell), then run the installer again."
}

# ---------------------------------------------------------------- 3. PeerSwap in Linux
$homeDir = (Invoke-Wsl @("-d", $Distro, "--cd", "~", "--exec", "pwd")).Text
if ($LinuxDir.StartsWith("~")) { $LinuxDir = $homeDir + $LinuxDir.Substring(1) }
$src = Invoke-Wsl @("-d", $Distro, "--exec", "wslpath", "-a", $RepoRoot)
if ($src.Code -ne 0) { Fail "Couldn't find $RepoRoot from inside WSL: $($src.Text)" }

# Run the helper from a copy with Linux line endings, whatever Git did on Windows.
$helper = Join-Path $env:TEMP "peerswap-wsl-setup.sh"
$text = (Get-Content -Raw (Join-Path $PSScriptRoot "wsl-setup.sh")) -replace "`r`n", "`n"
[IO.File]::WriteAllText($helper, $text, (New-Object Text.UTF8Encoding($false)))
$helperLinux = (Invoke-Wsl @("-d", $Distro, "--exec", "wslpath", "-a", $helper)).Text
& wsl.exe -d $Distro --exec bash $helperLinux $src.Text $LinuxDir
$rc = $LASTEXITCODE
Remove-Item $helper -ErrorAction SilentlyContinue
if ($rc -ne 0) { Fail "Copying PeerSwap into $Distro failed (see above)." }

# ---------------------------------------------------------------- 4. launcher and shortcuts
Say "Creating shortcuts..."
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
Copy-Item (Join-Path $PSScriptRoot "launcher.ps1") $StateDir -Force
Copy-Item (Join-Path $PSScriptRoot "peerswap.ico") $StateDir -Force
@{ distro = $Distro; linuxDir = $LinuxDir; windowsDir = $RepoRoot } | ConvertTo-Json |
    Set-Content -Path (Join-Path $StateDir "launcher.json") -Encoding ASCII

New-Item -ItemType Directory -Force -Path $StartMenuDir | Out-Null
New-Shortcut $DesktopLink "Start" "Start PeerSwap and open it in your browser"
New-Shortcut (Join-Path $StartMenuDir "PeerSwap.lnk") "Start" "Start PeerSwap and open it in your browser"
New-Shortcut (Join-Path $StartMenuDir "Stop PeerSwap.lnk") "Stop" "Stop PeerSwap, its coin daemons and Tor"
New-Shortcut (Join-Path $StartMenuDir "Restart PeerSwap.lnk") "Restart" "Restart PeerSwap"
New-Shortcut (Join-Path $StartMenuDir "PeerSwap Linux terminal.lnk") "Shell" "Open a Linux terminal in the PeerSwap folder"
if ($AutoStart) {
    New-Shortcut $StartupLink "Start" "Start PeerSwap when you sign in" "7"
    Say "PeerSwap will start when you sign in to Windows."
}

Write-Host ""
Write-Host "Installed. Shortcuts: 'PeerSwap' on the desktop and in the Start menu," -ForegroundColor Green
Write-Host "plus 'Stop PeerSwap' and 'Restart PeerSwap' in the Start menu." -ForegroundColor Green
Write-Host "PeerSwap's files are in Ubuntu at $LinuxDir; your wallets will be in ~/.basicswap there."
Write-Host ""

# ---------------------------------------------------------------- 5. start
if ($NoStart) {
    Read-Host "Press Enter to close this window" | Out-Null
    exit 0
}
Say "Starting PeerSwap. The first start installs Linux packages (asks for your Linux password)"
Say "and then opens wallet setup in your browser. Keep this window open until setup is done."
Write-Host ""
$launchArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $StateDir "launcher.ps1"), "-Action", "Start")
if ($NoTor) { $launchArgs += "-NoTor" }
& powershell.exe @launchArgs
exit $LASTEXITCODE
