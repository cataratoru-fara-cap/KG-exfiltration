"""Réception des versions envoyées par la machine de calcul (E1) : le seul
chemin d'écriture, authentifié par le jeton de publication.

    PUT /api/versions/{numero}
        Authorization: Bearer <PUBLISH_TOKEN>
        X-Manifeste:   <manifest.json en base64url>
        Content-Type:  application/n-triples
        <le fichier graph.nt>

    GET /api/versions/{numero}       état d'une version (même jeton)

Le jeton est vérifié avant de lire le corps : avec un jeton invalide, rien
n'est écrit. Le fichier est écrit au fil de l'eau, sa somme SHA-256 et sa
taille calculées au passage.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import uuid

import anyio
import psycopg
from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import db, versions
from ..config import reglages

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)


def _verifier_jeton(authorization: str | None) -> None:
    attendu = f"Bearer {reglages().publish_token}"
    if not authorization or not hmac.compare_digest(authorization.encode(), attendu.encode()):
        raise HTTPException(401, "jeton de publication invalide",
                            headers={"WWW-Authenticate": "Bearer"})


def _etat(v: dict) -> dict:
    return {"numero": v["numero"], "statut": v["statut"], "build_id": v["build_id"],
            "taille_octets": v["taille_octets"], "sha256": v["sha256"],
            "triplets_annonces": v["triplets_annonces"],
            "triplets_charges": v["triplets_charges"], "raison_rejet": v["raison_rejet"],
            "recue_le": v["recue_le"].isoformat()}


@router.put("/versions/{numero}")
async def recevoir(numero: str, request: Request,
                   authorization: str | None = Header(None),
                   x_manifeste: str | None = Header(None)):
    _verifier_jeton(authorization)
    if not versions.NUMERO.match(numero):
        raise HTTPException(422, "numéro de version invalide")
    try:
        manifeste = json.loads(base64.urlsafe_b64decode(x_manifeste or ""))
        infos = versions.lire_manifeste(manifeste, numero)
    except (binascii.Error, ValueError, UnicodeDecodeError) as e:
        raise HTTPException(422, f"manifeste illisible : {e}") from None

    with db.pool().connection() as c:
        if c.execute("SELECT 1 FROM version WHERE numero = %s", (numero,)).fetchone():
            raise HTTPException(409, f"la version {numero} a déjà été reçue")

    dossier = os.path.join(reglages().data_dir, "versions")
    os.makedirs(dossier, exist_ok=True)
    jeton_fichier = uuid.uuid4().hex[:12]
    partiel = os.path.join(dossier, f".partiel-{jeton_fichier}")
    final = os.path.join(dossier, f"{numero}-{jeton_fichier}.nt")
    h, taille = hashlib.sha256(), 0
    try:
        async with await anyio.open_file(partiel, "wb") as fh:
            async for morceau in request.stream():
                h.update(morceau)
                taille += len(morceau)
                await fh.write(morceau)
        if taille == 0:
            raise HTTPException(422, "fichier du graphe vide")
        os.replace(partiel, final)
        with db.pool().connection() as c:
            v = c.execute(
                "INSERT INTO version (numero, build_id, sha256, sha256_calculee, taille_octets, "
                "triplets_annonces, fichier, manifeste) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                "RETURNING *",
                (numero, infos["build_id"], infos["sha256"], h.hexdigest(), taille,
                 infos["triplets_annonces"], final, json.dumps(manifeste))).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, f"la version {numero} a déjà été reçue") from None
    except BaseException:
        for p in (partiel, final):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass
        raise
    log.info("version %s reçue : %s octets", numero, taille)
    return JSONResponse(_etat(v), status_code=201)


@router.get("/versions/{numero}")
def etat(numero: str, authorization: str | None = Header(None)):
    _verifier_jeton(authorization)
    with db.pool().connection() as c:
        v = c.execute("SELECT * FROM version WHERE numero = %s", (numero,)).fetchone()
    if v is None:
        raise HTTPException(404, "version inconnue")
    return _etat(v)
