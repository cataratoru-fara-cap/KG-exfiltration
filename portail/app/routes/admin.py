"""Console des versions, côté mainteneur (E3–E6), protégée par HTTP Basic.
Les formulaires portent aussi le jeton CSRF du visiteur : le navigateur renvoie
de lui-même l'authentification Basic, elle ne suffit donc pas à prouver
l'intention."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from .. import db, file, sparql, versions
from ..config import reglages
from ..rendu import page
from ..visiteur import Visiteur, verifier_csrf, visiteur

basic = HTTPBasic(realm="MemeAtlas - mainteneur")


def mainteneur(cred: HTTPBasicCredentials = Depends(basic)) -> str:
    r = reglages()
    ok = (hmac.compare_digest(cred.username.encode(), r.admin_user.encode())
          & hmac.compare_digest(cred.password.encode(), r.admin_password.encode()))
    if not ok:
        raise HTTPException(401, "Identifiants incorrects.",
                            headers={"WWW-Authenticate": 'Basic realm="MemeAtlas - mainteneur"'})
    return cred.username


router = APIRouter(prefix="/admin", dependencies=[Depends(mainteneur)])

MESSAGES = {"en_ligne": "Version {n} mise en ligne : la console l'interroge dès la "
                        "prochaine demande.",
            "supprimee": "Version {n} supprimée, ainsi que son fichier."}


@router.get("/")
def accueil(request: Request):
    return RedirectResponse(request.url_for("liste_versions"), status_code=303)


@router.get("/versions")
def liste_versions(request: Request, statut: str = Query(""), ok: str = "", n: str = "",
                   erreur: str = "", _v: Visiteur = Depends(visiteur)):
    statut = statut if statut in versions.LIBELLES else ""
    with db.pool().connection() as c:
        liste = versions.lister(c, statut or None)
        etat = file.etat(c)
        demandes = c.execute(
            "SELECT id, statut, forme, soumise_le, commencee_le, numero_version FROM demande "
            "WHERE statut IN ('en_attente', 'en_cours') ORDER BY soumise_le, id LIMIT 60"
        ).fetchall()
    message = MESSAGES[ok].format(n=n[:40]) if ok in MESSAGES else None
    return page(request, "admin_versions.html", onglet="admin", versions=liste,
                statut=statut, libelles=versions.LIBELLES, message=message,
                erreur=erreur[:300] or None, etat=etat, demandes=demandes,
                raisons={v["id"]: versions.raison_interdite(v) for v in liste})


def _retour(request: Request, **params):
    return RedirectResponse(
        request.url_for("liste_versions").include_query_params(**params), status_code=303)


@router.post("/versions/{version_id}/en-ligne")
def mettre_en_ligne(request: Request, version_id: int, csrf: str = Form(""),
                    v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    try:
        ver = versions.mettre_en_ligne(version_id)
    except versions.RegleRefusee as e:
        return _retour(request, erreur=str(e))
    return _retour(request, ok="en_ligne", n=ver["numero"])


@router.post("/versions/{version_id}/supprimer")
def supprimer(request: Request, version_id: int, csrf: str = Form(""),
              v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    try:
        ver = versions.supprimer(version_id)
    except versions.RegleRefusee as e:
        return _retour(request, erreur=str(e))
    except sparql.ErreurFuseki as e:
        return _retour(request, erreur=f"Fuseki a refusé la suppression : {e}")
    return _retour(request, ok="supprimee", n=ver["numero"])
