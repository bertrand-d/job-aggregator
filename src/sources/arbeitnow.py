from __future__ import annotations

from src.models import JobOffer, parse_date
from src.sources.base import BaseSource


class ArbeitnowSource(BaseSource):
    """API publique Arbeitnow (EU / remote)."""

    name = "arbeitnow"
    URL = "https://www.arbeitnow.com/api/job-board-api"

    def fetch(self) -> list[JobOffer]:
        response = self.client.get(self.URL)
        response.raise_for_status()
        payload = response.json()
        offers: list[JobOffer] = []

        for job in payload.get("data", []):
            tags = [str(t) for t in job.get("tags") or []]
            job_types = [str(t) for t in job.get("job_types") or []]
            offers.append(
                JobOffer(
                    title=job.get("title") or "",
                    url=job.get("url") or "",
                    techs=[*tags, *job_types],
                    posted_at=parse_date(job.get("created_at")),
                    company=job.get("company_name") or "",
                    source=self.name,
                    description=job.get("description") or "",
                    location=job.get("location") or "",
                )
            )
        return offers
