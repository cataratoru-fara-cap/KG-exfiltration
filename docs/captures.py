#!/usr/bin/env python3
"""Captures d'écran du portail, pour le rapport et la présentation.

Utilise l'application lancée (demo/seance.sh) et Chromium sans interface. Les
pages qui demandent un cookie de visiteur ou l'authentification du mainteneur
sont récupérées en HTML avec httpx, puis photographiées depuis un fichier local
(leurs feuilles de style pointent vers le portail).

    python3 docs/captures.py            # écrit docs/img/*.png
Nécessite httpx et chromium.
"""
import os
import re
import subprocess
import sys
import tempfile
import time

import httpx

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SORTIE = os.path.join(RACINE, "docs", "img")
B = "http://127.0.0.1:8080"
U = B + "/atlas"


def env(cle, fichier=".env"):
    with open(os.path.join(RACINE, fichier), encoding="utf-8") as fh:
        for ligne in fh:
            if ligne.startswith(cle + "="):
                return ligne.split("=", 1)[1].strip()


def photo(nom, cible, largeur=1280, hauteur=820):
    sortie = os.path.join(SORTIE, nom + ".png")
    subprocess.run(["chromium", "--headless=new", "--no-sandbox", "--disable-gpu",
                    "--hide-scrollbars", f"--window-size={largeur},{hauteur}",
                    "--force-device-scale-factor=2", f"--screenshot={sortie}", cible],
                   check=True, capture_output=True, timeout=90)
    print("écrit", sortie)


def local(html):
    f = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
    f.write(html.replace('"/atlas/static', '"' + U + "/static"))
    f.close()
    return "file://" + f.name


def main():
    os.makedirs(SORTIE, exist_ok=True)
    photo("recherche", U + "/?q=doge&categorie=meme", hauteur=560)
    photo("fiche", U + "/fiche?iri=https://knowyourmeme.com/memes/doge", hauteur=760)

    # la console avec une demande terminée
    c = httpx.Client(base_url=U, follow_redirects=True)
    console = c.get("/console?exemple=3").text
    csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', console).group(1)
    texte = re.search(r'<template id="ex-3">(.*?)</template>', console, re.S).group(1)
    texte = (texte.replace("&lt;", "<").replace("&gt;", ">").replace("&#34;", '"')
             .replace("&#39;", "'").replace("&amp;", "&"))
    r = c.post("/demandes", data={"texte": texte, "csrf": csrf})
    did = re.search(r'id="demande-(\d+)"', r.text).group(1)
    for _ in range(30):
        panneau = c.get(f"/demandes/{did}", headers={"HX-Request": "true"}).text
        if re.search(r"pastille s-(terminee|echouee)", panneau):
            break
        time.sleep(1)
    page = console.replace('<div id="zone-demande">', '<div id="zone-demande">' + panneau, 1)
    photo("console", local(page), hauteur=1000)

    # un refus : une syntaxe invalide (rien n'entre dans la file)
    faux = "PREFIX m4s: <https://meme4.science/>\nSELECT ?f WHERE {\n  ?f m4s:title\n}"
    r = c.post("/demandes", data={"texte": faux, "csrf": csrf})
    page = c.get("/console", params={"texte": faux}).text
    page = page.replace('<div id="zone-demande">', '<div id="zone-demande">' + r.text, 1)
    page = page.replace('data-hauteur="420px"', 'data-hauteur="150px"')
    photo("refus", local(page), hauteur=560)

    # la console du mainteneur
    a = httpx.get(U + "/admin/versions", auth=(env("ADMIN_USER"), env("ADMIN_PASSWORD")))
    a.raise_for_status()
    photo("versions", local(a.text), hauteur=640)


if __name__ == "__main__":
    sys.exit(main())
