"""kym_kg (mock) — the monthly MemeAtlas build, as the compute machine runs it.

Stand-in for upstream's real kym_kg DAG (airflow/dags/kym_kg_dag.py), whose
scrape → parse → build → load chain needs infrastructure that no longer exists.
The shape is the same: build the export, verify it, publish it. `publish`
emits the Asset MEMEATLAS_KG, which is what triggers kym_kg_mirror.

Trigger it from the UI ("Trigger Dag w/ config") to choose:
    numero     version number; empty = next minor after the last build (7.0.0 first)
    frames     size of the mock graph (Know Your Meme entries)
    corrompre  "" | "sha" | "triples" — publish a build whose manifest lies, to
               show the portal rejecting it (E2)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime

from airflow.sdk import Asset, Param, dag, task

EXPORTS = os.environ.get("KG_EXPORT_DIR", "/opt/airflow/data/kg")
MEMEATLAS_KG = Asset("memeatlas://kg/published")


def _cle(numero: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", numero))


def _prochain_numero() -> str:
    deja = [d for d in os.listdir(EXPORTS) if re.fullmatch(r"\d+\.\d+\.\d+", d)] \
        if os.path.isdir(EXPORTS) else []
    if not deja:
        return "7.0.0"
    major, minor, _ = _cle(max(deja, key=_cle))
    return f"{major}.{minor + 1}.0"


@dag(
    dag_id="kym_kg",
    schedule="@monthly",
    start_date=datetime(2026, 10, 1),
    catchup=False,
    max_active_runs=1,
    tags=["kg", "mock"],
    params={
        "numero": Param("", type="string", description="vide = version suivante"),
        "frames": Param(800, type="integer", minimum=50, maximum=20000),
        "corrompre": Param("", enum=["", "sha", "triples"],
                           description="publier un manifeste faux (démonstration du rejet)"),
    },
    doc_md=__doc__,
)
def kym_kg():
    @task
    def construire(params: dict | None = None) -> dict:
        """build + write_exports: graph.nt and manifest.json (mock_kg/generate.py)."""
        from mock_kg import generate

        params = params or {}
        numero = params.get("numero") or _prochain_numero()
        dossier = os.path.join(EXPORTS, numero)
        if os.path.exists(os.path.join(dossier, "manifest.json")):
            raise ValueError(f"la version {numero} existe déjà : {dossier}")
        m = generate.ecrire(numero, dossier, frames=int(params.get("frames", 800)),
                            seed=int(datetime.now().timestamp()) % 1000,
                            corrupt=params.get("corrompre") or None)
        print(m["_resume"])
        return {"numero": numero, "dossier": dossier, "build_id": m["build_id"],
                "corrompu": bool(params.get("corrompre"))}

    @task
    def verifier(build: dict) -> dict:
        """The local check upstream's verify task does (file == manifest). A
        deliberately corrupted build is let through, so that the PORTAL rejects it."""
        with open(os.path.join(build["dossier"], "manifest.json"), encoding="utf-8") as fh:
            m = json.load(fh)
        h, lignes = hashlib.sha256(), 0
        with open(os.path.join(build["dossier"], "graph.nt"), "rb") as fh:
            for ligne in fh:
                h.update(ligne)
                lignes += 1
        ok = (h.hexdigest() == m["files"]["graph.nt"]["sha256"]
              and lignes == m["counts"]["triples"])
        print(f"{build['numero']}: {lignes} triples, sha256 {h.hexdigest()[:16]}… "
              f"{'conforme' if ok else 'NON conforme'} au manifeste")
        if not ok and not build["corrompu"]:
            raise ValueError("le fichier ne correspond pas au manifeste")
        return build

    @task(outlets=[MEMEATLAS_KG])
    def publish(build: dict) -> dict:
        """Make this build the current one, and emit the Asset that triggers the mirror."""
        pointeur = os.path.join(EXPORTS, "current")
        with open(pointeur + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(build["numero"])
        os.replace(pointeur + ".tmp", pointeur)
        print(f"version {build['numero']} publiée sur la machine de calcul")
        return build

    publish(verifier(construire()))


kym_kg()
