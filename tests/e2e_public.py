"""E7–E12 end to end, one httpx client (cookie jar) per visitor.

Runs INSIDE the app container (tests/run.sh copies it there) and talks to
uvicorn with the same /atlas paths nginx forwards. nginx would set X-Real-IP to
the client's address; here each simulated visitor sends its own, so several
"visitors" can be tested from one machine despite the one-request-per-IP rule.

    python e2e_public.py STEP     STEP in: e7 e8 e9 e10 e12 e10-plein e11-demarree
e10-plein expects the queue workers to be stopped; run.sh does that.
"""
import os
import re
import sys
import time
import threading

import httpx
import psycopg

U = "http://localhost:8000/atlas"
PFX = ("PREFIX m4s: <https://meme4.science/> PREFIX kym: <https://knowyourmeme.com/memes/> "
       "PREFIX mk: <https://meme4.science/atlas/> PREFIX wd: <http://www.wikidata.org/entity/> ")
LENT = PFX + "SELECT (COUNT(*) AS ?n) { ?a m4s:tag ?t . ?b m4s:tag ?u }"      # ~2-3 s
TRES_LENT = "SELECT (COUNT(*) AS ?n) { ?a ?b ?c . ?d ?e ?f . ?g ?h ?i }"     # > 30 s


class Visiteur:
    def __init__(self, ip):
        self.c = httpx.Client(base_url=U, headers={"X-Real-IP": ip}, timeout=60,
                              follow_redirects=True)
        r = self.c.get("/console")
        self.csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', r.text).group(1)

    def soumettre(self, texte):
        r = self.c.post("/demandes", data={"texte": texte, "csrf": self.csrf})
        m = re.search(r'id="demande-(\d+)"', r.text)
        return (int(m.group(1)) if m else None), r.text

    def panneau(self, did):
        return self.c.get(f"/demandes/{did}", headers={"HX-Request": "true"}).text

    def attendre(self, did, limite=60):
        t = time.time()
        while time.time() - t < limite:
            h = self.panneau(did)
            s = re.search(r'pastille s-(\w+)', h).group(1)
            if s not in ("en_attente", "en_cours"):
                return s, h
            time.sleep(0.5)
        return "timeout", h


def texte(h):
    h = re.sub(r"<[^>]+>", " ", h)
    return re.sub(r"\s+", " ", h).strip()


def refus(h):
    m = re.search(r'class="message refus"[^>]*>(.*?)</div>', h, re.S)
    return m and texte(m.group(1))


def section(t):
    print(f"\n=== {t}")


ok = True


def verifie(cond, msg):
    global ok
    ok &= bool(cond)
    print(("  OK   " if cond else "  FAIL ") + msg)


step = sys.argv[1] if len(sys.argv) > 1 else "all"

if step in ("all", "e7"):
    section("E7 recherche")
    a = Visiteur("10.0.0.1")
    h = a.c.get("/", params={"q": "doge", "categorie": "meme"}).text
    titres = re.findall(r'class="titre" href="[^"]+">([^<]+)<', h)
    print("  ", titres)
    verifie("Doge" in titres, "« doge » + catégorie meme contient la fiche Doge")
    lien = re.search(r'href="(/atlas/fiche\?iri=[^"]+)">Doge<', h).group(1).replace("/atlas", "")
    f = a.c.get(lien.replace("&amp;", "&")).text
    verifie("https://knowyourmeme.com/memes/doge" in f and "wikidata.org/entity/Q38280" in f
            and "2010" in f and "Tumblr" in f, "la fiche donne titre, année, origine, KYM, Wikidata")
    h = a.c.get("/", params={"q": "doge", "categorie": "person"}).text
    verifie("Doge</a>" not in h, "le filtre catégorie exclut Doge pour « person »")

if step in ("all", "e8"):
    section("E8 soumission, résultat, troncature, délai, refus")
    a = Visiteur("10.0.1.1")
    did, h = a.soumettre(PFX + 'SELECT ?f ?titre WHERE { ?f m4s:title ?titre ; m4s:tag "shiba" } LIMIT 100')
    verifie(did and ("position" in h or "en cours" in h), f"demande {did} créée, position affichée")
    s, h = a.attendre(did)
    verifie(s == "terminee" and "Doge" in h, f"terminée, résultat affiché ({texte(h)[:90]}…)")
    did, _ = a.soumettre("SELECT * { ?s ?p ?o }")
    s, h = a.attendre(did)
    verifie(s == "terminee" and "tronqué à 10" in texte(h), "SELECT * tronqué à 10 000 lignes")
    csv = a.c.get(f"/demandes/{did}/resultat.csv").text
    verifie(csv.count("\n") == 10001, f"CSV : {csv.count(chr(10)) - 1} lignes")
    did, h = a.soumettre("SELECT * {\n  ?s ?p \n}")
    verifie(did is None and "Ligne 3, colonne 1" in (refus(h) or ""), f"syntaxe : {refus(h)}")
    did, h = a.soumettre("INSERT DATA { <a:b> <a:c> <a:d> }")
    verifie(did is None and "modification refusée" in (refus(h) or ""), f"INSERT : {refus(h)}")
    did, h = a.soumettre(PFX + "DELETE WHERE { ?s ?p ?o }")
    verifie(did is None and refus(h), f"DELETE : {refus(h)}")
    did, h = a.soumettre("LOAD <http://example.org/x>")
    verifie(did is None and refus(h), f"LOAD : {refus(h)}")
    did, h = a.soumettre("SELECT * WHERE { SERVICE <https://query.wikidata.org/sparql> { ?s ?p ?o } }")
    verifie(did is None and "SERVICE" in (refus(h) or ""), f"SERVICE : {refus(h)}")
    t = time.time()
    did, _ = a.soumettre(TRES_LENT)
    s, h = a.attendre(did, 90)
    verifie(s == "echouee" and "30 s dépassé" in texte(h),
            f"délai : {s} après {time.time() - t:.0f} s — {refus(h)}")

if step in ("all", "e9"):
    section("E9 FIFO, deux à la fois")
    vs = [Visiteur(f"10.0.9.{i}") for i in range(5)]
    vus, arret = [], threading.Event()

    def sonde():
        with psycopg.connect(os.environ["DATABASE_URL"]) as c:
            while not arret.is_set():
                vus.append(c.execute("select count(*) from demande where statut='en_cours'"
                                     ).fetchone()[0])
                time.sleep(0.05)
    th = threading.Thread(target=sonde)
    th.start()
    ids = []
    for v in vs:
        did, h = v.soumettre(LENT)
        ids.append(did)
        time.sleep(0.05)
    print("  demandes", ids)
    for v, did in zip(vs, ids):
        v.attendre(did, 120)
    arret.set()
    th.join()
    with psycopg.connect(os.environ["DATABASE_URL"]) as c:
        rows = c.execute("select id, soumise_le, commencee_le, terminee_le, statut, duree_ms "
                         "from demande where id = any(%s) order by soumise_le", (ids,)).fetchall()
    for r in rows:
        print(f"   {r[0]}: {r[4]} {r[5]} ms, démarrée {r[2].time()}")
    debuts = [r[2] for r in rows]
    verifie(debuts == sorted(debuts), "démarrées dans l'ordre de soumission")
    verifie(max(vus) <= 2, f"jamais plus de deux en cours (max observé {max(vus)})")
    verifie(max(vus) == 2, "deux en même temps quand la file le permet")
    # strict FIFO: the 3rd starts after one of the first two finished
    verifie(rows[2][2] >= min(rows[0][3], rows[1][3]), "la 3e attend la fin d'une des deux premières")

if step in ("all", "e10"):
    section("E10 une demande vivante par visiteur ; file bornée")
    a = Visiteur("10.0.10.1")
    d1, _ = a.soumettre(LENT)
    d2, h = a.soumettre("ASK {}")
    verifie(d2 is None and "vous avez déjà une demande" in (refus(h) or ""), f"même jeton : {refus(h)}")
    b = Visiteur("10.0.10.1")          # autre navigateur, même adresse IP
    d3, h = b.soumettre("ASK {}")
    verifie(d3 is None and "adresse IP" in (refus(h) or ""), f"même IP : {refus(h)}")
    a.attendre(d1, 120)
    d4, h = a.soumettre("ASK {}")
    verifie(d4 is not None, "après la fin de la première, une nouvelle est acceptée")
    a.attendre(d4)

if step == "e10-plein":   # run with workers stopped
    section("E10 file pleine, E11 modifier / annuler")
    vs = [Visiteur(f"10.1.{i // 200}.{i % 200}") for i in range(51)]
    ids = []
    for v in vs[:50]:
        did, h = v.soumettre("ASK {}")
        ids.append(did)
    verifie(all(ids), "50 demandes en attente")
    d, h = vs[50].soumettre("ASK {}")
    verifie(d is None and "File pleine : 50 demandes en attente, réessayez dans quelques minutes."
            in (refus(h) or ""), f"51e : {refus(h)}")
    v10 = vs[10]
    h = v10.c.post(f"/demandes/{ids[10]}/modifier", data={"texte": "ASK { ?s ?p ?o }",
                                                           "csrf": v10.csrf}).text
    verifie("position 11" in h and "garde sa place" in h, "modifiée : garde la position 11")
    h = v10.c.post(f"/demandes/{ids[10]}/modifier", data={"texte": "SELEC nope", "csrf": v10.csrf}).text
    verifie("Requête refusée" in h and "position 11" in h, "modification invalide refusée, place gardée")
    v20 = vs[20]
    avant = vs[30].panneau(ids[30])
    h = v20.c.post(f"/demandes/{ids[20]}/annuler", data={"csrf": v20.csrf}).text
    verifie("annulée" in h, "la 21e est annulée")
    apres = vs[30].panneau(ids[30])
    p1 = re.search(r"position (\d+)", avant).group(1)
    p2 = re.search(r"position (\d+)", apres).group(1)
    verifie((p1, p2) == ("31", "30"), f"celle de derrière avance : {p1} → {p2}")
    d, h = vs[50].soumettre("ASK {}")
    verifie(d is not None, "une place libérée : la 51e passe maintenant")
    h = vs[0].c.post(f"/demandes/{ids[1]}/annuler", data={"csrf": vs[0].csrf}).text
    verifie(r"introuvable" in h.lower(), "on ne peut annuler la demande d'un autre")
    print("  ids", ids[0], "…", ids[-1])

if step == "e11-demarree":  # after workers restarted: modify / cancel a finished one
    section("E11 refus après démarrage")
    a = Visiteur("10.0.11.1")
    did, _ = a.soumettre("ASK {}")
    a.attendre(did)
    h = a.c.post(f"/demandes/{did}/annuler", data={"csrf": a.csrf}).text
    verifie("ne peut plus être annulée" in h, f"annuler une terminée : {refus(h)}")
    h = a.c.post(f"/demandes/{did}/modifier", data={"texte": "ASK {}", "csrf": a.csrf}).text
    verifie("ne peut plus être modifiée" in h, f"modifier une terminée : {refus(h)}")

if step in ("all", "e12"):
    section("E12 requêtes enregistrées")
    a = Visiteur("10.0.12.1")
    r = a.c.post("/requetes", data={"titre": "", "description": "", "texte_sparql": "ASK {}",
                                    "csrf": a.csrf})
    verifie(r.status_code == 422 and "Le titre est obligatoire" in r.text, "titre vide refusé")
    r = a.c.post("/requetes", data={"titre": "ab", "texte_sparql": "ASK {}", "csrf": a.csrf})
    verifie(r.status_code == 422 and "3 à 100" in r.text, "titre trop court refusé")
    r = a.c.post("/requetes", data={"titre": "Requête cassée", "texte_sparql": "SELEC",
                                    "csrf": a.csrf})
    verifie(r.status_code == 422 and "Texte SPARQL incorrect" in r.text, "SPARQL incorrect refusé")
    r = a.c.post("/requetes", data={"titre": "Mèmes avec un chien", "description": "shiba",
                                    "texte_sparql": PFX + 'SELECT ?f { ?f m4s:tag "dog" }',
                                    "csrf": a.csrf})
    verifie("Mèmes avec un chien" in r.text and "Requête enregistrée" in r.text, "ajoutée")
    rid = int(re.search(r'/requetes/(\d+)/soumettre', r.text).group(1))
    b = Visiteur("10.0.12.2")
    verifie("Mèmes avec un chien" not in b.c.get("/mes-requetes").text,
            "invisible pour un autre navigateur")
    verifie(b.c.get(f"/requetes/{rid}").status_code == 404, "consultation par un autre : 404")
    r = a.c.post(f"/requetes/{rid}", data={"titre": "Mèmes avec un chien", "description": "",
                                           "texte_sparql": PFX + 'SELECT ?f { ?f m4s:tag "cat" }',
                                           "csrf": a.csrf})
    verifie("Requête modifiée" in r.text, "modifiée")
    verifie("tag &#34;cat&#34;" in a.c.get(f"/requetes/{rid}").text
            or 'tag "cat"' in a.c.get(f"/requetes/{rid}").text, "nouveau texte affiché")
    r = a.c.post(f"/requetes/{rid}/soumettre", data={"csrf": a.csrf})
    did = int(re.search(r"/demandes/(\d+)$", str(r.url)).group(1))
    a.attendre(did)
    r = a.c.post(f"/requetes/{rid}/supprimer", data={"csrf": a.csrf})
    verifie("Requête supprimée" in r.text and "Mèmes avec un chien</strong>" not in r.text,
            "supprimée")
    h = a.panneau(did)
    verifie('tag "cat"' in h or "tag &#34;cat&#34;" in h, "la demande passée garde son texte")

print("\nTOUT EST OK" if ok else "\nDES ÉCHECS")
sys.exit(0 if ok else 1)
