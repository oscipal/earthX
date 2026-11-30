<#
.SYNOPSIS
    Runs the local check block of a pull request's plan with one line (docs/lokale-pruefung.md).

.DESCRIPTION
    Windows PowerShell 5.1, no extra modules, no local Python: the block does its work in `docker compose`.

    A plan names a check run as a ```powershell block between <!-- local-check:<name> --> and <!-- /local-check -->. This
    script: checks the repository root, a clean checkout, a logged-in gh and that no harvest run is going; remembers the
    current branch and checks out the pull request (`gh pr checkout`); looks for blocks in the plan files the pull request
    changes (docs/plans/*.md only), shows the one chosen and asks J/N; runs it with the variable $out set to
    ..\earthx-ausgaben\<pr>-<name>\ (next to the checkout, never inside it) and writes the log to $out\lauf.txt; and goes
    back to the remembered branch in every case, also after an error. The script fetches no source itself.

    Example, from the repository root:
        powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 480

.PARAMETER Pr
    Number of the pull request.

.PARAMETER Name
    Name of the block, when the plan files of the pull request hold more than one.
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateRange(1, 2147483647)]
    [int]$Pr,
    [ValidatePattern('^[a-z0-9][a-z0-9-]*$')]
    [string]$Name = ''
)

$ErrorActionPreference = 'Stop'
$Utf8 = New-Object System.Text.UTF8Encoding $false
$Utf8Bom = New-Object System.Text.UTF8Encoding $true
$PreviousConsoleEncoding = [Console]::OutputEncoding
$PreviousOutputEncoding = $OutputEncoding
[Console]::OutputEncoding = $Utf8
$OutputEncoding = $Utf8

$Repo = Split-Path -Parent $PSScriptRoot
$OutRoot = Join-Path (Split-Path -Parent $Repo) 'earthx-ausgaben'
$Started = Get-Date
# All services of the compose profile `harvest` (docker-compose.yml): a container of one of them means a run is going.
$HarvestServices = @('harvest', 'harvest-report', 'harvest-grants', 'harvest-linkcheck', 'harvest-display', 'harvest-propose', 'harvest-spellings', 'harvest-cycle', 'harvest-registers', 'harvest-tick', 'onboarding-queue')

# A block: a marker line, a powershell fence without a fence inside, the closing marker. Only plan files count.
$BlockPattern = '(?s)<!--\s*local-check:([a-z0-9][a-z0-9-]*)\s*-->\s*```powershell\r?\n((?:(?!```).)*?)\r?\n```\s*<!--\s*/local-check\s*-->'
$MarkerPattern = '(?m)^<!--\s*local-check:'
$PlanPathPattern = '^docs/plans/.+\.md$'

# What a block must not do: it reads the local database and starts nothing with the code of the branch. A help for the
# author, not a lock; the question J/N is the decision.
$Refused = @(
    @{ Pattern = '(?im)^[^#\r\n]*\bcompose\b(?:(?!\b(?:run|exec)\b)[^#\r\n])*\s(up|start|restart|stop|down|create)\b'
       Why = 'compose up/start/restart/stop/down/create startet oder beendet Dienste mit dem Code des Branches' },
    @{ Pattern = '(?im)^(?![^\r\n]*--no-deps)[^#\r\n]*\bcompose\b[^#\r\n]*\srun\b'
       Why = 'compose run ohne --no-deps startet ueber depends_on catalog-load, und das wendet Migrationen an' },
    @{ Pattern = '(?i)catalog-load|pgstac-migrate|earthx\.catalog\.load|pypgstac'
       Why = 'Migrationen (catalog-load, pgstac-migrate) gehoeren nicht in einen Pruefblock' }
)

$script:Log = $null
$script:LastOutput = @()
$script:Original = $null
$script:OriginalIsBranch = $true

function Say([string]$Text) {
    Write-Host $Text
    if ($script:Log) { [System.IO.File]::AppendAllText($script:Log, $Text + "`n", $Utf8) }
}

# One item of the output of a native command as text. Windows PowerShell 5.1 hands a line of standard error over as an
# ErrorRecord, and an empty one prints as its type name: that is text for the log, never an error.
function Text-Of($Item) {
    if ($Item -is [System.Management.Automation.ErrorRecord]) { $text = "$($Item.Exception.Message)" } else { $text = "$Item" }
    if ($text -eq 'System.Management.Automation.RemoteException') { return '' }
    return $text
}

# Run a native command; its output stays in $script:LastOutput. Returns the exit code. Windows PowerShell 5.1 turns stderr
# into errors under 'Stop', hence 'Continue' around it. Only exit codes decide whether a command failed.
function Native([string]$Label, [string[]]$Command) {
    $exe = $Command[0]
    $rest = @()
    if ($Command.Count -gt 1) { $rest = $Command[1..($Command.Count - 1)] }
    if ($script:Log) { [System.IO.File]::AppendAllText($script:Log, "== $Label`n", $Utf8) }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $lines = @(& $exe @rest 2>&1 | ForEach-Object { Text-Of $_ })
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    $script:LastOutput = $lines
    if ($script:Log -and $lines.Count) { [System.IO.File]::AppendAllText($script:Log, ($lines -join "`n") + "`n", $Utf8) }
    return $code
}

# The same, but every line goes to the window and to the log at once (the block takes minutes).
function Native-Show([string]$Label, [string[]]$Command) {
    $exe = $Command[0]
    $rest = @()
    if ($Command.Count -gt 1) { $rest = $Command[1..($Command.Count - 1)] }
    [System.IO.File]::AppendAllText($script:Log, "== $Label`n", $Utf8)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $exe @rest 2>&1 | ForEach-Object {
            $text = Text-Of $_
            Write-Host $text
            [System.IO.File]::AppendAllText($script:Log, $text + "`n", $Utf8)
        }
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    return $code
}

# The standard output of a native command as an array of its non-empty lines, $null on an exit code other than 0. Never
# unrolled: PowerShell turns a returned empty array into $null and a one-element array into its element, so the array
# goes back wrapped (return ,$out). Standard error goes nowhere (2>$null).
function Lines([string[]]$Command) {
    $exe = $Command[0]
    $rest = @()
    if ($Command.Count -gt 1) { $rest = $Command[1..($Command.Count - 1)] }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $found = @(& $exe @rest 2>$null | ForEach-Object { Text-Of $_ } | Where-Object { $_ -ne '' })
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($code -ne 0) { return $null }
    return ,$found
}

# The last lines of the last native command, for an error message.
function Tail {
    return (@($script:LastOutput | Select-Object -Last 4) -join ' | ')
}

function Same-Path([string]$A, [string]$B) {
    $x = [System.IO.Path]::GetFullPath($A).TrimEnd('\', '/')
    $y = [System.IO.Path]::GetFullPath($B).TrimEnd('\', '/')
    return [string]::Equals($x, $y, [System.StringComparison]::OrdinalIgnoreCase)
}

function Is-Inside([string]$Path, [string]$Folder) {
    $x = [System.IO.Path]::GetFullPath($Path).TrimEnd('\', '/')
    $y = [System.IO.Path]::GetFullPath($Folder).TrimEnd('\', '/')
    return (Same-Path $x $y) -or
           $x.StartsWith($y + '\', [System.StringComparison]::OrdinalIgnoreCase) -or
           $x.StartsWith($y + '/', [System.StringComparison]::OrdinalIgnoreCase)
}

# The blocks in the plan files among $Files (paths of a pull request, with /). One object per block; nothing for none.
function Find-LocalChecks([string[]]$Files) {
    foreach ($file in $Files) {
        if ($file -cnotmatch $PlanPathPattern) { continue }
        $path = Join-Path $Repo $file
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
        $text = [System.IO.File]::ReadAllText($path, $Utf8)
        $found = [regex]::Matches($text, $BlockPattern)
        $opened = [regex]::Matches($text, $MarkerPattern).Count
        if ($opened -gt $found.Count) {
            Say "WARNUNG: $file hat $opened Markerzeilen, aber nur $($found.Count) gueltige Bloecke (Format: docs/lokale-pruefung.md)."
        }
        foreach ($match in $found) {
            [pscustomobject]@{ Name = $match.Groups[1].Value; File = $file; Body = $match.Groups[2].Value }
        }
    }
}

# A harvest run needs the checkout on its own branch, and its containers read the repository: no check while one goes.
function Assert-No-Harvest {
    $lock = Join-Path $OutRoot 'lauf.lock'
    if (Test-Path -LiteralPath $lock) {
        $other = "$(Get-Content -LiteralPath $lock -ErrorAction SilentlyContinue)".Trim()
        if (($other -match '^[0-9]{1,9}$') -and [bool](Get-Process -Id ([int]$other) -ErrorAction SilentlyContinue)) {
            throw "Pruefen: Ein Harvest-Lauf laeuft (Prozess $other, $lock). Erst abwarten, bis sein Fenster zu ist."
        }
    }
    $ask = @('docker', 'ps', '-q')
    foreach ($service in $HarvestServices) { $ask += @('--filter', "label=com.docker.compose.service=$service") }
    $running = Lines $ask
    if ($null -eq $running) { throw 'Pruefen: Docker antwortet nicht; ob ein Harvest-Lauf laeuft, ist nicht zu sehen.' }
    if ($running.Count) { throw "Pruefen: Ein Harvest-Container laeuft ($($running.Count)). Erst abwarten, bis der Lauf fertig ist." }
}

# Back to the remembered branch, in every case. Never deletes the branch of the pull request.
function Restore-Branch {
    if (-not $script:Original) { return $true }
    if ($script:OriginalIsBranch) { $command = @('git', 'switch', $script:Original) } else { $command = @('git', 'switch', '--detach', $script:Original) }
    if ((Native 'git switch (zurueck)' $command) -ne 0) {
        Say "WARNUNG: Der Rueckweg auf '$($script:Original)' ist gescheitert: $(Tail)"
        Say "Von Hand: git switch $($script:Original)"
        return $false
    }
    Say "Zurueck auf '$($script:Original)'."
    return $true
}

$ExitCode = 1
$Step = 'Start'
$OutDir = $null
try {
    $Step = 'Pruefen'
    foreach ($tool in 'git', 'gh', 'docker') {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Pruefen: $tool fehlt (siehe docs/lokale-pruefung.md)." }
    }
    $here = (Get-Location).ProviderPath
    if (-not (Same-Path $here $Repo) -or -not (Test-Path -LiteralPath (Join-Path $here 'docker-compose.yml'))) {
        throw "Pruefen: Bitte aus dem Wurzelverzeichnis des Repos starten ($Repo)."
    }
    $dirty = Lines @('git', 'status', '--porcelain')
    if ($null -eq $dirty) { throw 'Pruefen: git status scheitert.' }
    if ($dirty.Count) { throw 'Pruefen: Der Arbeitsstand ist nicht sauber. Erst committen oder mit git stash weglegen.' }
    if ((Native 'gh auth status' @('gh', 'auth', 'status')) -ne 0) { throw 'Pruefen: gh ist nicht angemeldet. Erst: gh auth login, dann gh auth setup-git.' }
    Assert-No-Harvest

    $Step = 'Branch'
    $current = Lines @('git', 'branch', '--show-current')
    if ($null -eq $current) { throw 'Branch: git branch scheitert.' }
    if ($current.Count) {
        $script:Original = $current[0]
    } else {
        $head = Lines @('git', 'rev-parse', 'HEAD')
        if ($null -eq $head -or -not $head.Count) { throw 'Branch: Der aktuelle Stand ist nicht zu lesen.' }
        $script:Original = $head[0]
        $script:OriginalIsBranch = $false
    }
    Say "Aktueller Stand: $($script:Original)"

    $Step = 'Checkout'
    if ((Native 'gh pr checkout' @('gh', 'pr', 'checkout', "$Pr")) -ne 0) { throw "Checkout: gh pr checkout $Pr scheitert. $(Tail)" }
    $short = Lines @('git', 'rev-parse', '--short', 'HEAD')
    $commit = ''
    if ($null -ne $short -and $short.Count) { $commit = $short[0] }

    $Step = 'Suche'
    $changed = Lines @('gh', 'pr', 'diff', "$Pr", '--name-only')
    if ($null -eq $changed) { throw "Suche: Die geaenderten Dateien von PR $Pr sind nicht zu lesen." }
    $blocks = @(Find-LocalChecks $changed)
    if (-not $blocks.Count) {
        throw "Suche: PR $Pr hat in seinen Plan-Dateien (docs/plans/*.md) keinen Block local-check. Format: docs/lokale-pruefung.md."
    }
    if ($Name) {
        $chosen = @($blocks | Where-Object { $_.Name -ceq $Name })
        if (-not $chosen.Count) {
            Write-Host "Kein Block '$Name' in PR $Pr. Es gibt:"
            foreach ($b in $blocks) { Write-Host ("  {0}   ({1})" -f $b.Name, $b.File) }
            throw "Suche: Block '$Name' nicht gefunden."
        }
        if ($chosen.Count -gt 1) { throw "Suche: Der Name '$Name' kommt in mehreren Plan-Dateien vor." }
    } elseif ($blocks.Count -eq 1) {
        $chosen = $blocks
    } else {
        Write-Host "PR $Pr hat mehrere Pruefblock. Mit -Name waehlen:"
        foreach ($b in $blocks) { Write-Host ("  {0}   ({1})" -f $b.Name, $b.File) }
        throw 'Suche: Mehrere Bloecke, bitte -Name angeben.'
    }
    $block = $chosen[0]
    foreach ($rule in $Refused) {
        if ([regex]::IsMatch($block.Body, $rule.Pattern)) {
            throw "Vorpruefung: Block '$($block.Name)' abgelehnt, $($rule.Why). Den Block im Plan aendern (docs/lokale-pruefung.md)."
        }
    }

    $Step = 'Bestaetigung'
    Write-Host ''
    Write-Host "== Block '$($block.Name)' aus $($block.File) (PR $Pr, Stand $commit) =="
    Write-Host $block.Body
    Write-Host '== Ende des Blocks =='
    $answer = Read-Host 'Diesen Block ausfuehren? (J/N)'
    if ($answer -notmatch '^\s*[jJ]([aA])?\s*$') {
        Say 'Abgebrochen, nichts ausgefuehrt.'
    } else {
        $Step = 'Ausgabe'
        $OutDir = Join-Path $OutRoot "$Pr-$($block.Name)"
        if (Is-Inside $OutDir $Repo) { throw "Ausgabe: $OutDir liegt im Repo. Ausgaben gehen nie ins Repo." }
        New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
        $script:Log = Join-Path $OutDir 'lauf.txt'
        [System.IO.File]::WriteAllText($script:Log, '', $Utf8)
        Say "Lokale Pruefung $(Get-Date -Format s)"
        Say "PR $Pr, Block $($block.Name) aus $($block.File), Stand $commit"
        Say "Ausgabe: $OutDir"

        # The block runs in a process of its own (its working directory, `exit` and variables stay its own), with the
        # encodings set and $out defined; UTF-8 with BOM, so that Windows PowerShell 5.1 reads umlauts right.
        $Step = 'Block'
        $quoted = $OutDir.Replace("'", "''")
        $preface = "`$ErrorActionPreference = 'Stop'`n[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding `$false`n`$OutputEncoding = New-Object System.Text.UTF8Encoding `$false`n`$out = '$quoted'`n"
        $blockFile = Join-Path $OutDir 'block.ps1'
        [System.IO.File]::WriteAllText($blockFile, $preface + $block.Body + "`n", $Utf8Bom)
        $shell = (Get-Process -Id $PID).Path
        $code = Native-Show "block $($block.Name)" @($shell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $blockFile)
        if ($code -ne 0) { throw "Block: Der Block endete mit Exit-Code $code. Siehe $($script:Log)." }
        $after = Lines @('git', 'status', '--porcelain')
        if ($null -ne $after -and $after.Count) {
            Say 'WARNUNG: Der Block hat Dateien im Repo veraendert (Ausgaben gehoeren nach $out):'
            foreach ($line in @($after | Select-Object -First 10)) { Say "  $line" }
            throw 'Block: Der Arbeitsstand ist nach dem Block nicht mehr sauber.'
        }
        Say 'Block fertig.'
        $ExitCode = 0
    }
} catch {
    Say "FEHLER (Schritt $Step): $($_.Exception.Message)"
    $ExitCode = 1
} finally {
    if (-not (Restore-Branch)) { $ExitCode = 1 }
    [Console]::OutputEncoding = $PreviousConsoleEncoding
    $OutputEncoding = $PreviousOutputEncoding
}

if ($OutDir -and (Test-Path -LiteralPath $OutDir)) {
    Write-Host ''
    Write-Host "Ausgabedateien in $OutDir :"
    foreach ($item in @(Get-ChildItem -LiteralPath $OutDir -File -Recurse)) {
        $old = ''
        if ($item.LastWriteTime -lt $Started) { $old = '  (alt, nicht aus diesem Lauf)' }
        Write-Host ('  {0}  ({1} Bytes){2}' -f $item.FullName, $item.Length, $old)
    }
}
exit $ExitCode
