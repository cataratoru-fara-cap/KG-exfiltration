#!/bin/bash
# The whole chain on ONE machine, for a live demo (fits in 8 GB of RAM):
#
#   compute "machine" (Airflow: kym_kg → kym_kg_mirror)
#        │  HTTP PUT, outgoing only, over the "memeatlas-internet" network
#        ▼
#   portal "machine" (nginx = meme4.science → app, workers, verifier, PostgreSQL, Fuseki)
#
#   demo/demo.sh up        build and start both sides, print the URLs and logins
#   demo/demo.sh status    containers and memory use
#   demo/demo.sh panne     stop the portal's front door (to show E13: the send fails,
#   demo/demo.sh retour    is journaled, and is delivered when the portal comes back)
#   demo/demo.sh down      stop everything (data kept)
#   demo/demo.sh reset     stop everything and delete all data (both sides)
set -euo pipefail
cd "$(dirname "$0")/.."
RESEAU=memeatlas-internet
portail() { docker compose -f docker-compose.yml -f demo/portail.demo.yml "$@"; }
calcul()  { docker compose -f compute/docker-compose.yml -f demo/calcul.demo.yml "$@"; }
val() { grep -E "^$1=" "$2" | cut -d= -f2-; }

case "${1:-}" in
up)
  [ -f .env ] || ./genere-env.sh
  docker network inspect $RESEAU >/dev/null 2>&1 || docker network create $RESEAU >/dev/null
  echo "== portal (meme4.science)"
  portail up -d --build --wait
  if [ ! -f compute/.env ]; then
    sed -e "s|^PORTAIL_URL=.*|PORTAIL_URL=http://meme4.science/atlas|" \
        -e "s|^PUBLISH_TOKEN=.*|PUBLISH_TOKEN=$(val PUBLISH_TOKEN .env)|" \
        -e "s|^AIRFLOW_ADMIN_PASSWORD=.*|AIRFLOW_ADMIN_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(12))')|" \
        compute/.env.example > compute/.env
    chmod 600 compute/.env
  fi
  echo "== compute machine (Airflow) — first start takes ~1 min"
  calcul up -d --build --wait
  cat <<MSG

Ready.
  Portal (public)       http://127.0.0.1:$(val PORTAIL_PORT .env)/atlas/
  Portal (maintainer)   http://127.0.0.1:$(val PORTAIL_PORT .env)/atlas/admin/versions
                        user $(val ADMIN_USER .env)   password $(val ADMIN_PASSWORD .env)
  Airflow (compute)     http://127.0.0.1:$(val AIRFLOW_PORT compute/.env)/
                        user admin   password $(val AIRFLOW_ADMIN_PASSWORD compute/.env)

Run the chain: in Airflow, trigger the "kym_kg" DAG; kym_kg_mirror follows and
uploads the version; it appears as « reçue » then « vérifiée » in the maintainer page.
MSG
  ;;
status)
  portail ps --format 'table {{.Service}}\t{{.Status}}'
  calcul ps --format 'table {{.Service}}\t{{.Status}}'
  docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}' \
    $(docker ps -q --filter name=memeatlas-portail- --filter name=memeatlas-calcul-)
  ;;
panne)  portail stop nginx; echo "portal unreachable: the next send will fail and be journaled" ;;
retour) portail start nginx; echo "portal back: the mirror's next retry delivers the journaled send" ;;
down)   calcul down; portail down ;;
reset)
  read -r -p "Delete ALL data of both sides (graphs, requests, Airflow history)? [y/N] " r
  [ "$r" = y ] || exit 1
  calcul down -v; portail down -v
  docker network rm $RESEAU >/dev/null 2>&1 || true
  rm -f compute/.env
  ;;
*) sed -n '2,15p' "$0"; exit 1 ;;
esac
