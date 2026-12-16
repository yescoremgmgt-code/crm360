#!/usr/bin/env bash
# Undo go-direct.sh: stop Caddy, start the Cloudflare tunnel again.
# ALSO put the Cloudflare DNS record back: delete the A record, then on the VPS run
#     cloudflared tunnel route dns <tunnel-id> <name>      (or re-add the CNAME to <tunnel-id>.cfargotunnel.com, proxied)
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run as root."; exit 1; }
systemctl stop caddy 2>/dev/null || true
systemctl disable caddy >/dev/null 2>&1 || true
systemctl enable cloudflared >/dev/null
systemctl restart cloudflared
ufw delete allow 80/tcp >/dev/null 2>&1 || true
ufw delete allow 443/tcp >/dev/null 2>&1 || true
echo "Tunnel running again, Caddy stopped, ports 80/443 closed."
echo "Now point the Cloudflare DNS record back to the tunnel (CNAME <tunnel-id>.cfargotunnel.com, proxied / orange)."
