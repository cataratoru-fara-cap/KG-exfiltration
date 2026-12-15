"""Portail public MemeAtlas — l'application web.

    uvicorn app.main:app
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db
from .config import reglages
from .rendu import page
from .routes import admin, api, console, public, requetes
from .visiteur import poser_cookie

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")


@asynccontextmanager
async def cycle(_app: FastAPI):
    db.attendre_base()
    db.appliquer_schema()
    db.pool()
    yield
    db.fermer()


app = FastAPI(title="MemeAtlas — portail public", lifespan=cycle,
              root_path=reglages().root_path, docs_url=None, redoc_url=None,
              openapi_url=None)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
for module in (public, console, requetes, admin, api):
    app.include_router(module.router)


@app.middleware("http")
async def entetes(request: Request, call_next):
    response = await call_next(request)
    poser_cookie(request, response)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    return response


@app.exception_handler(StarletteHTTPException)
async def erreur_http(request: Request, exc: StarletteHTTPException):
    if request.url.path.startswith("/api/") or exc.status_code == 401:
        from fastapi.exception_handlers import http_exception_handler
        return await http_exception_handler(request, exc)
    return page(request, "erreur.html", status_code=exc.status_code,
                code=exc.status_code, message=exc.detail)


@app.get("/sante", response_class=HTMLResponse, include_in_schema=False)
def sante() -> str:
    with db.pool().connection() as c:
        c.execute("SELECT 1")
    return "ok"
