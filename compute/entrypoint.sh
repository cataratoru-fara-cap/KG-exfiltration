#!/bin/bash
# Writes the UI password, then runs Airflow in standalone mode (api-server,
# scheduler, dag-processor and triggerer in one container: light enough for an
# 8 GB laptop next to the portal).
set -euo pipefail
: "${AIRFLOW_ADMIN_PASSWORD:?AIRFLOW_ADMIN_PASSWORD must be set}"
mkdir -p "$KG_EXPORT_DIR"
python - <<PY
import json, os
with open(os.environ["AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_PASSWORDS_FILE"], "w") as fh:
    json.dump({"admin": os.environ["AIRFLOW_ADMIN_PASSWORD"]}, fh)
PY
chmod 600 "$AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_PASSWORDS_FILE"
exec airflow standalone
