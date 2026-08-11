# Job Aggregator — offres front-end → Google Sheets

Parcourt automatiquement des offres / missions front-end, filtre selon tes technos, déduplique, et ajoute les nouveautés dans un Google Sheet.

## Colonnes du Sheet

| Colonne | Contenu |
|---------|---------|
| Titre | Titre de l'offre |
| Lien | URL pour postuler |
| Technos | Stack détectée |
| Date de l'offre | Date de publication |
| Statut | `en attente` / `postulé` (à renseigner à la main) |
| Entreprise | Nom de l'entreprise |
| Source | remotive / remoteok / arbeitnow / linkedin |
| Score | Score de matching (React boosté) |
| Réponse | `en attente` / `accepté` / `refusé` |

## Technos suivies

React (préférée), Vue, Angular, HTML, CSS, Javascript, TypeScript, Tailwind, SASS, SCSS, Node, Next, Redux.

Modifiables dans `config/techs.yaml`.

## Sources

| Source | Type | Notes |
|--------|------|--------|
| Remotive | API publique | Remote software |
| RemoteOK | API publique | Remote tech |
| Arbeitnow | API publique | EU / remote |
| LinkedIn | HTML guest jobs | Fragile + CGU : usage perso à tes risques. Désactivable. |
| Welcome to the Jungle | Algolia public | Excellent pour le marché FR |
| Free-Work | HTML | Missions / CDI tech FR |
| Jobicy | API publique | Remote |
| Himalayas | API publique | Remote |
| We Work Remotely | RSS | Front-end remote |

Non retenues pour l’instant : **Malt** (annuaire de freelances, pas d’offres à candidater), **Collective.work** (accès bloqué / 403).

## Setup rapide

### 1. Python

```bash
cd job-aggregator
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
copy .env.example .env
```

### 2. Google Sheet + compte de service

1. Crée un [Google Cloud project](https://console.cloud.google.com/)
2. Active **Google Sheets API** et **Google Drive API**
3. Crée un **compte de service** → clé JSON
4. Télécharge le JSON et place-le à la racine sous `service_account.json`
5. Crée un Google Sheet vide
6. Partage le Sheet en **Éditeur** avec l'email du compte de service (`...@....iam.gserviceaccount.com`)
7. Copie l'ID du Sheet (dans l'URL : `https://docs.google.com/spreadsheets/d/<ID>/edit`)
8. Mets cet ID dans `.env` : `GOOGLE_SHEETS_ID=...`

### 3. Lancer

```bash
# Test sans écrire dans Sheets
python -m src.main --dry-run

# Écriture réelle (+ mise en page auto : select Statut, couleurs, filtres)
python -m src.main
```

## GitHub Actions (manuel uniquement)

Secrets à ajouter dans le repo :

- `GOOGLE_SHEETS_ID`
- `GOOGLE_SERVICE_ACCOUNT_JSON` — contenu **entier** du JSON du compte de service

Le workflow `.github/workflows/scrape.yml` n’a **plus de cron** : lancement manuel uniquement via *Actions → Scrape jobs → Run workflow*.

## Déduplication

- Clé = hash SHA256 de l'URL canonique (sans `utm_*`)
- Fallback titre + entreprise si pas d'URL propre
- Les offres déjà présentes (même URL / lien) ne sont **pas** réécrites → ton statut `postulé` est préservé

## LinkedIn

Par défaut activé (`LINKEDIN_ENABLED=true`).

```env
LINKEDIN_KEYWORDS=frontend react typescript
LINKEDIN_LOCATION=France
LINKEDIN_ENABLED=true
```

Si LinkedIn bloque (429 / 999), les autres sources continuent. Tu peux le couper sans toucher au reste.

## Structure

```
job-aggregator/
├── config/techs.yaml
├── src/
│   ├── main.py
│   ├── config.py
│   ├── filters.py
│   ├── dedup.py
│   ├── sheets.py
│   ├── models.py
│   └── sources/
├── .github/workflows/scrape.yml
├── requirements.txt
└── .env.example
```
