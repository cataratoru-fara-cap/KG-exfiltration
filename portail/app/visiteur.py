"""Le visiteur n'a pas de compte : un jeton aléatoire dans un cookie de son
navigateur relie ses demandes et ses requêtes. La base n'en garde que
l'empreinte ; l'adresse IP n'est gardée que sous forme d'empreinte HMAC.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass

from fastapi import HTTPException, Request, Response

from .config import reglages

COOKIE = "visiteur"
DUREE_COOKIE = 60 * 60 * 24 * 365


@dataclass(frozen=True)
class Visiteur:
    jeton: str            # la valeur du cookie (jamais stockée)
    empreinte: str        # sha256(jeton) : ce que la base garde
    empreinte_ip: str
    nouveau: bool

    @property
    def csrf(self) -> str:
        return hmac.new(reglages().secret.encode(), b"csrf:" + self.jeton.encode(),
                        hashlib.sha256).hexdigest()


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def adresse_ip(request: Request) -> str:
    # nginx remplace X-Real-IP par l'adresse du client ; l'application n'est
    # joignable qu'à travers lui.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def empreinte_ip(ip: str) -> str:
    return hmac.new(reglages().secret.encode(), b"ip:" + ip.encode(), hashlib.sha256).hexdigest()


def visiteur(request: Request) -> Visiteur:
    """Dépendance FastAPI : le visiteur de cette requête (créé si besoin)."""
    if (v := getattr(request.state, "visiteur", None)) is not None:
        return v
    jeton = request.cookies.get(COOKIE, "")
    nouveau = not (32 <= len(jeton) <= 128 and jeton.replace("-", "").replace("_", "").isalnum())
    if nouveau:
        jeton = secrets.token_urlsafe(32)
    v = Visiteur(jeton, _empreinte(jeton), empreinte_ip(adresse_ip(request)), nouveau)
    request.state.visiteur = v
    return v


def poser_cookie(request: Request, response: Response) -> None:
    v: Visiteur | None = getattr(request.state, "visiteur", None)
    if v is not None and v.nouveau:
        response.set_cookie(COOKIE, v.jeton, max_age=DUREE_COOKIE, httponly=True,
                            samesite="lax", secure=reglages().cookie_secure,
                            path=reglages().root_path or "/")


def verifier_csrf(v: Visiteur, jeton_formulaire: str | None) -> None:
    if v.nouveau or not jeton_formulaire or not hmac.compare_digest(v.csrf, jeton_formulaire):
        raise HTTPException(403, "Formulaire expiré : rechargez la page.")
