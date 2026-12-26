<#
.SYNOPSIS
The stack probe of M6-35 on Otto's computer: proxy, Keycloak, api and the built frontend together under
https://earthx.localhost (docs/plans/m6/m6-35-lokale-gesamtprobe.md; docs/lokale-pruefung.md, "Gesamtprobe").

.DESCRIPTION
Called from the local-check blocks of a plan, with the $out of the block:

    & .\scripts\stack-probe.ps1 -Action start -Out $out

ca         makes the certificate of the probe in ..\earthx-ausgaben\probe-ca\ (deploy/probe/tls.py: the key of the root
           is never written) and trusts the root in Cert:\CurrentUser\Root; again when it ends within 30 days, then the
           old root goes from the store (Auflage a)
ca-remove  takes every root of the probe from Cert:\CurrentUser\Root and deletes ..\earthx-ausgaben\probe-ca\
start      first checks that nothing listens on port 443 (Auflage b), then builds the images of the branch, copies
           deploy/ to $out\probe, writes throwaway secrets and starts the project earthx-stack-probe
step       one step of an overlay for the browser steps (-Step <name>, deploy/probe/<overlay>/steps.psd1), in the running
           project: a step of the profile setup, or stop and start of one of its services
end        reads counts and logs, then removes the project, its volumes, networks and images and the copy

The exception of F7 (Otto, 18.12.2026): this script starts and removes the project earthx-stack-probe, builds and
removes its images earthx-stack-probe-*:local and writes ..\earthx-ausgaben\probe-ca\; nothing else outside $out.
With Otto's extension of 19.12.2026 (M5-46 G7) it also pulls and removes exactly the image of Silo by digest
($PulledImages), only as a service of that project. Nothing of the local stack, no source: the services of the probe
have no way out. Windows PowerShell 5.1.
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('ca', 'ca-remove', 'start', 'step', 'end')]
    [string]$Action,
    [Parameter(Mandatory = $true)]
    [string]$Out,
    # A task's addition to the base, deploy/probe/compose.<name>.yaml (plan 2.8); the end finds them by the project.
    # With deploy/probe/<name>/prepare.py the start runs the step prepare-<name> before catalog-load, with
    # deploy/probe/<name>/check.py the end runs check-<name> with the logs before down -v (M5-45 plan 13.1).
    [ValidatePattern('^[a-z0-9][a-z0-9-]*$')]
    [string[]]$Overlay = @(),
    # With -Action step: the name of the step in deploy/probe/<overlay>/steps.psd1 (M5-46 plan 11).
    [ValidatePattern('^[a-z][a-z0-9-]*$')]
    [string]$Step
)

$ErrorActionPreference = 'Stop'

$Project = 'earthx-stack-probe'
$HostName = 'earthx.localhost'
$ImagePrefix = 'earthx-stack-probe-'
# Images an overlay pulls by digest (F7, extension Otto 19.12.2026, M5-46 G7): the end removes exactly these.
$PulledImages = @('pgsty/silo@sha256:e4c99e238f95c277084ff4ea3d1767cda5cd53739d1405d86f5bb6cfa5022d8f')
$RootSubject = 'CN=EarthX stack probe root*'
$Origin = "https://$HostName"
$Mailpit = 'http://127.0.0.1:18026'
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Utf8 = New-Object System.Text.UTF8Encoding $false
$script:Fails = 0
$script:Lines = @()
$script:Code = 0

function Port-Users {
    # Who listens on 443 on the loopback or on every address; another address does not keep 127.0.0.1:443 from us.
    $found = @(Get-NetTCPConnection -LocalPort 443 -State Listen -ErrorAction SilentlyContinue |
        Where-Object { @('127.0.0.1', '0.0.0.0', '::') -contains $_.LocalAddress })
    foreach ($item in $found) {
        $process = Get-Process -Id $item.OwningProcess -ErrorAction SilentlyContinue
        if ($process) { "$($process.ProcessName) (PID $($process.Id), $($item.LocalAddress))" } else { "PID $($item.OwningProcess) ($($item.LocalAddress))" }
    }
}

if ($Action -eq 'start') {
    # Auflage b: before anything else, nothing built and nothing started if the port is taken.
    $users = @(Port-Users | Sort-Object -Unique)
    if ($users.Count) {
        throw "Port 443 ist belegt von: $($users -join ', '). Nichts gebaut, nichts gestartet. Laeuft die Probe noch, erst der Block end."
    }
    Write-Host 'ok      Port 127.0.0.1:443 ist frei'
}

$OutFull = [System.IO.Path]::GetFullPath($Out)
$OutRoot = Split-Path -Parent $OutFull
if ((Split-Path -Leaf $OutRoot) -ne 'earthx-ausgaben') { throw "-Out muss in ..\earthx-ausgaben\ liegen (der Ordner des Blocks): $OutFull" }
if ($OutFull.StartsWith($Repo + '\', [System.StringComparison]::OrdinalIgnoreCase)) { throw "-Out liegt im Repo: $OutFull" }
New-Item -ItemType Directory -Force -Path $OutFull | Out-Null
$CaDir = Join-Path $OutRoot 'probe-ca'
$DockerLog = Join-Path $OutFull 'docker.txt'

function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $head = "> $($Cmd[0..([Math]::Min(3, $Cmd.Count - 1))] -join ' ') ..."
    [System.IO.File]::AppendAllText($DockerLog, ((@($head) + $script:Lines) -join "`r`n") + "`r`n", $Utf8)
}
function Must([string[]]$Cmd, [string]$What) {
    Run $Cmd
    if ($script:Code -ne 0) { throw "$What ist gescheitert (Exit $($script:Code), siehe docker.txt)." }
}
function Line([bool]$Good, [string]$Text) {
    if ($Good) { Write-Host "ok      $Text" } else { Write-Host "FEHLER  $Text"; $script:Fails++ }
}
function Write-File([string]$Path, [string]$Text) { [System.IO.File]::WriteAllText($Path, $Text, $Utf8) }
function Hex {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    -join ($bytes | ForEach-Object { $_.ToString('x2') })
}
function Cert([string]$Path) { New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList $Path }
function Probe-Roots { @(Get-ChildItem -Path Cert:\CurrentUser\Root | Where-Object { $_.Subject -like $RootSubject }) }
function Remove-Root([string]$Thumbprint) {
    # Windows asks itself before it takes a root from the store; certutil ends with an error if Otto says no.
    Run @('certutil', '-user', '-delstore', 'Root', $Thumbprint)
    Line (-not (Test-Path -LiteralPath "Cert:\CurrentUser\Root\$Thumbprint")) "Wurzel $Thumbprint aus Cert:\CurrentUser\Root entfernt"
}
function Label-Count([string[]]$Kind) {
    Run (@('docker') + $Kind + @('--filter', "label=com.docker.compose.project=$Project"))
    if ($script:Code -ne 0) { throw 'Docker antwortet nicht.' }
    @($script:Lines | Where-Object { $_ }).Count
}
function Probe-Images {
    Run @('docker', 'images', '--format', '{{.Repository}}:{{.Tag}}')
    if ($script:Code -ne 0) { throw 'Docker antwortet nicht.' }
    @($script:Lines | Where-Object { $_ -like "$ImagePrefix*" })
}
function Pulled-Images {
    foreach ($image in $PulledImages) {
        Run @('docker', 'image', 'inspect', '--format', '{{.Id}}', $image)
        if ($script:Code -eq 0) { $image }
    }
}
function Overlay-Steps([string]$Folder, [string]$Name) {
    # deploy/probe/<overlay>/steps.psd1, read as data (Import-PowerShellDataFile runs no code): the entries of $Name.
    $path = Join-Path $Folder 'steps.psd1'
    if (-not (Test-Path -LiteralPath $path)) { return @() }
    $table = Import-PowerShellDataFile -LiteralPath $path
    if (-not $table.ContainsKey($Name)) { return @() }
    @($table[$Name] | ForEach-Object { "$_" })
}
function Overlay-Names([string]$Folder, [string]$Name) {
    # The lists of steps.psd1 that name images or services, not steps (M5-48): plain names only.
    foreach ($entry in @(Overlay-Steps $Folder $Name)) {
        if ($entry -notmatch '^[a-z][a-z0-9-]*$') { throw "steps.psd1 (${Name}): Name nicht lesbar: $entry" }
        $entry
    }
}
function Volume-Users([string]$Volume) {
    # The services of the project whose running containers mount the volume, by the label Compose gives each.
    Run @('docker', 'ps', '-q', '--filter', "label=com.docker.compose.project=$Project", '--filter', "volume=${Project}_$Volume")
    if ($script:Code -ne 0) { throw 'Docker antwortet nicht.' }
    $found = @()
    foreach ($id in @($script:Lines | Where-Object { $_ })) {
        Run @('docker', 'inspect', '--format', '{{json .Config.Labels}}', $id)
        $service = $null
        if ($script:Code -eq 0) {
            try { $service = (($script:Lines -join "`n") | ConvertFrom-Json).'com.docker.compose.service' } catch { $service = $null }
        }
        if (-not $service) { $service = '?' }
        $found += $service
    }
    @($found | Sort-Object -Unique)
}
function Run-Steps([string[]]$Dc, [string]$OverlayName, [string[]]$Entries, [string]$What) {
    # Each entry is a verb and a service: run (a step of the profile setup, once), stop or start (a service), up (a
    # service, until healthy), exec (a script of the overlay's folder in a running service), mounts (who mounts a volume).
    foreach ($entry in $Entries) {
        if ($entry -match '^(run|stop|start|up) ([a-z0-9][a-z0-9-]*)$') {
            $verb = $Matches[1]
            $service = $Matches[2]
            if ($verb -eq 'run') { $command = @('run', '--rm', '--no-deps', $service) }
            elseif ($verb -eq 'up') { $command = @('up', '-d', '--no-deps', '--wait', '--wait-timeout', '300', $service) }
            else { $command = @($verb, $service) }
        } elseif ($entry -match '^exec ([a-z0-9][a-z0-9-]*) ([a-z0-9_]+\.py)$') {
            $command = @('exec', '-T', $Matches[1], 'python', "/probe/$OverlayName/$($Matches[2])", $Matches[1])
        } elseif ($entry -match '^mounts ([a-z0-9][a-z0-9-]*) ([a-z0-9-]+(,[a-z0-9-]+)*)$') {
            $volume = $Matches[1]
            $wanted = @($Matches[2] -split ',' | Sort-Object -Unique)
            $users = @(Volume-Users $volume)
            Line (($users -join ',') -eq ($wanted -join ',')) "${What}: Volume $volume nur in $($wanted -join ', '), laufend in $($users -join ', ')"
            continue
        } else {
            throw "steps.psd1 (${What}): Eintrag nicht lesbar: $entry"
        }
        Run ($Dc + $command)
        $script:Lines | Where-Object { $_ -match '^(ok|FEHLER)' } | ForEach-Object { Write-Host $_ }
        Line ($script:Code -eq 0) "${What}: $entry"
    }
}
# Not `Curl`: in Windows PowerShell 5.1 the alias curl (Invoke-WebRequest) goes before a function of that name.
function Fetch([string[]]$Arguments) {
    Run (@('curl.exe', '--silent', '--show-error', '--ssl-no-revoke', '--max-time', '30', '--resolve', "${HostName}:443:127.0.0.1") + $Arguments)
}

function Set-Prod-Images {
    # The images of auth and proxy as compose.prod.yaml pins them (one place for the digests, watched by Dependabot).
    $service = $null
    $images = @{}
    foreach ($row in [System.IO.File]::ReadAllLines((Join-Path $Repo 'compose.prod.yaml'))) {
        if ($row -match '^  ([a-z0-9-]+):\s*$') { $service = $Matches[1] }
        elseif ($row -match '^    image: (\S+@sha256:[0-9a-f]{64})\s*$' -and @('auth', 'proxy') -contains $service) { $images[$service] = $Matches[1] }
    }
    if ($images.Count -ne 2) { throw 'compose.prod.yaml nennt die Images von auth und proxy nicht mit Digest.' }
    $env:EARTHX_PROBE_IMAGE_AUTH = $images['auth']
    $env:EARTHX_PROBE_IMAGE_PROXY = $images['proxy']
}

# --- ca, ca-remove ---------------------------------------------------------------------------------------------------

function Make-Ca {
    $leafFile = Join-Path $CaDir "$HostName.crt"
    $rootFile = Join-Path $CaDir 'root.crt'
    $old = $null
    if ((Test-Path -LiteralPath $leafFile) -and (Test-Path -LiteralPath $rootFile)) {
        $old = Cert $rootFile
        $ends = (Cert $leafFile).NotAfter
        $trusted = Test-Path -LiteralPath "Cert:\CurrentUser\Root\$($old.Thumbprint)"
        if ($ends -gt (Get-Date).AddDays(30) -and $trusted) {
            Write-Host "ok      Zertifikat gilt bis $($ends.ToString('yyyy-MM-dd')), Wurzel $($old.Thumbprint) vertraut; nichts zu tun"
            return
        }
        if ($ends -gt (Get-Date).AddDays(30)) {
            Write-Host "Wurzel $($old.Thumbprint) ist nicht im Speicher; neu wie beim ersten Mal."
        } else {
            Write-Host "Zertifikat endet $($ends.ToString('yyyy-MM-dd')); neue Wurzel."
        }
    }
    $new = Join-Path $OutFull 'tls'
    if (Test-Path -LiteralPath $new) { Remove-Item -LiteralPath $new -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $new | Out-Null
    $image = "${ImagePrefix}app:local"
    Must @('docker', 'build', '--target', 'app', '-t', $image, (Join-Path $Repo 'backend')) 'Bau des Images app'
    $said = @()
    try {
        Must @('docker', 'run', '--rm', '--network', 'none', '-v', "${new}:/out", '-v', "$(Join-Path $Repo 'deploy\probe\tls.py'):/probe/tls.py:ro", $image, 'python', '/probe/tls.py', '--out', '/out', '--name', $HostName) 'tls.py'
        $said = @($script:Lines | Where-Object { $_ -match '^tls: ' })
    } finally {
        Run @('docker', 'image', 'rm', $image)
    }
    $said | ForEach-Object { Write-Host $_ }
    $root = Cert (Join-Path $new 'root.crt')
    $named = @($said | Where-Object { $_ -eq "tls: root $($root.Thumbprint)" }).Count
    if ($named -ne 1) { throw 'tls.py nennt einen anderen Fingerabdruck als root.crt.' }
    # Windows shows the thumbprint and asks; certutil ends with an error if Otto says no.
    Run @('certutil', '-user', '-addstore', 'Root', (Join-Path $new 'root.crt'))
    if (-not (Test-Path -LiteralPath "Cert:\CurrentUser\Root\$($root.Thumbprint)")) {
        Remove-Item -LiteralPath $new -Recurse -Force
        throw 'Die neue Wurzel ist nicht im Speicher (abgelehnt?); nichts geaendert.'
    }
    Write-Host "ok      Wurzel $($root.Thumbprint) in Cert:\CurrentUser\Root"
    foreach ($stale in Probe-Roots) {
        if ($stale.Thumbprint -ne $root.Thumbprint) { Remove-Root $stale.Thumbprint }
    }
    if (Test-Path -LiteralPath $CaDir) { Remove-Item -LiteralPath $CaDir -Recurse -Force }
    Move-Item -LiteralPath $new -Destination $CaDir
    $me = "$env:USERDOMAIN\$env:USERNAME"
    Run @('icacls', $CaDir, '/inheritance:r', '/grant:r', "${me}:(OI)(CI)F")
    Line ($script:Code -eq 0) "$CaDir nur fuer $me lesbar"
    Write-Host "ok      Zertifikat fuer $HostName gilt bis $((Cert (Join-Path $CaDir "$HostName.crt")).NotAfter.ToString('yyyy-MM-dd'))"
}

function Remove-Ca {
    foreach ($root in Probe-Roots) { Remove-Root $root.Thumbprint }
    Line ((Probe-Roots).Count -eq 0) 'keine Wurzel der Probe mehr in Cert:\CurrentUser\Root'
    if (Test-Path -LiteralPath $CaDir) { Remove-Item -LiteralPath $CaDir -Recurse -Force }
    Line (-not (Test-Path -LiteralPath $CaDir)) "$CaDir geloescht"
}

function Check-Account([string]$Probe, [string]$PasswordFile) {
    # Sign in as the browser does (api, Keycloak, back to api), then GET /account must be 200: the whole way of D2
    # with the account of check-account.sh, before Otto's first step. DELETE /account removes it again, so the count
    # of the end block stays the one of D1-D10, and checks the delete through the Admin API on the way.
    $jar = Join-Path $Probe 'check-cookies.txt'
    $page = Join-Path $Probe 'check-login.html'
    $doc = Join-Path $Probe 'check-account.json'
    $cookies = @('-c', $jar, '-b', $jar, '-u', 'probe:probe')
    Fetch (@('-L', '-o', $page, '-w', '%{http_code}') + $cookies + @("$Origin/account/login?return_to=/account"))
    $action = $null
    if (Test-Path -LiteralPath $page) {
        $found = [regex]::Match([System.IO.File]::ReadAllText($page), 'action="([^"]*/login-actions/authenticate[^"]*)"')
        if ($found.Success) { $action = [System.Net.WebUtility]::HtmlDecode($found.Groups[1].Value) }
    }
    if (-not ($action -and $action.StartsWith("$Origin/auth/"))) {
        Line $false "Anmeldung des Pruefkontos: kein Formular von Keycloak ($($script:Lines -join ' '))"
        return
    }
    Fetch (@('-L', '-o', $doc, '-w', '%{http_code}', '--data-urlencode', 'username=pruef@probe.invalid', '--data-urlencode', "password@$PasswordFile") + $cookies + @($action))
    Line ($script:Lines -contains '200') "Anmeldung des Pruefkontos bis zurueck auf /account: $($script:Lines -join ' ') (erwartet 200)"
    Fetch (@('-o', $doc, '-w', '%{http_code}') + $cookies + @("$Origin/account"))
    $email = $null
    try { $email = ([System.IO.File]::ReadAllText($doc) | ConvertFrom-Json).email } catch { $email = $null }
    Line (($script:Lines -contains '200') -and ($email -eq 'pruef@probe.invalid')) "GET /account angemeldet: $($script:Lines -join ' ') (erwartet 200 mit der Adresse des Pruefkontos)"
    Fetch (@('-X', 'DELETE', '-H', 'Content-Type: application/json', '-o', 'NUL', '-w', '%{http_code}') + $cookies + @("$Origin/account"))
    Line ($script:Lines -contains '204') "DELETE /account des Pruefkontos: $($script:Lines -join ' ') (erwartet 204)"
}

# --- start -----------------------------------------------------------------------------------------------------------

function Start-Probe {
    foreach ($kind in @(@('ps', '-aq'), @('volume', 'ls', '-q'), @('network', 'ls', '-q'))) {
        if ((Label-Count $kind) -gt 0) { throw "Vom Projekt $Project ist noch etwas da ($($kind[0])); erst der Block end." }
    }
    $leafFile = Join-Path $CaDir "$HostName.crt"
    $rootFile = Join-Path $CaDir 'root.crt'
    if (-not ((Test-Path -LiteralPath $leafFile) -and (Test-Path -LiteralPath $rootFile))) { throw 'Kein Zertifikat der Probe; erst der Block ca.' }
    $ends = (Cert $leafFile).NotAfter
    if ($ends -lt (Get-Date).AddDays(1)) { throw "Das Zertifikat endet $($ends.ToString('yyyy-MM-dd')); erst der Block ca." }
    $thumb = (Cert $rootFile).Thumbprint
    if (-not (Test-Path -LiteralPath "Cert:\CurrentUser\Root\$thumb")) { throw 'Die Wurzel der Probe ist nicht in Cert:\CurrentUser\Root; erst der Block ca.' }
    Write-Host "ok      Zertifikat bis $($ends.ToString('yyyy-MM-dd')), Wurzel $thumb vertraut"
    if (-not (Get-Command curl.exe -ErrorAction SilentlyContinue)) { throw 'curl.exe fehlt (Teil von Windows 10 ab 1803).' }

    $probe = Join-Path $OutFull 'probe'
    if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe -Recurse -Force }
    $deploy = Join-Path $probe 'deploy'
    foreach ($dir in @('proxy', 'identity')) { New-Item -ItemType Directory -Force -Path (Join-Path $deploy $dir) | Out-Null }
    New-Item -ItemType Directory -Force -Path (Join-Path $probe 'catalog') | Out-Null
    Copy-Item -Recurse -Path (Join-Path $Repo 'deploy\probe') -Destination (Join-Path $deploy 'probe')
    Copy-Item -Recurse -Path (Join-Path $Repo 'deploy\auth') -Destination (Join-Path $deploy 'auth')
    Copy-Item -Path (Join-Path $Repo 'deploy\identity\db.sh') -Destination (Join-Path $deploy 'identity')
    Copy-Item -Path (Join-Path $Repo 'deploy\proxy\Caddyfile') -Destination (Join-Path $deploy 'proxy')
    Copy-Item -Recurse -Path (Join-Path $Repo 'deploy\proxy\about') -Destination (Join-Path $deploy 'proxy\about')
    Copy-Item -Path (Join-Path $Repo 'backend\catalog\hosts.yaml') -Destination (Join-Path $probe 'catalog')
    $tls = Join-Path $deploy 'probe\tls'
    New-Item -ItemType Directory -Force -Path $tls | Out-Null
    Copy-Item -Path (Join-Path $CaDir "$HostName.crt"), (Join-Path $CaDir "$HostName.key") -Destination $tls
    $file = Join-Path $deploy 'probe\compose.yaml'
    $files = @($file)
    foreach ($name in $Overlay) {
        $extra = Join-Path $deploy "probe\compose.$name.yaml"
        if (-not (Test-Path -LiteralPath $extra)) { throw "Kein deploy\probe\compose.$name.yaml in diesem Stand." }
        $files += $extra
    }
    Set-Prod-Images

    $started = Get-Date
    Must @('docker', 'build', '-t', "${ImagePrefix}postgres:local", (Join-Path $Repo 'compose\postgres')) 'Bau von postgres'
    Must @('docker', 'build', '--target', 'search', '-t', "${ImagePrefix}search:local", (Join-Path $Repo 'backend')) 'Bau von search'
    foreach ($name in $Overlay) {
        foreach ($target in @(Overlay-Names (Join-Path $deploy "probe\$name") 'images')) {
            Must @('docker', 'build', '--target', $target, '-t', "${ImagePrefix}${target}:local", (Join-Path $Repo 'backend')) "Bau von $target"
        }
    }
    Must @('docker', 'build', '--output', "type=local,dest=$(Join-Path $probe 'web')", (Join-Path $Repo 'frontend')) 'Bau des Frontends'
    Line (Test-Path -LiteralPath (Join-Path $probe 'web\srv\index.html')) "Bau der Images und des Frontends: $([int]((Get-Date) - $started).TotalSeconds) s"

    $secrets = Join-Path $deploy 'probe\probe-secrets'
    New-Item -ItemType Directory -Force -Path $secrets | Out-Null
    $postgres = Hex
    $identity = Hex
    foreach ($name in @('auth_db_password', 'auth_admin_password', 'client_secret', 'service_secret', 'check_password', 's3_access_key', 's3_secret_key', 's3_root_user', 's3_root_key')) {
        Write-File (Join-Path $secrets $name) (Hex)
    }
    Write-File (Join-Path $secrets 'postgres_password') $postgres
    Write-File (Join-Path $secrets 'identity_db_password') $identity
    Write-File (Join-Path $secrets 'pgpass') "postgres:5432:earthx:earthx:$postgres`n"
    Write-File (Join-Path $secrets 'identity_pgpass') "postgres:5432:earthx:earthx_identity:$identity`n"
    Write-File (Join-Path $secrets 'auth_smtp_password') ''
    Must @('docker', 'run', '--rm', '--network', 'none', $env:EARTHX_PROBE_IMAGE_PROXY, 'caddy', 'hash-password', '--plaintext', 'probe') 'caddy hash-password'
    $hash = @($script:Lines | Where-Object { $_ -match '^\$2[aby]\$' })[0]
    if (-not $hash) { throw 'caddy hash-password gab keinen Hash.' }
    Write-File (Join-Path $secrets 'proxy_basic_auth') "probe $hash`n"

    $dc = @('docker', 'compose', '-p', $Project) + @($files | ForEach-Object { '-f'; $_ })
    $started = Get-Date
    Must ($dc + @('up', '-d', '--wait', '--wait-timeout', '180', 'postgres')) 'Start von postgres (danach der Block end)'
    Must ($dc + @('exec', '-T', 'postgres', 'bash', '/earthx/auth-db.sh')) 'deploy/auth/db.sh'
    Must ($dc + @('exec', '-T', 'postgres', 'bash', '/earthx/identity-db.sh')) 'deploy/identity/db.sh'
    # The migrations of pgstac and our own, only in the database of this project (F5 = 1).
    $steps = @('secrets-init', 'pgstac-migrate')
    foreach ($name in $Overlay) {
        if (Test-Path -LiteralPath (Join-Path $deploy "probe\$name\prepare.py")) { $steps += "prepare-$name" }
    }
    $steps += 'catalog-load'
    foreach ($step in $steps) {
        Must ($dc + @('run', '--rm', '--no-deps', $step)) "Schritt $step (danach der Block end)"
    }
    Line $true "Datenbank der Probe bereit: $([int]((Get-Date) - $started).TotalSeconds) s"
    Must ($dc + @('up', '-d', '--wait', '--wait-timeout', '600', 'auth', 'api', 'proxy', 'mailpit')) 'Start von auth, api, proxy, mailpit (danach der Block end)'
    Line $true "Start bis gesund: $([int]((Get-Date) - $started).TotalSeconds) s"
    foreach ($name in $Overlay) {
        Run-Steps $dc $name @(Overlay-Steps (Join-Path $deploy "probe\$name") 'start') "Overlay $name, start"
    }

    Run ($dc + @('exec', '-T', 'auth', 'bash', '/probe/setup.sh'))
    $script:Lines | Where-Object { $_ -match '^(ok|FEHLER|setup:)' } | ForEach-Object { Write-Host $_ }
    if ($script:Code -ne 0) { $script:Fails++ }
    Run ($dc + @('exec', '-T', 'auth', 'bash', '/probe/clients.sh'))
    $script:Lines | Where-Object { $_ -match '^(ok|FEHLER|clients:)' } | ForEach-Object { Write-Host $_ }
    if ($script:Code -ne 0) { $script:Fails++ }
    Run ($dc + @('exec', '-T', 'auth', 'bash', '/probe/check-account.sh'))
    $script:Lines | Where-Object { $_ -match '^(ok|FEHLER|check-account:)' } | ForEach-Object { Write-Host $_ }
    if ($script:Code -ne 0) { $script:Fails++ }

    # Through Windows' own trust (curl.exe uses Schannel): no --cacert, so a check passes only with the root in the store.
    Fetch @('-o', 'NUL', '-w', '%{http_code}', "$Origin/health")
    Line (($script:Code -eq 0) -and ($script:Lines -contains '200')) "TLS ueber den Speicher von Windows, /health: $($script:Lines -join ' ')"
    Fetch @('-o', 'NUL', '-w', '%{http_code}', '-u', 'probe:probe', "$Origin/account")
    Line ($script:Lines -contains '401') "Stufe accounts, /account abgemeldet: $($script:Lines -join ' ') (erwartet 401)"
    Fetch @("$Origin/auth/realms/earthx/.well-known/openid-configuration")
    $issuer = $null
    try { $issuer = (($script:Lines -join "`n") | ConvertFrom-Json).issuer } catch { $issuer = $null }
    Line ($issuer -eq "$Origin/auth/realms/earthx") "Issuer von Keycloak: $issuer"
    Fetch @('-D', '-', '-o', 'NUL', '-u', 'probe:probe', "$Origin/")
    Line (@($script:Lines | Where-Object { $_ -match "^content-security-policy: default-src 'self'; script-src 'self';" }).Count -eq 1) 'CSP der App auf /'
    Line (@($script:Lines | Where-Object { $_ -match '^HTTP/\S+ 200' }).Count -eq 1) 'Oberflaeche des Branches unter /'

    Check-Account $probe (Join-Path $secrets 'check_password')

    $urls = @(
        "App:         $Origin/",
        "Mailpit:     $Mailpit",
        'Basic Auth:  probe / probe',
        'Adressen:    konto@probe.invalid (D2), konto-neu@probe.invalid (D6)'
    )
    Write-File (Join-Path $OutFull 'urls.txt') (($urls -join "`r`n") + "`r`n")
    $urls | ForEach-Object { Write-Host $_ }
    if ($script:Fails -gt 0) { throw "$($script:Fails) Schritt(e) mit FEHLER; das Projekt laeuft weiter, Ende mit dem Block end." }
}

# --- step, end -------------------------------------------------------------------------------------------------------

function Project-Files {
    # The compose files of the project, from the labels of its containers: Compose gives each container the files, the
    # base first, separated by commas. docker inspect hands the labels over as JSON. No format string with " inside:
    # Windows PowerShell 5.1 drops those quotes on the way to a native program ({{.Label "x"}} broke the end of run 3).
    Run @('docker', 'ps', '-aq', '--filter', "label=com.docker.compose.project=$Project")
    if ($script:Code -ne 0) { return @{ Containers = -1; Files = @(); Why = "docker ps antwortet nicht: $($script:Lines -join ' ')" } }
    $ids = @($script:Lines | Where-Object { $_ })
    $sets = @()
    foreach ($id in $ids) {
        Run @('docker', 'inspect', '--format', '{{json .Config.Labels}}', $id)
        $value = $null
        if ($script:Code -eq 0) {
            try { $value = (($script:Lines -join "`n") | ConvertFrom-Json).'com.docker.compose.project.config_files' } catch { $value = $null }
        }
        if (-not $value) { return @{ Containers = $ids.Count; Files = @(); Why = "Labels von Container $id nicht lesbar" } }
        $sets += $value
    }
    $sets = @($sets | Select-Object -Unique)
    if ($sets.Count -gt 1) { return @{ Containers = $ids.Count; Files = @(); Why = 'Container des Projekts nennen verschiedene Dateien' } }
    $files = @()
    if ($sets.Count -eq 1) { $files = @($sets[0] -split ',' | Where-Object { $_ }) }
    $missing = @($files | Where-Object { -not (Test-Path -LiteralPath $_) })
    if ($missing.Count) { return @{ Containers = $ids.Count; Files = @(); Why = "Dateien des Projekts fehlen: $($missing -join ', ')" } }
    return @{ Containers = $ids.Count; Files = $files; Why = $null }
}

function Step-Probe {
    # One step of the browser steps in the running project, from the steps.psd1 of each overlay it was started with.
    if (-not $Step) { throw '-Action step braucht -Step <name>.' }
    if ($Step -eq 'start') { throw 'Der Schritt start gehoert zum Block start.' }
    if (@('images', 'logs') -contains $Step) { throw "Die Liste $Step nennt Images oder Dienste, keine Schritte." }
    $found = Project-Files
    if ($found.Why) { throw "Kein Schritt: $($found.Why)" }
    $files = @($found.Files)
    if ($found.Containers -eq 0 -or $files.Count -eq 0) { throw 'Kein Container des Projekts; erst der Block start.' }
    Set-Prod-Images
    $dc = @('docker', 'compose', '-p', $Project) + @($files | ForEach-Object { '-f'; $_ })
    $done = 0
    foreach ($extra in $files) {
        $overlay = [regex]::Match((Split-Path -Leaf $extra), '^compose\.([a-z0-9][a-z0-9-]*)\.yaml$')
        if (-not $overlay.Success) { continue }
        $name = $overlay.Groups[1].Value
        $entries = @(Overlay-Steps (Join-Path (Split-Path -Parent $extra) $name) $Step)
        if ($entries.Count -eq 0) { continue }
        Run-Steps $dc $name $entries "Overlay $name, $Step"
        $done++
    }
    if ($done -eq 0) { throw "Kein Overlay des Projekts kennt den Schritt $Step." }
}

function End-Probe {
    $found = Project-Files
    $files = @($found.Files)
    $file = $null
    if (-not $found.Why -and $files.Count) { $file = $files[0] }
    $probe = $null
    if ($file) { $probe = Split-Path -Parent (Split-Path -Parent (Split-Path -Parent $file)) }
    $dc = @('docker', 'compose', '-p', $Project) + @($files | ForEach-Object { '-f'; $_ })
    try {
        # Only cleaning up is fine when nothing of the project runs; containers without readable files are an error.
        if ($found.Containers -eq 0) { throw 'Kein Container des Projekts; es wird nur aufgeraeumt.' }
        if (-not $file) { throw "Keine Pruefungen: $($found.Why); es wird nur aufgeraeumt." }
        Set-Prod-Images
        try {
            $list = Invoke-RestMethod -Uri "$Mailpit/api/v1/messages?limit=200" -TimeoutSec 20
            Write-Host "mails: $($list.messages_count)"
        } catch {
            Line $false 'Mailpit antwortet nicht'
        }
        Run ($dc + @('exec', '-T', 'postgres', 'psql', '-X', '-At', '-U', 'earthx', '-d', 'earthx', '-c', 'SELECT count(*) FROM identity.account'))
        Write-Host "konten in identity: $($script:Lines -join ' ') (nach D9: 0)"

        $logged = @('api', 'auth', 'proxy')
        foreach ($extra in $files) {
            $overlay = [regex]::Match((Split-Path -Leaf $extra), '^compose\.([a-z0-9][a-z0-9-]*)\.yaml$')
            if ($overlay.Success) { $logged += @(Overlay-Names (Join-Path (Split-Path -Parent $extra) $overlay.Groups[1].Value) 'logs') }
        }
        Run ($dc + @('logs', '--no-color') + $logged)
        $logs = $script:Lines
        Run ($dc + @('exec', '-T', 'proxy', 'cat', '/var/log/caddy/access.log'))
        $access = $script:Lines
        Write-File (Join-Path $OutFull 'logs.txt') ((@($logs) + @($access)) -join "`r`n")
        $patterns = [ordered]@{
            'Mail-Adresse' = '@probe\.invalid'
            'code=' = 'code='
            'session_state' = 'session_state'
            'Cookie von Keycloak' = 'KEYCLOAK_(SESSION|IDENTITY)|AUTH_SESSION_ID|KC_RESTART'
            'Wert der Basic Auth' = 'cHJvYmU6cHJvYmU'
            'Query im Pfad' = '"uri":"[^"]*\?[^"]'
        }
        foreach ($source in @(@{ Name = "logs $($logged -join '+')"; Lines = $logs }, @{ Name = 'access.log'; Lines = $access })) {
            foreach ($key in $patterns.Keys) {
                $hits = @($source.Lines | Where-Object { $_ -match $patterns[$key] }).Count
                Line ($hits -eq 0) "$($source.Name): $key $hits Treffer"
            }
        }
        $logFile = Join-Path $OutFull 'logs.txt'
        foreach ($extra in $files) {
            $overlay = [regex]::Match((Split-Path -Leaf $extra), '^compose\.([a-z0-9][a-z0-9-]*)\.yaml$')
            if (-not $overlay.Success) { continue }
            $name = $overlay.Groups[1].Value
            if (-not (Test-Path -LiteralPath (Join-Path (Split-Path -Parent $extra) "$name\check.py"))) { continue }
            Run ($dc + @('run', '--rm', '--no-deps', '-v', "${logFile}:/probe-logs/logs.txt:ro", "check-$name"))
            $script:Lines | Where-Object { $_ -match '^(ok|FEHLER)' } | ForEach-Object { Write-Host $_ }
            if ($script:Code -ne 0) { $script:Fails++ }
        }
    } catch {
        if ($found.Containers -eq 0) { Write-Host $_.Exception.Message } else { Line $false $_.Exception.Message }
    } finally {
        if ($file) {
            Run ($dc + @('--profile', 'setup', 'down', '-v', '--remove-orphans'))
            Line ($script:Code -eq 0) "down -v $Project"
        }
        # Whatever is still there (a start that stopped half way, or the copy is gone): by the label of the project.
        Run @('docker', 'ps', '-aq', '--filter', "label=com.docker.compose.project=$Project")
        foreach ($id in @($script:Lines | Where-Object { $_ })) { Run @('docker', 'rm', '-f', '-v', $id) }
        Run @('docker', 'volume', 'ls', '-q', '--filter', "label=com.docker.compose.project=$Project")
        foreach ($id in @($script:Lines | Where-Object { $_ })) { Run @('docker', 'volume', 'rm', $id) }
        Run @('docker', 'network', 'ls', '-q', '--filter', "label=com.docker.compose.project=$Project")
        foreach ($id in @($script:Lines | Where-Object { $_ })) { Run @('docker', 'network', 'rm', $id) }
        foreach ($image in Probe-Images) { Run @('docker', 'image', 'rm', $image) }
        foreach ($image in Pulled-Images) { Run @('docker', 'image', 'rm', $image) }

        $containers = Label-Count @('ps', '-aq')
        $volumes = Label-Count @('volume', 'ls', '-q')
        $networks = Label-Count @('network', 'ls', '-q')
        $images = @(Probe-Images).Count
        $pulled = @(Pulled-Images).Count
        $left = $containers + $volumes + $networks + $images + $pulled
        Line ($left -eq 0) "nichts uebrig: Container $containers, Volumes $volumes, Netze $networks, Images $images, Images per Digest $pulled"
        if ($left -eq 0 -and $probe -and (Split-Path -Leaf $probe) -eq 'probe' -and (Test-Path -LiteralPath $probe)) {
            Remove-Item -LiteralPath $probe -Recurse -Force
        }
        if ($probe) { Line (-not (Test-Path -LiteralPath $probe)) 'Kopie mit Wegwerf-Secrets geloescht' }
        Write-Host 'Build-Cache bleibt (docker builder prune); Zertifikat und Wurzel bleiben (Block ca-remove).'
    }
    if ($script:Fails -gt 0) { throw "$($script:Fails) Pruefung(en) mit FEHLER." }
}

switch ($Action) {
    'ca' { Make-Ca }
    'ca-remove' { Remove-Ca }
    'start' { Start-Probe }
    'step' { Step-Probe }
    'end' { End-Probe }
}
if ($script:Fails -gt 0) { throw "$($script:Fails) Schritt(e) mit FEHLER." }
Write-Host "stack-probe ${Action}: fertig."
