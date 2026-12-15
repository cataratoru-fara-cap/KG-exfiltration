#!/bin/sh
# Writes .env from .env.example with fresh random secrets.
set -eu
cd "$(dirname "$0")"
[ -e .env ] && { echo ".env exists; remove it first" >&2; exit 1; }
r() { python3 -c 'import secrets; print(secrets.token_urlsafe(32))'; }
sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(r)|" \
    -e "s|^FUSEKI_ADMIN_PASSWORD=.*|FUSEKI_ADMIN_PASSWORD=$(r)|" \
    -e "s|^PUBLISH_TOKEN=.*|PUBLISH_TOKEN=$(r)|" \
    -e "s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=$(r)|" \
    -e "s|^SECRET=.*|SECRET=$(r)$(r)|" .env.example > .env
chmod 600 .env
echo "wrote .env (admin user: $(grep ^ADMIN_USER= .env | cut -d= -f2))"
