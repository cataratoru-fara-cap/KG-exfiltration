"""La file des demandes (E8–E11) — la règle du devoir 1, section 4.

Les demandes sont servies dans leur ordre d'arrivée (FIFO), deux à la fois,
chacune limitée à 30 s et à 10 000 lignes. Une nouvelle demande n'est acceptée
que si le visiteur (son jeton ou son adresse IP) n'en a pas déjà une en attente
ou en cours, et si la file compte moins de 50 demandes en attente. Une demande
ne peut être modifiée ou annulée que tant qu'elle attend.
"""
from __future__ import annotations

import logging
import os

import psycopg

from . import sparql
from .config import reglages
from .visiteur import Visiteur

log = logging.getLogger(__name__)

VERROU_FILE = 7001      # pg_advisory_xact_lock : insertion (taille de la file)
VERROU_PRISE = 7002     # pg_advisory_xact_lock : prise d'une demande (concurrence)
CONCURRENCE = 2

LIBELLES = {"en_attente": "en attente", "en_cours": "en cours", "terminee": "terminée",
            "echouee": "échouée", "annulee": "annulée"}


class Refus(Exception):
    """Une demande refusée par la règle ; le message est montré tel quel."""


def position(conn: psycopg.Connection, d: dict) -> int | None:
    """Rang dans la file (1 = la prochaine à démarrer), si la demande attend."""
    if d["statut"] != "en_attente":
        return None
    return conn.execute(
        "SELECT count(*) AS n FROM demande WHERE statut = 'en_attente' "
        "AND (soumise_le, id) <= (%s, %s)", (d["soumise_le"], d["id"])).fetchone()["n"]


def etat(conn: psycopg.Connection) -> dict:
    r = conn.execute("SELECT count(*) FILTER (WHERE statut = 'en_attente') AS attente, "
                     "count(*) FILTER (WHERE statut = 'en_cours') AS cours "
                     "FROM demande WHERE statut IN ('en_attente', 'en_cours')").fetchone()
    return {"en_attente": r["attente"], "en_cours": r["cours"],
            "max": reglages().file_max}


def vivante(conn: psycopg.Connection, v: Visiteur) -> dict | None:
    """La demande en attente ou en cours de ce visiteur (jeton ou adresse IP)."""
    return conn.execute(
        "SELECT * FROM demande WHERE statut IN ('en_attente', 'en_cours') "
        "AND (jeton_visiteur = %s OR empreinte_ip = %s) ORDER BY soumise_le LIMIT 1",
        (v.empreinte, v.empreinte_ip)).fetchone()


def _message_deja(conn: psycopg.Connection, d: dict, v: Visiteur) -> str:
    ou = ("en cours d'exécution" if d["statut"] == "en_cours"
          else f"en attente (position {position(conn, d)})")
    if d["jeton_visiteur"] == v.empreinte:
        return f"Refusé : vous avez déjà une demande {ou}."
    return f"Refusé : une demande venant de votre adresse IP est déjà {ou}."


def soumettre(conn: psycopg.Connection, v: Visiteur, texte: str,
              requete_id: int | None = None) -> dict:
    """E8, E10 : valide puis met en file ; lève SparqlInvalide ou Refus."""
    forme = sparql.valider(texte)          # hors transaction : rien n'entre dans la file
    r = reglages()
    try:
        with conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (VERROU_FILE,))
            if (d := vivante(conn, v)) is not None:
                raise Refus(_message_deja(conn, d, v))
            if conn.execute("SELECT 1 FROM version WHERE statut = 'en_ligne'").fetchone() is None:
                raise Refus("Aucune version du graphe n'est en ligne pour le moment.")
            n = conn.execute("SELECT count(*) AS n FROM demande "
                             "WHERE statut = 'en_attente'").fetchone()["n"]
            if n >= r.file_max:
                raise Refus(f"File pleine : {r.file_max} demandes en attente, réessayez dans "
                            "quelques minutes.")
            if requete_id is not None and conn.execute(
                    "SELECT 1 FROM requete WHERE id = %s AND jeton_visiteur = %s",
                    (requete_id, v.empreinte)).fetchone() is None:
                requete_id = None
            return conn.execute(
                "INSERT INTO demande (jeton_visiteur, empreinte_ip, texte_sparql, forme, "
                "requete_id) VALUES (%s, %s, %s, %s, %s) RETURNING *",
                (v.empreinte, v.empreinte_ip, texte, forme, requete_id)).fetchone()
    except psycopg.errors.UniqueViolation:
        # l'index unique partiel, si deux soumissions se croisent malgré tout
        d = vivante(conn, v)
        raise Refus(_message_deja(conn, d, v) if d else
                    "Refusé : vous avez déjà une demande en attente.") from None


def _a_moi(conn: psycopg.Connection, v: Visiteur, demande_id: int) -> dict:
    d = conn.execute("SELECT * FROM demande WHERE id = %s AND jeton_visiteur = %s",
                     (demande_id, v.empreinte)).fetchone()
    if d is None:
        raise Refus("Demande introuvable.")
    return d


def modifier(conn: psycopg.Connection, v: Visiteur, demande_id: int, texte: str) -> dict:
    """E11 : modifie le texte d'une demande qui attend ; elle garde sa place."""
    _a_moi(conn, v, demande_id)
    forme = sparql.valider(texte)
    with conn.transaction():
        d = conn.execute(
            "UPDATE demande SET texte_sparql = %s, forme = %s WHERE id = %s "
            "AND jeton_visiteur = %s AND statut = 'en_attente' RETURNING *",
            (texte, forme, demande_id, v.empreinte)).fetchone()
    if d is None:
        d = _a_moi(conn, v, demande_id)
        raise Refus(f"Cette demande est {LIBELLES[d['statut']]} : elle ne peut plus être "
                    "modifiée.")
    return d


def annuler(conn: psycopg.Connection, v: Visiteur, demande_id: int) -> dict:
    """E11 : annule une demande qui attend ; celles derrière elle avancent d'une place."""
    with conn.transaction():
        d = conn.execute(
            "UPDATE demande SET statut = 'annulee', terminee_le = now() WHERE id = %s "
            "AND jeton_visiteur = %s AND statut = 'en_attente' RETURNING *",
            (demande_id, v.empreinte)).fetchone()
    if d is None:
        d = _a_moi(conn, v, demande_id)
        raise Refus(f"Cette demande est {LIBELLES[d['statut']]} : elle ne peut plus être "
                    "annulée.")
    return d


# --- côté processus de file (worker.py) ---------------------------------------

def prendre(conn: psycopg.Connection) -> dict | None:
    """E9 : prend la plus ancienne demande en attente, s'il y a moins de deux
    demandes en cours, et la passe « en cours » sur la version en ligne."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (VERROU_PRISE,))
        cours = conn.execute("SELECT count(*) AS n FROM demande "
                             "WHERE statut = 'en_cours'").fetchone()["n"]
        if cours >= CONCURRENCE:
            return None
        d = conn.execute(
            "SELECT * FROM demande WHERE statut = 'en_attente' ORDER BY soumise_le, id "
            "LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()
        if d is None:
            return None
        v = conn.execute("SELECT id, numero FROM version WHERE statut = 'en_ligne'").fetchone()
        if v is None:
            return None                      # rien en ligne : la demande attend
        return conn.execute(
            "UPDATE demande SET statut = 'en_cours', commencee_le = clock_timestamp(), "
            "version_id = %s, numero_version = %s WHERE id = %s RETURNING *",
            (v["id"], v["numero"], d["id"])).fetchone()


def chemin_resultat(demande_id: int) -> str:
    return os.path.join(reglages().data_dir, "resultats", f"{demande_id}.json")


def terminer(conn: psycopg.Connection, d: dict, res: sparql.Resultat) -> None:
    chemin = chemin_resultat(d["id"])
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(res.en_json())
    os.replace(chemin + ".tmp", chemin)
    with conn.transaction():
        conn.execute(
            "UPDATE demande SET statut = 'terminee', terminee_le = clock_timestamp(), "
            "duree_ms = (extract(epoch FROM clock_timestamp() - commencee_le) * 1000)::int, "
            "lignes = %s, tronque = %s, fichier_resultat = %s "
            "WHERE id = %s AND statut = 'en_cours'",
            (res.nb_lignes, res.tronque, chemin, d["id"]))


def echouer(conn: psycopg.Connection, d: dict, message: str) -> None:
    with conn.transaction():
        conn.execute(
            "UPDATE demande SET statut = 'echouee', terminee_le = clock_timestamp(), "
            "duree_ms = (extract(epoch FROM clock_timestamp() - commencee_le) * 1000)::int, "
            "message = %s WHERE id = %s AND statut = 'en_cours'", (message, d["id"]))


def liberer_orphelines(conn: psycopg.Connection) -> int:
    """Une demande « en cours » bien après son délai vient d'un processus arrêté."""
    with conn.transaction():
        n = conn.execute(
            "UPDATE demande SET statut = 'echouee', terminee_le = now(), "
            "message = 'Interrompue par un redémarrage du serveur.' "
            "WHERE statut = 'en_cours' AND commencee_le < now() - make_interval(secs => %s)",
            (reglages().delai_requete_s + 60,)).rowcount
    return n
