from __future__ import annotations

from datetime import datetime, timezone

from src.models import JobOffer, parse_date
from src.sources.base import BaseSource


class RemoteOKSource(BaseSource):
    """API publique RemoteOK."""

    name = "remoteok"
    URL = "https://remoteok.com/api"

    def fetch(self) -> list[JobOffer]:
        headers = {
            **dict(self.client.headers),
            "User-Agent": "JobAggregator/1.0 (personal research bot)",
        }
        response = self.client.get(self.URL, headers=headers)
        response.raise_for_status()
        payload = response.json()
        offers: list[JobOffer] = []

        for job in payload:
            if not isinstance(job, dict) or "id" not in job:
                continue  # first item is metadata
            tags = [str(t) for t in job.get("tags") or []]
            epoch = job.get("epoch") or job.get("date")
            posted = None
            if isinstance(epoch, (int, float)):
                posted = datetime.fromtimestamp(epoch, tz=timezone.utc).date()
            else:
                posted = parse_date(str(epoch) if epoch else None)

            url = job.get("url") or job.get("apply_url") or ""
            if url and url.startswith("/"):
                url = f"https://remoteok.com{url}"

            offers.append(
                JobOffer(
                    title=job.get("position") or job.get("title") or "",
                    url=url,
                    techs=tags,
                    posted_at=posted,
                    company=job.get("company") or "",
                    source=self.name,
                    description=job.get("description") or "",
                    location=job.get("location") or "",
                )
            )
        return offers
