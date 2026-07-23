from __future__ import annotations

import json
import logging
from datetime import datetime, date
from pathlib import Path
from typing import Iterable

import gspread
from google.oauth2.service_account import Credentials

from src.config import ROOT, get_settings
from src.dedup import make_unique_id
from src.models import JobOffer

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

HEADERS = [
    "Titre",
    "Lien",
    "Technos",
    "Date de l'offre",
    "Statut",
    "Entreprise",
    "Source",
    "Score",
    "Réponse",
]

STATUS_OPTIONS = ["en attente", "postulé", "rejeté"]
RESPONSE_OPTIONS = ["en attente", "accepté", "refusé"]
SHEET_TITLE = "Offres"
MAX_ROWS = 3000

# Indices colonnes
COL_LIEN = 1
COL_DATE = 3
COL_STATUT = 4
COL_ENTREPRISE = 5
COL_SOURCE = 6
COL_SCORE = 7
COL_REPONSE = 8

COLUMN_WIDTHS = {
    0: 300,  # Titre
    1: 240,  # Lien
    2: 220,  # Technos
    3: 120,  # Date
    4: 130,  # Statut
    5: 180,  # Entreprise
    6: 110,  # Source
    7: 80,  # Score
    8: 120,  # Réponse
}

SOURCE_COLORS = {
    "linkedin": (
        {"red": 0.88, "green": 0.93, "blue": 0.98},
        {"red": 0.05, "green": 0.28, "blue": 0.53},
    ),
    "remotive": (
        {"red": 0.88, "green": 0.95, "blue": 0.96},
        {"red": 0.05, "green": 0.35, "blue": 0.40},
    ),
    "remoteok": (
        {"red": 0.90, "green": 0.96, "blue": 0.91},
        {"red": 0.13, "green": 0.40, "blue": 0.22},
    ),
    "arbeitnow": (
        {"red": 0.98, "green": 0.93, "blue": 0.88},
        {"red": 0.55, "green": 0.27, "blue": 0.07},
    ),
    "wttj": (
        {"red": 0.90, "green": 0.96, "blue": 0.92},
        {"red": 0.00, "green": 0.45, "blue": 0.32},
    ),
    "freework": (
        {"red": 0.93, "green": 0.95, "blue": 0.98},
        {"red": 0.20, "green": 0.30, "blue": 0.50},
    ),
    "jobicy": (
        {"red": 0.94, "green": 0.96, "blue": 0.98},
        {"red": 0.15, "green": 0.30, "blue": 0.45},
    ),
    "himalayas": (
        {"red": 0.93, "green": 0.97, "blue": 0.95},
        {"red": 0.10, "green": 0.40, "blue": 0.35},
    ),
    "weworkremotely": (
        {"red": 0.98, "green": 0.94, "blue": 0.90},
        {"red": 0.55, "green": 0.25, "blue": 0.10},
    ),
}


def _credentials() -> Credentials:
    settings = get_settings()
    if settings.google_service_account_json:
        info = json.loads(settings.google_service_account_json)
        return Credentials.from_service_account_info(info, scopes=SCOPES)

    path = Path(settings.google_service_account_file)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        raise FileNotFoundError(
            f"Fichier compte de service introuvable: {path}. "
            "Place service_account.json à la racine ou définis GOOGLE_SERVICE_ACCOUNT_JSON."
        )
    return Credentials.from_service_account_file(str(path), scopes=SCOPES)


def format_date_ddmmyyyy(value: date | datetime | str | None) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d-%m-%Y")
    if isinstance(value, date):
        return value.strftime("%d-%m-%Y")
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).strftime("%d-%m-%Y")
        except ValueError:
            continue
    return text


def normalize_score_column(worksheet) -> None:
    """Force la colonne Score en vrais nombres (évite texte / dates locale FR)."""
    raw = worksheet.get("H2:H", value_render_option="FORMATTED_VALUE")
    if not raw:
        return
    cleaned: list[list[float | str]] = []
    changed = False
    for row in raw:
        cell = row[0] if row else ""
        if cell == "" or cell is None:
            cleaned.append([""])
            continue
        try:
            # "8,0" / "8.0" / 8
            text = str(cell).strip().replace(",", ".")
            num = round(float(text), 1)
            # Écarter les dates sérialisées absurdes (ex: 46149)
            if num > 100:
                cleaned.append([""])
                changed = True
                continue
            cleaned.append([num])
            if str(cell).strip() != str(num):
                changed = True
            else:
                # même affichage mais type peut être texte → on réécrit quand même
                changed = True
        except ValueError:
            cleaned.append([""])
            changed = True
    if changed and cleaned:
        worksheet.update(
            range_name=f"H2:H{1 + len(cleaned)}",
            values=cleaned,
            value_input_option="RAW",  # conserve le type number
        )
        logger.info("Colonne Score normalisée (%s cellules)", len(cleaned))


def normalize_date_column(worksheet) -> None:
    """Réécrit la colonne Date au format DD-MM-YYYY."""
    raw = worksheet.get("D2:D", value_render_option="FORMATTED_VALUE")
    if not raw:
        return
    cleaned: list[list[str]] = []
    changed = False
    for row in raw:
        cell = row[0] if row else ""
        formatted = format_date_ddmmyyyy(cell)
        cleaned.append([formatted])
        if formatted != str(cell).strip():
            changed = True
    if cleaned:
        # Toujours réécrire pour uniformiser le format affiché
        worksheet.update(
            range_name=f"D2:D{1 + len(cleaned)}",
            values=cleaned,
            value_input_option="RAW",
        )
        if changed:
            logger.info("Colonne Date normalisée en DD-MM-YYYY (%s cellules)", len(cleaned))


def ensure_reponse_defaults(worksheet) -> None:
    """Remplit la colonne Réponse à 'en attente' pour les lignes déjà présentes."""
    titres = worksheet.col_values(1)
    reponses = worksheet.col_values(COL_REPONSE + 1)
    updates: list[list[str]] = []
    changed = False
    for i in range(1, len(titres)):
        has_row = bool(titres[i].strip())
        current = reponses[i].strip() if i < len(reponses) else ""
        if has_row and not current:
            updates.append(["en attente"])
            changed = True
        elif has_row:
            updates.append([current])
        else:
            updates.append([current] if current else [""])
    if changed and updates:
        worksheet.update(
            range_name=f"I2:I{1 + len(updates)}",
            values=updates,
            value_input_option="RAW",
        )
        logger.info("Colonne Réponse initialisée (en attente)")


def open_worksheet():
    settings = get_settings()
    if not settings.google_sheets_id:
        raise ValueError("GOOGLE_SHEETS_ID manquant dans .env")

    client = gspread.authorize(_credentials())
    spreadsheet = client.open_by_key(settings.google_sheets_id)

    try:
        worksheet = spreadsheet.worksheet(SHEET_TITLE)
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(
            title=SHEET_TITLE, rows=MAX_ROWS, cols=len(HEADERS)
        )

    _ensure_headers(worksheet)
    repair_misplaced_rows(worksheet)
    normalize_score_column(worksheet)
    normalize_date_column(worksheet)
    ensure_reponse_defaults(worksheet)
    _apply_layout(worksheet)
    return worksheet


def _col_letter(n: int) -> str:
    """1 -> A, 8 -> H, 9 -> I…"""
    result = ""
    while n:
        n, rem = divmod(n - 1, 26)
        result = chr(65 + rem) + result
    return result


def _ensure_headers(worksheet) -> None:
    current = worksheet.row_values(1)[: len(HEADERS)]
    if current != HEADERS:
        worksheet.update(range_name=f"A1:{_col_letter(len(HEADERS))}1", values=[HEADERS])


def _count_conditional_rules(worksheet) -> int:
    meta = worksheet.spreadsheet.fetch_sheet_metadata()
    for sheet in meta.get("sheets", []):
        if sheet["properties"]["sheetId"] == worksheet.id:
            return len(sheet.get("conditionalFormats", []))
    return 0


def _clear_validation_request(sheet_id: int, start_col: int, end_col: int) -> dict:
    return {
        "setDataValidation": {
            "range": {
                "sheetId": sheet_id,
                "startRowIndex": 1,
                "endRowIndex": MAX_ROWS,
                "startColumnIndex": start_col,
                "endColumnIndex": end_col,
            }
            # rule omise = suppression de la validation
        }
    }


def _score_format(bg: dict, fg: dict) -> dict:
    return {
        "backgroundColor": bg,
        "textFormat": {"foregroundColor": fg, "bold": True},
    }


def _apply_layout(worksheet) -> None:
    """En-têtes, largeurs, freeze, select Statut uniquement, couleurs."""
    sheet_id = worksheet.id
    requests: list[dict] = []

    # Retirer le filtre auto (flèches "select" sur toutes les colonnes)
    requests.append({"clearBasicFilter": {"sheetId": sheet_id}})

    requests.append(
        {
            "updateSheetProperties": {
                "properties": {
                    "sheetId": sheet_id,
                    "gridProperties": {"frozenRowCount": 1},
                },
                "fields": "gridProperties.frozenRowCount",
            }
        }
    )

    requests.append(
        {
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": len(HEADERS),
                },
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": {"red": 0.12, "green": 0.16, "blue": 0.22},
                        "horizontalAlignment": "CENTER",
                        "verticalAlignment": "MIDDLE",
                        "wrapStrategy": "WRAP",
                        "textFormat": {
                            "foregroundColor": {"red": 1, "green": 1, "blue": 1},
                            "bold": True,
                            "fontSize": 11,
                            "fontFamily": "Google Sans",
                        },
                    }
                },
                "fields": (
                    "userEnteredFormat(backgroundColor,textFormat,"
                    "horizontalAlignment,verticalAlignment,wrapStrategy)"
                ),
            }
        }
    )

    requests.append(
        {
            "updateDimensionProperties": {
                "range": {
                    "sheetId": sheet_id,
                    "dimension": "ROWS",
                    "startIndex": 0,
                    "endIndex": 1,
                },
                "properties": {"pixelSize": 36},
                "fields": "pixelSize",
            }
        }
    )

    for index, width in COLUMN_WIDTHS.items():
        requests.append(
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": index,
                        "endIndex": index + 1,
                    },
                    "properties": {"pixelSize": width},
                    "fields": "pixelSize",
                }
            }
        )

    requests.append(
        {
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 1,
                    "endRowIndex": MAX_ROWS,
                    "startColumnIndex": 0,
                    "endColumnIndex": len(HEADERS),
                },
                "cell": {
                    "userEnteredFormat": {
                        "verticalAlignment": "MIDDLE",
                        "wrapStrategy": "CLIP",
                        "textFormat": {"fontFamily": "Google Sans", "fontSize": 10},
                    }
                },
                "fields": "userEnteredFormat(verticalAlignment,wrapStrategy,textFormat)",
            }
        }
    )

    requests.append(
        {
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 1,
                    "endRowIndex": MAX_ROWS,
                    "startColumnIndex": COL_LIEN,
                    "endColumnIndex": COL_LIEN + 1,
                },
                "cell": {
                    "userEnteredFormat": {
                        "textFormat": {
                            "foregroundColor": {
                                "red": 0.15,
                                "green": 0.39,
                                "blue": 0.92,
                            },
                            "underline": True,
                        }
                    }
                },
                "fields": "userEnteredFormat.textFormat",
            }
        }
    )

    for col in (COL_STATUT, COL_SCORE, COL_REPONSE):
        requests.append(
            {
                "repeatCell": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": 1,
                        "endRowIndex": MAX_ROWS,
                        "startColumnIndex": col,
                        "endColumnIndex": col + 1,
                    },
                    "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                    "fields": "userEnteredFormat.horizontalAlignment",
                }
            }
        )

    # Supprimer toute validation hors Statut (Entreprise, Source, etc.)
    for start, end in (
        (0, COL_STATUT),
        (COL_STATUT + 1, 12),
    ):
        requests.append(_clear_validation_request(sheet_id, start, end))

    # Liste déroulante UNIQUEMENT sur Statut + Réponse
    requests.append(
        {
            "setDataValidation": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 1,
                    "endRowIndex": MAX_ROWS,
                    "startColumnIndex": COL_STATUT,
                    "endColumnIndex": COL_STATUT + 1,
                },
                "rule": {
                    "condition": {
                        "type": "ONE_OF_LIST",
                        "values": [{"userEnteredValue": v} for v in STATUS_OPTIONS],
                    },
                    "showCustomUi": True,
                    "strict": True,
                },
            }
        }
    )
    requests.append(
        {
            "setDataValidation": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 1,
                    "endRowIndex": MAX_ROWS,
                    "startColumnIndex": COL_REPONSE,
                    "endColumnIndex": COL_REPONSE + 1,
                },
                "rule": {
                    "condition": {
                        "type": "ONE_OF_LIST",
                        "values": [{"userEnteredValue": v} for v in RESPONSE_OPTIONS],
                    },
                    "showCustomUi": True,
                    "strict": True,
                },
            }
        }
    )

    for index in range(_count_conditional_rules(worksheet) - 1, -1, -1):
        requests.append(
            {"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": index}}
        )

    rule_index = 0

    status_range = {
        "sheetId": sheet_id,
        "startRowIndex": 1,
        "endRowIndex": MAX_ROWS,
        "startColumnIndex": COL_STATUT,
        "endColumnIndex": COL_STATUT + 1,
    }

    for value, bg, fg in (
        (
            "en attente",
            {"red": 1.0, "green": 0.95, "blue": 0.80},
            {"red": 0.57, "green": 0.25, "blue": 0.05},
        ),
        (
            "postulé",
            {"red": 0.82, "green": 0.94, "blue": 0.86},
            {"red": 0.02, "green": 0.37, "blue": 0.27},
        ),
        (
            "rejeté",
            {"red": 0.99, "green": 0.89, "blue": 0.89},
            {"red": 0.60, "green": 0.11, "blue": 0.11},
        ),
    ):
        requests.append(
            {
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [status_range],
                        "booleanRule": {
                            "condition": {
                                "type": "TEXT_EQ",
                                "values": [{"userEnteredValue": value}],
                            },
                            "format": _score_format(bg, fg),
                        },
                    },
                    "index": rule_index,
                }
            }
        )
        rule_index += 1

    reponse_range = {
        "sheetId": sheet_id,
        "startRowIndex": 1,
        "endRowIndex": MAX_ROWS,
        "startColumnIndex": COL_REPONSE,
        "endColumnIndex": COL_REPONSE + 1,
    }
    for value, bg, fg in (
        (
            "en attente",
            {"red": 1.0, "green": 0.95, "blue": 0.80},
            {"red": 0.57, "green": 0.25, "blue": 0.05},
        ),
        (
            "accepté",
            {"red": 0.82, "green": 0.94, "blue": 0.86},
            {"red": 0.02, "green": 0.37, "blue": 0.27},
        ),
        (
            "refusé",
            {"red": 0.99, "green": 0.89, "blue": 0.89},
            {"red": 0.60, "green": 0.11, "blue": 0.11},
        ),
    ):
        requests.append(
            {
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [reponse_range],
                        "booleanRule": {
                            "condition": {
                                "type": "TEXT_EQ",
                                "values": [{"userEnteredValue": value}],
                            },
                            "format": _score_format(bg, fg),
                        },
                    },
                    "index": rule_index,
                }
            }
        )
        rule_index += 1

    score_range = {
        "sheetId": sheet_id,
        "startRowIndex": 1,
        "endRowIndex": MAX_ROWS,
        "startColumnIndex": COL_SCORE,
        "endColumnIndex": COL_SCORE + 1,
    }

    # Score : 0–3 rouge, 4–6 orange, >6 vert
    score_rules = [
        (
            "NUMBER_LESS",
            ["4"],
            {"red": 0.99, "green": 0.89, "blue": 0.89},
            {"red": 0.60, "green": 0.11, "blue": 0.11},
        ),
        (
            "NUMBER_BETWEEN",
            ["4", "6"],
            {"red": 1.0, "green": 0.94, "blue": 0.84},
            {"red": 0.60, "green": 0.35, "blue": 0.05},
        ),
        (
            "NUMBER_GREATER",
            ["6"],
            {"red": 0.86, "green": 0.95, "blue": 0.91},
            {"red": 0.02, "green": 0.37, "blue": 0.27},
        ),
    ]
    for condition_type, values, bg, fg in score_rules:
        requests.append(
            {
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [score_range],
                        "booleanRule": {
                            "condition": {
                                "type": condition_type,
                                "values": [{"userEnteredValue": v} for v in values],
                            },
                            "format": _score_format(bg, fg),
                        },
                    },
                    "index": rule_index,
                }
            }
        )
        rule_index += 1

    source_range = {
        "sheetId": sheet_id,
        "startRowIndex": 1,
        "endRowIndex": MAX_ROWS,
        "startColumnIndex": COL_SOURCE,
        "endColumnIndex": COL_SOURCE + 1,
    }
    for label, (bg, fg) in SOURCE_COLORS.items():
        requests.append(
            {
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [source_range],
                        "booleanRule": {
                            "condition": {
                                "type": "TEXT_EQ",
                                "values": [{"userEnteredValue": label}],
                            },
                            "format": _score_format(bg, fg),
                        },
                    },
                    "index": rule_index,
                }
            }
        )
        rule_index += 1

    try:
        worksheet.spreadsheet.batch_update({"requests": requests})
        logger.info("Mise en page Google Sheet appliquée")
    except Exception as exc:
        logger.warning("Mise en page partielle / échouée: %s", exc)


def existing_ids(worksheet) -> set[str]:
    """Dédup via les URLs (colonne Lien = B)."""
    urls = worksheet.col_values(COL_LIEN + 1)  # gspread 1-indexé
    titles = worksheet.col_values(1)
    companies = worksheet.col_values(COL_ENTREPRISE + 1)
    ids: set[str] = set()
    for i, url in enumerate(urls[1:], start=1):
        title = titles[i] if i < len(titles) else ""
        company = companies[i] if i < len(companies) else ""
        if url and url.strip():
            ids.add(make_unique_id(url.strip(), title, company))
    return ids


def offer_to_row(offer: JobOffer) -> list:
    return [
        offer.title,
        offer.url,
        ", ".join(offer.techs),
        format_date_ddmmyyyy(offer.posted_at),
        offer.status or "en attente",
        offer.company,
        offer.source,
        round(float(offer.score), 1),
        offer.response or "en attente",
    ]


def _next_data_row(worksheet) -> int:
    """Prochaine ligne libre dans A:I (ignore les colonnes perso à droite)."""
    titres = worksheet.col_values(1)
    liens = worksheet.col_values(2)
    last = 1
    for i in range(max(len(titres), len(liens))):
        title = titres[i].strip() if i < len(titres) else ""
        link = liens[i].strip() if i < len(liens) else ""
        if i == 0:
            continue
        if title or link:
            last = i + 1  # 1-based
    return last + 1


def repair_misplaced_rows(worksheet) -> int:
    """
    Corrige les écritures décalées en colonne J+ (bug append_rows avec colonnes perso).
    Déplace J:Q → A:I si A/B vides, déduplique, nettoie J:Q.
    """
    values = worksheet.get_all_values()
    if len(values) <= 1:
        return 0

    to_write: list[list[str]] = []
    seen: set[str] = set()
    for row in values[1:]:
        padded = row + [""] * 9
        title_a, url_b = padded[0].strip(), padded[1].strip()
        if title_a or url_b:
            uid = make_unique_id(url_b, title_a, padded[5])
            if uid not in seen:
                seen.add(uid)
                block = padded[:8]
                reponse = padded[8].strip() if len(padded) > 8 else ""
                block.append(reponse or "en attente")
                to_write.append(block)

    for row in values[1:]:
        padded = row + [""] * 17
        title_a, url_b = padded[0].strip(), padded[1].strip()
        title_j, url_k = padded[9].strip(), padded[10].strip()
        if (title_a or url_b) or not (title_j or url_k):
            continue
        block = padded[9:17]
        uid = make_unique_id(block[1], block[0], block[5])
        if uid in seen:
            continue
        seen.add(uid)
        block.append("en attente")
        to_write.append(block)

    end_clear = max(len(values), len(to_write) + 1)
    worksheet.batch_clear([f"A2:I{end_clear}", f"J2:Q{end_clear}"])
    if to_write:
        worksheet.update(range_name="A2", values=to_write, value_input_option="USER_ENTERED")
    logger.info("Réparation colonnes: %s offres repositionnées en A:I", len(to_write))
    return len(to_write)


def append_offers(worksheet, offers: Iterable[JobOffer]) -> int:
    """Écrit explicitement en colonnes A:I (évite le décalage vers J+)."""
    rows = [offer_to_row(o) for o in offers]
    if not rows:
        return 0
    start = _next_data_row(worksheet)
    end = start + len(rows) - 1
    worksheet.update(
        range_name=f"A{start}:I{end}",
        values=rows,
        value_input_option="RAW",
    )
    return len(rows)
