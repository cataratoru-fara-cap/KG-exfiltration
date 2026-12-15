#!/bin/sh
# Writes an env file (default: .env) from .env.example with fresh random secrets.
#   ./genere-env.sh [TARGET]
set -eu
cd "$(dirname "$0")"
cible=${1:-.env}
[ -e "$cible" ] && { echo "$cible exists; remove it first" >&2; exit 1; }
r() { python3 -c 'import secrets; print(secrets.token_urlsafe(32))'; }
mkdir -p "$(dirname "$cible")"
sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(r)|" \
    -e "s|^FUSEKI_ADMIN_PASSWORD=.*|FUSEKI_ADMIN_PASSWORD=$(r)|" \
    -e "s|^PUBLISH_TOKEN=.*|PUBLISH_TOKEN=$(r)|" \
    -e "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=$(r)|" \
    -e "s|^SECRET=.*|SECRET=$(r)$(r)|" .env.example > "$cible"
chmod 600 "$cible"
echo "wrote $cible (admin user: $(grep ^ADMIN_USER= "$cible" | cut -d= -f2))"
