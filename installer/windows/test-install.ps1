$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'install.ps1')

function Put([string]$Path, [string]$Text) {
    [void][IO.Directory]::CreateDirectory((Split-Path -Parent $Path))
    [IO.File]::WriteAllText($Path, $Text)
}

function Check([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

function Expect-Error([scriptblock]$Body, [string]$Pattern) {
    try { & $Body }
    catch {
        if ($_.Exception.Message -notmatch $Pattern) { throw }
        return
    }
    throw "Expected failure: $Pattern"
}

$root = Join-Path ([IO.Path]::GetTempPath()) ('vnrevival-installer-test-' + [Guid]::NewGuid())
$game = Join-Path $root 'game'
$payload = Join-Path $root 'payload'
$main = Join-Path $game 'main.rpy'
$target = Join-Path $game 'tl/vnr_es/translation.rpy'

try {
    Put (Join-Path $game 'archive.rpa') 'fixture'
    Put $main 'stock'
    Put (Join-Path $game 'tl/official/base.rpy') 'other locale'
    Put (Join-Path $game 'untouched.webp') 'image sentinel'
    Put (Join-Path $payload 'main.rpy') 'localized'
    Put (Join-Path $payload 'tl/vnr_es/translation.rpy') 'new translation'
    $package = [pscustomobject]@{
        revision = 'fixture'; archiveSHA256 = (Get-Fingerprint $game 'archive.rpa')
        files = @(
            [pscustomobject]@{path = 'main.rpy'; sha256 = (Get-Fingerprint $payload 'main.rpy');
                originalSHA256 = (Get-Fingerprint $game 'main.rpy')},
            [pscustomobject]@{path = 'tl/vnr_es/translation.rpy'; originalSHA256 = $null;
                sha256 = (Get-Fingerprint $payload 'tl/vnr_es/translation.rpy')}
        )
    }

    Expect-Error { Install-Translation $package $payload $root {
        param($Index)
        if ($Index -eq 2) { throw 'Injected failure' }
    } } '^Injected failure$'
    Check ([IO.File]::ReadAllText($main) -eq 'stock') 'Rollback did not restore stock.'
    Check (-not [IO.File]::Exists($target)) 'Rollback retained the new file.'

    Put $target 'foreign mod'
    Expect-Error { Install-Translation $package $payload $root } 'modified or missing file'
    Check ([IO.File]::ReadAllText($main) -eq 'stock') 'Preflight made a partial change.'
    [IO.File]::Delete($target)

    Put ($target + 'c') 'compiled mod'
    Expect-Error { Install-Translation $package $payload $root } 'Another script already uses this path'
    [IO.File]::Delete($target + 'c')

    $archive = Join-Path $game 'archive.rpa'
    Put $archive 'unrelated game'
    Expect-Error { Install-Translation $package $payload $root } 'original Stranded 0.5.2 game archive'
    Put $archive 'fixture'

    $transaction = Join-Path $root $TransactionName
    Put (Join-Path $transaction 'before/main.rpy') 'stock'
    Put $main 'localized'
    Put (Join-Path $transaction 'journal.json') '{"revision":"fixture","paths":["main.rpy","tl/vnr_es/translation.rpy"]}'
    $script:written = 0
    Install-Translation $package $payload $root { param($Index) $script:written = $Index }
    Check ($script:written -eq 2) 'Recovery did not restore the first entry before reinstall.'
    Check ([IO.File]::ReadAllText($main) -eq 'localized') 'The stock script was not patched.'
    Check ([IO.File]::ReadAllText($target) -eq 'new translation') 'The added locale was not installed.'
    Check ([IO.File]::ReadAllText((Join-Path $game 'untouched.webp')) -eq 'image sentinel') 'Image sentinel changed.'
    Check ([IO.File]::ReadAllText((Join-Path $game 'tl/official/base.rpy')) -eq 'other locale') 'Official locale changed.'
    Install-Translation $package $payload $root { throw 'An unchanged repeat wrote a file.' }
    Check (-not [IO.Directory]::Exists($transaction)) 'A finished journal remains.'
    Write-Output 'PowerShell installer fixture checks passed.'
} finally {
    if ([IO.Directory]::Exists($root)) { Remove-Item -LiteralPath $root -Recurse -Force }
}
