from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Applique les privilèges PostgreSQL (Niveau 2 CDCT §4.2) pour le rôle applicatif app_service_user."

    def add_arguments(self, parser):
        parser.add_argument("--role", default="app_service_user")

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            self.stdout.write(self.style.WARNING("Base non-PostgreSQL : setup_pg_roles ignoré."))
            return

        role = options["role"]
        sensitive_tables = [
            "invoices",
            "invoice_items",
            "payments",
            "stock_movements",
            "deliveries",
            "partner_settlements",
            "audit_logs",
            "alert_logs",
        ]
        sql_statements = [
            f"REVOKE CREATE ON SCHEMA public FROM {role};",
            f"GRANT USAGE ON SCHEMA public TO {role};",
            f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {role};",
            f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role};",
            f"REVOKE DELETE, TRUNCATE ON {', '.join(sensitive_tables)} FROM {role};",
            f"REVOKE UPDATE ON audit_logs, stock_movements FROM {role};",
            f"GRANT DELETE ON django_session, alert_jobs TO {role};",
        ]
        with connection.cursor() as cursor:
            for stmt in sql_statements:
                cursor.execute(stmt)
        self.stdout.write(self.style.SUCCESS(f"Privilèges PostgreSQL appliqués avec succès pour {role}."))
