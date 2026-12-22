#!/bin/sh
# Runs deploy/proxy/Caddyfile without a domain, server or stack (M6-04, plan §5): inside one throwaway container of the
# pinned Caddy image, started by compose.check.yaml with `docker compose ... run --rm --no-deps check`. Stand-ins answer
# for api, tiler and Keycloak (auth), the frontend is two small files and the domain is `localhost` with Caddy's own CA, so nothing
# leaves the container. Prints one line per check, `ok ...` or `FEHLER ...`, without addresses; exits 1 on a failure.
set -u

CADDYFILE=/etc/caddy/Caddyfile
# The CSP of Keycloak's pages, as the snippet csp_auth of the Caddyfile has it (M6-34).
CSP_AUTH=$(sed -n '/^(csp_auth) {$/,/^}$/s/^[[:space:]]*Content-Security-Policy "\(.*\)"$/\1/p' "$CADDYFILE")
ORIGIN=https://localhost
WORK=$(mktemp -d)
H=$WORK/headers
B=$WORK/body
fails=0

ok() { printf 'ok      %s\n' "$*"; }
bad() { printf 'FEHLER  %s\n' "$*"; fails=$((fails + 1)); }
expect() { if [ "$2" = "$3" ]; then ok "$1"; else bad "$1: erwartet [$3], bekommen [$2]"; fi; }

# get PATH [wget options]: the response of $ORIGIN/PATH, its headers in $H and its body in $B.
get() {
  path=$1
  shift
  : >"$H"
  : >"$B"
  wget -S -q -T 10 -O "$B" "$@" "$ORIGIN$path" 2>"$H"
  status=$(sed -n 's/^  HTTP\/[0-9.]* \([0-9][0-9][0-9]\).*/\1/p' "$H" | tail -n 1)
}
# header NAME: every value of that header in the last response, one per line.
header() { sed -n "s/^  $1: //Ip" "$H" | tr -d '\r'; }
# seen PATH [wget options]: as get, but through the relay below: $status and the headers in $H are those of the proxy,
# on any status. Busybox wget stops at a status of 400 or more before it reads the headers.
seen() {
  path=$1
  shift
  : >"$H"
  : >"$B"
  wget -S -q -T 10 -O "$B" "$@" "http://$RELAY$path" 2>"$H"
  status=$(header X-Check-Status)
}
# secure LABEL [SERVER]: the security headers of the last response; a header of the same name from upstream is replaced,
# not doubled. One CSP, enforced: under /auth/ that of the snippet csp_auth, in place of Keycloak's own (M6-34), on
# every other page that of the app (M6-18 F7 = 1). Server header: none, but `Caddy` (no version) on a response Caddy
# writes itself for an error of a route, set before any handler, which only a deferred delete would remove (Caddyfile;
# F11 = 1). The relay says whether the proxy sent one (X-Check-Server-Present yes/no); without that answer the check
# fails.
secure() {
  expect "$1 HSTS" "$(header Strict-Transport-Security)" 'max-age=31536000'
  expect "$1 X-Content-Type-Options" "$(header X-Content-Type-Options)" 'nosniff'
  expect "$1 Referrer-Policy" "$(header Referrer-Policy)" 'strict-origin-when-cross-origin'
  csp=$(header Content-Security-Policy)
  case $path in
    /auth/*) expect "$1 CSP von /auth/ erzwungen" "$csp" "$CSP_AUTH" ;;
    *)
      case $csp in
        "default-src 'self';"*"connect-src 'self'"*"$S3_PUBLIC_ENDPOINT;"*) ok "$1 CSP erzwungen" ;;
        *) bad "$1 CSP: [$csp]" ;;
      esac
      ;;
  esac
  expect "$1 nur eine CSP" "$(header Content-Security-Policy | wc -l | tr -d ' ')" 1
  expect "$1 keine CSP, die nur berichtet" "$(header Content-Security-Policy-Report-Only)" ''
  if [ -n "${2:-}" ]; then
    expect "$1 Server-Kopf" "$(header X-Check-Server-Present) $(header X-Check-Server)" "yes $2"
  else
    expect "$1 kein Server-Kopf" "$(header X-Check-Server-Present)" no
  fi
}
# paths NAME: the paths of the matcher @NAME in the Caddyfile, `/x/*` as `/x/sub`.
paths() { sed -n "s/^[[:space:]]*@$1 path //p" "$CADDYFILE" | tr ' ' '\n' | sed 's#/\*$#/sub#'; }

# Stand-ins at the addresses compose.check.yaml gives the names api and tiler.
caddy respond --listen 127.0.0.2:8000 --header 'X-Stand-In: api' --body api >/dev/null 2>&1 &
api_pid=$!
caddy respond --listen 127.0.0.3:8000 --header 'X-Stand-In: tiler' --header 'Content-Type: image/png' \
  --header 'Cache-Control: public, max-age=3600' --header 'ETag: "tile-1"' \
  --header 'X-Content-Type-Options: stand-in' --body "$(head -c 2048 /dev/zero | tr '\0' 't')" >/dev/null 2>&1 &

# Keycloak (M6-17a) at the address compose.check.yaml gives the name auth: it answers with the forwarded headers it got,
# so the check sees what the proxy passes on. A Caddy of its own without admin endpoint, beside the one under test. The
# site is any host on port 8080, bound to the stand-in's address: the proxy passes Host on (localhost), and a site
# named after the address would match no request and answer an empty 200.
AUTH_STAND_IN=127.0.0.4
cat >"$WORK/auth.caddy" <<CADDY
{
	admin off
	auto_https off
}
:8080 {
	bind $AUTH_STAND_IN
	header X-Stand-In auth
	header Content-Security-Policy "frame-src 'self'; frame-ancestors 'self'; object-src 'none'"
	respond "xff=[{header.X-Forwarded-For}] proto=[{header.X-Forwarded-Proto}] host=[{header.X-Forwarded-Host}]"
}
CADDY
caddy run --config "$WORK/auth.caddy" --adapter caddyfile >"$WORK/auth.log" 2>&1 &

# The relay for seen: a third Caddy passes every response of the proxy under test on as 200, with its headers (not
# its length) and its status in X-Check-Status. The relay's own Server header and the copied one go; whether the proxy
# sent one is in X-Check-Server-Present, its value in X-Check-Server. Two handlers, because Caddy leaves the placeholder
# of a header the response does not have as it is ({http.reverse_proxy.header.Server}, probe 4).
RELAY=127.0.0.5:8081
cat >"$WORK/relay.caddy" <<CADDY
{
	admin off
	auto_https off
}
:${RELAY#*:} {
	bind ${RELAY%:*}
	reverse_proxy https://localhost {
		header_up Host localhost
		transport http {
			tls_insecure_skip_verify
			tls_server_name localhost
		}
		@no_server header !Server
		handle_response @no_server {
			header -Server
			header X-Check-Status {rp.status_code}
			header X-Check-Server-Present no
			copy_response_headers {
				exclude Content-Length Content-Encoding Transfer-Encoding
			}
			respond 200
		}
		handle_response {
			header -Server
			header X-Check-Status {rp.status_code}
			header X-Check-Server-Present yes
			header X-Check-Server {rp.header.Server}
			copy_response_headers {
				exclude Content-Length Content-Encoding Transfer-Encoding
			}
			respond 200
		}
	}
}
CADDY
caddy run --config "$WORK/relay.caddy" --adapter caddyfile >"$WORK/relay.log" 2>&1 &

mkdir -p /srv/assets /run/secrets /var/www/catalog
cp /check/catalog/hosts.yaml /var/www/catalog/hosts.yaml
# The page of the frontend as the repository holds it (title and meta tags with the name as an action), plus the script
# tag Vite adds. A file that looks like an action is no template: assets go through the proxy as they are.
{ cat /check/index.html; printf '<script type="module" src="/assets/app-check.js"></script>\n'; } >/srv/index.html
head -c 4096 /dev/zero | tr '\0' 'a' >/srv/assets/app-check.js
printf 'const x = "{{ env `EARTHX_PUBLIC_NAME` | html }}";\n' >/srv/assets/app-action.js
printf 'check %s\n' "$(caddy hash-password --plaintext check)" >/run/secrets/proxy-basic-auth
AUTH="Authorization: Basic $(printf 'check:check' | base64)"

caddy start --config "$CADDYFILE" --adapter caddyfile >"$WORK/caddy.log" 2>&1 || {
  cat "$WORK/caddy.log"
  bad 'Caddy startet nicht mit der Caddyfile'
  exit 1
}
i=0
until get /health && [ "$status" = 200 ]; do
  i=$((i + 1))
  [ "$i" -lt 30 ] || { bad 'Caddy antwortet nicht'; exit 1; }
  sleep 1
done
i=0
until seen /health && [ "$status" = 200 ]; do
  i=$((i + 1))
  [ "$i" -lt 30 ] || { cat "$WORK/relay.log"; bad 'Relay der Pruefung antwortet nicht'; exit 1; }
  sleep 1
done

# Lock (F6 = 1): only /health and the page for operators of the sources (M6-11 Q5 = 1) are open.
get /health
expect '/health ohne Anmeldung' "$status $(header X-Stand-In)" '200 api'
get /about/crawler
expect '/about/crawler ohne Anmeldung' "$status" 200
for p in / /assets/app-check.js /about /about/crawler/x /about/crawler.html /about/crawler.html/ $(paths api) $(paths tiler) \
  $(paths auth_public) /auth/admin/; do
  get "$p"
  [ "$status" = 401 ] || bad "$p ohne Anmeldung: $status statt 401"
done
ok 'alles ausser /health verlangt eine Anmeldung'
get /stac --header 'Authorization: Basic d3Jvbmc6d3Jvbmc='
expect 'falsches Passwort' "$status" 401

# Routes: every path of @api (/account of M6-17b among them) and @tiler reaches its stand-in, everything else is a file
# of the frontend.
for name in api tiler; do
  for p in $(paths "$name"); do
    get "$p" --header "$AUTH"
    [ "$status $(header X-Stand-In)" = "200 $name" ] || bad "$p: $status $(header X-Stand-In) statt $name"
  done
  ok "alle Pfade von @$name gehen an $name"
done
# Keycloak (M6-17a, K4 = 1): the realm earthx and the theme's files reach it, without the visitor's address; the rest
# of /auth/ is 404, the admin console and the realm master among it. /auth itself and /authx are no path of Keycloak.
for p in $(paths auth_public) /auth/realms/earthx/.well-known/openid-configuration; do
  get "$p" --header "$AUTH" --header 'X-Forwarded-For: 192.0.2.7'
  [ "$status $(header X-Stand-In)" = '200 auth' ] || bad "$p: $status $(header X-Stand-In) statt auth"
done
ok 'Realm earthx und /auth/resources/ gehen an auth'
get /auth/realms/earthx/protocol/openid-connect/certs --header "$AUTH" --header 'X-Forwarded-For: 192.0.2.7'
expect 'Keycloak bekommt keine Adresse, aber Schema und Host' "$(cat "$B")" 'xff=[] proto=[https] host=[localhost]'
for p in /auth/ /auth/admin/ /auth/admin/master/console/ /auth/realms/master/ /auth/realms/master/protocol/openid-connect/token \
  /auth/.well-known/openid-configuration /auth/realms/earthxy/ /auth/js/keycloak.js /auth/health/ready /auth/metrics \
  /auth/realms/earthx/account /auth/realms/earthx/account/ /auth/realms/earthx/account/credentials; do
  get "$p" --header "$AUTH"
  [ "$status $(header X-Stand-In)" = '404 ' ] || bad "$p: $status $(header X-Stand-In) statt 404"
done
ok 'der Rest von /auth/ ist 404, ohne auth, die Konto-Konsole darunter'
for p in /auth /authx; do
  get "$p" --header "$AUTH"
  [ "$(header X-Stand-In)" = '' ] || bad "$p erreicht auth"
done
ok '/auth und /authx erreichen auth nicht'

get / --header "$AUTH"
expect '/ liefert index.html' "$status $(head -c 15 "$B")" '200 <!doctype html>'
expect 'index.html wird jedes Mal geprueft' "$(header Cache-Control)" 'no-cache'
# The display name in the page itself (M6): the tab, the source and the link preview carry it without JavaScript.
if grep -qF '<title>Probe.Name — geo and satellite data viewer</title>' "$B"; then ok 'index.html: Titel mit dem Namen'; else bad 'index.html: Titel'; fi
if grep -qF '<meta name="application-name" content="Probe.Name" />' "$B"; then ok 'index.html: application-name'; else bad 'index.html: application-name'; fi
if grep -qF '<meta property="og:site_name" content="Probe.Name" />' "$B" \
  && grep -qF '<meta property="og:title" content="Probe.Name — geo and satellite data viewer" />' "$B"; then
  ok 'index.html: Open-Graph-Angaben mit dem Namen'
else
  bad 'index.html: Open-Graph-Angaben'
fi
if grep -q '{{\|}}' "$B"; then bad 'index.html: Template-Rest'; else ok 'index.html: ohne Template-Rest'; fi
if grep -q '<script type="module" src="/assets/app-check.js">' "$B"; then ok 'index.html: Skript bleibt erhalten'; else bad 'index.html: Skript fehlt'; fi
# A name full of what HTML must escape: the same action over the environment's contact value, which holds quotes.
printf '<title>{{ env `EARTHX_CONTACT` | html }}</title><meta content="{{ env `EARTHX_CONTACT` | html }}" />\n' >/srv/escape.html
get /escape.html --header "$AUTH"
if grep -qF '<title>a&#34;b&lt;c&gt;&amp;d@probe.invalid</title><meta content="a&#34;b&lt;c&gt;&amp;d@probe.invalid" />' "$B"; then
  ok 'index.html: Werte in Titel und Attribut maskiert'
else
  bad 'index.html: Werte in Titel und Attribut nicht maskiert'
fi
rm /srv/escape.html
get /assets/app-action.js --header "$AUTH"
if grep -qF '{{ env `EARTHX_PUBLIC_NAME` | html }}' "$B" && ! grep -q 'Probe.Name' "$B"; then ok 'Assets: kein Template'; else bad 'Assets: laufen durch das Template'; fi
get /no-such-page --header "$AUTH"
expect 'unbekannter Pfad' "$status" 404

# The page /about/crawler (M6-11): rendered from hosts.yaml and the environment, every value escaped.
get /about/crawler
expect 'Seite: Content-Type' "$(header Content-Type)" 'text/html; charset=utf-8'
expect 'Seite: wird jedes Mal geprueft' "$(header Cache-Control)" 'no-cache'
hosts=$(grep -c '^  [a-z0-9.-]*:$' /var/www/catalog/hosts.yaml)
rows=$(grep -c '^<tr><td>' "$B")
if [ "$hosts" -gt 0 ] && [ "$rows" = "$hosts" ]; then ok "Seite: eine Zeile je Host ($rows)"; else bad "Seite: $rows Zeilen, $hosts Hosts"; fi
if grep -qF '<h1>About the Probe.Name crawler</h1>' "$B"; then ok 'Seite: Name eingesetzt'; else bad 'Seite: Name fehlt'; fi
if grep -q 'ProbeToken/&lt;release&gt; (+https://localhost/about/crawler)' "$B"; then ok 'Seite: User-Agent mit dem Token'; else bad 'Seite: User-Agent'; fi
if grep -q '^<pre><code>User-agent: ProbeToken</code></pre>' "$B"; then ok 'Seite: Zeile fuer robots.txt mit dem Token'; else bad 'Seite: Zeile fuer robots.txt'; fi
# M6-32: the token of the local default, then each token of EARTHX_CRAWLER_AGENT_FORMER on a line of its own.
if grep -qx '<code><span data-from="robots.default_token">EarthX</span></code>,' "$B" && grep -qx '<code>OldProbe</code>,' "$B" \
  && grep -qF '<code>x&lt;b&gt;&amp;&#34;y</code>. When groups' "$B" && ! grep -qF '<code></code>' "$B"; then
  ok 'Seite: fruehere Tokens genannt und maskiert'
else
  bad 'Seite: fruehere Tokens'
fi
if grep -qF -e 'Probe.Name/' -e 'User-agent: Probe.Name' "$B"; then bad 'Seite: der Name steht als Token'; else ok 'Seite: der Name steht nirgends als Token'; fi
if grep -qF 'mailto:a&#34;b&lt;c&gt;&amp;d@probe.invalid' "$B" && grep -qF 'srv&#39;&lt;i&gt;&amp;.probe.invalid' "$B"; then
  ok 'Seite: Werte aus der Umgebung maskiert'
else
  bad 'Seite: Werte aus der Umgebung nicht maskiert'
fi
if grep -Eq '\{\{|\}\}|reason|Otto|M5-|adr/' "$B"; then bad 'Seite: Template-Rest oder interner Verweis'; else ok 'Seite: ohne Template-Rest und interne Verweise'; fi
# A hosts.yaml full of what HTML must escape: nothing of it may come out as markup.
cat >/var/www/catalog/hosts.yaml <<'YAML'
hosts:
  "<script>\"&x":
    connections: "<b>&\""
    interval_s: "</td>&'"
    harvest_interval_s: "<u>'&\""
    timeout_s: "<i>"
YAML
get /about/crawler
if [ "$status" = 200 ] && grep -qF '<tr><td>&lt;script&gt;&#34;&amp;x</td><td>&lt;b&gt;&amp;&#34;</td><td>&lt;/td&gt;&amp;&#39;</td><td>&lt;u&gt;&#39;&amp;&#34;</td><td>&lt;i&gt;</td></tr>' "$B" \
  && ! grep -qE '<script|<b>|<u>|<i>|</td>&' "$B"; then
  ok 'Seite: Werte aus hosts.yaml maskiert'
else
  bad 'Seite: Werte aus hosts.yaml nicht maskiert'
fi
cp /check/catalog/hosts.yaml /var/www/catalog/hosts.yaml

# Security headers on every response: the page, api, tiler, Keycloak, the page for operators, and the answers Caddy
# writes itself: 404 under /auth/, 404 of a missing file, 401 of the Basic Auth (502 without api: at the end).
for p in / /stac /collections/x/tiles/1/2/3.png /about/crawler /auth/realms/earthx/protocol/openid-connect/certs \
  /auth/admin/ /account; do
  seen "$p" --header "$AUTH"
  secure "$p ($status)"
done
seen /no-such-page --header "$AUTH"
secure "/no-such-page ($status)" Caddy
seen /stac
expect '/stac ohne Anmeldung: Status' "$status" 401
if [ -n "$(header WWW-Authenticate)" ]; then ok '/stac ohne Anmeldung: Aufforderung'; else bad '/stac ohne Anmeldung: keine Aufforderung'; fi
secure "/stac ($status)" Caddy

# CSP hosts (M6-12 Z13): every host the source of the frontend names, except those only linked to (csp-no-load-hosts.txt),
# is in connect-src of the policy served; a host with a tile template ({z}) is in img-src as well, unless img-src allows
# any https host (M6-12 §6.1a). The asset hosts of the datasets with `access.cors: true` are in connect-src too: the page
# fetches their originals itself (M6-18).
get / --header "$AUTH"
csp=$(header Content-Security-Policy)
directive() { printf '%s' "$csp" | tr ';' '\n' | sed -n "s/^ *$1 //p"; }
grep -v '^[[:space:]]*#' /check/csp-no-load-hosts.txt >"$WORK/no-load"
# load_hosts PATTERN: the hosts of the matches in the source, without tests and fixtures and without the linked hosts.
load_hosts() {
  find /check/frontend-src -type f \( -name '*.ts' -o -name '*.tsx' \) ! -name '*.test.*' ! -path '*/fixtures/*' -exec cat {} + \
    | grep -oE "$1" | sed -E 's#^https?://##; s#[^A-Za-z0-9.-].*$##' | sort -u | grep -vxF -f "$WORK/no-load"
}
connect=$(directive connect-src)
image=$(directive img-src)
n=0
before=$fails
for h in $(load_hosts 'https?://[A-Za-z0-9.-]+'); do
  n=$((n + 1))
  case " $connect " in *" https://$h "*) ;; *) bad "CSP: $h fehlt in connect-src" ;; esac
done
case " $image " in
  *" https: "*) ;;
  *)
    for h in $(load_hosts 'https?://[A-Za-z0-9.-]+[^ ]*\{z\}'); do
      case " $image " in *" https://$h "*) ;; *) bad "CSP: $h fehlt in img-src" ;; esac
    done
    ;;
esac
# cors_hosts: the asset hosts of the datasets with `cors: true` (one-line lists, `asset_hosts: [a, b]`).
cors_hosts() {
  for f in /check/catalog/datasets/*.yaml; do
    grep -qx '  cors: true' "$f" || continue
    sed -n 's/^  asset_hosts: \[\(.*\)\]$/\1/p' "$f" | tr ',' '\n' | tr -d ' '
  done | sed '/^$/d' | sort -u
}
c=0
for h in $(cors_hosts); do
  c=$((c + 1))
  case " $connect " in *" https://$h "*) ;; *) bad "CSP: Asset-Host $h (cors) fehlt in connect-src" ;; esac
done
if [ "$n" -eq 0 ]; then
  bad 'CSP: keine Hosts im Quelltext des Frontends gefunden'
elif [ "$c" -eq 0 ]; then
  bad 'CSP: keine Asset-Hosts mit cors im Katalog gefunden'
elif [ "$fails" = "$before" ]; then
  ok "CSP: alle $n Hosts des Frontends und $c Asset-Hosts mit cors stehen in connect-src, Kachel-Hosts in img-src"
fi

# Tiles: cache headers as the tiler set them, no compression of an image.
get /collections/x/tiles/1/2/3.png --header "$AUTH" --header 'Accept-Encoding: gzip, zstd'
expect 'Kachel Cache-Control' "$(header Cache-Control)" 'public, max-age=3600'
expect 'Kachel ETag' "$(header ETag)" '"tile-1"'
expect 'Kachel unkomprimiert' "$(header Content-Encoding)" ''
get /assets/app-check.js --header "$AUTH" --header 'Accept-Encoding: gzip'
expect 'JavaScript komprimiert' "$(header Content-Encoding)" 'gzip'
expect 'Assets unveraenderlich' "$(header Cache-Control)" 'public, max-age=31536000, immutable'

# HTTP goes to HTTPS.
printf 'GET /stac HTTP/1.0\r\nHost: localhost\r\n\r\n' | nc -w 5 127.0.0.1 80 | tr -d '\r' >"$H"
code=$(sed -n '1s/^HTTP\/[0-9.]* \([0-9]*\).*/\1/p' "$H")
expect 'HTTP leitet um' "$code $(sed -n 's/^Location: //p' "$H")" '308 https://localhost/stac'

# Access log (F10 = 1): masked addresses, no query, no headers, no health checks.
FULL='"(remote|client)_ip":"127\.0\.0\.[1-9]|bbox|"headers"'
get '/stac/search?bbox=1.5,2.5,3.5,4.5' --header "$AUTH"
log=/var/log/caddy/access.log
sleep 1
if [ -s "$log" ]; then
  if grep -q '"remote_ip":"127.0.0.0"' "$log"; then ok 'Log: Adresse gekuerzt'; else bad 'Log: ungekuerzt'; fi
  if grep -Eq "$FULL"'|Authorization|"/health' "$log"; then
    bad 'Log: volle Adresse, Abfrage, Kopfzeilen oder /health'
  else
    ok 'Log: ohne volle Adresse, Abfrage, Kopfzeilen und /health'
  fi
  if grep -q '"uri":"/stac/search?"' "$log"; then ok 'Log: Pfad ohne Abfrage'; else bad 'Log: Pfad der Suche fehlt'; fi
else
  bad 'Log fehlt'
fi

# M6-16 E1: every path of log-paths.txt reaches the access log as the line next to it, without its identifiers.
TAB=$(printf '\t')
n=0
while IFS=$TAB read -r path line; do
  case $path in '' | '#'*) continue ;; esac
  get "$path" --header "$AUTH"
  n=$((n + 1))
done </check/log-paths.txt
get '/processing/jobs/FANGWERTJOB_0000000000/events?after=1' --header "$AUTH"
sleep 1
missing=0
while IFS=$TAB read -r path line; do
  case $path in '' | '#'*) continue ;; esac
  if ! grep -qF "\"uri\":\"$line\"" "$log"; then
    bad "Log: $line fehlt"
    missing=$((missing + 1))
  fi
done </check/log-paths.txt
[ "$missing" -gt 0 ] || ok "Log: alle $n Pfade aus log-paths.txt maskiert"
if grep -qi fangwert "$log"; then bad 'Log: eine Kennung aus log-paths.txt steht im Log'; else ok 'Log: keine Kennung aus log-paths.txt'; fi
if grep -qF '"uri":"/processing/jobs/{jobID}' "$log" && ! grep -qF 'after=' "$log"; then
  ok 'Log: Kennung und Abfrage zusammen weg'
else
  bad 'Log: Kennung mit Abfrage nicht maskiert'
fi

# The stage `accounts` (M6-17b A3 = 1, plan §4.4): /processing, /aoi/upload and the open paths of Keycloak without the
# Basic Auth, everything else as before; a stage of another name stops Caddy.
if EARTHX_ACCESS=public caddy adapt --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1; then
  bad 'Stufe public: Caddy startet'
else
  ok 'nur die Stufen locked und accounts'
fi
caddy stop >/dev/null 2>&1
EARTHX_ACCESS=accounts caddy start --config "$CADDYFILE" --adapter caddyfile >"$WORK/caddy.log" 2>&1 || {
  cat "$WORK/caddy.log"
  bad 'Caddy startet nicht mit der Stufe accounts'
  exit 1
}
i=0
until get /health && [ "$status" = 200 ]; do
  i=$((i + 1))
  [ "$i" -lt 30 ] || { bad 'Caddy antwortet nicht (accounts)'; exit 1; }
  sleep 1
done
for p in /processing /processing/sub /processing/jobs/x/results/y /aoi/upload; do
  get "$p"
  [ "$status $(header X-Stand-In)" = '200 api' ] || bad "accounts: $p ohne Anmeldung: $status $(header X-Stand-In) statt api"
done
for p in $(paths auth_public); do
  get "$p"
  [ "$status $(header X-Stand-In)" = '200 auth' ] || bad "accounts: $p ohne Anmeldung: $status $(header X-Stand-In) statt auth"
done
for p in /auth/ /auth/admin/ /auth/realms/master/ /auth/realms/earthx/account; do
  get "$p"
  [ "$status $(header X-Stand-In)" = '404 ' ] || bad "accounts: $p: $status $(header X-Stand-In) statt 404"
done
ok 'accounts: /processing, /aoi/upload und der offene Teil von /auth/ ohne Basic Auth'
for p in / /assets/app-check.js /stac /aoi /aoi/upload/x /aoi/uploadx /processingx /results/sub /account /account/sub \
  /about; do
  get "$p"
  [ "$status" = 401 ] || bad "accounts: $p ohne Anmeldung: $status statt 401"
done
ok 'accounts: der Rest verlangt weiter eine Anmeldung'

# Error log on stderr (F10 = 1): with api gone, a failed request is logged as redacted as the access log.
kill "$api_pid"
sleep 1
get '/stac/search?bbox=1.5,2.5,3.5,4.5' --header "$AUTH"
expect 'ohne api' "$status" 502
seen /stac --header "$AUTH"
secure "/stac ohne api ($status)" Caddy
if grep -q '"status":502' "$WORK/caddy.log" && ! grep -Eq "$FULL" "$WORK/caddy.log"; then
  ok 'Fehler-Log: gekuerzt, ohne Abfrage und Kopfzeilen'
else
  bad 'Fehler-Log: fehlt oder volle Adresse, Abfrage, Kopfzeilen'
fi

caddy stop >/dev/null 2>&1
if [ "$fails" -gt 0 ]; then
  printf '%s Abweichung(en)\n' "$fails"
  exit 1
fi
printf 'alles ok\n'
