# Steps of the overlay keys (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md 7, 11; docs/lokale-pruefung.md,
# "Schritte eines Overlays"). scripts/stack-probe.ps1 reads this file as data, never runs it: `start` after `up`,
# the others with -Action step -Step <name>. Each entry is a verb and a service of the overlay: run (a step of the
# profile setup, once), stop or start (a service of the project), up (a service of the overlay, until it is healthy),
# exec (a script of this folder in a running service, named after it), mounts (the running services that mount a
# volume of the project, no more and no fewer). Since M5-48 (docs/plans/m5/m5-48-jobs-mit-key.md 3) `images` names the
# targets of backend/Dockerfile the start builds as earthx-stack-probe-<target>:local, and `logs` the services whose
# logs the end reads besides api, auth and proxy; neither is a step.
@{
    images  = @('worker')
    logs    = @('worker')
    start   = @('run setup-keys', 'run setup-store', 'run load-keyed', 'up worker', 'exec api socket_check.py', 'exec worker socket_check.py', 'run socket-stranger', 'mounts key-socket api,worker')
    revoke  = @('run step-revoke', 'run age-keys')
    outage  = @('stop s3', 'run age-keys')
    restore = @('start s3')
    renew   = @('run step-renew', 'run age-keys')
    age     = @('run age-keys')
    reject  = @('run step-renew')
    results = @('run store-results')
}
