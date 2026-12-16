#!/bin/bash
# Prépare la séance de tests (ou la soutenance) : « l'application déjà lancée,
# avec des données d'exemple ». Repart de zéro, puis laisse :
#
#   7.0.0  en ligne        (construite par Airflow au premier démarrage)
#   7.1.0  vérifiée        (prête : le testeur-mainteneur peut la mettre en ligne)
#   7.2.0  rejetée         (manifeste faux : le portail l'a refusée)
#
#   demo/seance.sh          demande confirmation (EFFACE toutes les données)
#   demo/seance.sh --oui    sans confirmation
#
# Durée : 2 à 4 minutes (images déjà construites). Voir docs/SCENARIO-SEANCE.md.
set -euo pipefail
cd "$(dirname "$0")/.."
val() { grep -E "^$1=" "$2" | cut -d= -f2-; }
sql() { docker compose exec -T postgres psql -U portail -d portail -tAc "$1"; }
af() { docker compose -f compute/docker-compose.yml exec -T airflow "$@"; }
etape() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
attendre() {  # numero, statuts voulus (regex), délai en s
  local s=""
  for _ in $(seq $(( $3 / 3 ))); do
    s=$(sql "select statut from version where numero='$1'" 2>/dev/null || true)
    [[ "$s" =~ ^($2)$ ]] && { echo "   $1 : $s"; return 0; }
    sleep 3
  done
  echo "   $1 : « ${s:-absente} » après $3 s" >&2; return 1
}

if [ "${1:-}" != "--oui" ]; then
  read -r -p "Effacer TOUTES les données du portail et d'Airflow, puis préparer la séance ? [o/N] " r
  [ "$r" = o ] || exit 1
fi

etape "Remise à zéro"
docker compose -f compute/docker-compose.yml -f demo/calcul.demo.yml down -v >/dev/null 2>&1 || true
docker compose -f docker-compose.yml -f demo/portail.demo.yml down -v >/dev/null 2>&1 || true
rm -f compute/.env

etape "Démarrage des deux machines (demo/demo.sh up)"
demo/demo.sh up >/dev/null
port=$(val PORTAIL_PORT .env); base="http://127.0.0.1:${port:-8080}/atlas"

etape "Données d'exemple"
echo "   7.0.0 : le build mensuel planifié, lancé par Airflow à son premier démarrage"
attendre 7.0.0 verifiee 240
af airflow dags trigger kym_kg --conf '{"numero":"7.1.0","frames":800}' >/dev/null 2>&1
attendre 7.1.0 verifiee 240
af airflow dags trigger kym_kg --conf '{"numero":"7.2.0","frames":800,"corrompre":"sha"}' >/dev/null 2>&1
attendre 7.2.0 rejetee 240

etape "Mise en ligne de 7.0.0 (comme le ferait le mainteneur)"
jar=$(mktemp); trap 'rm -f "$jar"' EXIT
auth="$(val ADMIN_USER .env):$(val ADMIN_PASSWORD .env)"
page=$(curl -fsS -u "$auth" -c "$jar" -b "$jar" "$base/admin/versions")
csrf=$(grep -oE 'name="csrf" value="[0-9a-f]+"' <<<"$page" | head -1 | grep -oE '[0-9a-f]{64}')
id=$(sql "select id from version where numero='7.0.0'")
curl -fsS -o /dev/null -u "$auth" -c "$jar" -b "$jar" --data-urlencode "csrf=$csrf" \
     "$base/admin/versions/$id/en-ligne"
attendre 7.0.0 en_ligne 30

cat <<MSG

$(printf '\033[1mPrêt pour la séance.\033[0m') Ouvrez UNE fenêtre de navigateur NEUVE (navigation privée),
avec ces trois onglets, et connectez-vous AVANT l'arrivée des testeurs :

  1. Portail public       $base/
  2. Console mainteneur   $base/admin/versions
                          utilisateur $(val ADMIN_USER .env)   mot de passe $(val ADMIN_PASSWORD .env)
  3. Airflow (calcul)     http://127.0.0.1:$(val AIRFLOW_PORT compute/.env)/
                          utilisateur admin   mot de passe $(val AIRFLOW_ADMIN_PASSWORD compute/.env)

Puis suivez docs/SCENARIO-SEANCE.md.
MSG
