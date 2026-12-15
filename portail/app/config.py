"""Réglages du portail, lus dans l'environnement (fichier .env de Docker Compose)."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Reglages(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://portail:portail@postgres:5432/portail"

    fuseki_url: str = "http://fuseki:3030"
    fuseki_admin_password: str = Field(min_length=12)
    graphe_base: str = "https://meme4.science/atlas/version/"

    publish_token: str = Field(min_length=24)      # jeton de publication (E1)
    admin_user: str = "mainteneur"
    admin_password: str = Field(min_length=12)     # console des versions (HTTP Basic)
    secret: str = Field(min_length=32)             # empreinte des adresses IP, CSRF

    root_path: str = "/atlas"
    data_dir: str = "/data"
    cookie_secure: bool = True

    # La règle (devoir 1, section 4)
    delai_requete_s: int = 30
    lignes_max: int = 10_000
    file_max: int = 50
    texte_max: int = 20_000
    versions_chargees_max: int = 2                 # en ligne + la dernière retirée (E4)

    @property
    def fuseki_query(self) -> str:
        return f"{self.fuseki_url}/atlas/query"

    @property
    def fuseki_rw_query(self) -> str:
        return f"{self.fuseki_url}/atlas-rw/query"

    @property
    def fuseki_data(self) -> str:
        return f"{self.fuseki_url}/atlas-rw/data"

    def graphe(self, numero: str) -> str:
        return self.graphe_base + numero


@lru_cache
def reglages() -> Reglages:
    return Reglages()  # type: ignore[call-arg]
