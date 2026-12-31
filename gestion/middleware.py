import threading
from django.conf import settings
from django.core.management import call_command

_bootstrap_lock = threading.Lock()
_bootstrapped = False


class DemoAutoBootstrapMiddleware:
    """
    Only active when running on Vercel without DATABASE_URL configured yet (SQLite fallback in /tmp).
    Automatically runs migrate + seed_demo once per cold start so the live preview works immediately.
    Completely bypassed when PostgreSQL DATABASE_URL is configured.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        global _bootstrapped
        if getattr(settings, "IS_DEMO_SQLITE_FALLBACK", False) and getattr(settings, "IS_VERCEL", False) and not _bootstrapped:
            with _bootstrap_lock:
                if not _bootstrapped:
                    from gestion.models import Role
                    try:
                        has_roles = Role.objects.exists()
                    except Exception:
                        has_roles = False
                    if not has_roles:
                        call_command("migrate", verbosity=0, interactive=False)
                        call_command("seed_demo", quiet=True)
                    _bootstrapped = True
        return self.get_response(request)
