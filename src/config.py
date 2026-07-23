from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]
TECHS_PATH = ROOT / "config" / "techs.yaml"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_sheets_id: str = ""
    google_service_account_file: str = "service_account.json"
    google_service_account_json: str = ""

    linkedin_keywords: str = "frontend react typescript"
    linkedin_location: str = "France"
    linkedin_enabled: bool = True

    min_tech_matches: int = 1
    prefer_react: bool = True
    location_hint: str = "France,Remote,Télétravail,Worldwide"
    # Langues acceptées — la localisation n'est pas un critère d'exclusion
    allowed_languages: str = "fr,en"
    # legacy .env — ignoré (filtre = langue seule)
    exclude_de_locations: bool = False
    # Âge max d'une offre (jours). Au-delà → ignorée. 0 = pas de limite.
    max_offer_age_days: int = 30

    dry_run: bool = False
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def load_tech_config() -> dict[str, Any]:
    with TECHS_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def get_tech_names() -> list[str]:
    return list(load_tech_config()["techs"])


def get_aliases() -> dict[str, list[str]]:
    return dict(load_tech_config().get("aliases", {}))


def get_preferred() -> list[str]:
    return list(load_tech_config().get("preferred", ["React"]))


def get_job_keywords() -> list[str]:
    return list(load_tech_config().get("job_keywords", []))
