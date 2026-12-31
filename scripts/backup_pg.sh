#!/usr/bin/env bash
# ==============================================================================
# BâtiPro Gestion — Sauvegarde PostgreSQL chiffrée AES-256 avec rotation (CDCT §6.2)
# Rétention : 7 journalières, 4 hebdomadaires (dimanche), 12 mensuelles (1er du mois)
# Cron recommandé (02h00) : 0 2 * * * /opt/batipro/scripts/backup_pg.sh
# ==============================================================================
set -euo pipefail

BACKUP_ROOT="${BACKUP_ROOT:-/var/backups/batipro}"
PG_URL="${DATABASE_URL:?DATABASE_URL doit être défini}"
BACKUP_PASSPHRASE="${BACKUP_PASSPHRASE:?BACKUP_PASSPHRASE (AES-256) doit être défini}"

DATE_STAMP="$(date +%Y%m%d_%H%M%S)"
DAY_OF_WEEK="$(date +%u)"   # 7 = dimanche
DAY_OF_MONTH="$(date +%d)"  # 01 = 1er du mois

mkdir -p "$BACKUP_ROOT"/{daily,weekly,monthly}

OUT_FILE="$BACKUP_ROOT/daily/batipro_${DATE_STAMP}.sql.gz.enc"

pg_dump "$PG_URL" --format=plain --no-owner --no-acl \
  | gzip -9 \
  | openssl enc -aes-256-cbc -pbkdf2 -salt -pass "pass:$BACKUP_PASSPHRASE" -out "$OUT_FILE"

chmod 600 "$OUT_FILE"

if [ "$DAY_OF_WEEK" = "7" ]; then
  cp "$OUT_FILE" "$BACKUP_ROOT/weekly/batipro_weekly_${DATE_STAMP}.sql.gz.enc"
fi
if [ "$DAY_OF_MONTH" = "01" ]; then
  cp "$OUT_FILE" "$BACKUP_ROOT/monthly/batipro_monthly_${DATE_STAMP}.sql.gz.enc"
fi

# Rotation glissante : 7 journalières, 4 hebdomadaires, 12 mensuelles
ls -1t "$BACKUP_ROOT/daily"/*.enc 2>/dev/null | tail -n +8 | xargs -r rm -f
ls -1t "$BACKUP_ROOT/weekly"/*.enc 2>/dev/null | tail -n +5 | xargs -r rm -f
ls -1t "$BACKUP_ROOT/monthly"/*.enc 2>/dev/null | tail -n +13 | xargs -r rm -f

echo "[OK] Sauvegarde chiffrée générée : $OUT_FILE"
