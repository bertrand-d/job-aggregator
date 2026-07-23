from __future__ import annotations

from src.models import JobOffer, parse_date
from src.sources.base import BaseSource


class RemotiveSource(BaseSource):
    """API publique Remotive — jobs remote tech."""

    name = "remotive"
    URL = "https://remotive.com/api/remote-jobs"

    def fetch(self) -> list[JobOffer]:
        response = self.client.get(self.URL, params={"category": "software-dev"})
        response.raise_for_status()
        payload = response.json()
        offers: list[JobOffer] = []

        for job in payload.get("jobs", []):
            tags = [str(t) for t in job.get("tags") or []]
            offers.append(
                JobOffer(
                    title=job.get("title") or "",
                    url=job.get("url") or "",
                    techs=tags,
                    posted_at=parse_date(job.get("publication_date")),
                    company=job.get("company_name") or "",
                    source=self.name,
                    description=job.get("description") or "",
                    location=job.get("candidate_required_location") or "",
                )
            )
        return offers
