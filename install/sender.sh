#!/bin/bash
# Install / update the SENDER: the compute machine (Airflow 3.2.2 running the
# monthly MemeAtlas build, mocked, and kym_kg_mirror, which uploads each
# published build to the portal). It only makes outgoing connections.
#
#   install/sender.sh --url https://xxxx.trycloudflare.com/atlas --token <PUBLISH_TOKEN>
#   install/sender.sh --url <new address>       after the receiver's tunnel changed
#
# Options:
#   --pull          use the image CI published on GHCR instead of building here
#   --registre R    image registry (default: ghcr.io/<owner>/<repo> of the git remote)
#   --tag T         image tag (default: latest)
#   --port P        Airflow UI port on this machine (default 8081, bound to 127.0.0.1)
#   --env FILE      settings file (default: <repo>/compute/.env)
set -euo pipefail
source "$(dirname "$0")/commun.sh"
url="" jeton="" pull=false tag=latest registre="" port="" env=""
while [ $# -gt 0 ]; do
  case $1 in
    --url) url=${2%/}; shift ;; --token) jeton=$2; shift ;;
    --pull) pull=true ;; --registre) registre=$2; shift ;; --tag) tag=$2; shift ;;
    --port) port=$2; shift ;; --env) env=$2; shift ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) fatal "unknown option $1" ;;
  esac; shift
done
cd "$racine"
besoin_docker
env=${env:-$racine/compute/.env}
export CALCUL_ENV_FILE=$env
if [ ! -f "$env" ]; then
  mkdir -p "$(dirname "$env")"
  [ -n "$url" ] && [ -n "$jeton" ] || fatal "first install: --url and --token are required (the receiver prints them)"
  cp compute/.env.example "$env"; chmod 600 "$env"
  regler AIRFLOW_ADMIN_PASSWORD "$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')" "$env"
fi
[ -n "$url" ] && regler PORTAIL_URL "$url" "$env"
[ -n "$jeton" ] && regler PUBLISH_TOKEN "$jeton" "$env"
[ -n "$port" ] && regler AIRFLOW_PORT "$port" "$env"
url=$(lire PORTAIL_URL "$env"); jeton=$(lire PUBLISH_TOKEN "$env")

info "checking the portal at $url"
code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 \
       -H "Authorization: Bearer $jeton" "$url/api/versions/0.0.0-verification" || true)
case $code in
  404) echo "   reachable, publish token accepted" ;;
  401) fatal "the portal refused the publish token" ;;
  000) echo "   WARNING: portal unreachable right now; sends will be journaled and retried" ;;
  *)   echo "   WARNING: unexpected answer HTTP $code (is the URL right? it must end in /atlas)" ;;
esac

compose=(docker compose --env-file "$env" -f "$racine/compute/docker-compose.yml")
if $pull; then
  regler REGISTRE "${registre:-$(registre_ghcr)}" "$env"; regler TAG "$tag" "$env"
  info "pulling the Airflow image"
  "${compose[@]}" pull --quiet
  info "starting Airflow (first start: ~1 min)"
  "${compose[@]}" up -d --wait --no-build
else
  info "building and starting Airflow (first time: a few minutes)"
  "${compose[@]}" up -d --wait --build
fi

cat <<MSG

$(printf '\033[1mSender ready.\033[0m')
  Airflow   http://127.0.0.1:$(lire AIRFLOW_PORT "$env")/   user admin   password $(lire AIRFLOW_ADMIN_PASSWORD "$env")
  Portal    $url

Trigger the "kym_kg" DAG: it builds a mock version and publishes it; kym_kg_mirror
then uploads it to the portal. On its very first start, Airflow also runs this
month's scheduled build by itself, so a first version is sent right away.
MSG
