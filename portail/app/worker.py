"""Processus de traitement de la file (E9). Docker Compose en lance deux.

Chacun prend la plus ancienne demande en attente (ORDER BY soumise_le, id …
FOR UPDATE SKIP LOCKED), l'exécute sur la version en ligne et enregistre le
résultat. Il est réveillé par NOTIFY à chaque soumission, et vérifie la file
chaque seconde de toute façon.

    python -m app.worker
"""
from __future__ import annotations

import logging
import os
import signal
import socket
import time

from . import db, file, sparql
from .config import reglages

log = logging.getLogger("worker")
_arret = False


def _stop(*_):
    global _arret
    _arret = True


def traiter(conn, d: dict) -> None:
    r = reglages()
    log.info("demande %s : démarre sur la version %s", d["id"], d["numero_version"])
    try:
        res = sparql.executer(d["texte_sparql"], d["forme"], r.graphe(d["numero_version"]))
    except sparql.DelaiDepasse:
        file.echouer(conn, d, f"Délai de {r.delai_requete_s} s dépassé : la demande a été "
                              "interrompue. Ajoutez des filtres ou une clause LIMIT.")
        log.info("demande %s : délai dépassé", d["id"])
        return
    except sparql.ErreurFuseki as e:
        file.echouer(conn, d, f"Erreur du serveur RDF : {e}")
        log.warning("demande %s : %s", d["id"], e)
        return
    file.terminer(conn, d, res)
    log.info("demande %s : %s lignes%s", d["id"], res.nb_lignes,
             " (tronqué)" if res.tronque else "")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    db.attendre_base()
    db.appliquer_schema()
    nom = f"{socket.gethostname()}:{os.getpid()}"
    log.info("processus de file %s prêt", nom)

    with db.connecter(autocommit=True) as ecoute, db.connecter(autocommit=True) as conn:
        ecoute.execute("LISTEN file_demandes")
        dernier_menage = 0.0
        while not _arret:
            if time.monotonic() - dernier_menage > 30:
                if n := file.liberer_orphelines(conn):
                    log.warning("%s demande(s) orpheline(s) marquée(s) échouée(s)", n)
                dernier_menage = time.monotonic()
            d = file.prendre(conn)
            if d is not None:
                try:
                    traiter(conn, d)
                except Exception as e:  # noqa: BLE001 — la file ne doit jamais s'arrêter
                    log.exception("demande %s", d["id"])
                    file.echouer(conn, d, f"Erreur interne : {type(e).__name__}")
                continue
            # rien à prendre : attendre une soumission (ou 1 s)
            for _ in ecoute.notifies(timeout=1.0, stop_after=1):
                pass
    log.info("processus de file %s arrêté", nom)


if __name__ == "__main__":
    main()
