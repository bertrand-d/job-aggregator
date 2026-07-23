from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "ref",
    "source",
}


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS
    ]
    clean = parts._replace(
        scheme=parts.scheme.lower(),
        netloc=parts.netloc.lower(),
        path=parts.path.rstrip("/") or "/",
        query=urlencode(query),
        fragment="",
    )
    return urlunsplit(clean)


def normalize_text(value: str) -> str:
    text = value.lower().strip()
    text = re.sub(r"[^\w\s+.#]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text)


def make_unique_id(url: str, title: str = "", company: str = "") -> str:
    canonical = canonicalize_url(url) if url else ""
    if canonical and canonical not in {"/", "http://", "https://"}:
        base = canonical
    else:
        base = f"{normalize_text(title)}|{normalize_text(company)}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]
