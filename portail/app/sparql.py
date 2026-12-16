"""Le protocole SPARQL vers Fuseki, joignable du seul serveur.

- `valider` : validation côté serveur (E8), par l'analyseur de Jena exposé par
  Fuseki (`/$/validate/query`) : il comprend SPARQL-star et donne la ligne et
  la colonne d'une erreur. Une requête de modification (INSERT, DELETE, LOAD…)
  n'appartient pas à la grammaire des requêtes : elle est refusée.
- `executer` : exécute une demande sur la version en ligne, avec
  `default-graph-uri` = son graphe nommé (les paramètres du protocole
  l'emportent sur FROM, et aucun graphe nommé n'est visible), en lisant au plus
  `lignes_max` lignes, et au plus `delai_requete_s` secondes.
- chargement, comptage et suppression d'une version (Graph Store Protocol),
  pour le vérificateur et la console des versions.
"""
from __future__ import annotations

import csv
import io
import json
import re
import time
from dataclasses import dataclass, field

import httpx

from .config import reglages

FORMES = ("SELECT", "ASK", "CONSTRUCT", "DESCRIBE")
_LIGNE_COLONNE = re.compile(r"line (\d+), column (\d+)")
_PROLOGUE = re.compile(r"^\s*(?:(?:PREFIX\s+\S*\s*<[^>]*>|BASE\s+<[^>]*>)\s*)*", re.I)
_MOTS_MODIF = re.compile(
    r"^\s*(INSERT|DELETE|LOAD|CLEAR|CREATE|DROP|COPY|MOVE|ADD|WITH)\b", re.I)


class SparqlInvalide(ValueError):
    def __init__(self, message: str, ligne: int | None = None, colonne: int | None = None):
        super().__init__(message)
        self.message, self.ligne, self.colonne = message, ligne, colonne

    def __str__(self) -> str:
        if self.ligne:
            return f"Ligne {self.ligne}, colonne {self.colonne} : {self.message}"
        return self.message


class DelaiDepasse(Exception):
    pass


class ErreurFuseki(Exception):
    pass


def _client(timeout: float = 10.0, admin: bool = False) -> httpx.Client:
    auth = ("admin", reglages().fuseki_admin_password) if admin else None
    return httpx.Client(timeout=timeout, auth=auth)


_RENCONTRE = re.compile(r'Encountered\s+"\s*(\S+)\s+"(.*?)\s*""')
_PREFIXE = re.compile(r"Unresolved prefixed name: (\S+)")
_LEXICALE = re.compile(r'Lexical error.*?after (?:prefix )?"(.*?)"')


def _traduire(msg: str) -> str:
    """Le message de l'analyseur de Jena, en une ligne lisible."""
    premiere = msg.split("\n", 1)[0]
    if m := _RENCONTRE.search(premiere):
        jeton = m.group(2).strip() or m.group(1).strip('"')
        return f"« {jeton} » inattendu ici."
    if m := _LEXICALE.search(premiere):
        return f"« {m.group(1)} » : mot ou symbole inconnu."
    if m := _PREFIXE.search(premiere):
        nom = m.group(1).rstrip(".")
        return (f"préfixe inconnu dans « {nom} » : ajoutez "
                f"PREFIX {nom.split(':')[0]}: <…> en tête de la requête.")
    return re.sub(r"\s*at line \d+, column \d+\.?", "", premiere)


def valider(texte: str) -> str:
    """Renvoie la forme de la requête (SELECT, ASK, CONSTRUCT, DESCRIBE) ou lève
    SparqlInvalide."""
    r = reglages()
    if not texte or not texte.strip():
        raise SparqlInvalide("La requête est vide.")
    if len(texte) > r.texte_max:
        raise SparqlInvalide(f"La requête dépasse {r.texte_max} caractères.")
    sans_prologue = _PROLOGUE.sub("", texte, count=1)
    if m := _MOTS_MODIF.match(sans_prologue):
        raise SparqlInvalide(
            f"Requête de modification refusée ({m.group(1).upper()}) : le portail est en "
            "lecture seule ; seules SELECT, ASK, CONSTRUCT et DESCRIBE sont acceptées.")
    try:
        with _client() as c:
            rep = c.post(f"{r.fuseki_url}/$/validate/query",
                         data={"query": texte, "languageSyntax": "SPARQL"},
                         headers={"Accept": "application/json"})
            rep.raise_for_status()
            res = rep.json()
    except (httpx.HTTPError, ValueError) as e:
        raise ErreurFuseki(f"validation impossible : {e}") from e
    if res.get("errors"):
        msg = res["errors"][0].get("parse-error", "erreur de syntaxe")
        ligne = colonne = None
        if m := _LIGNE_COLONNE.search(msg):
            ligne, colonne = int(m.group(1)), int(m.group(2))
        raise SparqlInvalide(_traduire(msg), ligne, colonne)
    if "(service " in res.get("algebra", ""):
        raise SparqlInvalide("SERVICE (requête fédérée vers un autre point d'accès) n'est pas "
                             "autorisé : le portail n'interroge que la version en ligne.")
    formatee = _PROLOGUE.sub("", res.get("formatted", ""), count=1).lstrip()
    forme = formatee.split(None, 1)[0].upper() if formatee else ""
    if forme not in FORMES:
        raise SparqlInvalide("Seules les requêtes SELECT, ASK, CONSTRUCT et DESCRIBE sont "
                             "acceptées.")
    return forme


@dataclass
class Resultat:
    forme: str
    variables: list[str] = field(default_factory=list)
    lignes: list[list[str]] = field(default_factory=list)
    booleen: bool | None = None
    tronque: bool = False

    @property
    def nb_lignes(self) -> int:
        return 1 if self.forme == "ASK" else len(self.lignes)

    def en_json(self) -> str:
        return json.dumps({"forme": self.forme, "variables": self.variables,
                           "lignes": self.lignes, "booleen": self.booleen,
                           "tronque": self.tronque}, ensure_ascii=False)


def _tsv_cellules(ligne: str) -> list[str]:
    # TSV SPARQL : chaque cellule est un terme RDF en syntaxe Turtle/N-Triples ;
    # les tabulations et retours à la ligne sont échappés dans les littéraux.
    return ligne.rstrip("\n").rstrip("\r").split("\t")


def executer(texte: str, forme: str, graphe: str) -> Resultat:
    """Exécute la requête sur le graphe `graphe` ; lève DelaiDepasse ou ErreurFuseki."""
    r = reglages()
    accept = {"SELECT": "text/tab-separated-values",
              "ASK": "application/sparql-results+json",
              "CONSTRUCT": "application/n-triples",
              "DESCRIBE": "application/n-triples"}[forme]
    debut = time.monotonic()
    limite = r.delai_requete_s
    res = Resultat(forme)
    try:
        with _client(timeout=httpx.Timeout(limite + 5, connect=5)) as c, c.stream(
                "POST", r.fuseki_query,
                data={"query": texte, "default-graph-uri": graphe},
                headers={"Accept": accept}) as rep:
            if rep.status_code >= 400:
                corps = rep.read()
                if rep.status_code == 503 or b"timed out" in corps.lower():
                    raise DelaiDepasse()
                raise ErreurFuseki(corps.decode("utf-8", "replace").strip()[:500])
            if forme == "ASK":
                res.booleen = bool(json.loads(rep.read()).get("boolean"))
                return res
            premiere = forme == "SELECT"
            for ligne in rep.iter_lines():
                if time.monotonic() - debut > limite:
                    raise DelaiDepasse()
                if not ligne.strip():
                    continue
                if premiere:
                    res.variables = [v.lstrip("?") for v in _tsv_cellules(ligne)]
                    premiere = False
                    continue
                if len(res.lignes) >= r.lignes_max:
                    res.tronque = True
                    break                       # ferme la connexion : Fuseki s'arrête
                res.lignes.append(_tsv_cellules(ligne) if forme == "SELECT"
                                  else [ligne.rstrip(" .")])
            if forme != "SELECT":
                res.variables = ["triplet"]
            return res
    except httpx.TimeoutException as e:
        raise DelaiDepasse() from e
    except httpx.RemoteProtocolError as e:
        # Fuseki coupe la réponse quand le délai expire en cours d'envoi.
        if time.monotonic() - debut >= limite - 1:
            raise DelaiDepasse() from e
        raise ErreurFuseki(str(e)) from e
    except httpx.HTTPError as e:
        raise ErreurFuseki(str(e)) from e


# --- gestion des versions (Graph Store Protocol, utilisateur admin) ----------

def charger(numero: str, chemin: str) -> None:
    r = reglages()
    with _client(timeout=httpx.Timeout(3600, connect=10), admin=True) as c, \
            open(chemin, "rb") as fh:
        rep = c.put(r.fuseki_data, params={"graph": r.graphe(numero)},
                    content=fh, headers={"Content-Type": "application/n-triples"})
    if rep.status_code >= 400:
        raise ErreurFuseki(f"chargement refusé par Fuseki ({rep.status_code}) : "
                           f"{rep.text.strip()[:300]}")


def compter(numero: str) -> int:
    r = reglages()
    with _client(timeout=600, admin=True) as c:
        rep = c.post(r.fuseki_rw_query,
                     data={"query": "SELECT (COUNT(*) AS ?n) { ?s ?p ?o }",
                           "default-graph-uri": r.graphe(numero)},
                     headers={"Accept": "application/sparql-results+json"})
        rep.raise_for_status()
        return int(rep.json()["results"]["bindings"][0]["n"]["value"])


def supprimer(numero: str) -> None:
    r = reglages()
    with _client(timeout=600, admin=True) as c:
        rep = c.delete(r.fuseki_data, params={"graph": r.graphe(numero)})
    if rep.status_code not in (200, 204, 404):
        raise ErreurFuseki(f"suppression refusée par Fuseki ({rep.status_code})")


FICHES = """
PREFIX m4s:  <https://meme4.science/>
PREFIX mk:   <https://meme4.science/atlas/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?f ?titre ?cat ?annee ?origine ?wd ?wdlabel ?about
       (GROUP_CONCAT(DISTINCT ?tag; SEPARATOR="\\u001f") AS ?tags)
WHERE {
  ?f a m4s:MediaFrame ; m4s:title ?titre .
  OPTIONAL { ?f a ?catc . FILTER(STRSTARTS(STR(?catc), "https://knowyourmeme.com/memes/"))
             BIND(LCASE(STRAFTER(STR(?catc), "https://knowyourmeme.com/memes/")) AS ?cat) }
  OPTIONAL { ?f m4s:year ?annee }
  OPTIONAL { ?f m4s:from ?origine }
  OPTIONAL { ?f mk:fromTitle ?wd . OPTIONAL { ?wd rdfs:label ?wdlabel } }
  OPTIONAL { ?f m4s:about ?about }
  OPTIONAL { ?f m4s:tag ?tag }
}
GROUP BY ?f ?titre ?cat ?annee ?origine ?wd ?wdlabel ?about
"""


def fiches(numero: str):
    """Les fiches d'une version, pour l'index de recherche (E7)."""
    r = reglages()
    with _client(timeout=httpx.Timeout(3600, connect=10), admin=True) as c, c.stream(
            "POST", r.fuseki_rw_query,
            data={"query": FICHES, "default-graph-uri": r.graphe(numero)},
            headers={"Accept": "text/csv"}) as rep:
        rep.raise_for_status()
        lecteur = csv.DictReader(io.StringIO("".join(rep.iter_text())))
        for ligne in lecteur:
            yield ligne
