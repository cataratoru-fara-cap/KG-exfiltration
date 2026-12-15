"""Gestion des versions (E1–E6).

Statuts : recue → verifiee | rejetee ; verifiee → en_ligne → retiree → en_ligne…
Seule une version vérifiée (ou retirée encore chargée) peut être mise en ligne ;
celle en ligne ne peut être supprimée. La mise en ligne et la suppression
vérifient le statut dans la même transaction, sous verrou de la ligne ; l'index
unique partiel `une_seule_version_en_ligne` garantit le reste.
"""
from __future__ import annotations

import logging
import os
import re

import psycopg

from . import db, sparql
from .config import reglages

log = logging.getLogger(__name__)

NUMERO = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")

LIBELLES = {"recue": "reçue", "verifiee": "vérifiée", "rejetee": "rejetée",
            "en_ligne": "en ligne", "retiree": "retirée"}

MSG_SEULE_VERIFIEE = "Seule une version vérifiée peut être mise en ligne."
MSG_SUPPR_EN_LIGNE = ("La version en ligne ne peut être supprimée : mettez d'abord une autre "
                      "version en ligne.")


class RegleRefusee(Exception):
    """Une action interdite par une règle ; le message est montré tel quel."""


def en_ligne(conn: psycopg.Connection) -> dict | None:
    return conn.execute("SELECT * FROM version WHERE statut = 'en_ligne'").fetchone()


def lister(conn: psycopg.Connection, statut: str | None = None) -> list[dict]:
    if statut:
        return conn.execute("SELECT * FROM version WHERE statut = %s ORDER BY recue_le DESC",
                            (statut,)).fetchall()
    return conn.execute("SELECT * FROM version ORDER BY recue_le DESC").fetchall()


def raison_interdite(v: dict) -> dict[str, str | None]:
    """Pour l'interface : pourquoi chaque action est interdite (None = permise)."""
    if v["statut"] == "en_ligne":
        en_ligne_r = "Cette version est déjà en ligne."
    elif v["statut"] in ("verifiee", "retiree") and v["chargee"]:
        en_ligne_r = None
    elif v["statut"] == "retiree":
        en_ligne_r = ("Cette version n'est plus chargée dans Fuseki : supprimez-la, puis "
                      "renvoyez-la depuis la machine de calcul.")
    else:
        en_ligne_r = MSG_SEULE_VERIFIEE
    return {"mettre_en_ligne": en_ligne_r,
            "supprimer": MSG_SUPPR_EN_LIGNE if v["statut"] == "en_ligne" else None}


def mettre_en_ligne(version_id: int) -> dict:
    """E3, E4 : met en ligne une version vérifiée, ou rétablit une version retirée
    encore chargée. La précédente passe à « retirée »."""
    with db.connecter() as c, c.transaction():
        v = c.execute("SELECT * FROM version WHERE id = %s FOR UPDATE", (version_id,)).fetchone()
        if v is None:
            raise RegleRefusee("Version introuvable.")
        if (r := raison_interdite(v)["mettre_en_ligne"]) is not None:
            raise RegleRefusee(r)
        c.execute("UPDATE version SET statut = 'retiree', retiree_le = now() "
                  "WHERE statut = 'en_ligne'")
        c.execute("UPDATE version SET statut = 'en_ligne', en_ligne_le = now(), "
                  "retiree_le = NULL WHERE id = %s", (version_id,))
    log.info("version %s mise en ligne", v["numero"])
    decharger_anciennes()
    return v


def decharger_anciennes() -> None:
    """Garde chargées la version en ligne et la dernière retirée (E4) ; décharge
    les autres versions retirées de Fuseki pour tenir dans le disque."""
    garder = max(reglages().versions_chargees_max - 1, 0)
    with db.connecter() as c:
        anciennes = c.execute(
            "SELECT id, numero FROM version WHERE statut = 'retiree' AND chargee "
            "ORDER BY retiree_le DESC OFFSET %s", (garder,)).fetchall()
        for v in anciennes:
            try:
                sparql.supprimer(v["numero"])
            except sparql.ErreurFuseki as e:
                log.warning("déchargement de %s impossible : %s", v["numero"], e)
                continue
            c.execute("UPDATE version SET chargee = false WHERE id = %s", (v["id"],))
            c.commit()
            log.info("version %s déchargée de Fuseki", v["numero"])


def supprimer(version_id: int) -> dict:
    """E5 : supprime une version qui n'est pas en ligne : son graphe, son fichier
    et sa ligne."""
    with db.connecter() as c, c.transaction():
        try:
            v = c.execute("SELECT * FROM version WHERE id = %s FOR UPDATE NOWAIT",
                          (version_id,)).fetchone()
        except psycopg.errors.LockNotAvailable:
            raise RegleRefusee("La vérification de cette version est en cours : réessayez "
                               "dans un instant.") from None
        if v is None:
            raise RegleRefusee("Version introuvable.")
        if v["statut"] == "en_ligne":
            raise RegleRefusee(MSG_SUPPR_EN_LIGNE)
        if v["chargee"]:
            sparql.supprimer(v["numero"])
        c.execute("DELETE FROM version WHERE id = %s", (version_id,))
        try:
            os.remove(v["fichier"])
        except FileNotFoundError:
            pass
    log.info("version %s supprimée", v["numero"])
    return v


def lire_manifeste(manifeste: dict, numero: str | None) -> dict:
    """Extrait d'un manifeste MemeAtlas (serialize.write_build) ce que le portail
    garde ; lève ValueError s'il est incomplet."""
    try:
        fichier = manifeste["files"]["graph.nt"]
        sha = str(fichier["sha256"]).lower()
        triplets = int(fichier.get("triples", manifeste["counts"]["triples"]))
        build_id = str(manifeste["build_id"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"manifeste incomplet : {e}") from e
    numero = numero or (manifeste.get("stamps") or {}).get("kg_version")
    if not numero or not NUMERO.match(str(numero)):
        raise ValueError("numéro de version absent ou invalide (stamps.kg_version)")
    if not SHA256.match(sha):
        raise ValueError("somme SHA-256 invalide dans le manifeste")
    if triplets <= 0:
        raise ValueError("nombre de triplets invalide dans le manifeste")
    return {"numero": str(numero), "build_id": build_id, "sha256": sha,
            "triplets_annonces": triplets}
