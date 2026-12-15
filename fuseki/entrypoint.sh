#!/bin/sh
# Render the config and the Shiro file (the write user's password comes from the
# environment), then start Fuseki.
set -eu
: "${FUSEKI_ADMIN_PASSWORD:?FUSEKI_ADMIN_PASSWORD must be set}"
: "${FUSEKI_QUERY_TIMEOUT_MS:=30000}"
export FUSEKI_QUERY_TIMEOUT_MS
mkdir -p "$FUSEKI_BASE"
envsubst '${FUSEKI_QUERY_TIMEOUT_MS}' < /opt/fuseki/config.ttl.tmpl > "$FUSEKI_BASE/config.ttl"
envsubst '${FUSEKI_ADMIN_PASSWORD}' < /opt/fuseki/shiro.ini.tmpl > "$FUSEKI_BASE/shiro.ini"
chmod 600 "$FUSEKI_BASE/shiro.ini"
exec java $JVM_ARGS -jar /opt/fuseki/fuseki-server.jar --config="$FUSEKI_BASE/config.ttl"
