"""Corrige les erreurs SSL sous Windows quand un antivirus intercepte le HTTPS.

Avast (et similaires) injectent leur propre CA. Python/certifi ne la connaissent
pas → CERTIFICATE_VERIFY_FAILED. On fusionne alors cette CA avec le bundle certifi
et on pointe SSL_CERT_FILE / REQUESTS_CA_BUNDLE dessus.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
COMBINED_BUNDLE = ROOT / ".venv" / "cacert-with-avast.pem"

# Chemins connus du certificat racine Avast Web Shield
AVAST_CA_CANDIDATES = (
    Path(r"C:\ProgramData\Avast Software\Avast\wscert.pem"),
    Path(r"C:\Program Files\Avast Software\Avast\wscert.pem"),
)


def ensure_ssl_trust() -> None:
    if os.name != "nt":
        return
    if os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE"):
        return

    avast_ca = next((p for p in AVAST_CA_CANDIDATES if p.is_file()), None)
    if avast_ca is None:
        return

    try:
        import certifi
    except ImportError:
        return

    try:
        combined = Path(certifi.where()).read_bytes() + b"\n" + avast_ca.read_bytes()
        COMBINED_BUNDLE.parent.mkdir(parents=True, exist_ok=True)
        COMBINED_BUNDLE.write_bytes(combined)
        path = str(COMBINED_BUNDLE.resolve())
        os.environ["SSL_CERT_FILE"] = path
        os.environ["REQUESTS_CA_BUNDLE"] = path
        logger.info("SSL: CA Avast ajoutée au trust store (%s)", avast_ca)
    except OSError as exc:
        logger.warning("SSL: impossible de fusionner la CA Avast: %s", exc)
