from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from src.models import JobOffer
from src.sources.base import BaseSource

logger = logging.getLogger(__name__)


class WeWorkRemotelySource(BaseSource):
    """Flux RSS We Work Remotely — front-end."""

    name = "weworkremotely"
    URL = "https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss"

    def fetch(self) -> list[JobOffer]:
        response = self.client.get(self.URL, headers={"Accept": "application/rss+xml, application/xml"})
        response.raise_for_status()
        root = ET.fromstring(response.text)
        offers: list[JobOffer] = []

        for item in root.findall(".//item"):
            title_raw = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            description = (item.findtext("description") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()

            if not title_raw or not link:
                continue

            # Format fréquent: "Company: Title"
            company = ""
            title = title_raw
            if ": " in title_raw:
                company, title = title_raw.split(": ", 1)

            posted = None
            if pub:
                try:
                    posted = parsedate_to_datetime(pub).date()
                except Exception:
                    posted = None

            offers.append(
                JobOffer(
                    title=title.strip(),
                    url=link,
                    techs=[],
                    posted_at=posted,
                    company=company.strip(),
                    source=self.name,
                    description=f"{title_raw}\n{description}",
                    location="Remote",
                )
            )

        logger.info("WeWorkRemotely: %s offres brutes", len(offers))
        return offers
