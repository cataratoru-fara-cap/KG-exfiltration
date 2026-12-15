# The compute machine, as far as the demo needs it: Airflow 3.2.2 (upstream's
# version) with the mock kym_kg DAG and the kym_kg_mirror sender.
# Build context: the repository root.
FROM apache/airflow:3.2.2

ENV PYTHONPATH=/opt/memeatlas \
    KG_EXPORT_DIR=/opt/airflow/data/kg \
    AIRFLOW__CORE__LOAD_EXAMPLES=False \
    AIRFLOW__CORE__DAGS_ARE_PAUSED_AT_CREATION=False \
    AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_USERS=admin:admin \
    AIRFLOW__CORE__SIMPLE_AUTH_MANAGER_PASSWORDS_FILE=/opt/airflow/data/passwords.json \
    AIRFLOW__DAG_PROCESSOR__REFRESH_INTERVAL=30 \
    AIRFLOW__DATABASE__SQL_ALCHEMY_CONN=sqlite:////opt/airflow/data/airflow.db \
    AIRFLOW__LOGGING__BASE_LOG_FOLDER=/opt/airflow/data/logs
# The database and the logs live in the volume (/opt/airflow/data): recreating
# the container must not lose the run history, or the scheduler would replay
# this month's build.

COPY --chown=airflow:root mock_kg/generate.py /opt/memeatlas/mock_kg/generate.py
COPY --chown=airflow:root sender/envoyer.py /opt/memeatlas/sender/envoyer.py
COPY --chown=airflow:root compute/dags/ /opt/airflow/dags/
COPY --chown=airflow:root compute/entrypoint.sh /opt/memeatlas/entrypoint.sh

USER root
RUN mkdir -p /opt/airflow/data/kg && chown -R airflow:root /opt/airflow/data \
    && chmod +x /opt/memeatlas/entrypoint.sh
USER airflow
EXPOSE 8080
CMD ["bash", "/opt/memeatlas/entrypoint.sh"]
