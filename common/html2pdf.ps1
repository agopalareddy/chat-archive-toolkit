<#
.SYNOPSIS
  Converts a folder of per-chat "chat.html" exports into individual PDFs using
  headless Chrome/Edge, in parallel.

.DESCRIPTION
  Expects $SrcDir to contain one subfolder per conversation, each with a
  "chat.html" file (this is the layout produced by all export scripts in this
  repo). Writes "<folder name>.pdf" for each into $OutDir.

  Requires PowerShell 7+ (pwsh), because it uses ForEach-Object -Parallel.
  Windows PowerShell 5.1 (powershell.exe) will fail with a confusing
  "parameter set cannot be resolved" error -- make sure you're running this
  with `pwsh`, not `powershell`.

.PARAMETER SrcDir
  Directory containing one subfolder per chat, each with chat.html.

.PARAMETER OutDir
  Directory to write PDFs into (created if missing).

.PARAMETER ThrottleLimit
  How many Chrome instances to run at once. Higher is faster but uses more
  memory/CPU; 4 is a safe default on most machines.

.PARAMETER ChromePath
  Path to chrome.exe / msedge.exe. Auto-detected if not given.

.EXAMPLE
  pwsh ./common/html2pdf.ps1 -SrcDir ./export/html -OutDir ./export/pdf

.NOTES
  Known issue: repeatedly re-running this script (e.g. retrying failed
  conversions) can leave orphaned headless Chrome processes behind if a
  previous run was interrupted. A large pile of stray processes will make
  *new* conversions fail silently (empty exit code, no error text, no output
  file) purely from resource exhaustion -- this looks identical to a real
  render failure. If conversions that used to work suddenly start failing
  with no error output, check `Get-Process chrome` / `Get-Process msedge`
  for an unexpectedly large process count before assuming the content itself
  is the problem.

  If you need to clean up stray processes, filter by command line rather
  than killing every browser process -- indiscriminately killing all
  chrome/msedge processes will also close the user's actual browser
  session:
    Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" |
      Where-Object { $_.CommandLine -match 'html2pdf-profile-' } |
      ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

  Very large single chats (rule of thumb: a chat.html embedding more than a
  few hundred MB of local media, e.g. hundreds of photos/videos) can cause
  Chrome to hang or fail to print even with a generous
  -virtual-time-budget, regardless of message count. If a specific chat
  keeps failing, split it into smaller pieces first with split_large_chat.py
  (in the google-messages/sms-backup-restore-method folder; works on any
  chat.html produced by this repo) and convert the pieces instead.
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$SrcDir,

    [Parameter(Mandatory = $true)]
    [string]$OutDir,

    [int]$ThrottleLimit = 4,

    [string]$ChromePath
)

if ($PSVersionTable.PSVersion.Major -lt 7) {
    Write-Error "This script requires PowerShell 7+ (pwsh) for -Parallel support. You're running $($PSVersionTable.PSVersion). Re-run with: pwsh -File html2pdf.ps1 ..."
    exit 1
}

function Find-Browser {
    param([string]$Explicit)
    if ($Explicit -and (Test-Path $Explicit)) { return $Explicit }
    $candidates = @(
        "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
        "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
        "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe",
        "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
        "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    $cmd = Get-Command chrome, msedge -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd) { return $cmd.Source }
    return $null
}

$browser = Find-Browser -Explicit $ChromePath
if (-not $browser) {
    Write-Error "Could not find Chrome or Edge. Pass -ChromePath explicitly."
    exit 1
}
Write-Output "Using browser: $browser"

New-Item -ItemType Directory -Force $OutDir | Out-Null
$dirs = Get-ChildItem $SrcDir -Directory

# Build a flat list of (label, htmlFile) jobs. A folder with a plain
# chat.html produces one PDF named after the folder. A folder split by
# split_large_chat.py (chat_part001.html, chat_part002.html, ...) produces
# one numbered PDF per chunk instead -- both are picked up automatically so
# you don't need a separate manual step for oversized chats.
$jobs = foreach ($d in $dirs) {
    $parts = Get-ChildItem $d.FullName -Filter 'chat_part*.html' | Sort-Object Name
    if ($parts) {
        foreach ($p in $parts) {
            $partNum = [regex]::Match($p.BaseName, '\d+$').Value
            [PSCustomObject]@{ Label = "$($d.Name) (part $partNum)"; HtmlFile = $p.FullName }
        }
    }
    else {
        $htmlFile = Join-Path $d.FullName 'chat.html'
        if (Test-Path $htmlFile) {
            [PSCustomObject]@{ Label = $d.Name; HtmlFile = $htmlFile }
        }
    }
}

$jobs | ForEach-Object -Parallel {
    $job = $_
    $pdf = Join-Path $using:OutDir ($job.Label + '.pdf')
    $len = (Get-Item $job.HtmlFile).Length
    $budget = [Math]::Min(90000, [Math]::Max(8000, [int]($len / 1KB * 20)))
    $profileDir = "$env:TEMP\html2pdf-profile-$([guid]::NewGuid())"
    & $using:browser --headless=new --disable-gpu --no-pdf-header-footer `
        --virtual-time-budget=$budget --user-data-dir="$profileDir" `
        --print-to-pdf="$pdf" "file:///$($job.HtmlFile -replace '\\','/')" 2>$null | Out-Null
    if (Test-Path $pdf) {
        "OK   {0}  ({1:N1} KB)" -f $job.Label, ((Get-Item $pdf).Length / 1KB)
    }
    else {
        "FAIL {0}" -f $job.Label
    }
} -ThrottleLimit $ThrottleLimit
