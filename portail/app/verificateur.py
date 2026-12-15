"""Vérification des versions reçues (E2).

Pour chaque version « reçue » :
  1. la somme SHA-256 calculée à la réception est comparée à celle du manifeste ;
  2. le fichier est chargé dans son graphe nommé de Fuseki ;
  3. le nombre de triplets chargés est comparé à celui du manifeste ;
  4. l'index de recherche (table fiche) est rempli.
Si une étape échoue, la version passe à « rejetée » avec la valeur attendue et la
valeur obtenue, et son graphe est retiré de Fuseki ; sinon à « vérifiée ».

    python -m app.verificateur
"""
from __future__ import annotations

import logging
import signal

import time

import httpx
import psycopg

from . import db, sparql

log = logging.getLogger("verificateur")
_arret = False


def _stop(*_):
    global _arret
    _arret = True


def _n(x: int) -> str:
    return f"{x:,}".replace(",", "\u202f")


def _rejeter(conn, v: dict, raison: str, charges: int | None = None) -> None:
    conn.execute("UPDATE version SET statut = 'rejetee', raison_rejet = %s, "
                  "triplets_charges = %s, chargee = false, verifiee_le = now() WHERE id = %s",
                  (raison, charges, v["id"]))
    log.warning("version %s rejetée : %s", v["numero"], raison)


def _remplir_fiches(conn, v: dict) -> int:
    n = 0
    with conn.cursor() as cur:
        cur.execute("DELETE FROM fiche WHERE version_id = %s", (v["id"],))
        with cur.copy("COPY fiche (version_id, iri, titre, categorie, annee, origine, "
                      "wikidata, wikidata_label, a_propos, etiquettes) FROM STDIN") as cp:
            vus = set()
            for f in sparql.fiches(v["numero"]):
                if f["f"] in vus:
                    continue
                vus.add(f["f"])
                try:
                    annee = int(f["annee"]) if f["annee"] else None
                except ValueError:
                    annee = None
                tags = sorted(t for t in (f.get("tags") or "").split("\x1f") if t)
                cp.write_row((v["id"], f["f"], f["titre"], f["cat"] or None, annee,
                              f["origine"] or None, f["wd"] or None, f["wdlabel"] or None,
                              (f["about"] or "")[:2000] or None, tags))
                n += 1
    return n


def verifier(conn, v: dict) -> None:
    """`conn` tient le verrou de la ligne pendant toute la vérification."""
    if v["sha256_calculee"] != v["sha256"]:
        _rejeter(conn, v, f"Somme SHA-256 différente : attendue {v['sha256']}, obtenue "
                          f"{v['sha256_calculee']}.")
        return
    try:
        sparql.charger(v["numero"], v["fichier"])
        charges = sparql.compter(v["numero"])
    except httpx.TransportError:
        raise                       # Fuseki injoignable : la version reste « reçue »
    except (sparql.ErreurFuseki, OSError, httpx.HTTPError) as e:
        _rejeter(conn, v, f"Chargement impossible : {e}")
        _retirer(v)
        return
    if charges != v["triplets_annonces"]:
        _rejeter(conn, v, f"Nombre de triplets différent : attendu "
                          f"{_n(v['triplets_annonces'])}, obtenu {_n(charges)}.", charges)
        _retirer(v)
        return
    try:
        with conn.transaction():          # point de sauvegarde
            n = _remplir_fiches(conn, v)
    except (httpx.HTTPError, psycopg.Error, KeyError) as e:
        _rejeter(conn, v, f"Index de recherche impossible à construire : {e}", charges)
        _retirer(v)
        return
    conn.execute("UPDATE version SET statut = 'verifiee', triplets_charges = %s, "
                 "chargee = true, verifiee_le = now() WHERE id = %s", (charges, v["id"]))
    log.info("version %s vérifiée : %s triplets, %s fiches", v["numero"], charges, n)


def _retirer(v: dict) -> None:
    try:
        sparql.supprimer(v["numero"])
    except Exception as e:  # noqa: BLE001
        log.warning("graphe de %s non retiré : %s", v["numero"], e)


def une_passe(conn) -> bool:
    with conn.transaction():
        v = conn.execute("SELECT * FROM version WHERE statut = 'recue' ORDER BY recue_le "
                         "LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()
        if v is None:
            return False
        log.info("vérification de la version %s", v["numero"])
        verifier(conn, v)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    db.attendre_base()
    db.appliquer_schema()
    with db.connecter(autocommit=True) as ecoute, db.connecter(autocommit=True) as conn:
        ecoute.execute("LISTEN versions_recues")
        log.info("vérificateur prêt")
        while not _arret:
            try:
                if une_passe(conn):
                    continue
            except httpx.TransportError as e:
                log.warning("Fuseki injoignable (%s) : nouvel essai dans 10 s", e)
                time.sleep(10)
                continue
            for _ in ecoute.notifies(timeout=5.0, stop_after=1):
                pass


if __name__ == "__main__":
    main()
