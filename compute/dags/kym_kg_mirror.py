"""kym_kg_mirror — send each published MemeAtlas build to the public portal (E1, E13).

Scheduled on the Asset that kym_kg's `publish` task emits, so it runs after
every publication, as a separate DAG: a failed send never fails or rolls back
the publication on the compute machine (E13). The connection goes OUT from the
compute machine, over HTTPS; nothing connects in.

A failed send is journaled (KG_EXPORT_DIR/envois_en_echec.jsonl) and the task
is retried; each run first retries what the journal holds.

Settings (Airflow Variables, or the env vars AIRFLOW_VAR_PORTAIL_URL / AIRFLOW_VAR_PUBLISH_TOKEN):
    PORTAIL_URL     e.g. https://meme4.science/atlas
    PUBLISH_TOKEN   the portal's publish token

In upstream AeroSemanticParser: copy this file and sender/envoyer.py (as
modules/portail/envoyer.py, adjusting the import below), and add
`outlets=[Asset("memeatlas://kg/published")]` to kym_kg's `publish` task.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.sdk import Asset, Variable, dag, task

EXPORTS = os.environ.get("KG_EXPORT_DIR", "/opt/airflow/data/kg")
MEMEATLAS_KG = Asset("memeatlas://kg/published")


@dag(
    dag_id="kym_kg_mirror",
    schedule=[MEMEATLAS_KG],
    start_date=datetime(2026, 10, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": int(os.environ.get("MIRROR_RETRIES", "3")),
                  "retry_delay": timedelta(seconds=int(os.environ.get("MIRROR_RETRY_S", "60")))},
    tags=["kg", "portail"],
    doc_md=__doc__,
)
def kym_kg_mirror():
    @task
    def envoyer_au_portail() -> dict:
        from sender import envoyer as env

        url = Variable.get("PORTAIL_URL")
        jeton = Variable.get("PUBLISH_TOKEN")
        journal = os.path.join(EXPORTS, "envois_en_echec.jsonl")

        if os.path.exists(journal) and os.path.getsize(journal):
            print("envois en échec à relancer d'abord :")
            env.relancer(journal, jeton, url)

        with open(os.path.join(EXPORTS, "current"), encoding="utf-8") as fh:
            numero = fh.read().strip()
        dossier = os.path.join(EXPORTS, numero)
        print(f"envoi de la version {numero} à {url}")
        try:
            etat = env.envoyer(dossier, url, jeton, numero, progression=False)
        except env.EnvoiEchoue as e:
            env.journaliser(journal, dossier, numero, url, str(e))
            print(f"échec, consigné dans {journal} : {e}")
            raise
        print(f"le portail a reçu {etat['numero']} : statut « {etat['statut']} »"
              + (" (déjà reçue)" if etat.get("deja_recue") else ""))
        return etat

    envoyer_au_portail()


kym_kg_mirror()
