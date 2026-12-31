# BâtiPro Gestion — Plateforme de Gestion Commerciale, Caisse, Stocks, Crédits & Livraisons

Application web professionnelle réalisée en **Django 5.2 + Django REST Framework + PostgreSQL 16/17 + HTMX + Tailwind CSS**, conçue pour digitaliser intégralement une entreprise de construction et de négoce de matériaux à Lomé (Togo) en remplacement d'Excel.

## Architecture en couches
- **Présentation (Web + Mobile responsive)** : Templates Django + HTMX + Tailwind CSS (build minifié servi par WhiteNoise) + Chart.js pour le tableau de bord Direction. Interfaces adaptées à chaque rôle.
- **API REST (`/api/v1/...`)** : Django REST Framework, validation stricte par serializers (`DecimalField`, aucun flottant), authentification JWT 15 min + Refresh Token rotatif en cookie `HttpOnly` avec liste noire (`simplejwt.token_blacklist`).
- **Services métier ACID (`gestion/services/`)** : transactions atomiques avec `SELECT ... FOR UPDATE` (verrouillage ordonné des produits par ID croissant pour éliminer tout deadlock), numérotation séquentielle sans trou (`FAC-2027-00001`), calculs transport en `Decimal` (`ROUND_HALF_UP`).
- **Persistance & Souveraineté BDD (3 niveaux)** :
  1. **Niveau 1 — RBAC serveur** : 5 profils (`FACTURIER`, `CAISSIER`, `GESTIONNAIRE_STOCK`, `ADMIN`, `CHEF_ENTREPRISE`), HTTP `403` sur toute route non autorisée.
  2. **Niveau 2 — Privilèges PostgreSQL** : rôle applicatif `app_service_user` privé de `DELETE`/`TRUNCATE` sur les tables sensibles et de tout DDL (`python manage.py setup_pg_roles`).
  3. **Niveau 3 — Triggers SQL d'immuabilité** : migration `0002_pg_security` protégeant `audit_logs`, `stock_movements`, `invoices` validées, `invoice_items` et `payments`, avec exception exclusive au contexte privilégié `SET LOCAL app.privileged = 'CHEF_ENTREPRISE'` (double confirmation mot de passe + audit forcé).
- **Alertes stock asynchrones** : file en base (`alert_jobs`) déclenchée post-commit (`transaction.on_commit`) et par worker/cron sécurisé (`/api/v1/internal/process-alerts`). Destinataires **exclusivement** `CHEF_ENTREPRISE` et `GESTIONNAIRE_STOCK`, cooldown anti-spam configurable, renvoi immédiat en rupture totale, réarmement automatique et 5 tentatives avec backoff exponentiel (1, 5, 15, 30, 60 min).
- **Documents générés (6 PDF + Excel)** : Facture client A4/A5, Reçu de caisse & Bon de sortie, Bon de livraison chantier A4, Relevé de compte client à crédit, Rapport de clôture de caisse journalière, État périodique des commissions transport (PDF + `.xlsx`).

## Installation locale (Développement & Tests PostgreSQL)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install && npm run build:css

# Configurer DATABASE_URL dans .env (PostgreSQL 16+)
python manage.py migrate
python manage.py setup_pg_roles
python manage.py seed_demo
python manage.py runserver
```

## Tests automatisés (PostgreSQL)
```bash
pytest
```
Couvre : calculs `Decimal`, numérotation sans trou, 4 modes de paiement, plafond de crédit (HTTP 422 `CREDIT_LIMIT_EXCEEDED`), commissions transport, stocks/inventaires, alertes e-mail (destinataires exclusifs, cooldown, rupture, réarmement, 5 retries), matrice RBAC complète (web + API), privilèges `app_service_user`, triggers SQL d'immuabilité, concurrence multi-threads réelle sur PostgreSQL, 6 PDF + Excel et les 5 scénarios de recette du §8 du CDCF (**49/49 tests verts**).

## Déploiement
### Option A — Cloud gratuit (Vercel + PostgreSQL Neon)
1. Relier le dépôt GitHub à Vercel (runtime Python WSGI via `vercel.json`).
2. Configurer les variables chiffrées sur Vercel : `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DATABASE_URL` (Neon PostgreSQL), `GMAIL_USER`, `GMAIL_APP_PASSWORD`, `CRON_SECRET`, `APP_BASE_URL`.
3. Exécuter `python manage.py migrate && python manage.py setup_pg_roles && python manage.py seed_demo` contre la base Neon.
4. Optionnel : renseigner `APP_URL` et `CRON_SECRET` dans les secrets GitHub Actions pour activer le worker d'alertes toutes les 15 minutes (`.github/workflows/alert-worker.yml`).

### Option B — Serveur local en boutique (Docker Compose)
```bash
cp .env.example .env
docker compose up -d --build
```

## Sauvegardes chiffrées (CDCT §6.2)
Le script `scripts/backup_pg.sh` exécute `pg_dump` compressé et chiffré AES-256 avec rotation glissante (7 journalières, 4 hebdomadaires, 12 mensuelles) :
```bash
0 2 * * * DATABASE_URL="postgresql://..." BACKUP_PASSPHRASE="..." /opt/batipro/scripts/backup_pg.sh
```

## Matrice de conformité
Voir [`docs/CONFORMITE.md`](docs/CONFORMITE.md).