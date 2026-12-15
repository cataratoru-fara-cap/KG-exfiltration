#!/bin/bash
# End-to-end tests of the portal (E1–E13) against the running Docker Compose stack.
#
#   tests/run.sh            needs a stack with NO versions yet
#   tests/run.sh --fresh    first runs `docker compose down -v` (deletes ALL portal data)
#
# Host requirements: Docker Compose, and a python3 with httpx (or set PYTHON=...).
set -uo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
URL=${PORTAIL_URL:-http://127.0.0.1:8080/atlas}
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
ECHECS=0
etape() { printf '\n### %s\n' "$*"; }
verifie() { if eval "$1"; then echo "  OK   $2"; else echo "  FAIL $2"; ECHECS=$((ECHECS+1)); fi; }
sql() { docker compose exec -T postgres psql -U portail -d portail -tAc "$1"; }

$PY -c 'import httpx' 2>/dev/null || { echo "python3 with httpx needed (PYTHON=...)" >&2; exit 2; }
[ -f .env ] || { echo "no .env: run ./genere-env.sh first" >&2; exit 2; }
set -a; . ./.env; set +a

if [ "${1:-}" = "--fresh" ]; then
  docker compose down -v >/dev/null 2>&1
fi
docker compose up -d --build --wait >/dev/null 2>&1 || { echo "the stack did not start" >&2; exit 2; }
if [ "$(sql 'select count(*) from version')" != 0 ]; then
  echo "the portal already holds versions; rerun with --fresh (deletes all portal data)" >&2
  exit 2
fi

etape "Mock versions"
$PY mock_kg/generate.py --out "$TMP" --numero 7.1.0 --frames 700
$PY mock_kg/generate.py --out "$TMP" --numero 7.2.0
$PY mock_kg/generate.py --out "$TMP" --numero 7.3.0 --corrupt sha
$PY mock_kg/generate.py --out "$TMP" --numero 7.3.1 --corrupt triples
$PY mock_kg/generate.py --out "$TMP" --numero 7.4.0 --frames 900
envoyer() { $PY sender/envoyer.py "$TMP/$1" --url "$URL" --journal "$TMP/journal.jsonl" "${@:2}"; }

etape "E1 receive"
envoyer 7.1.0 --token wrong-token-wrong-token-wrong >/dev/null 2>&1
verifie '[ $? -ne 0 ] && [ "$(sql "select count(*) from version")" = 0 ]' \
  "invalid token: refused, nothing recorded"
for n in 7.1.0 7.2.0 7.3.0 7.3.1; do
  envoyer $n --token "$PUBLISH_TOKEN" >/dev/null 2>&1
  verifie '[ "$(sql "select statut from version where numero='"'$n'"'")" != "" ]' "$n received"
done
rm -f "$TMP/journal.jsonl"

etape "E2 verify"
for _ in $(seq 60); do [ "$(sql "select count(*) from version where statut='recue'")" = 0 ] && break; sleep 1; done
verifie '[ "$(sql "select string_agg(numero||'"'='"'||statut, '"','"' order by numero) from version")" = "7.1.0=verifiee,7.2.0=verifiee,7.3.0=rejetee,7.3.1=rejetee" ]' \
  "good versions verified, corrupted ones rejected"
verifie '[ "$(sql "select count(*) from version where statut='"'rejetee'"' and raison_rejet like '"'%attendu%obtenu%'"'")" = 2 ]' \
  "each rejection gives the expected and the obtained value"

etape "E3–E6 versions (through nginx)"
$PY tests/e2e_versions.py || ECHECS=$((ECHECS+1))

etape "E7–E12 public access"
docker compose cp tests/e2e_public.py app:/tmp/e2e_public.py >/dev/null 2>&1
for s in e7 e8 e9 e10 e12; do
  docker compose exec -T app python /tmp/e2e_public.py $s || ECHECS=$((ECHECS+1))
done
docker compose stop worker >/dev/null 2>&1
docker compose exec -T app python /tmp/e2e_public.py e10-plein || ECHECS=$((ECHECS+1))
docker compose start worker >/dev/null 2>&1
for _ in $(seq 60); do [ "$(sql "select count(*) from demande where statut in ('en_attente','en_cours')")" = 0 ] && break; sleep 1; done
docker compose exec -T app python /tmp/e2e_public.py e11-demarree || ECHECS=$((ECHECS+1))

etape "E13 a failed send is journaled and retried"
docker compose stop nginx >/dev/null 2>&1
envoyer 7.4.0 --token "$PUBLISH_TOKEN" >/dev/null 2>&1
verifie '[ $? -ne 0 ] && [ "$(wc -l < "$TMP/journal.jsonl")" = 1 ]' "portal down: send fails and is journaled"
docker compose start nginx >/dev/null 2>&1; sleep 2
$PY sender/envoyer.py --relancer --url "$URL" --token "$PUBLISH_TOKEN" --journal "$TMP/journal.jsonl" >/dev/null 2>&1
verifie '[ $? -eq 0 ] && [ ! -s "$TMP/journal.jsonl" ] && [ "$(sql "select count(*) from version where numero='"'7.4.0'"'")" = 1 ]' \
  "portal back: --relancer delivers it and empties the journal"

echo
if [ $ECHECS = 0 ]; then echo "ALL PASSED"; else echo "$ECHECS FAILED"; fi
exit $(( ECHECS > 0 ))
