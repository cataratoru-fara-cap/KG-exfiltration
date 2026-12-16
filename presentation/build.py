#!/usr/bin/env python3
"""Builds the talk: one self-contained HTML file, and its PDF.

    python3 presentation/build.py          → presentation/soutenance.html + soutenance.pdf
    python3 presentation/build.py --html   → the HTML only

src/deck.html, deck.css, deck.js are assembled; fonts (assets/fonts), icons
(assets/icons, Font Awesome Free) and images (assets/img, and the screenshots of
docs/img, made by docs/captures.py) are inlined, so the file opens offline from
anywhere (Moodle, a USB stick). The PDF is one screenshot per stop, taken by
headless Chromium: exactly what the audience sees, without the camera moves.
Needs Pillow; the PDF needs chromium.
"""
from __future__ import annotations

import base64
import io
import os
import re
import subprocess
import sys
import tempfile

from PIL import Image

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
SRC, ASSETS = os.path.join(ICI, "src"), os.path.join(ICI, "assets")
SORTIE = os.path.join(ICI, "soutenance.html")
PDF = os.path.join(ICI, "soutenance.pdf")

POLICES = [("Fira Sans", 400, "fira-sans-latin-400-normal.woff2"),
           ("Fira Sans", 500, "fira-sans-latin-500-normal.woff2"),
           ("Fira Sans", 600, "fira-sans-latin-600-normal.woff2"),
           ("Fira Sans", 700, "fira-sans-latin-700-normal.woff2"),
           ("Fira Mono", 400, "fira-mono-latin-400-normal.woff2")]

# Screenshots from docs/img: (crop box in pixels or None, width once resized)
CAPTURES = {"versions": ((0, 0, 2560, 1090), 1600),
            "console": (None, 1400),
            "refus": ((0, 0, 1830, 880), 1300)}


def b64(data: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def polices() -> str:
    css = []
    for famille, poids, fichier in POLICES:
        with open(os.path.join(ASSETS, "fonts", fichier), "rb") as fh:
            url = b64(fh.read(), "font/woff2")
        css.append(f"@font-face {{ font-family: '{famille}'; font-weight: {poids}; font-style: normal; "
                   f"font-display: block; src: url({url}) format('woff2'); }}")
    return "\n".join(css)


def icone(nom: str) -> str:
    with open(os.path.join(ASSETS, "icons", nom + ".svg"), encoding="utf-8") as fh:
        svg = fh.read()
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S)
    return svg.replace("<svg ", '<svg class="icon" aria-hidden="true" ', 1)


def image(nom: str) -> str:
    if nom in CAPTURES:
        boite, largeur = CAPTURES[nom]
        im = Image.open(os.path.join(RACINE, "docs", "img", nom + ".png")).convert("RGB")
        if boite:
            im = im.crop(boite)
        if im.width > largeur:
            im = im.resize((largeur, round(im.height * largeur / im.width)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=90, method=6)
        return b64(buf.getvalue(), "image/webp")
    chemin = os.path.join(ASSETS, "img", nom)
    mime = "image/jpeg" if nom.endswith((".jpg", ".jpeg")) else "image/png"
    with open(chemin, "rb") as fh:
        return b64(fh.read(), mime)


def construire() -> None:
    lire = lambda n: open(os.path.join(SRC, n), encoding="utf-8").read()  # noqa: E731
    html = lire("deck.html")
    html = html.replace("{{FONTS}}", polices()).replace("{{CSS}}", lire("deck.css"))
    html = html.replace("{{JS}}", lire("deck.js"))
    html = re.sub(r"\{\{icon:([\w-]+)\}\}", lambda m: icone(m.group(1)), html)
    cache: dict[str, str] = {}
    html = re.sub(r"\{\{img:([\w.-]+)\}\}", lambda m: cache.setdefault(m.group(1), image(m.group(1))), html)
    restes = re.findall(r"\{\{[^}]+\}\}", html)
    if restes:
        sys.exit(f"placeholders left: {restes}")
    with open(SORTIE, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"{os.path.relpath(SORTIE, RACINE)}: {len(html) / 1e6:.1f} Mo")


def imprimer() -> None:
    """The PDF: each stop as the audience sees it (1600 × 900, at 2× for sharpness)."""
    with open(SORTIE, encoding="utf-8") as fh:
        html = fh.read()
    n = 2 + html.count('<div class="chapter"') + html.count('<article class="slide"')  # + final view
    pages = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(1, n + 1):
            png = os.path.join(tmp, f"{i:02d}.png")
            subprocess.run(["chromium", "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                            "--window-size=1600,900", "--force-device-scale-factor=2",
                            "--virtual-time-budget=6000", f"--screenshot={png}", f"file://{SORTIE}#{i}"],
                           check=True, capture_output=True, timeout=120)
            pages.append(Image.open(png).convert("RGB"))
    pages[0].save(PDF, "PDF", save_all=True, append_images=pages[1:], resolution=192, quality=90)
    print(f"{os.path.relpath(PDF, RACINE)}: {len(pages)} pages, {os.path.getsize(PDF) / 1e6:.1f} Mo")


if __name__ == "__main__":
    construire()
    if "--html" not in sys.argv:
        imprimer()
