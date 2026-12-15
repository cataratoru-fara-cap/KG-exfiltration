#!/bin/bash
# End-to-end test of the WHOLE production chain on one machine (the demo setup):
#   Airflow kym_kg builds and publishes → kym_kg_mirror uploads → the portal verifies.
# Also: a corrupted build is rejected by the portal, and a send made while the
# portal is down is journaled and delivered once it is back (E13).
#
#   tests/chaine.sh          starts the demo (demo/demo.sh up) if needed
# Uses version numbers 99.x.0, removing them from both sides first.
set -uo pipefail
cd "$(dirname "$0")/.."
ECHECS=0
verifie() { if eval "$1"; then echo "  OK   $2"; else echo "  FAIL $2"; ECHECS=$((ECHECS+1)); fi; }
sql() { docker compose exec -T postgres psql -U portail -d portail -tAc "$1"; }
af() { docker compose -f compute/docker-compose.yml exec -T airflow "$@"; }
attendre_version() {  # numero, wanted statuses (regex), timeout s
  local s=""
  for _ in $(seq $(( $3 / 3 ))); do
    s=$(sql "select statut from version where numero='$1'")
    [[ "$s" =~ ^($2)$ ]] && break; sleep 3
  done
  echo "$s"
}
declencher() { af airflow dags trigger kym_kg --conf "$1" >/dev/null 2>&1; }

demo/demo.sh up >/dev/null || { echo "demo did not start" >&2; exit 2; }
# a clean slate for the 99.x versions on both sides
for id in $(sql "select id from version where numero like '99.%'"); do
  sql "delete from version where id=$id" >/dev/null   # test-only shortcut: a re-upload replaces the graph
done
af bash -c 'rm -rf /opt/airflow/data/kg/99.* ; rm -f /opt/airflow/data/kg/envois_en_echec.jsonl'

echo "### build → publish → mirror → portal"
declencher '{"numero":"99.0.0","frames":300}'
s=$(attendre_version 99.0.0 'verifiee|rejetee' 180)
verifie '[ "$s" = verifiee ]' "99.0.0 built by Airflow, uploaded and verified by the portal ($s)"
verifie '[ "$(sql "select count(*) from fiche f join version v on v.id=f.version_id where v.numero='"'99.0.0'"'")" = 300 ]' \
  "its 300 entries are searchable"

echo "### a corrupted build is rejected by the portal (E2)"
declencher '{"numero":"99.1.0","frames":300,"corrompre":"sha"}'
s=$(attendre_version 99.1.0 'verifiee|rejetee' 180)
verifie '[ "$s" = rejetee ]' "99.1.0 (wrong SHA-256 in its manifest) rejected ($s)"

echo "### portal down during a send (E13)"
demo/demo.sh panne >/dev/null 2>&1
declencher '{"numero":"99.2.0","frames":300}'
for _ in $(seq 40); do af test -s /opt/airflow/data/kg/envois_en_echec.jsonl && break; sleep 3; done
verifie 'af test -s /opt/airflow/data/kg/envois_en_echec.jsonl' "the failed send is journaled"
k=$(af bash -c "airflow dags list-runs kym_kg -o plain 2>/dev/null | grep -m1 -E '^kym_kg ' | awk '{print \$3}'")
verifie '[ "$k" = success ]' "the publication on the compute side still succeeded ($k)"
demo/demo.sh retour >/dev/null 2>&1
s=$(attendre_version 99.2.0 'verifiee|rejetee' 240)
verifie '[ "$s" = verifiee ]' "portal back: the retry delivered 99.2.0 ($s)"
verifie '! af test -s /opt/airflow/data/kg/envois_en_echec.jsonl' "the journal is empty again"

echo
if [ $ECHECS = 0 ]; then echo "CHAIN OK"; else echo "$ECHECS FAILED"; fi
exit $(( ECHECS > 0 ))
