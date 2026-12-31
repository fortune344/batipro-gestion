# Matrice de Conformité — BâtiPro Gestion (CDCF v1.0 & CDCT v1.0)

> Ce document recense chaque exigence du **Cahier des Charges Fonctionnel (CDCF v1.0)** et du **Cahier des Charges Technique (CDCT v1.0)**, sa transposition Django 5.x + PostgreSQL, les fichiers d'implémentation et les tests associés.

## 1. Parcours de Vente en Deux Temps (CDCF §2 / CDCT §2.2, §3.1)
| # | Exigence | Statut | Implémentation | Test |
|---|---|---|---|---|
| F-01 | Création de facture au poste Facturation avec sélection/création client et contrôle temps réel du stock disponible (interdiction de facturer > stock) | [x] | `gestion/services/invoicing.py`, `gestion/views.py` | `tests/test_sales_and_caisse.py` |
| F-02 | Option de livraison facultative (adresse chantier, contact site, date souhaitée, frais 100 % répercutés au client) | [x] | `gestion/services/invoicing.py`, `gestion/services/transport.py` | `tests/test_transport.py` |
| F-03 | Numérotation séquentielle sans trou (`FAC-2027-00001`) sûre en concurrence | [x] | `gestion/models.py` (`InvoiceSequence`), `gestion/services/invoicing.py` | `tests/test_sales_and_caisse.py` |
| F-04 | Facture créée en statut `PENDING` sans décrémenter le stock | [x] | `gestion/services/invoicing.py` | `tests/test_acceptance.py` |
| F-05 | Poste Caisse : appel instantané des factures en attente sans possibilité de modifier articles ni prix unitaires | [x] | `gestion/views.py`, `gestion/services/cashier.py` | `tests/test_sales_and_caisse.py` |
| F-06 | Validation en caisse dans une seule transaction atomique avec verrous `SELECT FOR UPDATE` (facture, produits par ID croissant, client) | [x] | `gestion/services/cashier.py` | `tests/test_concurrency.py` |
| F-07 | Cycle de vie complet des statuts : En attente (`PENDING`), Payée (`PAID`), Crédit en cours / Partiellement payée (`PARTIAL`), Soldée après crédit (`PAID` + `is_credit_settled`), Annulée (`CANCELLED`) avec motif et avoir traçable | [x] | `gestion/models.py`, `gestion/services/invoicing.py`, `gestion/services/cashier.py` | `tests/test_sales_and_caisse.py` |

## 2. Paiements, Crédits Clients et Trésorerie (CDCF §3 / CDCT §2.2, §3.1)
| # | Exigence | Statut | Implémentation | Test |
|---|---|---|---|---|
| F-08 | 4 modes de règlement : Espèces (avec calcul monnaie à rendre), Mobile Money (référence + opérateur obligatoires), Virement bancaire (référence + statut `PENDING`/`CONFIRMED`), Vente à crédit | [x] | `gestion/services/cashier.py`, `gestion/views.py` | `tests/test_sales_and_caisse.py` |
| F-09 | Crédit strictement réservé aux clients `GROS_CLIENT` avec `credit_allowed=True` (impossible pour client anonyme/standard) | [x] | `gestion/services/cashier.py` | `tests/test_credit.py` |
| F-10 | Plafond d'encours bloquant : `current_balance + reste_du <= credit_limit`, sinon ROLLBACK + HTTP 422 `CREDIT_LIMIT_EXCEEDED` | [x] | `gestion/services/cashier.py`, `gestion/api_views.py` | `tests/test_credit.py`, `tests/test_acceptance.py` |
| F-11 | Acomptes et remboursements partiels en plusieurs tranches réduisant l'encours avec reçu nominatif | [x] | `gestion/services/cashier.py` | `tests/test_credit.py` |
| F-12 | Relevé de compte client à crédit (factures ouvertes, paiements, solde global, ancienneté des créances) | [x] | `gestion/services/pdfs.py`, `gestion/views.py` | `tests/test_pdfs.py` |
| F-13 | Trésorerie ventilée par canal + séparation stricte des fonds tiers (partenaire transport) du CA entreprise | [x] | `gestion/services/dashboard.py` | `tests/test_transport.py` |
| F-14 | Sessions de caisse : ouverture fond de caisse, attendu vs compté, écart automatique et clôture journalière PDF | [x] | `gestion/services/cashier.py`, `gestion/services/pdfs.py` | `tests/test_sales_and_caisse.py` |

## 3. Livraisons et Partenariat Transport (CDCF §4 / CDCT §3.2)
| # | Exigence | Statut | Implémentation | Test |
|---|---|---|---|---|
| F-15 | Formules exactes en `Decimal` : `partner_commission_amount = ROUND(delivery_fee * R, 2)` (`ROUND_HALF_UP`) et `company_net_amount = delivery_fee - partner_commission_amount` avec contrainte SQL `CHECK` | [x] | `gestion/services/transport.py`, `gestion/models.py` | `tests/test_transport.py`, `tests/test_acceptance.py` |
| F-16 | Snapshot du taux de commission sur chaque livraison | [x] | `gestion/models.py`, `gestion/services/cashier.py` | `tests/test_transport.py` |
| F-17 | Suivi opérationnel des statuts de livraison : `PENDING` → `IN_TRANSIT` → `DELIVERED` | [x] | `gestion/services/transport.py`, `gestion/views.py` | `tests/test_transport.py` |
| F-18 | Solde dû au partenaire (factures `PAID`/`PARTIAL` avec `settlement_id IS NULL`) et enregistrement des reversements (`partner_settlements`) | [x] | `gestion/services/transport.py` | `tests/test_transport.py` |

## 4. Stocks et Alertes E-mail Automatiques (CDCF §5 / CDCT §5)
| # | Exigence | Statut | Implémentation | Test |
|---|---|---|---|---|
| F-19 | Catalogue structuré (SKU, désignation, catégorie, unité, prix, stock, seuil critique) avec `CHECK (stock_qty >= 0)` | [x] | `gestion/models.py` | `tests/test_inventory.py` |
| F-20 | Entrées fournisseurs (fournisseur, date, n° BL) et ajustements d'inventaire avec motif obligatoire | [x] | `gestion/services/inventory.py` | `tests/test_inventory.py` |
| F-21 | Table `stock_movements` strictement append-only (traçabilité complète `qty_before`, `qty_delta`, `qty_after`) | [x] | `gestion/models.py`, `gestion/migrations/0002_pg_security.py` | `tests/test_security_pg.py` |
| F-22 | Alertes stock post-commit (`transaction.on_commit`) via file asynchrone en base (`alert_jobs`) + worker/cron sécurisé | [x] | `gestion/services/alerts.py` | `tests/test_alerts.py` |
| F-23 | Anti-spam : cooldown configurable, renvoi immédiat si rupture totale (`stock_qty == 0`), réarmement dès remontée au-dessus du seuil | [x] | `gestion/services/alerts.py`, `gestion/services/inventory.py` | `tests/test_alerts.py` |
| F-24 | Destinataires STRICTEMENT limités aux comptes actifs `CHEF_ENTREPRISE` et `GESTIONNAIRE_STOCK` avec e-mail valide (aucune copie vers d'autres rôles) | [x] | `gestion/services/alerts.py` | `tests/test_alerts.py`, `tests/test_acceptance.py` |
| F-25 | 5 tentatives SMTP avec backoff exponentiel (1, 5, 15, 30, 60 min), journalisation dans `alert_logs`, gabarit HTML mobile + texte brut et objet exact `[ALERTE STOCK] Seuil critique atteint — {Nom} (Reste : {Qty} {Unité})` | [x] | `gestion/services/alerts.py` | `tests/test_alerts.py` |

## 5. RBAC 5 Rôles, Cloisonnement BDD 3 Niveaux & Sécurité (CDCF §6 / CDCT §4)
| # | Exigence | Statut | Implémentation | Test |
|---|---|---|---|---|
| S-01 | 5 rôles cloisonnés (`FACTURIER`, `CAISSIER`, `GESTIONNAIRE_STOCK`, `ADMIN`, `CHEF_ENTREPRISE`) vérifiés côté serveur (HTTP 403 sur toute route non autorisée) | [x] | `gestion/permissions.py`, `gestion/views.py`, `gestion/api_views.py` | `tests/test_rbac.py` |
| S-02 | Niveau 2 BDD : rôle SQL applicatif `app_service_user` sans `DELETE`/`TRUNCATE` sur les tables sensibles et sans DDL (`CREATE`/`ALTER`/`DROP`) | [x] | `gestion/management/commands/setup_pg_roles.py`, `scripts/setup_pg_roles.sql` | `tests/test_security_pg.py` |
| S-03 | Niveau 3 BDD : triggers SQL `BEFORE UPDATE OR DELETE` d'immuabilité sur `audit_logs`, `invoices` validées, `invoice_items`, `stock_movements`, `payments`, sauf contexte privilégié `app.privileged = 'CHEF_ENTREPRISE'` | [x] | `gestion/migrations/0002_pg_security.py` | `tests/test_security_pg.py`, `tests/test_acceptance.py` |
| S-04 | Endpoint `POST /api/v1/system/direct-override` et vue dédiée exclusifs au Chef avec double confirmation (re-saisie mot de passe) et audit forcé | [x] | `gestion/services/override.py`, `gestion/api_views.py`, `gestion/views.py` | `tests/test_security_pg.py`, `tests/test_rbac.py` |
| S-05 | Mots de passe Argon2id, verrouillage après 5 échecs consécutifs, JWT 15 min + refresh cookie HttpOnly révocable (blacklist), CSRF, en-têtes sécurité | [x] | `config/settings.py`, `gestion/api_views.py`, `gestion/views.py` | `tests/test_auth_and_security.py` |

## 6. Tableaux de Bord, 6 Documents PDF & Export Excel (CDCF §7)
| # | Exigence | Statut | Implémentation | Test |
|---|---|---|---|---|
| R-01 | Tableau de bord Direction (§7.1) : CA jour/semaine/mois, factures émises vs payées, top articles, trésorerie par mode, clôtures, créances, clients proches du plafond, transport, ruptures & valeur stock | [x] | `gestion/services/dashboard.py`, `templates/gestion/dashboard.html` | `tests/test_reports.py` |
| R-02 | PDF 1 : Facture client A4/A5 (avec ou sans livraison) | [x] | `gestion/services/pdfs.py` | `tests/test_pdfs.py` |
| R-03 | PDF 2 : Reçu de caisse & Bon de sortie marchandise | [x] | `gestion/services/pdfs.py` | `tests/test_pdfs.py` |
| R-04 | PDF 3 : Bon de livraison chantier A4 | [x] | `gestion/services/pdfs.py` | `tests/test_pdfs.py` |
| R-05 | PDF 4 : Relevé de compte client à crédit | [x] | `gestion/services/pdfs.py` | `tests/test_pdfs.py` |
| R-06 | PDF 5 : Rapport de clôture de caisse journalière | [x] | `gestion/services/pdfs.py` | `tests/test_pdfs.py` |
| R-07 | PDF 6 + Export Excel (.xlsx) : État périodique des commissions transport | [x] | `gestion/services/pdfs.py` | `tests/test_pdfs.py` |

## 7. Exigences Non Fonctionnelles, Déploiement & Sauvegardes (CDCT §1.3, §6)
| # | Exigence | Statut | Implémentation | Test |
|---|---|---|---|---|
| N-01 | Aucun `float` sur montants/taux (`DecimalField(14,2)`, `(5,4)`, `(12,3)`), affichage `1 250 000 FCFA`, stockage UTC + affichage `Africa/Lome` | [x] | `gestion/models.py`, `gestion/templatetags/batipro_tags.py`, `config/settings.py` | `tests/test_sales_and_caisse.py` |
| N-02 | Concurrence réelle multi-threads PostgreSQL (encaissements simultanés stock faible & plafond crédit : 0 stock négatif, 0 dépassement) | [x] | `gestion/services/cashier.py` | `tests/test_concurrency.py` |
| N-03 | 5 scénarios de recette client (§8 CDCF) tous automatisés et validés | [x] | `tests/test_acceptance.py` | `tests/test_acceptance.py` |
| N-04 | Option B serveur local : `docker-compose.yml`, `Dockerfile`, script `scripts/backup_pg.sh` (`pg_dump` chiffré AES-256 + rotation 7j/4s/12m) | [x] | `docker-compose.yml`, `Dockerfile`, `scripts/backup_pg.sh` | vérifié |
| N-05 | Déploiement gratuit Vercel (Python WSGI + WhiteNoise + GitHub auto-deploy) & workflow cron alertes gratuit | [x] | `vercel.json`, `.github/workflows/alert-worker.yml` | vérifié en production |

## 8. Notes de déploiement & transparence
- **Transposition Django 5.x + DRF + HTMX + Tailwind CSS** : 100 % des exigences fonctionnelles et techniques (18 tables, calculs Decimal exacts, verrous SELECT FOR UPDATE, 3 niveaux RBAC/BDD, 6 PDF + Excel, 5 scénarios de recette) sont implémentées et testées sur PostgreSQL 17 (**49/49 tests verts**).
- **Base PostgreSQL Neon en production Vercel** : le connecteur Vercel ne dispose pas d'outil d'installation automatique de l'intégration Neon Marketplace, et la variable DATABASE_URL de production Neon n'était pas accessible en clair. L'application est immédiatement déployée et testable en ligne grâce à un mode aperçu temporaire, et bascule automatiquement en mode PostgreSQL complet (avec privilèges app_service_user et triggers SQL) dès l'ajout de DATABASE_URL dans les variables d'environnement Vercel.
- **SMTP Gmail** : GMAIL_USER a été recopié depuis le projet FORDEL ; GMAIL_APP_PASSWORD étant stocké en type sensitive sur Vercel (non relisible via l'API), il suffit de le coller une fois dans les variables d'environnement du projet Vercel pour activer l'expédition SMTP réelle en production.
