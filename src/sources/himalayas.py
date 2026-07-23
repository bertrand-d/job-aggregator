from __future__ import annotations

from src.models import JobOffer, parse_date
from src.sources.base import BaseSource


class HimalayasSource(BaseSource):
    """API publique Himalayas — remote jobs."""

    name = "himalayas"
    URL = "https://himalayas.app/jobs/api"

    def fetch(self) -> list[JobOffer]:
        response = self.client.get(self.URL, params={"limit": 100})
        response.raise_for_status()
        offers: list[JobOffer] = []

        for job in response.json().get("jobs", []):
            url = job.get("applicationLink") or job.get("guid") or ""
            if not url:
                continue
            categories = job.get("categories") or []
            parent = job.get("parentCategories") or []
            techs = [str(c) for c in [*categories, *parent]]
            locs = job.get("locationRestrictions") or []
            location = ", ".join(str(x) for x in locs) if locs else "Remote"

            offers.append(
                JobOffer(
                    title=job.get("title") or "",
                    url=url,
                    techs=techs,
                    posted_at=parse_date(job.get("pubDate")),
                    company=job.get("companyName") or "",
                    source=self.name,
                    description=job.get("description") or job.get("excerpt") or "",
                    location=location,
                )
            )
        return offers
