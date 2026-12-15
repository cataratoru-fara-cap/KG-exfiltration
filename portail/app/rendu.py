"""Rendu des pages (Jinja2) et petits filtres d'affichage."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from . import db, file, versions
from .visiteur import visiteur

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
PARIS = ZoneInfo("Europe/Paris")

PREFIXES = {
    "https://meme4.science/atlas/": "mk",
    "https://meme4.science/": "m4s",
    "https://knowyourmeme.com/memes/": "kym",
    "https://knowyourmeme.com/types/": "kymt",
    "http://www.wikidata.org/entity/": "wd",
    "http://www.wikidata.org/prop/direct/": "wdt",
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#": "rdf",
    "http://www.w3.org/2000/01/rdf-schema#": "rdfs",
    "http://www.w3.org/2004/02/skos/core#": "skos",
    "http://www.w3.org/2001/XMLSchema#": "xsd",
}
PROLOGUE = "".join(f"PREFIX {p}: <{u}>\n" for u, p in
                   sorted(PREFIXES.items(), key=lambda x: x[1]))
_IRI = re.compile(r"<([^<>\s]*)>")
_ECHAP = re.compile(r"\\(.)")
_ECHAPS = {"n": "\n", "t": "\t", "r": "\r"}
_LIT = re.compile(r'^"(.*)"(?:@([\w-]+)|\^\^<([^>]+)>)?$', re.S)


def _abrege(iri: str) -> str:
    for base, p in sorted(PREFIXES.items(), key=lambda x: -len(x[0])):
        if iri.startswith(base) and re.fullmatch(r"[\w.\-/]*", iri[len(base):]):
            return f"{p}:{iri[len(base):]}"
    return iri


def terme(t: str, racine: str = "") -> Markup:
    """Un terme RDF (TSV SPARQL / N-Triples) rendu lisible, IRIs abrégées et
    fiches KYM liées au portail."""
    if t is None or t == "":
        return Markup('<span class="vide">—</span>')
    t = t.strip()
    if t.startswith("<<"):
        return Markup('<span class="quote">&lt;&lt; ') + Markup(" ").join(
            terme(f"<{m}>", racine) for m in _IRI.findall(t)) + Markup(" &gt;&gt;</span>")
    if t.startswith("<") and t.endswith(">"):
        iri = t[1:-1]
        court = escape(_abrege(iri))
        if iri.startswith("https://knowyourmeme.com/memes/"):
            href = f"{racine}/fiche?iri={iri}"
        elif iri.startswith("http"):
            href = iri
        else:
            return Markup(f'<span class="iri">{court}</span>')
        return Markup(f'<a class="iri" href="{escape(href)}" title="{escape(iri)}">{court}</a>')
    if m := _LIT.match(t):
        val = _ECHAP.sub(lambda e: _ECHAPS.get(e.group(1), e.group(1)), m.group(1))
        suffixe = (f'<span class="lang">@{escape(m.group(2))}</span>' if m.group(2) else
                   f'<span class="dt">{escape(_abrege(m.group(3)))}</span>' if m.group(3) else "")
        return Markup(f'<span class="lit">{escape(val)}</span>{suffixe}')
    return Markup(f'<span class="lit">{escape(t)}</span>')


def date_fr(d: datetime | None, heure: bool = True) -> str:
    if d is None:
        return "—"
    d = d.astimezone(PARIS)
    return d.strftime("%d/%m/%Y à %H h %M") if heure else d.strftime("%d/%m/%Y")


def nombre(n) -> str:
    return "—" if n is None else f"{n:,}".replace(",", " ")


def taille(n: int | None) -> str:
    if n is None:
        return "—"
    for unite in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or unite == "Go":
            return (f"{n:.0f}\u00a0{unite}" if unite == "o"
                    else f"{n:.1f}\u00a0{unite}".replace(".", ","))
        n /= 1024
    return str(n)


templates.env.filters.update(terme=terme, date_fr=date_fr, nombre=nombre, taille=taille,
                             statut_version=lambda s: versions.LIBELLES.get(s, s),
                             statut_demande=lambda s: file.LIBELLES.get(s, s),
                             tojson_pretty=lambda o: json.dumps(o, indent=2, ensure_ascii=False))


def page(request: Request, nom: str, status_code: int = 200, **ctx):
    v = visiteur(request)
    with db.pool().connection() as c:
        en_ligne = versions.en_ligne(c)
    ctx.setdefault("onglet", "")
    return templates.TemplateResponse(
        request, nom, {"version_en_ligne": en_ligne, "csrf": v.csrf,
                       "racine": request.scope.get("root_path", ""), **ctx},
        status_code=status_code)


def fragment(request: Request, nom: str, **ctx):
    v = visiteur(request)
    return templates.TemplateResponse(
        request, nom, {"csrf": v.csrf, "racine": request.scope.get("root_path", ""), **ctx})
