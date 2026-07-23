from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from src.config import get_settings
from src.models import JobOffer
from src.sources.base import BaseSource

logger = logging.getLogger(__name__)


def _parse_relative_date(text: str) -> date | None:
    text = (text or "").strip().lower()
    today = date.today()
    if not text:
        return None
    if "just now" in text or "aujourd" in text or "minute" in text or "hour" in text or "heure" in text:
        return today
    m = re.search(r"(\d+)\s*(day|days|jour|jours)", text)
    if m:
        return today - timedelta(days=int(m.group(1)))
    m = re.search(r"(\d+)\s*(week|weeks|semaine|semaines)", text)
    if m:
        return today - timedelta(weeks=int(m.group(1)))
    m = re.search(r"(\d+)\s*(month|months|mois)", text)
    if m:
        return today - timedelta(days=30 * int(m.group(1)))
    return today


class LinkedInSource(BaseSource):
    """
    Collecte via l'endpoint guest LinkedIn Jobs (HTML).

    Attention : le scraping LinkedIn peut contrevenir aux CGU et est fragile
    (anti-bot, HTML changeant). Usage personnel / à tes risques.
    Désactive avec LINKEDIN_ENABLED=false si besoin.
    """

    name = "linkedin"
    BASE = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

    def fetch(self) -> list[JobOffer]:
        settings = get_settings()
        if not settings.linkedin_enabled:
            logger.info("LinkedIn désactivé (LINKEDIN_ENABLED=false)")
            return []

        keywords = settings.linkedin_keywords
        location = settings.linkedin_location
        offers: list[JobOffer] = []
        seen_urls: set[str] = set()

        headers = {
            **dict(self.client.headers),
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
        }

        # Quelques pages (0, 25, 50) — rester léger pour limiter le rate-limit
        for start in (0, 25, 50):
            params = {
                "keywords": keywords,
                "location": location,
                "f_TPR": "r604800",  # 7 derniers jours
                "f_WT": "2",  # remote (souvent pertinent) — retiré si trop restrictif
                "start": str(start),
            }
            # Deux passes : remote puis toutes localisations FR
            for with_remote in (True, False):
                query = dict(params)
                if not with_remote:
                    query.pop("f_WT", None)
                url = f"{self.BASE}?keywords={quote_plus(query['keywords'])}"
                url += f"&location={quote_plus(query['location'])}"
                url += f"&f_TPR={query['f_TPR']}&start={query['start']}"
                if "f_WT" in query:
                    url += f"&f_WT={query['f_WT']}"

                try:
                    response = self.client.get(url, headers=headers)
                    if response.status_code in {429, 999}:
                        logger.warning("LinkedIn rate-limit / block (%s)", response.status_code)
                        return offers
                    response.raise_for_status()
                except Exception as exc:
                    logger.warning("LinkedIn fetch échoué (start=%s): %s", start, exc)
                    continue

                page_offers = self._parse_html(response.text)
                for offer in page_offers:
                    if offer.url in seen_urls:
                        continue
                    seen_urls.add(offer.url)
                    offers.append(offer)

        logger.info("LinkedIn: %s offres brutes", len(offers))
        return offers

    def _parse_html(self, html: str) -> list[JobOffer]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select("li")
        offers: list[JobOffer] = []

        for card in cards:
            link = card.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
            title_el = card.select_one("h3.base-search-card__title, h3")
            company_el = card.select_one("h4.base-search-card__subtitle, h4")
            time_el = card.select_one("time")

            if not link or not title_el:
                continue

            href = link.get("href") or ""
            # Canonicaliser l'URL job LinkedIn
            m = re.search(r"/jobs/view/(\d+)", href)
            if m:
                href = f"https://www.linkedin.com/jobs/view/{m.group(1)}"
            else:
                href = href.split("?")[0]

            posted = None
            if time_el:
                posted = _parse_relative_date(time_el.get_text(" ", strip=True))
                datetime_attr = time_el.get("datetime")
                if datetime_attr:
                    try:
                        posted = date.fromisoformat(datetime_attr[:10])
                    except ValueError:
                        pass

            title = title_el.get_text(" ", strip=True)
            company = company_el.get_text(" ", strip=True) if company_el else ""
            location_el = card.select_one(
                "span.job-search-card__location, .base-search-card__metadata span"
            )
            location = location_el.get_text(" ", strip=True) if location_el else ""

            offers.append(
                JobOffer(
                    title=title,
                    url=href,
                    techs=[],
                    posted_at=posted,
                    company=company,
                    source=self.name,
                    description=f"{title} {company}",
                    location=location,
                )
            )
        return offers
