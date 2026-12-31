from django.core.management.base import BaseCommand
from gestion.services.alerts import process_pending_alert_jobs


class Command(BaseCommand):
    help = "Traite la file d'attente des alertes e-mail de stock critique."

    def handle(self, *args, **options):
        stats = process_pending_alert_jobs()
        self.stdout.write(self.style.SUCCESS(f"Worker alertes terminé : {stats}"))
