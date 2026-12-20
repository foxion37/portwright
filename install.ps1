# Portwright one-line installer for Windows PowerShell and PowerShell 7:
#   irm https://raw.githubusercontent.com/foxion37/portwright/main/install.ps1 | iex
# Clones (or updates) Portwright, puts a portwright command in ~\.local\bin, then runs `portwright setup`.
# Environment: PORTWRIGHT_DIR (install dir), PORTWRIGHT_REPO (git URL), PORTWRIGHT_REF (branch or tag).
# The whole body lives in a function called on the last line, so a truncated download runs nothing.

function Install-Portwright {
  $ErrorActionPreference = 'Stop'
  if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'git is required (https://git-scm.com/download/win)' }

  $py = $null
  if ($env:PORTWRIGHT_PYTHON) { $py = @($env:PORTWRIGHT_PYTHON) }
  elseif (Get-Command py -ErrorAction SilentlyContinue) { $py = @('py', '-3') }
  elseif (Get-Command python -ErrorAction SilentlyContinue) { $py = @('python') }
  $ok = $false
  if ($py) {
    $args0 = @()
    if ($py.Count -gt 1) { $args0 = $py[1..($py.Count - 1)] }
    & $py[0] @args0 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' 2>$null
    $ok = ($LASTEXITCODE -eq 0)
  }
  if (-not $ok) { throw 'Python 3.9+ is required (https://www.python.org/downloads/windows/)' }

  $pw = if ($env:PORTWRIGHT_DIR) { $env:PORTWRIGHT_DIR } else { Join-Path $HOME '.local\share\portwright' }
  $repo = if ($env:PORTWRIGHT_REPO) { $env:PORTWRIGHT_REPO } else { 'https://github.com/foxion37/portwright.git' }
  $ref = if ($env:PORTWRIGHT_REF) { $env:PORTWRIGHT_REF } else { 'main' }

  $launcher = Join-Path $pw 'bin\portwright.cmd'
  if (Test-Path $launcher) {
    if ($ref -eq 'main') {
      & $launcher update --home $pw
      if ($LASTEXITCODE -ne 0) { throw 'portwright update failed' }
    } else {
      git -C $pw fetch --tags
      git -C $pw checkout $ref
      if ($LASTEXITCODE -ne 0) { throw "could not check out $ref" }
    }
  } elseif (-not (Test-Path $pw) -or -not (Get-ChildItem -Force $pw | Select-Object -First 1)) {
    git clone --branch $ref $repo $pw
    if ($LASTEXITCODE -ne 0) { throw 'git clone failed' }
  } else {
    throw "$pw exists and is not a Portwright install; set PORTWRIGHT_DIR"
  }
  $pw = (Resolve-Path $pw).Path
  $launcher = Join-Path $pw 'bin\portwright.cmd'

  # A small forwarding command, re-written on every install so it follows PORTWRIGHT_DIR.
  $binDir = Join-Path $HOME '.local\bin'
  New-Item -ItemType Directory -Force -Path $binDir | Out-Null
  $shim = Join-Path $binDir 'portwright.cmd'
  if (-not (Test-Path $shim) -or (Select-String -Path $shim -Pattern 'portwright-forwarder' -Quiet)) {
    $body = "@echo off`r`nrem portwright-forwarder`r`n`"$launcher`" %*`r`nexit /b %ERRORLEVEL%`r`n"
    [System.IO.File]::WriteAllText($shim, $body, (New-Object System.Text.UTF8Encoding $false))
  } else {
    Write-Host "$shim already exists; left unchanged"
  }

  $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
  $parts = @()
  if ($userPath) { $parts = $userPath -split ';' }
  if ($parts -notcontains $binDir) {
    $newPath = (@($parts | Where-Object { $_ }) + $binDir) -join ';'
    [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
    Write-Host "Added $binDir to your user PATH; open a new terminal to use portwright."
  }
  if (($env:Path -split ';') -notcontains $binDir) { $env:Path = "$env:Path;$binDir" }

  & $launcher setup --yes
  # No `exit`: under `irm | iex` it would close the user's PowerShell window.
  if ($LASTEXITCODE -ne 0) { Write-Warning "portwright setup finished with exit code $LASTEXITCODE" }
}

Install-Portwright
