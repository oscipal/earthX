# Steps of the overlay keys (M5-46; docs/plans/m5/m5-46-gateway-nachweis.md 7, 11; docs/lokale-pruefung.md,
# "Schritte eines Overlays"). scripts/stack-probe.ps1 reads this file as data, never runs it: `start` after `up`,
# the others with -Action step -Step <name>. Each entry is a verb and a service of the overlay: run (a step of the
# profile setup, once), stop or start (a service of the project).
@{
    start   = @('run setup-keys', 'run load-keyed')
    revoke  = @('run step-revoke', 'run age-keys')
    outage  = @('stop s3', 'run age-keys')
    restore = @('start s3')
    renew   = @('run step-renew', 'run age-keys')
    age     = @('run age-keys')
}
