<#
.SYNOPSIS
  Installs LiteratureScout on Windows: gets uv, syncs the backend (uv brings
  Python), makes sure the frontend is built, then hands over to the Python
  installer, which writes the config, the autostart task and the shortcut.

.EXAMPLE
  .\install.ps1                                  # autostart at logon + Start-menu shortcut
  .\install.ps1 -Start -DesktopShortcut          # and open it now
  .\install.ps1 -NoAutostart                     # start it yourself from the shortcut
  .\install.ps1 -Start -Yes                      # ask nothing: autostart on, Start-menu shortcut only
  .\install.ps1 -Port 14243                      # another port than 14242 (later: `port` under [server] in the config file)
  .\install.ps1 -Folder "C:\Notes\Research"     # notes and digests in a folder of your own (an Obsidian vault, for example)
  .\install.ps1 -Portable                       # everything next to the program (one movable folder)
  .\install.ps1 -Restart                         # after a change to the config file (the port, a path)
  .\install.ps1 -Uninstall                       # add -Purge to delete the app folder too (config, data, logs)
  .\install.ps1 -Instance test -Port 14243 -Start   # a second install beside the first (for trying a release); -Instance test -Uninstall -Purge removes it

  Any other argument is passed through to `python -m literaturescout.install install`.
#>
[CmdletBinding()]
param(
  [string]$Folder = "",
  [string]$AppDir = "",
  [switch]$Portable,
  [int]$Port = 14242,
  [switch]$NoAutostart,
  [switch]$NoShortcut,
  [switch]$DesktopShortcut,
  [switch]$Start,
  [switch]$Yes,
  [switch]$Uninstall,
  [switch]$Restart,
  [switch]$DryRun,
  [string]$Instance = "",
  [switch]$Purge,
  [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest
)
$ErrorActionPreference = "Stop"
$repo = $PSScriptRoot

# Runs a program and passes its output through as plain text. uv and npm write
# progress to stderr; Windows PowerShell 5.1 turns those lines into errors when
# the output is redirected, and "Stop" would end the script on the first one.
# The exit code ($LASTEXITCODE) decides success instead.
function Invoke-Tool {
  param([string]$Exe, [object[]]$ToolArgs = @())
  $ErrorActionPreference = "Continue"  # this function only
  & $Exe @ToolArgs 2>&1 | ForEach-Object { if ($_ -is [System.Management.Automation.ErrorRecord]) { $_.Exception.Message } else { $_ } }
}

# 1. uv (installs Python itself; nothing else to install by hand)
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe" }
if (-not (Test-Path $uv)) {
  Write-Host "==> Installing uv (https://docs.astral.sh/uv/)"
  Invoke-Tool powershell @("-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "irm https://astral.sh/uv/install.ps1 | iex")
  $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
}
Write-Host "    uv: $uv"

# 2. the backend environment (uv downloads Python 3.12 when needed)
Write-Host "==> Backend: uv sync (the first install downloads about 60 MB and can take a few minutes)"
Invoke-Tool $uv @("sync", "--frozen", "--no-dev", "--project", (Join-Path $repo "backend"))  # the app only; tests and linting are for development
if ($LASTEXITCODE) { throw "uv sync failed ($LASTEXITCODE)" }

# 3. the frontend: shipped in releases; built here only when npm is around
if (-not (Test-Path (Join-Path $repo "frontend\dist\index.html"))) {
  $npm = (Get-Command npm -ErrorAction SilentlyContinue).Source
  if (-not $npm) { throw "frontend\dist is missing and npm is not installed. Download a release that ships the built frontend, or install Node.js and re-run." }
  Write-Host "==> Frontend: npm ci && npm run build"
  Push-Location (Join-Path $repo "frontend")
  try {
    Invoke-Tool $npm @("ci", "--no-audit", "--no-fund"); if ($LASTEXITCODE) { throw "npm ci failed ($LASTEXITCODE)" }
    Invoke-Tool $npm @("run", "build"); if ($LASTEXITCODE) { throw "frontend build failed ($LASTEXITCODE)" }
  } finally { Pop-Location }
}

# 4. the installer proper
$installArgs = @()
if ($Uninstall) { $installArgs += "uninstall" } elseif ($Restart) { $installArgs += "restart" } else { $installArgs += "install" }
if ($AppDir) { $installArgs += @("--app-dir", $AppDir) }
if ($Portable) { $installArgs += "--portable" }
if ($Instance) { $installArgs += @("--instance", $Instance) }
$installArgs += @("--port", $Port)
if (-not $Uninstall -and -not $Restart) {
  if ($Folder) { $installArgs += @("--folder", $Folder) }
  if ($NoAutostart) { $installArgs += "--no-autostart" }
  if ($NoShortcut) { $installArgs += "--no-shortcut" }
  if ($DesktopShortcut) { $installArgs += "--desktop-shortcut" }
  if ($Start) { $installArgs += "--start" }
  if ($Yes) { $installArgs += "--yes" }
}
if ($Uninstall -and $Purge) { $installArgs += "--purge" }
if ($DryRun) { $installArgs += "--dry-run" }
$installArgs += $Rest
# called directly, not through Invoke-Tool: the installer asks two questions, and a piped prompt would not show until answered
$ErrorActionPreference = "Continue"
& $uv @(@("run", "--frozen", "--no-dev", "--project", (Join-Path $repo "backend"), "python", "-m", "literaturescout.install") + $installArgs)
exit $LASTEXITCODE
