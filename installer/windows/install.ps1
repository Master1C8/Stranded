param(
    [string]$BaseDirectory = $PSScriptRoot,
    [string]$StatusFile,
    [string]$GamePathFile,
    [string]$GamePath
)

$ErrorActionPreference = 'Stop'
$TransactionName = '.vnrevival-stranded-transaction'

function Get-Entry([string]$Path) {
    try { return Get-Item -LiteralPath $Path -Force -ErrorAction Stop }
    catch [System.Management.Automation.ItemNotFoundException] { return $null }
}

function Assert-Plain($Entry, [bool]$Directory) {
    if ($Entry.PSIsContainer -ne $Directory -or
        (($Entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
        throw "Unexpected file or link: $($Entry.FullName)."
    }
}

function Get-Fingerprint([string]$Root, [string]$Path) {
    $rootEntry = Get-Entry $Root
    if ($null -eq $rootEntry) { return $null }
    Assert-Plain $rootEntry $true
    $parts = $Path.Split('/')
    $current = $Root
    for ($index = 0; $index -lt $parts.Length; $index++) {
        $current = Join-Path $current $parts[$index]
        $entry = Get-Entry $current
        if ($null -eq $entry) { return $null }
        Assert-Plain $entry ($index -lt $parts.Length - 1)
    }
    return (Get-FileHash -LiteralPath $current -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-Package([string]$Config) {
    $package = Get-Content -LiteralPath $Config -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($package.schemaVersion -ne 1 -or $package.gameVersion -cne '0.5.2' -or
        $package.revision -cnotmatch '^[a-f0-9]{64}$' -or $package.archiveSHA256 -cnotmatch '^[a-f0-9]{64}$' -or
        @($package.languageCodes).Count -ne 24 -or @($package.languageCodes | Select-Object -Unique).Count -ne 24 -or
        @($package.files).Count -eq 0) { throw 'The installer package manifest is invalid.' }

    $seen = @{}
    foreach ($entry in $package.files) {
        $path = $entry.path
        $allowed = $path -cmatch '^[A-Za-z0-9_-]+\.rpy$' -or
                   ($path -cmatch '^tl/(vnr_[a-z]+)/[A-Za-z0-9_-]+\.rpy$' -and $package.languageCodes -ccontains $Matches[1]) -or
                   $path -cmatch '^font/vnr/[A-Za-z0-9_-]+\.(ttf|otf)$' -or
                   $path -cmatch '^font/vnr/[A-Za-z0-9_-]+-OFL\.txt$'
        if (-not $allowed -or $seen.ContainsKey($path) -or $entry.sha256 -cnotmatch '^[a-f0-9]{64}$' -or
            ($null -ne $entry.originalSHA256 -and $entry.originalSHA256 -cnotmatch '^[a-f0-9]{64}$')) {
            throw "Invalid payload entry: $path."
        }
        $seen[$path] = $true
    }
    return $package
}

function Copy-Verified([string]$Source, [string]$Destination, [string]$Path, [string]$Expected) {
    $file = Join-Path $Destination $Path
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $file))
    [IO.File]::Copy((Join-Path $Source $Path), $file)
    if ((Get-Fingerprint $Destination $Path) -cne $Expected) { throw "Staged file did not verify: $Path." }
}

function Set-GameFile([string]$Source, [string]$Game, [string]$Path) {
    $file = Join-Path $Game $Path
    $incoming = Join-Path $Source $Path
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $file))
    if ([IO.File]::Exists($file)) {
        # Windows PowerShell 5.1 uses .NET Framework, so use File.Replace for existing files.
        [IO.File]::Replace($incoming, $file, [NullString]::Value)
    } else {
        [IO.File]::Move($incoming, $file)
    }
}

function Complete-Transaction([string]$Transaction) {
    $finished = Join-Path (Split-Path -Parent $Transaction) ('.vnrevival-stranded-finished-' + [guid]::NewGuid())
    [IO.Directory]::Move($Transaction, $finished)
    Remove-Item -LiteralPath $finished -Recurse -Force -ErrorAction SilentlyContinue
}

function Restore-Transaction($Package, [string]$Transaction, [string]$Game) {
    Assert-Plain (Get-Entry $Transaction) $true
    $plan = Get-Entry (Join-Path $Transaction 'journal.json')
    if ($null -eq $plan) { throw 'The rollback directory is invalid.' }
    Assert-Plain $plan $false
    $journal = Get-Content -LiteralPath $plan.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($journal.revision -cne $Package.revision -or @($journal.paths).Count -eq 0 -or
        @($journal.paths | Select-Object -Unique).Count -ne @($journal.paths).Count) {
        throw 'Use the matching VN Revival installer to recover the unfinished installation.'
    }
    $entries = @{}
    foreach ($entry in $Package.files) { $entries[$entry.path] = $entry }
    $backup = Join-Path $Transaction 'before'
    $pending = [Collections.Generic.List[object]]::new()
    foreach ($path in $journal.paths) {
        if (-not $entries.ContainsKey($path)) { throw "Unrecognized rollback path: $path." }
        $entry = $entries[$path]
        $present = Get-Fingerprint $Game $entry.path
        if ($present -ceq $entry.originalSHA256) { continue }
        if ($present -cne $entry.sha256) { throw "A file changed after installation stopped: $path." }
        if ($null -ne $entry.originalSHA256 -and (Get-Fingerprint $backup $path) -cne $entry.originalSHA256) {
            throw "The original backup did not verify: $path."
        }
        $pending.Add($entry)
    }
    for ($index = $pending.Count - 1; $index -ge 0; $index--) {
        $entry = $pending[$index]
        if ($null -eq $entry.originalSHA256) {
            [IO.File]::Delete((Join-Path $Game $entry.path))
        } else {
            Set-GameFile $backup $Game $entry.path
        }
    }
    Complete-Transaction $Transaction
}

function Install-Translation($Package, [string]$Payload, [string]$Root, [scriptblock]$AfterWrite) {
    Assert-Plain (Get-Entry $Root) $true
    $game = Join-Path $Root 'game'
    $gameEntry = Get-Entry $game
    if ($null -eq $gameEntry) { throw 'The Stranded game folder is missing.' }
    Assert-Plain $gameEntry $true
    $lockPath = Join-Path $Root '.vnrevival-stranded.lock'
    $lockEntry = Get-Entry $lockPath
    if ($null -ne $lockEntry) { Assert-Plain $lockEntry $false }
    try { $lock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
    catch { throw 'The game folder is not writable or another installer is using it.' }
    try {
        if ((Get-Fingerprint $game 'archive.rpa') -cne $Package.archiveSHA256) {
            throw 'This installer requires the original Stranded 0.5.2 game archive.'
        }
        $transaction = Join-Path $Root $TransactionName
        if ($null -ne (Get-Entry $transaction)) { Restore-Transaction $Package $transaction $game }

        $changes = [Collections.Generic.List[object]]::new()
        foreach ($entry in $Package.files) {
            if ((Get-Fingerprint $Payload $entry.path) -cne $entry.sha256) {
                throw "The installer payload is damaged: $($entry.path)."
            }
            $present = Get-Fingerprint $game $entry.path
            if ($entry.path.EndsWith('.rpy')) {
                $alternate = $entry.path.Substring(0, $entry.path.Length - 4) + '_ren.py'
                if ($null -ne (Get-Fingerprint $game $alternate) -or
                    ($null -eq $present -and $null -ne (Get-Fingerprint $game ($entry.path + 'c')))) {
                    throw "Another script already uses this path: $($entry.path)."
                }
            }
            if ($present -ceq $entry.sha256) { continue }
            if ($present -cne $entry.originalSHA256) { throw "The game has a modified or missing file: $($entry.path)." }
            $changes.Add($entry)
        }
        if ($changes.Count -eq 0) { return }

        $stage = Join-Path $Root ('.vnrevival-stranded-stage-' + [guid]::NewGuid())
        [void][IO.Directory]::CreateDirectory($stage)
        try {
            foreach ($entry in $changes) {
                Copy-Verified $Payload (Join-Path $stage 'new') $entry.path $entry.sha256
                if ($null -ne $entry.originalSHA256) {
                    Copy-Verified $game (Join-Path $stage 'before') $entry.path $entry.originalSHA256
                }
            }
            $journal = @{revision = $Package.revision; paths = @($changes | ForEach-Object { $_.path })}
            $journal | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $stage 'journal.json') -Encoding UTF8
            [IO.Directory]::Move($stage, $transaction)
            try {
                $written = 0
                foreach ($entry in $changes) {
                    if ((Get-Fingerprint $game $entry.path) -cne $entry.originalSHA256) {
                        throw "A game file changed during installation: $($entry.path)."
                    }
                    Set-GameFile (Join-Path $transaction 'new') $game $entry.path
                    $written++
                    if ($AfterWrite) { & $AfterWrite $written }
                }
                foreach ($entry in $changes) {
                    if ((Get-Fingerprint $game $entry.path) -cne $entry.sha256) {
                        throw "Installed file verification failed: $($entry.path)."
                    }
                }
                Complete-Transaction $transaction
            } catch {
                $problem = $_
                try { Restore-Transaction $Package $transaction $game }
                catch { throw "$($problem.Exception.Message) Recovery retained: $($_.Exception.Message)" }
                throw $problem
            }
        } finally {
            if ([IO.Directory]::Exists($stage)) { Remove-Item -LiteralPath $stage -Recurse -Force }
        }
    } finally { $lock.Dispose() }
}

function Find-Game([string]$Selected, [string]$Near) {
    $parent = Split-Path -Parent $Near
    $candidates = if ($Selected) { @($Selected) } else {
        @($Near, $parent, (Join-Path $parent 'Stranded-0.5.2-pc'),
          (Join-Path $env:USERPROFILE 'Downloads/Stranded-0.5.2-pc'))
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and [IO.File]::Exists((Join-Path $candidate 'Stranded.exe')) -and
            [IO.File]::Exists((Join-Path $candidate 'game/archive.rpa'))) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $null
}

if ($MyInvocation.InvocationName -ne '.') {
    $utf8 = [Text.UTF8Encoding]::new($false)
    try {
        $root = Find-Game $GamePath $BaseDirectory
        if ($null -eq $root) { exit 2 }
        if (Get-Process -Name 'Stranded' -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -eq (Join-Path $root 'Stranded.exe') }) {
            throw 'Close Stranded before installing, then retry.'
        }
        $resources = Join-Path $BaseDirectory 'Resources'
        $package = Get-Package (Join-Path $resources 'PackageConfig.json')
        Install-Translation $package (Join-Path $resources 'ModPayload') $root
        [IO.File]::WriteAllText($GamePathFile, $root, $utf8)
        exit 0
    } catch {
        [IO.File]::WriteAllText($StatusFile, $_.Exception.Message, $utf8)
        exit 1
    }
}
