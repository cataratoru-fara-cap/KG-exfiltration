#!/bin/sh
# Behind a Cloudflare tunnel every request comes from the cloudflared container:
# take the visitor's address from CF-Connecting-IP instead, so the rate limits
# and the one-request-per-address rule (E10) apply per visitor.
# Only when TRUST_CF_CONNECTING_IP=true: nginx must then be reachable only
# through the tunnel (the receiver binds it to 127.0.0.1).
set -eu
if [ "${TRUST_CF_CONNECTING_IP:-false}" = "true" ]; then
  cat > /etc/nginx/conf.d/ip-reelle.conf <<CONF
set_real_ip_from 172.16.0.0/12;
set_real_ip_from 10.0.0.0/8;
set_real_ip_from 192.168.0.0/16;
real_ip_header CF-Connecting-IP;
CONF
  echo "40-ip-reelle: visitor address taken from CF-Connecting-IP"
else
  rm -f /etc/nginx/conf.d/ip-reelle.conf
fi
