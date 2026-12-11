<#
.SYNOPSIS
  Start, stop or restart PeerSwap, which runs in WSL (Windows Subsystem for Linux).

.DESCRIPTION
  Used by the PeerSwap shortcuts that install.ps1 creates. It runs the Linux
  scripts in the PeerSwap folder inside WSL:
    Start    ./install/linux/init.sh     (first time: opens wallet setup)
    Stop     ./install/linux/stop.sh     (PeerSwap, coin daemons, Tor)
    Restart  ./install/linux/restart.sh
    Status   shows whether PeerSwap is running
    Shell    opens a Linux terminal in the PeerSwap folder

  While PeerSwap runs, a hidden "wsl.exe sleep" process keeps WSL from shutting
  the Linux system down when no window is open. Stop ends it.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File launcher.ps1 -Action Start
#>
param(
    [ValidateSet("Start", "Stop", "Restart", "Status", "Shell")]
    [string]$Action = "Start",
    [switch]$NoTor,   # Start, first setup only: don't route PeerSwap through Tor
    [switch]$NoPause
)

$ErrorActionPreference = "Stop"
$env:WSL_UTF8 = "1"  # plain UTF-8 output from wsl.exe (newer WSL versions)

$StateDir = Join-Path $env:LOCALAPPDATA "PeerSwap"
$ConfigFile = Join-Path $StateDir "launcher.json"
$KeepAlivePidFile = Join-Path $StateDir "keepalive.pid"

function Say($msg)  { Write-Host "==> $msg" -ForegroundColor Cyan }
function Warn($msg) { Write-Host "Warning: $msg" -ForegroundColor Yellow }

function Finish([int]$code) {
    if (-not $NoPause) {
        Write-Host ""
        if ($code -eq 0) { Read-Host "Press Enter to close this window" | Out-Null }
        else { Read-Host "Something went wrong (see above). Press Enter to close this window" | Out-Null }
    }
    exit $code
}

if (-not (Test-Path $ConfigFile)) {
    Write-Host "PeerSwap isn't installed for this Windows user ($ConfigFile is missing)." -ForegroundColor Red
    Write-Host "Run Install-PeerSwap.cmd from the PeerSwap folder first."
    Finish 1
}
$cfg = Get-Content -Raw $ConfigFile | ConvertFrom-Json
$Distro = $cfg.distro
$LinuxDir = $cfg.linuxDir

function Get-KeepAlive {
    if (-not (Test-Path $KeepAlivePidFile)) { return $null }
    $id = (Get-Content $KeepAlivePidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    if (-not $id) { return $null }
    $p = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
    if ($p -and $p.ProcessName -eq "wsl") { return $p }
    return $null
}

function Start-KeepAlive {
    if (Get-KeepAlive) { return }
    $p = Start-Process -FilePath "wsl.exe" -ArgumentList @("-d", $Distro, "--exec", "sleep", "infinity") `
        -WindowStyle Hidden -PassThru
    Set-Content -Path $KeepAlivePidFile -Value $p.Id -Encoding ASCII
}

function Stop-KeepAlive {
    $p = Get-KeepAlive
    if ($p) { Stop-Process -Id $p.Id -ErrorAction SilentlyContinue }
    Remove-Item $KeepAlivePidFile -ErrorAction SilentlyContinue
}

$Host.UI.RawUI.WindowTitle = "PeerSwap - $Action"

# wsl.exe is called directly (not from a function) so its output and password
# prompts go straight to this window.
switch ($Action) {
    "Start" {
        Say "Starting PeerSwap in WSL ($Distro)..."
        Start-KeepAlive
        $initArgs = @()
        if ($NoTor) { $initArgs += "--no-tor" }
        & wsl.exe -d $Distro --cd $LinuxDir --exec ./install/linux/init.sh @initArgs
        $rc = $LASTEXITCODE
        if ($rc -ne 0) { Finish $rc }
        Write-Host "PeerSwap keeps running after you close this window."
        Write-Host "Use the 'Stop PeerSwap' shortcut before shutting down Windows."
        Finish 0
    }
    "Stop" {
        & wsl.exe -d $Distro --cd $LinuxDir --exec ./install/linux/stop.sh
        $rc = $LASTEXITCODE
        if ($rc -eq 0) { Stop-KeepAlive }
        Finish $rc
    }
    "Restart" {
        Start-KeepAlive
        & wsl.exe -d $Distro --cd $LinuxDir --exec ./install/linux/restart.sh
        Finish $LASTEXITCODE
    }
    "Status" {
        $check = "curl -fsS -o /dev/null --max-time 3 http://127.0.0.1:12700/ && echo 'PeerSwap is running: http://127.0.0.1:12700/' || echo 'PeerSwap is not answering at http://127.0.0.1:12700/'"
        & wsl.exe -d $Distro --exec bash -c $check
        Finish 0
    }
    "Shell" {
        Say "Linux terminal in $LinuxDir (type exit to leave)"
        & wsl.exe -d $Distro --cd $LinuxDir
        exit 0
    }
}
