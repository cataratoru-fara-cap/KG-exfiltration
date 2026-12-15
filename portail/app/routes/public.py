"""Recherche d'un mème et sa fiche (E7)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import db, versions
from ..rendu import page
from ..visiteur import Visiteur, visiteur

router = APIRouter()
CATEGORIES = ["meme", "event", "subculture", "person", "site", "culture"]
LIBELLES_CAT = {"meme": "mème", "event": "événement", "subculture": "sous-culture",
                "person": "personne", "site": "site", "culture": "culture"}


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/")
def rechercher(request: Request, q: str = Query("", max_length=200),
               categorie: str = Query("", max_length=20),
               annee: str = Query("", max_length=4),
               _v: Visiteur = Depends(visiteur)):
    q = q.strip()
    categorie = categorie if categorie in CATEGORIES else ""
    annee_i = int(annee) if annee.isdigit() else None
    resultats, annees, cherche = [], [], bool(q or categorie or annee_i)
    with db.pool().connection() as c:
        v = versions.en_ligne(c)
        if v is not None:
            annees = [r["annee"] for r in c.execute(
                "SELECT DISTINCT annee FROM fiche WHERE version_id = %s AND annee IS NOT NULL "
                "ORDER BY annee DESC", (v["id"],))]
            if cherche:
                resultats = c.execute(
                    """SELECT iri, titre, categorie, annee, origine FROM fiche
                       WHERE version_id = %(v)s
                         AND (%(q)s = '' OR lower(titre) LIKE lower(%(like)s)
                              OR lower(titre) %% lower(%(q)s))
                         AND (%(cat)s = '' OR categorie = %(cat)s)
                         AND (%(annee)s::int IS NULL OR annee = %(annee)s::int)
                       ORDER BY lower(titre) = lower(%(q)s) DESC,
                                lower(titre) LIKE lower(%(debut)s) DESC,
                                similarity(lower(titre), lower(%(q)s)) DESC, titre
                       LIMIT 100""",
                    {"v": v["id"], "q": q, "like": _like(q), "cat": categorie,
                     "annee": annee_i, "debut": _like(q)[1:]}).fetchall()
    return page(request, "rechercher.html", onglet="rechercher", q=q, categorie=categorie,
                annee=annee_i, annees=annees, categories=CATEGORIES, libelles=LIBELLES_CAT,
                resultats=resultats, cherche=cherche)


@router.get("/fiche")
def fiche(request: Request, iri: str = Query(..., max_length=500),
          _v: Visiteur = Depends(visiteur)):
    with db.pool().connection() as c:
        v = versions.en_ligne(c)
        f = c.execute("SELECT * FROM fiche WHERE version_id = %s AND iri = %s",
                      (v["id"] if v else None, iri)).fetchone()
        if f is None:
            raise HTTPException(404, "Cette fiche n'existe pas dans la version en ligne.")
        serie = c.execute("SELECT iri, titre FROM fiche WHERE version_id = %s AND iri <> %s "
                          "AND titre ILIKE %s ORDER BY titre LIMIT 8",
                          (v["id"], iri, _like(f["titre"].split()[0]))).fetchall()
    exemple = (f"SELECT ?p ?o WHERE {{\n  <{f['iri']}> ?p ?o .\n}}\nLIMIT 200")
    return page(request, "fiche.html", onglet="rechercher", f=f, serie=serie,
                libelles=LIBELLES_CAT, exemple=exemple)
