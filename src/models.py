from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class JobOffer(BaseModel):
    title: str
    url: str
    techs: list[str] = Field(default_factory=list)
    posted_at: Optional[date] = None
    company: str = ""
    source: str = ""
    status: str = "en attente"
    response: str = "en attente"
    unique_id: str = ""
    description: str = ""
    location: str = ""
    score: float = 0.0

    @field_validator("url")
    @classmethod
    def strip_url(cls, value: str) -> str:
        return value.strip()

    @field_validator("title", "company")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return " ".join(value.split())

    def ensure_unique_id(self) -> "JobOffer":
        if not self.unique_id:
            from src.dedup import make_unique_id

            self.unique_id = make_unique_id(self.url, self.title, self.company)
        return self


class ScrapeResult(BaseModel):
    fetched: int = 0
    matched: int = 0
    new: int = 0
    skipped_duplicates: int = 0
    errors: list[str] = Field(default_factory=list)


def parse_date(value: str | date | datetime | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:19].replace("Z", ""), fmt.replace("Z", "")).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None
