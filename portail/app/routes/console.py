"""La console SPARQL et les demandes (E8–E11).

    POST /demandes                     soumettre (htmx : renvoie le panneau de la demande)
    GET  /demandes/{id}                le panneau, rafraîchi toutes les 2 s tant qu'elle vit
    POST /demandes/{id}/modifier       tant qu'elle attend (E11)
    POST /demandes/{id}/annuler        tant qu'elle attend (E11)
    GET  /demandes/{id}/resultat.csv|json
"""
from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import Response

from .. import db, file, sparql
from ..rendu import PROLOGUE, fragment, page
from ..visiteur import Visiteur, verifier_csrf, visiteur

router = APIRouter()
AFFICHEES = 1000            # lignes montrées dans la page ; le reste au téléchargement

EXEMPLES = [
    ("Mèmes avec un shiba",
     "SELECT ?f ?titre WHERE {\n  ?f m4s:title ?titre ;\n     m4s:tag \"shiba\" .\n}\n"
     "LIMIT 100"),
    ("Mèmes qui montrent Bob l'éponge (IMKG, question 1)",
     "SELECT (COUNT(DISTINCT ?h) AS ?memes) WHERE {\n  ?h m4s:fromImage wd:Q83279 ;\n"
     "     a kym:Meme .\n}"),
    ("Les personnes les plus « mémables » (IMKG, question 2)",
     "SELECT ?personne ?nom (COUNT(DISTINCT ?h) AS ?memes) WHERE {\n"
     "  ?h m4s:fromImage ?personne ; a kym:Meme .\n  ?personne wdt:P31 wd:Q5 ;\n"
     "            rdfs:label ?nom .\n}\nGROUP BY ?personne ?nom\nORDER BY DESC(?memes)\nLIMIT 20"),
    ("Citations annotées (RDF-star)",
     "SELECT ?f ?url ?citation WHERE {\n  << ?f mk:citesExternal ?url >> mk:citationText "
     "?citation .\n}\nLIMIT 50"),
    ("La série de Doge",
     "SELECT ?f ?titre ?annee WHERE {\n  ?f skos:broader kym:doge ;\n     m4s:title ?titre ;\n"
     "     m4s:year ?annee .\n}\nORDER BY ?annee"),
    ("Mèmes par année",
     "SELECT ?annee (COUNT(?f) AS ?n) WHERE {\n  ?f a kym:Meme ; m4s:year ?annee .\n}\n"
     "GROUP BY ?annee\nORDER BY ?annee"),
]
EXEMPLES = [(t, PROLOGUE + "\n" + q) for t, q in EXEMPLES]


def _resultat(d: dict) -> dict | None:
    if d["statut"] != "terminee" or not d["fichier_resultat"]:
        return None
    try:
        with open(d["fichier_resultat"], encoding="utf-8") as fh:
            return json.load(fh)
    except OSError:
        return None


def _panneau(request: Request, d: dict, message: str | None = None,
             erreur: str | None = None, edition: bool = False):
    with db.pool().connection() as c:
        pos = file.position(c, d)
        etat = file.etat(c)
    res = _resultat(d)
    return fragment(request, "_demande.html", d=d, position=pos, etat=etat, res=res,
                    affichees=AFFICHEES, message=message, erreur=erreur, edition=edition)


def _refus(request: Request, message: str, texte: str = "", ligne=None, colonne=None):
    return fragment(request, "_refus.html", message=message, ligne=ligne, colonne=colonne)


def _ma_demande(v: Visiteur, demande_id: int) -> dict:
    with db.pool().connection() as c:
        d = c.execute("SELECT * FROM demande WHERE id = %s AND jeton_visiteur = %s",
                      (demande_id, v.empreinte)).fetchone()
    if d is None:
        raise HTTPException(404, "Demande introuvable.")
    return d


@router.get("/console")
def console(request: Request, requete: int | None = Query(None),
            exemple: int | None = Query(None), texte: str | None = Query(None, max_length=20000),
            v: Visiteur = Depends(visiteur)):
    requete_id, titre = None, None
    with db.pool().connection() as c:
        vivante = None if v.nouveau else file.vivante(c, v)
        if vivante is not None and vivante["jeton_visiteur"] != v.empreinte:
            vivante = None                           # même IP, autre navigateur
        if requete is not None:
            r = c.execute("SELECT * FROM requete WHERE id = %s AND jeton_visiteur = %s",
                          (requete, v.empreinte)).fetchone()
            if r:
                texte, requete_id, titre = r["texte_sparql"], r["id"], r["titre"]
    if texte is None and exemple is not None and 0 <= exemple < len(EXEMPLES):
        texte = EXEMPLES[exemple][1]
    if texte is None:
        texte = EXEMPLES[0][1]
    return page(request, "console.html", onglet="console", texte=texte, exemples=EXEMPLES,
                requete_id=requete_id, titre_requete=titre, vivante=vivante)


@router.post("/demandes")
def soumettre(request: Request, texte: str = Form("", max_length=40000),
              csrf: str = Form(""), requete_id: str = Form(""),
              v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    rid = int(requete_id) if requete_id.isdigit() else None
    try:
        with db.pool().connection() as c:
            d = file.soumettre(c, v, texte, rid)
    except sparql.SparqlInvalide as e:
        return _refus(request, f"Requête refusée — {e}", ligne=e.ligne, colonne=e.colonne)
    except file.Refus as e:
        return _refus(request, str(e))
    except sparql.ErreurFuseki:
        return _refus(request, "Le serveur RDF est momentanément indisponible ; réessayez.")
    return _panneau(request, d)


@router.get("/demandes/{demande_id}")
def voir(request: Request, demande_id: int, v: Visiteur = Depends(visiteur)):
    d = _ma_demande(v, demande_id)
    if request.headers.get("hx-request"):
        return _panneau(request, d)
    return page(request, "demande.html", onglet="console", d=d)


@router.get("/demandes/{demande_id}/edition")
def edition(request: Request, demande_id: int, v: Visiteur = Depends(visiteur)):
    return _panneau(request, _ma_demande(v, demande_id), edition=True)


@router.post("/demandes/{demande_id}/modifier")
def modifier(request: Request, demande_id: int, texte: str = Form("", max_length=40000),
             csrf: str = Form(""), v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    try:
        with db.pool().connection() as c:
            d = file.modifier(c, v, demande_id, texte)
    except sparql.SparqlInvalide as e:
        return _panneau(request, _ma_demande(v, demande_id), edition=True,
                        erreur=f"Requête refusée — {e}")
    except file.Refus as e:
        return _panneau(request, _ma_demande(v, demande_id), erreur=str(e))
    return _panneau(request, d, message="Demande modifiée : elle garde sa place dans la file.")


@router.post("/demandes/{demande_id}/annuler")
def annuler(request: Request, demande_id: int, csrf: str = Form(""),
            v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    try:
        with db.pool().connection() as c:
            d = file.annuler(c, v, demande_id)
    except file.Refus as e:
        return _panneau(request, _ma_demande(v, demande_id), erreur=str(e))
    return _panneau(request, d, message="Demande annulée : elle a quitté la file.")


@router.get("/demandes/{demande_id}/resultat.{fmt}")
def telecharger(demande_id: int, fmt: str, v: Visiteur = Depends(visiteur)):
    d = _ma_demande(v, demande_id)
    res = _resultat(d)
    if res is None or fmt not in ("csv", "json"):
        raise HTTPException(404, "Pas de résultat.")
    nom = f'attachment; filename="memeatlas-demande-{d["id"]}.{fmt}"'
    if fmt == "json":
        return Response(json.dumps(res, ensure_ascii=False), media_type="application/json",
                        headers={"Content-Disposition": nom})
    out = io.StringIO()
    w = csv.writer(out)
    if res["forme"] == "ASK":
        w.writerow(["boolean"])
        w.writerow([str(res["booleen"]).lower()])
    else:
        w.writerow(res["variables"])
        w.writerows(res["lignes"])
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": nom})
