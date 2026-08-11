from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Permet `python -m src.main` depuis la racine du projet
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import get_settings
from src.filters import filter_and_enrich
from src.models import JobOffer, ScrapeResult
from src.sheets import append_offers, existing_ids, open_worksheet
from src.sources import (
    ArbeitnowSource,
    FreeWorkSource,
    HimalayasSource,
    JobicySource,
    LinkedInSource,
    RemoteOKSource,
    RemotiveSource,
    WeWorkRemotelySource,
    WelcomeToTheJungleSource,
)
from src.sources.base import BaseSource
from src.ssl_fix import ensure_ssl_trust

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("job-aggregator")

# Avast (et co.) interceptent le HTTPS → sans ça : CERTIFICATE_VERIFY_FAILED
ensure_ssl_trust()



def build_sources() -> list[BaseSource]:
    return [
        RemotiveSource(),
        RemoteOKSource(),
        ArbeitnowSource(),
        LinkedInSource(),
        WelcomeToTheJungleSource(),
        FreeWorkSource(),
        JobicySource(),
        HimalayasSource(),
        WeWorkRemotelySource(),
    ]


def collect_all(sources: list[BaseSource]) -> tuple[list[JobOffer], list[str]]:
    offers: list[JobOffer] = []
    errors: list[str] = []
    for source in sources:
        try:
            batch = source.fetch()
            logger.info("%s: %s offres récupérées", source.name, len(batch))
            offers.extend(batch)
        except Exception as exc:
            msg = f"{source.name}: {exc}"
            logger.exception("Erreur source %s", source.name)
            errors.append(msg)
    return offers, errors


def dedupe_against(existing: set[str], offers: list[JobOffer]) -> tuple[list[JobOffer], int]:
    new_offers: list[JobOffer] = []
    skipped = 0
    seen_batch: set[str] = set()
    for offer in offers:
        offer.ensure_unique_id()
        if offer.unique_id in existing or offer.unique_id in seen_batch:
            skipped += 1
            continue
        seen_batch.add(offer.unique_id)
        new_offers.append(offer)
    return new_offers, skipped


def run(dry_run: bool | None = None) -> ScrapeResult:
    settings = get_settings()
    logging.getLogger().setLevel(settings.log_level.upper())
    is_dry = settings.dry_run if dry_run is None else dry_run

    result = ScrapeResult()
    sources = build_sources()
    raw, errors = collect_all(sources)
    result.fetched = len(raw)
    result.errors = errors

    matched = filter_and_enrich(raw)
    result.matched = len(matched)
    logger.info("Après filtre tech/front: %s offres", len(matched))

    if is_dry:
        for offer in matched[:30]:
            logger.info(
                "[DRY] %s | %s | %s | %s | score=%.1f",
                offer.source,
                offer.company,
                offer.title,
                ", ".join(offer.techs),
                offer.score,
            )
        result.new = len(matched)
        logger.info("DRY_RUN: aucune écriture Google Sheets (%s offres matchées)", len(matched))
        return result

    worksheet = open_worksheet()
    known = existing_ids(worksheet)
    fresh, skipped = dedupe_against(known, matched)
    result.skipped_duplicates = skipped
    result.new = append_offers(worksheet, fresh)
    logger.info(
        "Écriture terminée: %s nouvelles / %s doublons ignorés / %s matchées",
        result.new,
        result.skipped_duplicates,
        result.matched,
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Agrégateur d'offres front-end → Google Sheets")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parcourt les sources sans écrire dans Google Sheets",
    )
    args = parser.parse_args()
    result = run(dry_run=args.dry_run or None)
    if result.errors:
        logger.warning("Erreurs sources: %s", "; ".join(result.errors))
        # Ne pas faire échouer tout le run si au moins une source a marché
        if result.fetched == 0:
            sys.exit(1)


if __name__ == "__main__":
    main()
