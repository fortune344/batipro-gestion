import os
import re

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from psycopg import sql


class Command(BaseCommand):
    help = "Crée si nécessaire et applique les privilèges PostgreSQL (Niveau 2 CDCT §4.2) pour le rôle applicatif app_service_user."

    def add_arguments(self, parser):
        parser.add_argument("--role", default="app_service_user")

    def handle(self, *args, **options):
        if connection.vendor != "postgresql":
            self.stdout.write(self.style.WARNING("Base non-PostgreSQL : setup_pg_roles ignoré."))
            return

        role = options["role"]
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
            raise CommandError("Nom de rôle PostgreSQL invalide.")
        password = os.environ.get("APP_SERVICE_PASSWORD", "")
        if password and len(password) < 20:
            raise CommandError("APP_SERVICE_PASSWORD doit contenir au moins 20 caractères.")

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
        q = connection.ops.quote_name(role)
        sql_statements = [
            f"REVOKE CREATE ON SCHEMA public FROM {q};",
            f"GRANT USAGE ON SCHEMA public TO {q};",
            f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {q};",
            f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {q};",
            f"REVOKE DELETE, TRUNCATE ON {', '.join(sensitive_tables)} FROM {q};",
            f"REVOKE UPDATE ON audit_logs, stock_movements FROM {q};",
            f"GRANT DELETE ON django_session, alert_jobs TO {q};",
        ]

        connection.ensure_connection()
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT current_user")
            if cursor.fetchone()[0] == role:
                raise CommandError("Exécuter cette commande avec le rôle propriétaire, pas avec le rôle applicatif.")
            cursor.execute(
                "SELECT rolsuper, rolcreaterole, rolcreatedb, rolbypassrls, rolreplication FROM pg_roles WHERE rolname = %s",
                [role],
            )
            existing = cursor.fetchone()

            def execute_role_sql(template):
                # CREATE/ALTER ROLE do not accept bind parameters; compose safely escaped SQL.
                stmt = sql.SQL(template).format(sql.Identifier(role), sql.Literal(password))
                cursor.execute(stmt.as_string(connection.connection))

            if existing is None:
                if not password:
                    raise CommandError(
                        f"Le rôle {role} n'existe pas. Définir APP_SERVICE_PASSWORD (20 caractères minimum) pour le créer."
                    )
                execute_role_sql("CREATE ROLE {} WITH LOGIN PASSWORD {}")
            elif password:
                cursor.execute(
                    "SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = %s LIMIT 1",
                    [role],
                )
                if any(existing) or cursor.fetchone():
                    raise CommandError(f"Le rôle {role} possède des privilèges ou appartenances inattendus ; modification refusée.")
                execute_role_sql("ALTER ROLE {} WITH LOGIN PASSWORD {}")

            for stmt in sql_statements:
                cursor.execute(stmt)
        self.stdout.write(self.style.SUCCESS(f"Privilèges PostgreSQL appliqués avec succès pour {role}."))
