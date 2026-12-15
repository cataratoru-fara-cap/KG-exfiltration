#!/bin/bash
# Install / update the RECEIVER: the public portal (nginx, app, 2 queue workers,
# verifier, PostgreSQL, Fuseki). Run it on the machine that serves the portal.
#
#   install/receiver.sh                 public HTTPS address through a Cloudflare quick tunnel
#   install/receiver.sh --lan           listen on this machine's LAN address, port 8080
#   install/receiver.sh --local         127.0.0.1 only
#
# Options:
#   --pull             use the images CI published on GHCR instead of building here
#   --registre R       image registry (default: ghcr.io/<owner>/<repo> of the git remote)
#   --tag T            image tag (default: latest)
#   --env FILE         settings file (default: <repo>/.env; created with random secrets)
#   --update           only refresh images and restart (used by the CD deploy job)
#
# At the end it prints the public URL and the command to run on the sender.
set -euo pipefail
source "$(dirname "$0")/commun.sh"
mode=tunnel pull=false tag=latest registre="" env="" update=false
while [ $# -gt 0 ]; do
  case $1 in
    --lan) mode=lan ;; --local) mode=local ;; --tunnel) mode=tunnel ;;
    --pull) pull=true ;; --registre) registre=$2; shift ;; --tag) tag=$2; shift ;;
    --env) env=$2; shift ;; --update) update=true ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    *) fatal "unknown option $1" ;;
  esac; shift
done
cd "$racine"
besoin_docker
env=${env:-$racine/.env}
[ -f "$env" ] || { info "creating $env with random secrets"; ./genere-env.sh "$env"; }
export PORTAIL_ENV_FILE=$env

if ! $update; then
  case $mode in
    tunnel) regler PORTAIL_BIND 127.0.0.1 "$env"; regler COOKIE_SECURE true "$env"
            regler TRUST_CF_CONNECTING_IP true "$env"; regler MODE_RECEPTEUR tunnel "$env" ;;
    lan)    regler PORTAIL_BIND 0.0.0.0 "$env"; regler COOKIE_SECURE false "$env"
            regler TRUST_CF_CONNECTING_IP false "$env"; regler MODE_RECEPTEUR lan "$env" ;;
    local)  regler PORTAIL_BIND 127.0.0.1 "$env"; regler COOKIE_SECURE false "$env"
            regler TRUST_CF_CONNECTING_IP false "$env"; regler MODE_RECEPTEUR local "$env" ;;
  esac
fi
mode=$(lire MODE_RECEPTEUR "$env"); mode=${mode:-local}
compose=(docker compose --env-file "$env" -f "$racine/docker-compose.yml")
[ "$mode" = tunnel ] && compose+=(--profile tunnel)

if $pull; then
  export REGISTRE=${registre:-$(registre_ghcr)} TAG=$tag
  regler REGISTRE "$REGISTRE" "$env"; regler TAG "$TAG" "$env"
  info "pulling images from $REGISTRE (tag $TAG)"
  "${compose[@]}" pull --quiet
  info "starting the portal"
  "${compose[@]}" up -d --wait --no-build
else
  info "building and starting the portal (first time: a few minutes)"
  "${compose[@]}" up -d --wait --build
fi

port=$(lire PORTAIL_PORT "$env"); port=${port:-8080}
case $mode in
  tunnel)
    info "waiting for the Cloudflare tunnel address"
    url=""
    for _ in $(seq 60); do
      url=$("${compose[@]}" logs tunnel 2>/dev/null | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | tail -1 || true)
      [ -n "$url" ] && break; sleep 2
    done
    [ -n "$url" ] || fatal "no tunnel address yet: see '${compose[*]} logs tunnel'"
    for _ in $(seq 30); do curl -fsS -o /dev/null "$url/atlas/sante" 2>/dev/null && break; sleep 2; done
    base="$url/atlas" ;;
  lan)
    ip=$(hostname -I 2>/dev/null | awk '{print $1}'); ip=${ip:-$(ipconfig getifaddr en0 2>/dev/null || echo "<this-machine-ip>")}
    base="http://$ip:$port/atlas" ;;
  local) base="http://127.0.0.1:$port/atlas" ;;
esac
regler URL_PUBLIQUE "$base" "$env"

cat <<MSG

$(printf '\033[1mPortal ready.\033[0m')
  Public portal        $base/
  Maintainer console   $base/admin/versions
                       user $(lire ADMIN_USER "$env")   password $(lire ADMIN_PASSWORD "$env")
MSG
[ "$mode" = tunnel ] && echo "                       (use the https address: the session cookie is Secure)"
cat <<MSG

On the SENDER machine, in its copy of this repository, run:

  install/sender.sh --url $base --token $(lire PUBLISH_TOKEN "$env")

MSG
[ "$mode" = tunnel ] && echo "A quick tunnel gets a NEW address each time it restarts: rerun 'install/sender.sh --url <new>' on the sender."
