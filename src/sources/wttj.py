from __future__ import annotations

import logging

from src.models import JobOffer, parse_date
from src.sources.base import BaseSource

logger = logging.getLogger(__name__)

# Clés Algolia publiques embarquées dans le front WTTJ (peuvent changer).
ALGOLIA_APP_ID = "CSEKHVMS53"
ALGOLIA_API_KEY = "4bd8f6215d0cc52b26430765769e65a0"
ALGOLIA_INDEX = "wttj_jobs_production_fr"


class WelcomeToTheJungleSource(BaseSource):
    """Welcome to the Jungle via Algolia (recherche publique)."""

    name = "wttj"

    QUERIES = [
        "frontend react",
        "développeur front-end",
        "react typescript",
        "frontend typescript",
    ]

    def fetch(self) -> list[JobOffer]:
        url = f"https://{ALGOLIA_APP_ID.lower()}-dsn.algolia.net/1/indexes/{ALGOLIA_INDEX}/query"
        headers = {
            **dict(self.client.headers),
            "x-algolia-application-id": ALGOLIA_APP_ID,
            "x-algolia-api-key": ALGOLIA_API_KEY,
            "Content-Type": "application/json",
            "Referer": "https://www.welcometothejungle.com/",
            "Origin": "https://www.welcometothejungle.com",
            "Accept": "application/json",
        }

        offers: list[JobOffer] = []
        seen: set[str] = set()

        for query in self.QUERIES:
            body = {"query": query, "hitsPerPage": 30}
            try:
                response = self.client.post(url, json=body, headers=headers)
                response.raise_for_status()
                hits = response.json().get("hits", [])
            except Exception as exc:
                logger.warning("WTTJ query %r échouée: %s", query, exc)
                continue

            for hit in hits:
                offer = self._parse_hit(hit)
                if not offer or offer.url in seen:
                    continue
                seen.add(offer.url)
                offers.append(offer)

        logger.info("WTTJ: %s offres brutes", len(offers))
        return offers

    def _parse_hit(self, hit: dict) -> JobOffer | None:
        title = hit.get("name") or ""
        org = hit.get("organization") or {}
        company = org.get("name") or "" if isinstance(org, dict) else ""
        org_slug = org.get("slug") or "" if isinstance(org, dict) else ""
        job_slug = hit.get("slug") or hit.get("reference") or ""
        if not title or not job_slug:
            return None

        if org_slug:
            url = f"https://www.welcometothejungle.com/fr/companies/{org_slug}/jobs/{job_slug}"
        else:
            url = f"https://www.welcometothejungle.com/fr/jobs/{job_slug}"

        offices = hit.get("offices") or []
        location_parts = []
        if isinstance(offices, list) and offices and isinstance(offices[0], dict):
            if offices[0].get("city"):
                location_parts.append(offices[0]["city"])
            if offices[0].get("country_code"):
                location_parts.append(offices[0]["country_code"])
        if hit.get("has_remote") or hit.get("remote") in {"fulltime", "partial", "full"}:
            location_parts.append("Remote")

        skills = hit.get("skills") or hit.get("tools") or []
        if isinstance(skills, list):
            techs = [str(s.get("name") if isinstance(s, dict) else s) for s in skills]
        else:
            techs = []

        def _to_str(val) -> str:
            if not val:
                return ""
            if isinstance(val, list):
                return "\n".join(str(v) for v in val)
            return str(val)

        description = "\n\n".join(
            p
            for p in (
                _to_str(hit.get("summary")),
                _to_str(hit.get("profile")),
                _to_str(hit.get("key_missions")),
                " ".join(techs),
            )
            if p
        )

        return JobOffer(
            title=title,
            url=url,
            techs=techs,
            posted_at=parse_date(hit.get("published_at") or hit.get("created_at")),
            company=company,
            source=self.name,
            description=description,
            location=", ".join(location_parts),
        )
