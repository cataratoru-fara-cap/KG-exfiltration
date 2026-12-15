"""« Mes requêtes » : la demande en cours du visiteur (E11) et ses requêtes
enregistrées — ajouter, consulter, modifier, supprimer (E12).

La validation est faite côté serveur (Pydantic pour le titre, l'analyseur de
Fuseki pour le texte SPARQL) ; la base la double par des contraintes CHECK.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, ValidationError, field_validator

from .. import db, file, sparql
from ..rendu import page
from ..visiteur import Visiteur, verifier_csrf, visiteur

router = APIRouter()

MESSAGES = {  # messages fixes, passés par l'URL après une redirection
    "creee": "Requête enregistrée.",
    "modifiee": "Requête modifiée.",
    "supprimee": "Requête supprimée ; les demandes passées gardent leur texte.",
}


class RequeteForm(BaseModel):
    titre: str = Field(min_length=3, max_length=100)
    description: str = Field("", max_length=1000)
    texte_sparql: str = Field(min_length=1, max_length=20000)

    @field_validator("titre", "description", mode="before")
    @classmethod
    def nettoyer(cls, v: str) -> str:
        return (v or "").strip()


def _valider(titre: str, description: str, texte: str) -> tuple[RequeteForm | None, list[str]]:
    erreurs: list[str] = []
    form = None
    try:
        form = RequeteForm(titre=titre, description=description, texte_sparql=texte)
    except ValidationError as e:
        for err in e.errors():
            champ = err["loc"][0]
            if champ == "titre":
                erreurs.append("Le titre est obligatoire et doit compter de 3 à 100 caractères."
                               if titre.strip() else "Le titre est obligatoire.")
            elif champ == "texte_sparql":
                erreurs.append("Le texte SPARQL est obligatoire (20 000 caractères au plus).")
            else:
                erreurs.append("La description compte 1 000 caractères au plus.")
    if texte.strip():
        try:
            sparql.valider(texte)
        except sparql.SparqlInvalide as e:
            erreurs.append(f"Texte SPARQL incorrect — {e}")
        except sparql.ErreurFuseki:
            erreurs.append("Le texte SPARQL n'a pas pu être vérifié ; réessayez.")
    return (form if not erreurs else None), erreurs


def _ma_requete(c, v: Visiteur, rid: int) -> dict:
    r = c.execute("SELECT * FROM requete WHERE id = %s AND jeton_visiteur = %s",
                  (rid, v.empreinte)).fetchone()
    if r is None:
        raise HTTPException(404, "Requête introuvable.")
    return r


def _contexte(v: Visiteur) -> dict:
    with db.pool().connection() as c:
        requetes = c.execute("SELECT * FROM requete WHERE jeton_visiteur = %s "
                             "ORDER BY modifiee_le DESC", (v.empreinte,)).fetchall()
        demandes = c.execute(
            "SELECT d.*, r.titre AS titre_requete FROM demande d "
            "LEFT JOIN requete r ON r.id = d.requete_id "
            "WHERE d.jeton_visiteur = %s ORDER BY d.soumise_le DESC LIMIT 20",
            (v.empreinte,)).fetchall()
    vivante = next((d for d in demandes if d["statut"] in ("en_attente", "en_cours")), None)
    return {"requetes": requetes, "demandes": demandes, "vivante": vivante}


@router.get("/mes-requetes")
def mes_requetes(request: Request, ok: str = "", v: Visiteur = Depends(visiteur)):
    return page(request, "mes_requetes.html", onglet="requetes", message=MESSAGES.get(ok),
                **_contexte(v))


@router.get("/requetes/nouvelle")
def nouvelle(request: Request, texte: str = "", v: Visiteur = Depends(visiteur)):
    return page(request, "requete_form.html", onglet="requetes", r=None,
                valeurs={"titre": "", "description": "", "texte_sparql": texte}, erreurs=[])


@router.post("/requetes")
def creer(request: Request, titre: str = Form(""), description: str = Form(""),
          texte_sparql: str = Form("", max_length=40000), csrf: str = Form(""),
          v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    form, erreurs = _valider(titre, description, texte_sparql)
    if form is None:
        return page(request, "requete_form.html", onglet="requetes", r=None, erreurs=erreurs,
                    valeurs={"titre": titre, "description": description,
                             "texte_sparql": texte_sparql}, status_code=422)
    with db.pool().connection() as c:
        c.execute("INSERT INTO requete (jeton_visiteur, titre, description, texte_sparql) "
                  "VALUES (%s, %s, %s, %s)",
                  (v.empreinte, form.titre, form.description, form.texte_sparql))
    return RedirectResponse(request.url_for("mes_requetes").include_query_params(ok="creee"),
                            status_code=303)


@router.get("/requetes/{rid}")
def consulter(request: Request, rid: int, v: Visiteur = Depends(visiteur)):
    with db.pool().connection() as c:
        r = _ma_requete(c, v, rid)
    return page(request, "requete_form.html", onglet="requetes", r=r, erreurs=[],
                valeurs={"titre": r["titre"], "description": r["description"],
                         "texte_sparql": r["texte_sparql"]})


@router.post("/requetes/{rid}")
def modifier(request: Request, rid: int, titre: str = Form(""), description: str = Form(""),
             texte_sparql: str = Form("", max_length=40000), csrf: str = Form(""),
             v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    with db.pool().connection() as c:
        r = _ma_requete(c, v, rid)
    form, erreurs = _valider(titre, description, texte_sparql)
    if form is None:
        return page(request, "requete_form.html", onglet="requetes", r=r, erreurs=erreurs,
                    valeurs={"titre": titre, "description": description,
                             "texte_sparql": texte_sparql}, status_code=422)
    with db.pool().connection() as c:
        c.execute("UPDATE requete SET titre = %s, description = %s, texte_sparql = %s, "
                  "modifiee_le = now() WHERE id = %s AND jeton_visiteur = %s",
                  (form.titre, form.description, form.texte_sparql, rid, v.empreinte))
    return RedirectResponse(request.url_for("mes_requetes").include_query_params(ok="modifiee"),
                            status_code=303)


@router.post("/requetes/{rid}/supprimer")
def supprimer(request: Request, rid: int, csrf: str = Form(""),
              v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    with db.pool().connection() as c:
        _ma_requete(c, v, rid)
        # demande.requete_id passe à NULL (ON DELETE SET NULL) ; la demande garde son texte
        c.execute("DELETE FROM requete WHERE id = %s AND jeton_visiteur = %s",
                  (rid, v.empreinte))
    return RedirectResponse(
        request.url_for("mes_requetes").include_query_params(ok="supprimee"), status_code=303)


@router.post("/requetes/{rid}/soumettre")
def soumettre(request: Request, rid: int, csrf: str = Form(""),
              v: Visiteur = Depends(visiteur)):
    verifier_csrf(v, csrf)
    with db.pool().connection() as c:
        r = _ma_requete(c, v, rid)
        try:
            d = file.soumettre(c, v, r["texte_sparql"], r["id"])
        except (file.Refus, sparql.SparqlInvalide) as e:
            return _page_erreur(request, v, str(e))
        except sparql.ErreurFuseki:
            return _page_erreur(request, v, "Le serveur RDF est momentanément indisponible.")
    return RedirectResponse(request.url_for("voir", demande_id=d["id"]), status_code=303)


def _page_erreur(request: Request, v: Visiteur, message: str):
    return page(request, "mes_requetes.html", onglet="requetes", status_code=409,
                erreur=message, **_contexte(v))
