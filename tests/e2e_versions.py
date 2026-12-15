"""E3–E6 end to end, through nginx, as the maintainer's browser would.

Expects versions 7.1.0 and 7.2.0 verified, 7.3.0 and 7.3.1 rejected, none online
(tests/run.sh sets that up).

    ADMIN_PASSWORD=... python e2e_versions.py
"""
import os
import re
import sys

import httpx

U = os.environ.get("PORTAIL_URL", "http://127.0.0.1:8080/atlas")
auth = (os.environ.get("ADMIN_USER", "mainteneur"), os.environ["ADMIN_PASSWORD"])
c = httpx.Client(base_url=U, auth=auth, follow_redirects=True)
ok = True


def verifie(cond, msg):
    global ok
    ok &= bool(cond)
    print(("  OK   " if cond else "  FAIL ") + msg)


def page(path="/admin/versions"):
    r = c.get(path)
    r.raise_for_status()
    return r.text


def csrf(html):
    return re.search(r'name="csrf" value="([0-9a-f]+)"', html).group(1)


def statuts(html):
    return dict(re.findall(r'<strong>([\d.]+)</strong>.*?pastille s-(\w+)', html, re.S))


def action(numero, act):
    h = page()
    vid = dict(re.findall(r'<strong>([\d.]+)</strong>.*?/admin/versions/(\d+)/en-ligne',
                          h, re.S))[numero]
    h = c.post(f"/admin/versions/{vid}/{act}", data={"csrf": csrf(h)}).text
    m = re.search(r'class="message (ok|refus)"[^>]*>([^<]+)<', h)
    return (m.group(1), m.group(2).replace("&#39;", "'")) if m else (None, ""), statuts(h)


print("\n=== E3–E6 versions")
verifie(httpx.get(U + "/admin/versions").status_code == 401, "sans identifiants : 401")
verifie(httpx.get(U + "/admin/versions", auth=(auth[0], "faux")).status_code == 401,
        "mauvais mot de passe : 401")
h = page()
vid = re.search(r'/admin/versions/(\d+)/en-ligne', h).group(1)
verifie(c.post(f"/admin/versions/{vid}/en-ligne", data={}).status_code == 403,
        "sans jeton CSRF : 403")

(k, m), s = action("7.3.0", "en-ligne")
verifie(k == "refus" and m == "Seule une version vérifiée peut être mise en ligne.",
        f"E3 rejetée → refusée : {m}")
(k, m), s = action("7.1.0", "en-ligne")
verifie(k == "ok" and s["7.1.0"] == "en_ligne", "E3 7.1.0 en ligne")
(k, m), s = action("7.2.0", "en-ligne")
verifie(s["7.2.0"] == "en_ligne" and s["7.1.0"] == "retiree", "E3 7.2.0 en ligne, 7.1.0 retirée")
(k, m), s = action("7.2.0", "supprimer")
verifie(k == "refus" and "mettez d'abord une autre version en ligne" in m,
        f"E5 suppression de la version en ligne refusée : {m}")
(k, m), s = action("7.1.0", "en-ligne")
verifie(s["7.1.0"] == "en_ligne" and s["7.2.0"] == "retiree", "E4 7.1.0 rétablie")
(k, m), s = action("7.3.0", "supprimer")
verifie(k == "ok" and "7.3.0" not in s, "E5 version rejetée supprimée")
(k, m), s = action("7.2.0", "en-ligne")
verifie(s["7.2.0"] == "en_ligne", "7.2.0 de nouveau en ligne")
h = page("/admin/versions?statut=rejetee")
verifie(statuts(h) == {"7.3.1": "rejetee"} and "Nombre de triplets différent" in h,
        "E6 filtre « rejetée » : seules les rejetées, avec leur raison")

print("\nTOUT EST OK" if ok else "\nDES ÉCHECS")
sys.exit(0 if ok else 1)
