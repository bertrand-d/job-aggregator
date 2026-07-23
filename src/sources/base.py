from __future__ import annotations

from abc import ABC, abstractmethod

import httpx

from src.models import JobOffer

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; JobAggregator/1.0; +https://github.com/local/job-aggregator)"
    ),
    "Accept": "application/json, text/html;q=0.9,*/*;q=0.8",
}


class BaseSource(ABC):
    name: str = "base"

    def __init__(self, client: httpx.Client | None = None):
        self.client = client or httpx.Client(timeout=30.0, headers=DEFAULT_HEADERS, follow_redirects=True)

    @abstractmethod
    def fetch(self) -> list[JobOffer]:
        raise NotImplementedError
