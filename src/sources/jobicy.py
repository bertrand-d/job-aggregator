from __future__ import annotations

from src.models import JobOffer, parse_date
from src.sources.base import BaseSource


class JobicySource(BaseSource):
    """API publique Jobicy — remote jobs."""

    name = "jobicy"
    URL = "https://jobicy.com/api/v2/remote-jobs"

    TAGS = ["frontend", "javascript", "react", "typescript"]

    def fetch(self) -> list[JobOffer]:
        offers: list[JobOffer] = []
        seen: set[str] = set()

        for tag in self.TAGS:
            response = self.client.get(self.URL, params={"count": 50, "tag": tag})
            response.raise_for_status()
            for job in response.json().get("jobs", []):
                url = job.get("url") or ""
                if not url or url in seen:
                    continue
                seen.add(url)
                industry = job.get("jobIndustry") or []
                if isinstance(industry, str):
                    industry = [industry]
                offers.append(
                    JobOffer(
                        title=job.get("jobTitle") or "",
                        url=url,
                        techs=[str(x) for x in industry],
                        posted_at=parse_date(job.get("pubDate")),
                        company=job.get("companyName") or "",
                        source=self.name,
                        description=job.get("jobDescription") or job.get("jobExcerpt") or "",
                        location=job.get("jobGeo") or "Remote",
                    )
                )
        return offers
