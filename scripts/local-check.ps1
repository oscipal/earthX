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
    back to the remembered branch in every case, also after an error. Images the block built from the branch are built
    again from the branch it goes back to (only the services whose image changed). While it runs it holds
    ..\earthx-ausgaben\lauf.lock, the lock of the harvest run, so that no harvest run starts under it. The script fetches
    no source itself.

    A merged pull request (`gh pr view`, state MERGED) is not checked out: its branch is often gone. The script fetches
    main (`git fetch origin main`), reads the plan files the pull request changed from `origin/main`, and writes
    "PR gemergt, Block von main, Stand <commit>" at the head of the output. No block there any more: an error message.
    The question J/N stays.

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

$Lock = Join-Path $OutRoot 'lauf.lock'

$script:Log = $null
$script:LastOutput = @()
$script:LockTaken = $false
$script:ImagesBefore = $null
$script:Original = $null
$script:OriginalIsBranch = $true
$script:CheckedOut = $false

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
    if ($script:Log) { [System.IO.File]::AppendAllText($script:Log, "== $Label`n", $Utf8) }
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $exe @rest 2>&1 | ForEach-Object {
            $text = Text-Of $_
            Write-Host $text
            if ($script:Log) { [System.IO.File]::AppendAllText($script:Log, $text + "`n", $Utf8) }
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

# The text of a file as it is in a git ref (`git show <ref>:<file>`), $null where the ref has no such file. The lines are
# joined with a line feed; nothing else of the text changes.
function Get-RefText([string]$Ref, [string]$File) {
    if ((Native "git show $Ref`:$File" @('git', 'show', "$Ref`:$File")) -ne 0) { return $null }
    return ($script:LastOutput -join "`n")
}

# The blocks in the plan files among $Files (paths of a pull request, with /). One object per block; nothing for none.
# With $Ref the files are read from that git ref (a merged pull request: main), else from the checkout.
function Find-LocalChecks([string[]]$Files, [string]$Ref = '') {
    foreach ($file in $Files) {
        if ($file -cnotmatch $PlanPathPattern) { continue }
        if ($Ref) {
            $text = Get-RefText $Ref $file
            if ($null -eq $text) { continue }
        } else {
            $path = Join-Path $Repo $file
            if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }
            $text = [System.IO.File]::ReadAllText($path, $Utf8)
        }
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

# The lock holds the process id; made atomically (CreateNew), like the lock of scripts/harvest-cycle.ps1, which stops
# at a lock whose process lives ("Ein Lauf laeuft schon"). A lock whose process is gone is taken over.
function Take-Lock {
    try {
        $stream = [System.IO.File]::Open($Lock, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
        $bytes = $Utf8.GetBytes("$PID")
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Close()
        return $true
    } catch {
        return $false
    }
}

# A harvest run needs the checkout on its own branch, and its containers read the repository: no check while one goes,
# and no run while this one goes (the lock). Where Docker does not answer, a run cannot be ruled out.
function Assert-No-Harvest {
    New-Item -ItemType Directory -Force -Path $OutRoot | Out-Null
    if (-not (Take-Lock)) {
        $other = "$(Get-Content -LiteralPath $Lock -ErrorAction SilentlyContinue)".Trim()
        if (($other -match '^[0-9]{1,9}$') -and [bool](Get-Process -Id ([int]$other) -ErrorAction SilentlyContinue)) {
            throw "Pruefen: Ein Harvest-Lauf oder eine andere lokale Pruefung laeuft (Prozess $other, $Lock). Erst abwarten, bis ihr Fenster zu ist."
        }
        Remove-Item -LiteralPath $Lock -ErrorAction SilentlyContinue
        if (-not (Take-Lock)) { throw "Pruefen: $Lock ist nicht zu setzen." }
    }
    $script:LockTaken = $true
    $ask = @('docker', 'ps', '-q')
    foreach ($service in $HarvestServices) { $ask += @('--filter', "label=com.docker.compose.service=$service") }
    $running = Lines $ask
    if ($null -eq $running) { throw 'Pruefen: Docker antwortet nicht; ob ein Harvest-Lauf laeuft, ist nicht zu sehen.' }
    if ($running.Count) { throw "Pruefen: Ein Harvest-Container laeuft ($($running.Count)). Erst abwarten, bis der Lauf fertig ist." }
}

# The lock goes last, after the branch is back: only then may a harvest run start.
function Release-Lock {
    if ($script:LockTaken) {
        Remove-Item -LiteralPath $Lock -ErrorAction SilentlyContinue
        $script:LockTaken = $false
    }
}

# The image id of every service that has a `build:` (docker compose config, with the compose file of the branch that is
# checked out now), by service; '' where the image does not exist yet. $null where the state cannot be read.
function Get-BuiltImages {
    $json = Lines @('docker', 'compose', '--profile', 'harvest', 'config', '--format', 'json')
    if ($null -eq $json -or -not $json.Count) { return $null }
    try {
        $config = ($json -join "`n") | ConvertFrom-Json
    } catch {
        return $null
    }
    $project = "$($config.name)"
    if (-not $project) { $project = ((Split-Path -Leaf $Repo).ToLower() -replace '[^a-z0-9_-]', '') }
    $state = @{}
    foreach ($entry in $config.services.PSObject.Properties) {
        if (-not $entry.Value.build) { continue }
        $image = "$($entry.Value.image)"
        if (-not $image) { $image = "$project-$($entry.Name)" }
        $found = Lines @('docker', 'image', 'inspect', '--format', '{{.Id}}', $image)
        $id = ''
        if ($null -ne $found -and $found.Count) { $id = $found[0] }
        $state[$entry.Name] = $id
    }
    return $state
}

# Images that a block built from the branch have the name of the images of the platform and would be started by the
# next `docker compose up`. After the way back they are built again, from the branch it went back to; only the services
# whose image id changed. Built anew means: the old image stays as an image without a name (docker image prune).
function Restore-Images {
    if ($null -eq $script:ImagesBefore) { return $true }
    $now = Get-BuiltImages
    if ($null -eq $now) {
        Say 'WARNUNG: Der Stand der Images ist nicht zu lesen; ob der Block Images vom Branch gebaut hat, ist offen.'
        return $false
    }
    $changed = @()
    foreach ($service in @($script:ImagesBefore.Keys | Sort-Object)) {
        $was = $script:ImagesBefore[$service]
        if ($was -and $now.ContainsKey($service) -and $now[$service] -ne $was) { $changed += $service }
    }
    if (-not $changed.Count) { return $true }
    Say "Images vom Branch gebaut: $($changed -join ', '). Sie werden aus '$($script:Original)' neu gebaut."
    if ((Native-Show 'compose build (Images zurueck)' (@('docker', 'compose', '--profile', 'harvest', 'build') + $changed)) -ne 0) {
        Say "WARNUNG: Der Neubau ist gescheitert. Von Hand: docker compose --profile harvest build $($changed -join ' ')"
        return $false
    }
    Say 'Images sind wieder auf dem Stand des Branches, auf den es zurueckging.'
    return $true
}

# Back to the remembered branch, in every case. Never deletes the branch of the pull request.
function Restore-Branch {
    if (-not $script:Original -or -not $script:CheckedOut) { return $true }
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
    $script:ImagesBefore = Get-BuiltImages
    if ($null -eq $script:ImagesBefore) { throw 'Images: Der Stand der gebauten Images ist nicht zu lesen (docker compose config).' }

    # A merged pull request has no branch to check out (it is often deleted after the merge): its block comes from main.
    $Step = 'Checkout'
    $view = Lines @('gh', 'pr', 'view', "$Pr", '--json', 'state')
    if ($null -eq $view -or -not $view.Count) { throw "Checkout: Der Stand von PR $Pr ist nicht zu lesen (gh pr view)." }
    try {
        $info = ($view -join "`n") | ConvertFrom-Json
    } catch {
        throw "Checkout: Die Antwort von gh pr view $Pr ist nicht zu lesen."
    }
    $Merged = ("$($info.state)" -ceq 'MERGED')
    $Ref = ''
    $Origin = ''
    if ($Merged) {
        if ((Native 'git fetch origin main' @('git', 'fetch', 'origin', 'main')) -ne 0) { throw "Checkout: git fetch origin main scheitert. $(Tail)" }
        $Ref = 'origin/main'
        $short = Lines @('git', 'rev-parse', '--short', $Ref)
        $Origin = 'PR gemergt, Block von main'
    } else {
        if ((Native 'gh pr checkout' @('gh', 'pr', 'checkout', "$Pr")) -ne 0) { throw "Checkout: gh pr checkout $Pr scheitert. $(Tail)" }
        $script:CheckedOut = $true
        $short = Lines @('git', 'rev-parse', '--short', 'HEAD')
    }
    $commit = ''
    if ($null -ne $short -and $short.Count) { $commit = $short[0] }
    if ($Merged) { $Origin = "$Origin, Stand $commit" }

    $Step = 'Suche'
    $changed = Lines @('gh', 'pr', 'diff', "$Pr", '--name-only')
    if ($null -eq $changed) { throw "Suche: Die geaenderten Dateien von PR $Pr sind nicht zu lesen." }
    $blocks = @(Find-LocalChecks $changed $Ref)
    if (-not $blocks.Count) {
        if ($Merged) {
            throw "Suche: PR $Pr ist gemergt, aber auf main (Stand $commit) gibt es in seinen Plan-Dateien (docs/plans/*.md) keinen Block local-check mehr. Der Block ist dort gestrichen oder verschoben; Notloesung: die gespeicherte block.ps1 des frueheren Laufs."
        }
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
    if ($Merged) { Write-Host $Origin }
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
        if ($Merged) { Say $Origin }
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
    $branchBack = Restore-Branch
    if (-not $branchBack) { $ExitCode = 1 }
    if ($branchBack) {
        if (-not (Restore-Images)) { $ExitCode = 1 }
    } elseif ($null -ne $script:ImagesBefore) {
        Say 'WARNUNG: Images nicht zurueckgesetzt, solange der Branch nicht zurueck ist.'
    }
    Release-Lock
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
