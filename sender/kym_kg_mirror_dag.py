"""kym_kg_mirror — send each published MemeAtlas build to the public portal.

Drop-in DAG for upstream AeroSemanticParser (airflow/dags/), together with
envoyer.py copied to airflow/dags/modules/portail/envoyer.py.

- Runs after kym_kg publishes (ExternalTaskSensor on its `publish` task), so a
  failure here can never fail or roll back the publication (E13).
- The connection goes out from the compute machine; nothing connects in.
- On failure the send is journaled; the next run retries the journal first.

Airflow Variables / env:
    PORTAIL_URL      https://meme4.science/atlas
    PUBLISH_TOKEN    the portal's publish token (store it as a secret Variable)
    KG_EXPORT_DIR    where kym_kg writes build directories (default /opt/airflow/data/kg)
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.decorators import dag, task
from airflow.models import Variable
from airflow.sensors.external_task import ExternalTaskSensor


@dag(
    dag_id="kym_kg_mirror",
    schedule="@monthly",                 # same cadence as kym_kg
    start_date=datetime(2026, 10, 1),
    catchup=False,
    default_args={"retries": 3, "retry_delay": timedelta(minutes=30)},
    tags=["kg", "portail"],
)
def kym_kg_mirror():
    attendre = ExternalTaskSensor(
        task_id="attendre_publication",
        external_dag_id="kym_kg",
        external_task_id="publish",
        mode="reschedule",
        timeout=60 * 60 * 24,
        poke_interval=600,
        check_existence=True,
    )

    @task
    def envoyer_derniere_version() -> dict:
        from modules.portail import envoyer as env

        url = Variable.get("PORTAIL_URL", default_var=os.environ.get("PORTAIL_URL"))
        jeton = Variable.get("PUBLISH_TOKEN", default_var=os.environ.get("PUBLISH_TOKEN"))
        racine = os.environ.get("KG_EXPORT_DIR", "/opt/airflow/data/kg")
        journal = os.path.join(racine, "envois_en_echec.jsonl")

        env.relancer(journal, jeton, url)                    # earlier failures first
        builds = sorted(d for d in os.listdir(racine)
                        if os.path.isfile(os.path.join(racine, d, "manifest.json")))
        if not builds:
            raise RuntimeError(f"no build in {racine}")
        dossier = os.path.join(racine, builds[-1])
        try:
            return env.envoyer(dossier, url, jeton, progression=False)
        except env.EnvoiEchoue as e:
            env.journaliser(journal, dossier, None, url, str(e))
            raise

    attendre >> envoyer_derniere_version()


kym_kg_mirror()
