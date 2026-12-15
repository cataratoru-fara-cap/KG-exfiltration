#!/usr/bin/env python3
"""Envoi d'une version de MemeAtlas au portail public (E1, E13).

Runs on the compute machine. The connection goes OUT from it, over HTTPS; the
portal never connects to the compute machine. Reads a build directory written by
upstream's modules/kg/serialize.write_build (graph.nt + manifest.json) and streams
graph.nt to the portal with the manifest in a header.

    python envoyer.py BUILD_DIR --url https://meme4.science/atlas --token "$PUBLISH_TOKEN"
    python envoyer.py BUILD_DIR --numero 7.2.0 ...       # if the manifest has no stamps.kg_version
    python envoyer.py --relancer --url ... --token ...   # retry every send logged as failed

A failed send is appended to the journal (envois_en_echec.jsonl, next to this
script unless --journal is given) and the exit code is non-zero; the monthly
publication on the compute machine is not affected (E13).

Depends only on httpx (already in the Airflow image).
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from datetime import datetime, timezone

import httpx

JOURNAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "envois_en_echec.jsonl")
MORCEAU = 1 << 20


class EnvoiEchoue(Exception):
    pass


def _lire_par_morceaux(chemin: str, total: int, progression: bool):
    envoye, dernier = 0, 0.0
    with open(chemin, "rb") as fh:
        while morceau := fh.read(MORCEAU):
            envoye += len(morceau)
            if progression and time.monotonic() - dernier > 2:
                print(f"  {envoye / total:6.1%} ({envoye >> 20} Mo)", file=sys.stderr)
                dernier = time.monotonic()
            yield morceau


def envoyer(dossier: str, url: str, jeton: str, numero: str | None = None,
            progression: bool = True, timeout: float = 3600) -> dict:
    """Envoie la version du dossier ; renvoie l'état de la version côté portail.
    Lève EnvoiEchoue (une version déjà reçue n'est pas un échec)."""
    with open(os.path.join(dossier, "manifest.json"), encoding="utf-8") as fh:
        manifeste = json.load(fh)
    numero = numero or (manifeste.get("stamps") or {}).get("kg_version")
    if not numero:
        raise EnvoiEchoue("numéro de version absent : passez --numero")
    chemin = os.path.join(dossier, manifeste["files"]["graph.nt"]["path"])
    total = os.path.getsize(chemin)
    entete = base64.urlsafe_b64encode(
        json.dumps(manifeste, separators=(",", ":")).encode()).decode()
    cible = f"{url.rstrip('/')}/api/versions/{numero}"
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=30)) as c:
            rep = c.put(cible, content=_lire_par_morceaux(chemin, total, progression),
                        headers={"Authorization": f"Bearer {jeton}", "X-Manifeste": entete,
                                 "Content-Type": "application/n-triples",
                                 "Content-Length": str(total)})
            if rep.status_code == 409:
                etat = c.get(cible, headers={"Authorization": f"Bearer {jeton}"})
                if etat.status_code == 200:
                    return {**etat.json(), "deja_recue": True}
    except httpx.HTTPError as e:
        raise EnvoiEchoue(f"{type(e).__name__}: {e}") from e
    if rep.status_code != 201:
        raise EnvoiEchoue(f"HTTP {rep.status_code}: {rep.text[:300]}")
    return rep.json()


def journaliser(journal: str, dossier: str, numero: str | None, url: str, erreur: str) -> None:
    with open(journal, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"dossier": os.path.abspath(dossier), "numero": numero, "url": url,
                             "erreur": erreur,
                             "le": datetime.now(timezone.utc).isoformat()}) + "\n")


def relancer(journal: str, jeton: str, url: str | None) -> int:
    """Relance chaque envoi du journal ; garde ceux qui échouent encore."""
    if not os.path.exists(journal):
        print("aucun envoi en échec")
        return 0
    with open(journal, encoding="utf-8") as fh:
        entrees = [json.loads(ln) for ln in fh if ln.strip()]
    vus, restants = set(), []
    for e in entrees:
        cle = (e["dossier"], e.get("numero"))
        if cle in vus:
            continue
        vus.add(cle)
        try:
            etat = envoyer(e["dossier"], url or e["url"], jeton, e.get("numero"))
            print(f"{e['dossier']} : {etat['numero']} {etat['statut']}"
                  + (" (déjà reçue)" if etat.get("deja_recue") else ""))
        except (EnvoiEchoue, OSError, KeyError, ValueError) as err:
            print(f"{e['dossier']} : échec encore — {err}", file=sys.stderr)
            restants.append({**e, "erreur": str(err),
                             "le": datetime.now(timezone.utc).isoformat()})
    with open(journal + ".tmp", "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(e) + "\n" for e in restants)
    os.replace(journal + ".tmp", journal)
    return 1 if restants else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dossier", nargs="?", help="build directory (graph.nt, manifest.json)")
    ap.add_argument("--url", default=os.environ.get("PORTAIL_URL"),
                    help="portal base URL, e.g. https://meme4.science/atlas (env PORTAIL_URL)")
    ap.add_argument("--token", default=os.environ.get("PUBLISH_TOKEN"),
                    help="publish token (env PUBLISH_TOKEN)")
    ap.add_argument("--numero", help="version number (default: manifest stamps.kg_version)")
    ap.add_argument("--journal", default=JOURNAL, help="failed-send journal")
    ap.add_argument("--relancer", action="store_true", help="retry the logged failed sends")
    args = ap.parse_args()
    if not args.token:
        ap.error("--token or PUBLISH_TOKEN is required")
    if args.relancer:
        return relancer(args.journal, args.token, args.url)
    if not args.dossier or not args.url:
        ap.error("BUILD_DIR and --url are required")
    try:
        etat = envoyer(args.dossier, args.url, args.token, args.numero)
    except (EnvoiEchoue, OSError, KeyError, ValueError) as e:
        journaliser(args.journal, args.dossier, args.numero, args.url, str(e))
        print(f"échec de l'envoi : {e}\n(consigné dans {args.journal} ; relancez avec "
              "--relancer)", file=sys.stderr)
        return 1
    print(json.dumps(etat, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
