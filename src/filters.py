from __future__ import annotations

import re
from datetime import date, timedelta

from src.config import get_aliases, get_preferred, get_settings, get_tech_names
from src.models import JobOffer

TITLE_INCLUDE = re.compile(
    r"(front[\s-]?end|frontend|full[\s-]?stack|fullstack|"
    r"react|vue|angular|next\.?js|typescript|"
    r"d[eé]veloppeur|developer|engineer|ing[eé]nieur|"
    r"software|web)",
    re.I,
)

TITLE_EXCLUDE = re.compile(
    r"(devops|sre|data\s*scientist|data\s*engineer|machine\s*learning|"
    r"\bai\s*engineer\b|product\s*manager|project\s*manager|office\s*assistant|"
    r"sales|account\s*executive|recruiter|talent|"
    r"customer\s*success|support\s*specialist|qa\s*analyst|"
    r"network\s*planning|python\s*engineer|"
    r"backend\s*engineer|back[\s-]?end\s*engineer|"
    r"android|ios\s*engineer|mobile/android)",
    re.I,
)

FRONT_SIGNAL = re.compile(
    r"(front[\s-]?end|frontend|react|vue\.?js|angular|next\.?js|"
    r"typescript|tailwind|ui\s*engineer|web\s*developer)",
    re.I,
)

# Signaux forts d'annonce rédigée en allemand (pas le marché DE)
GERMAN_LANGUAGE = re.compile(
    r"("
    r"\bm/?w/?d\b|\bw/?m/?d\b|\(m/w/d\)|\(w/m/d\)|"
    r"entwickler(?:in)?|"
    r"mit\s+schwerpunkt|gesucht|vollzeit|teilzeit|"
    r"berufserfahrung|festanstellung|homeoffice|"
    r"stellenangebot|wir\s+suchen|für\s+unser|"
    r"kenntnisse|mindestens|jahre\s+erfahrung|"
    r"bewerbung|gehalt|unbefristet|"
    r"frontend-/|backend-/"
    r")",
    re.I,
)

# Mots FR explicites (pour trancher si besoin)
FRENCH_LANGUAGE = re.compile(
    r"("
    r"d[eé]veloppeur(?:se)?|ing[eé]nieur(?:e)?|"
    r"\bh/f\b|\(h/f\)|\bf/h\b|\(f/h\)|"
    r"cdi|cdd|freelance|mission|t[eé]l[eé]travail|"
    r"exp[eé]rience|ans\s+d['eé]|poste|"
    r"recrute|recherche|profil"
    r")",
    re.I,
)

ENGLISH_LANGUAGE = re.compile(
    r"("
    r"\bdeveloper\b|\bengineer\b|\bsoftware\b|\bremote\b|"
    r"\bfull[\s-]?stack\b|\bfront[\s-]?end\b|\bexperience\b|"
    r"\byears?\b|\blooking\s+for\b|\bwe\s+are\b|\bjoin\s+our\b"
    r")",
    re.I,
)


def _build_patterns() -> dict[str, re.Pattern[str]]:
    aliases = get_aliases()
    patterns: dict[str, re.Pattern[str]] = {}
    for tech in get_tech_names():
        variants = [tech, *(aliases.get(tech, []))]
        parts = []
        for v in variants:
            escaped = re.escape(v.lower())
            escaped = escaped.replace(r"\ ", r"[\s_-]*")
            parts.append(escaped)
        patterns[tech] = re.compile(
            r"(?<![a-z0-9])(" + "|".join(parts) + r")(?![a-z0-9])", re.I
        )
    return patterns


_PATTERNS = _build_patterns()


def extract_techs(*texts: str) -> list[str]:
    blob = "\n".join(t for t in texts if t)
    found: list[str] = []
    for tech, pattern in _PATTERNS.items():
        if pattern.search(blob):
            found.append(tech)
    return found


def is_german_offer(offer: JobOffer) -> bool:
    """True si l'offre est rédigée en allemand (indépendamment du pays)."""
    title = offer.title or ""
    desc = (offer.description or "")[:2000]
    blob = f"{title}\n{desc}"

    # Titre clairement allemand
    if GERMAN_LANGUAGE.search(title):
        return True

    # Description majoritairement allemande
    de_hits = len(GERMAN_LANGUAGE.findall(desc))
    fr_hits = len(FRENCH_LANGUAGE.findall(blob))
    en_hits = len(ENGLISH_LANGUAGE.findall(blob))
    if de_hits >= 2 and de_hits > fr_hits and de_hits > en_hits:
        return True

    return False


def is_allowed_language(offer: JobOffer) -> bool:
    """Ne garde que FR / EN — la localisation n'entre pas en jeu."""
    if is_german_offer(offer):
        return False

    title = offer.title or ""
    blob = f"{title}\n{(offer.description or '')[:1500]}"

    has_fr = bool(FRENCH_LANGUAGE.search(blob))
    has_en = bool(ENGLISH_LANGUAGE.search(blob))
    # Titre tech court sans marqueur clair (ex: "React Developer") → OK
    if not has_fr and not has_en:
        return not bool(GERMAN_LANGUAGE.search(blob))

    allowed = {
        x.strip().lower()
        for x in get_settings().allowed_languages.split(",")
        if x.strip()
    }
    if has_fr and "fr" in allowed:
        return True
    if has_en and "en" in allowed:
        return True
    return False


def looks_like_frontend(offer: JobOffer) -> bool:
    title = offer.title or ""
    if TITLE_EXCLUDE.search(title):
        return False
    if not TITLE_INCLUDE.search(title):
        return False
    blob = f"{title}\n{offer.description[:1500]}\n{' '.join(offer.techs)}"
    return bool(FRONT_SIGNAL.search(blob))


def score_offer(offer: JobOffer) -> float:
    settings = get_settings()
    techs = set(offer.techs)
    score = float(len(techs))
    preferred = set(get_preferred())
    if settings.prefer_react and preferred & techs:
        score += 3.0
    if "TypeScript" in techs:
        score += 1.0
    if "Next" in techs:
        score += 1.0
    if FRONT_SIGNAL.search(offer.title or ""):
        score += 2.0
    if FRENCH_LANGUAGE.search(offer.title or ""):
        score += 1.5
    return score


def _canonicalize_techs(raw: list[str]) -> list[str]:
    merged: list[str] = []
    for t in raw:
        canon = next((c for c in get_tech_names() if c.lower() == t.lower()), None)
        if canon and canon not in merged:
            merged.append(canon)
    return merged


def is_recent_enough(offer: JobOffer) -> bool:
    """Exclut les offres plus vieilles que MAX_OFFER_AGE_DAYS (si date connue)."""
    settings = get_settings()
    max_days = settings.max_offer_age_days
    if max_days <= 0:
        return True
    if offer.posted_at is None:
        # Pas de date → on garde (évite de perdre des sources sans chrono)
        return True
    cutoff = date.today() - timedelta(days=max_days)
    return offer.posted_at >= cutoff


def filter_and_enrich(offers: list[JobOffer]) -> list[JobOffer]:
    settings = get_settings()
    enriched: list[JobOffer] = []

    for offer in offers:
        from_text = extract_techs(offer.title, offer.description)
        from_tags = _canonicalize_techs(offer.techs)
        if FRONT_SIGNAL.search(offer.title or ""):
            merged = _canonicalize_techs([*from_text, *from_tags])
        else:
            merged = from_text or from_tags
        offer.techs = merged

        if len(offer.techs) < settings.min_tech_matches:
            continue
        if not looks_like_frontend(offer):
            continue
        if not is_allowed_language(offer):
            continue
        if not is_recent_enough(offer):
            continue

        offer.score = score_offer(offer)
        offer.ensure_unique_id()
        enriched.append(offer)

    enriched.sort(
        key=lambda o: (-o.score, -(o.posted_at.toordinal() if o.posted_at else 0), o.title)
    )
    return enriched
