#!/usr/bin/env bash
# =============================================================================
# Yes Print CRM 360 - serve the CRM DIRECTLY from this VPS with Caddy (v2.67), instead of the
# Cloudflare tunnel. Same address, free automatic HTTPS, much faster for users in India.
#
# BEFORE running: in Cloudflare DNS, point the name at this VPS (A record, "DNS only" / grey cloud).
# Run as root:
#     bash /opt/coreteam360/deploy/vps/go-direct.sh yescore.dpdns.org you@example.com
# (the e-mail is only for Let's Encrypt certificate notices)
#
# Undo:  bash /opt/coreteam360/deploy/vps/back-to-tunnel.sh   (and put the Cloudflare DNS record back)
# =============================================================================
set -euo pipefail
DOMAIN="${1:-}"
EMAIL="${2:-}"
APP=/opt/coreteam360
say()  { echo -e "\n\033[1;36m==> $*\033[0m"; }
ok()   { echo -e "\033[1;32m    $*\033[0m"; }
die()  { echo -e "\n\033[1;31mSTOPPED: $*\033[0m\n"; exit 1; }

[ "$(id -u)" = 0 ] || die "Run this as root."
[ -n "$DOMAIN" ] || die "Give the address, e.g.  bash go-direct.sh yescore.dpdns.org you@example.com"
[ -n "$EMAIL" ] || EMAIL="admin@$DOMAIN"

say "1/5  Checking that $DOMAIN points to this VPS"
command -v dig >/dev/null || apt-get install -y dnsutils >/dev/null
MYIP=$(curl -4 -fsS --max-time 10 https://api.ipify.org || hostname -I | awk '{print $1}')
DNSIP=$(dig +short @1.1.1.1 "$DOMAIN" A | tail -1)
echo "    This VPS: $MYIP    $DOMAIN (Cloudflare DNS 1.1.1.1): ${DNSIP:-nothing}"
if [ "$DNSIP" != "$MYIP" ]; then
    echo
    echo "  $DOMAIN does not point to this VPS yet."
    echo "  In Cloudflare -> DNS -> Records: delete the tunnel record for $DOMAIN (Type CNAME/Tunnel,"
    echo "  shown as '@' or as '${DOMAIN%%.*}') and add:"
    echo "     Type A   Name: the same ('@' or '${DOMAIN%%.*}')   IPv4: $MYIP   Proxy status: DNS only (grey cloud)"
    echo "  Delete any AAAA record for that name too. Wait 1-2 minutes, then run this again."
    die "DNS not pointing here yet - nothing was changed."
fi
ok "DNS is correct"

say "2/5  Installing Caddy (free web server with automatic HTTPS)"
if ! command -v caddy >/dev/null; then
    apt-get install -y debian-keyring debian-archive-keyring apt-transport-https >/dev/null
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
    chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -y >/dev/null
    apt-get install -y caddy
fi
ok "$(caddy version | head -1)"

say "3/5  Writing /etc/caddy/Caddyfile"
install -d -o caddy -g caddy /var/log/caddy
[ -f /etc/caddy/Caddyfile ] && cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.bak.$(date +%Y%m%d%H%M%S)"
sed -e "s|__DOMAIN__|$DOMAIN|g" -e "s|__EMAIL__|$EMAIL|g" "$APP/deploy/vps/Caddyfile.template" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null || die "Caddyfile check failed (see above)"
chown -R caddy:caddy /var/log/caddy   # v2.71.1: the check above (run as root) creates the log file as root
ok "Config OK"

say "4/5  Opening web ports and switching over"
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ok "Firewall: SSH, 80 and 443 open"
systemctl stop cloudflared 2>/dev/null || true
systemctl disable cloudflared >/dev/null 2>&1 || true
ok "Cloudflare tunnel stopped (kept installed - see back-to-tunnel.sh)"
systemctl enable caddy >/dev/null
systemctl restart caddy

say "5/5  Getting the HTTPS certificate and testing (up to 2 minutes)"
OKAY=""
for _ in $(seq 1 24); do
    if curl -fsS -o /dev/null --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/login" 2>/dev/null; then OKAY=1; break; fi
    sleep 5
done
if [ -z "$OKAY" ]; then
    journalctl -u caddy -n 25 --no-pager
    echo
    echo "  If the log mentions 'timeout' or 'connection refused' for the certificate: in the Hostinger panel ->"
    echo "  VPS -> Security -> Firewall, allow TCP 80 and 443 (or turn that firewall off), then: systemctl restart caddy"
    die "HTTPS is not working yet. The CRM is offline until it is - or run back-to-tunnel.sh to go back."
fi
ok "HTTPS works"
for _ in 1 2 3; do
    curl -s -o /dev/null -w "    connect %{time_connect}s  total %{time_total}s\n" "https://$DOMAIN/login"
done
echo -e "\n\033[1;32mDONE. https://$DOMAIN is now served directly from this VPS.\033[0m"
echo "Everyone: close the CRM and open it again (or Ctrl+F5)."
