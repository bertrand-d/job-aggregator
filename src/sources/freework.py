from __future__ import annotations

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.models import JobOffer
from src.sources.base import BaseSource

logger = logging.getLogger(__name__)


class FreeWorkSource(BaseSource):
    """Free-Work (FR) — offres / missions tech via HTML."""

    name = "freework"
    BASE = "https://www.free-work.com"
    SEARCHES = [
        "/fr/tech-it/jobs?query=react+frontend&page=1",
        "/fr/tech-it/jobs?query=d%C3%A9veloppeur+front-end&page=1",
        "/fr/tech-it/jobs?query=typescript+react&page=1",
    ]

    def fetch(self) -> list[JobOffer]:
        offers: list[JobOffer] = []
        seen: set[str] = set()
        headers = {
            **dict(self.client.headers),
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "fr-FR,fr;q=0.9",
        }

        for path in self.SEARCHES:
            try:
                response = self.client.get(urljoin(self.BASE, path), headers=headers)
                response.raise_for_status()
            except Exception as exc:
                logger.warning("Free-Work fetch échoué (%s): %s", path, exc)
                continue

            for offer in self._parse_html(response.text):
                if offer.url in seen:
                    continue
                seen.add(offer.url)
                offers.append(offer)

        logger.info("Free-Work: %s offres brutes", len(offers))
        return offers

    def _parse_html(self, html: str) -> list[JobOffer]:
        soup = BeautifulSoup(html, "html.parser")
        offers: list[JobOffer] = []

        for a in soup.select('a[href*="/job-mission/"]'):
            href = a.get("href") or ""
            if not href:
                continue

            heading = a.select_one("h1, h2, h3, h4, strong")
            title = (heading.get_text(" ", strip=True) if heading else "") or ""
            if not title:
                # Fallback: premier segment propre du lien
                raw = a.get_text("\n", strip=True)
                title = next(
                    (
                        line.strip()
                        for line in raw.split("\n")
                        if line.strip()
                        and line.strip().lower() not in {"voir cette offre", "voir l'offre", "candidater"}
                        and len(line.strip()) > 8
                    ),
                    "",
                )
            # Couper le bruit marketing collé
            for stopper in ("Publiée", "Publié", "Voir cette offre", "CDI Offre", "Freelance CDI"):
                if stopper in title and title.index(stopper) > 10:
                    title = title[: title.index(stopper)].strip()
            title = re.sub(r"\s+", " ", title).strip()
            if not title or title.lower() in {"voir cette offre", "voir l'offre", "candidater"}:
                continue
            if len(title) > 140:
                title = title[:137] + "…"

            url = urljoin(self.BASE, href.split("?")[0])
            slug_techs = re.findall(
                r"(react|angular|vue|typescript|javascript|node|next)",
                href,
                flags=re.I,
            )
            techs = list(
                dict.fromkeys("Next" if t.lower() == "next" else t.capitalize() for t in slug_techs)
            )

            offers.append(
                JobOffer(
                    title=title,
                    url=url,
                    techs=techs,
                    company="",
                    source=self.name,
                    description=f"{title} {' '.join(techs)}",
                    location="France",
                )
            )

        unique: dict[str, JobOffer] = {}
        for offer in offers:
            prev = unique.get(offer.url)
            if not prev or len(offer.title) > len(prev.title):
                unique[offer.url] = offer
        return list(unique.values())
