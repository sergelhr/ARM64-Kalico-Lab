#!/usr/bin/env bash
# Provision the same-origin HTTP Configurator route on the selected private LAN.
# No login, certificate, port 8443, tunnel, Klipper or MCU operation.
set -Eeuo pipefail
refresh=0
case ${1:-} in
    --refresh) refresh=1; shift;;
    --automatic) shift;;
esac
[[ $(id -u) == 0 && $# -le 1 ]] || { echo 'Run: sudo bash release/lan/install.sh [--refresh|--automatic] [LAN_IP]' >&2; exit 2; }
for cmd in nginx curl ip systemctl python3; do command -v "$cmd" >/dev/null; done
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
values=$(python3 "$here/lan_identity.py" --all "${1:-}")
mapfile -t lan <<< "$values"
[[ ${#lan[@]} -ge 2 ]]
mdns=${lan[0]}
ips=(); networks=()
for line in "${lan[@]:1}"; do
    read -r address network <<< "$line"
    ips+=("$address"); networks+=("$network")
done
ip_addr=${ips[0]}
# Re-render only when the active addresses or local name change.
fingerprint=$(printf '%s' "$values" | sha256sum | cut -d' ' -f1)

conf=/etc/nginx/conf.d/ratos-kalico-lan.conf
route=/etc/nginx/ratos-kalico-lan-route.conf
site=/etc/nginx/sites-enabled/mainsail
marker='# RatOS-Kalico LAN direct HTTP v1'
exec 9>/run/lock/ratos-kalico-lan.lock
flock -w 15 9
systemctl is-active --quiet nginx
systemctl is-active --quiet ratos-configurator
curl -fsS --max-time 10 http://127.0.0.1:3000/configure/wizard -o /dev/null
[[ -f "$site" && -f "$route" && ! -L "$route" ]]
grep -Fq 'include /etc/nginx/ratos-kalico-lan-route.conf;' "$site"
nginx -T 2>&1 | grep -F '/etc/nginx/conf.d/*.conf' >/dev/null || { echo 'Expected nginx conf.d include is missing' >&2; exit 1; }
if (( refresh )); then
    [[ -f "$conf" && ! -L "$conf" ]]
    grep -Fxq "$marker" "$conf" || { echo 'Legacy HTTPS proxy: use the matching release or install the new image.' >&2; exit 1; }
    grep -Fxq "$marker" "$route"
    if grep -Fxq "# Network fingerprint: $fingerprint" "$conf"; then exit 0; fi
else
    [[ ! -e "$conf" && ! -L "$conf" ]]
    grep -Fxq 'return 503;' "$route"
fi
umask 077
backup=$(mktemp -d /root/ratos-lan-backup.XXXXXXXX)
cp -a "$route" "$backup/route.conf"
if (( refresh )); then cp -a "$conf" "$backup/lan.conf"; fi
rollback() {
    rc=$?; trap - EXIT
    if (( rc != 0 )); then
        cp -a "$backup/route.conf" "$route"
        if (( refresh )); then cp -a "$backup/lan.conf" "$conf"; else rm -f "$conf"; fi
        nginx -t && systemctl reload nginx || true
        echo 'LAN proxy installation rolled back' >&2
    fi
    exit "$rc"
}
trap rollback EXIT
# No browser authentication. The route is same-origin with Mainsail; deny
# other origins, unrecognized Host headers and traffic outside the LAN.
origins=$(for address in "${ips[@]}"; do printf '    "GET|http://%s" 0;\n    "HEAD|http://%s" 0;\n    "POST|http://%s" 0;\n' "$address" "$address" "$address"; done)
hosts=$(for address in "${ips[@]}"; do printf '    "%s" 0;\n    "%s:80" 0;\n' "$address" "$address"; done)
allow_networks=$(printf 'allow %s;\n' "${networks[@]}" | sort -u)
cat > "$conf" <<NGINX
$marker
# Network fingerprint: $fingerprint
map "\$http_sec_fetch_site|\$request_method|\$uri|\$http_sec_fetch_mode|\$http_sec_fetch_dest" \$ratos_lan_cross_site {
    default 0;
    "~^(cross-site|same-site)[|]GET[|]/configure/wizard[|]navigate[|]document$" 0;
    "~^(cross-site|same-site)[|]" 1;
}
map "\$request_method|\$http_origin" \$ratos_lan_bad_origin {
    default 1;
    "GET|" 0;
    "HEAD|" 0;
$origins
    "GET|http://$mdns" 0;
    "HEAD|http://$mdns" 0;
    "POST|http://$mdns" 0;
}
map \$http_host \$ratos_lan_bad_host {
    default 1;
$hosts
    "$mdns" 0;
    "$mdns:80" 0;
}
NGINX
cat > "$route" <<NGINX
$marker
if (\$ratos_lan_bad_host) { return 421; }
if (\$ratos_lan_cross_site) { return 403; }
if (\$ratos_lan_bad_origin) { return 403; }
$allow_networks
allow 127.0.0.1;
deny all;
satisfy all;
auth_basic off;
add_header X-Frame-Options DENY always;
proxy_pass http://127.0.0.1:3000;
proxy_http_version 1.1;
proxy_set_header Host \$http_host;
proxy_set_header X-Forwarded-Host \$http_host;
proxy_set_header X-Forwarded-Proto http;
proxy_set_header X-Forwarded-For \$remote_addr;
proxy_set_header Authorization "";
proxy_read_timeout 660s;
proxy_send_timeout 660s;
proxy_buffering off;
client_max_body_size 16m;
NGINX
chmod 0644 "$conf" "$route"
nginx -t
systemctl reload nginx
# Probe only document GETs and rejected requests, never a firmware or Apply API.
for host in "${ips[@]}" "$mdns"; do
    url="http://$host/configure/wizard"
    probe() { curl --noproxy '*' -sS --max-time 10 --connect-to "$host:80:127.0.0.1:80" -o /dev/null -w '%{http_code}' "$@" "$url"; }
    # nginx reload is asynchronous; old workers may briefly serve the 503 stub.
    status=000
    for attempt in {1..10}; do
        status=$(probe) || status=000
        [[ "$status" == 200 ]] && break
        sleep 1
    done
    if [[ "$status" != 200 ]]; then
        printf 'LAN readiness: %s returned HTTP %s, expected 200\n' "$url" "$status" >&2
        exit 1
    fi
    [[ $(probe -H 'Sec-Fetch-Site: same-origin') == 200 ]]
    [[ $(probe -H 'Sec-Fetch-Site: cross-site') == 403 ]]
    [[ $(probe -H 'Sec-Fetch-Site: cross-site' -H 'Sec-Fetch-Mode: navigate' -H 'Sec-Fetch-Dest: document') == 200 ]]
    [[ $(probe -X POST -H 'Sec-Fetch-Site: cross-site' -H 'Sec-Fetch-Mode: navigate' -H 'Sec-Fetch-Dest: document') == 403 ]]
    [[ $(probe -H 'Sec-Fetch-Site: same-site') == 403 ]]
    [[ $(probe -X POST -H 'Origin: http://untrusted.invalid') == 403 ]]
    [[ $(probe -H 'Host: untrusted.invalid') == 421 ]]
    redirect=$(curl --noproxy '*' -sS --max-time 10 --connect-to "$host:80:127.0.0.1:80" -o /dev/null -w '%{redirect_url}' "http://$host/configure")
    [[ "$redirect" == "$url" ]]
done
trap - EXIT
printf '\nConfigurator LAN URLs: http://%s/configure/wizard and http://%s/configure/wizard\n' "$ip_addr" "$mdns"
printf 'No login or password. Any device on the allowed LAN can use the wizard and its available operations. Never expose it to the internet.\n'
printf 'Previous route backed up: %s\nNo firmware actions performed.\n' "$backup"
