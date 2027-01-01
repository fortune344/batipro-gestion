from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
import pytest
from django.core import mail
from django.utils import timezone
from gestion.models import AlertJob, AlertJobStatus, AlertLog, AlertLogStatus, RoleCode
from gestion.services.alerts import (
    enqueue_stock_alert,
    get_exclusive_alert_recipients,
    process_pending_alert_jobs,
)
from gestion.services.inventory import record_supplier_entry


@pytest.mark.django_db
def test_alert_recipients_strictly_exclusive(users):
    recips = get_exclusive_alert_recipients()
    roles = {u.role_code for u in recips}
    assert roles == {RoleCode.CHEF_ENTREPRISE, RoleCode.GESTIONNAIRE_STOCK}
    assert RoleCode.ADMIN not in roles
    assert RoleCode.FACTURIER not in roles
    assert RoleCode.CAISSIER not in roles


@pytest.mark.django_db
def test_alert_subject_cooldown_rupture_and_rearm(users, catalog, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    p = catalog["p1"]
    p.stock_qty = Decimal("8.000")  # <= threshold 10
    p.save(update_fields=["stock_qty"])

    enqueue_stock_alert(p.id, p.stock_qty, p.alert_threshold)
    stats = process_pending_alert_jobs()
    assert stats["sent"] == 2
    assert len(mail.outbox) == 2
    expected_subj = f"[ALERTE STOCK] Seuil critique atteint — {p.name} (Reste : 8 {p.unit})"
    assert mail.outbox[0].subject == expected_subj
    sent_to = {m.to[0] for m in mail.outbox}
    assert sent_to == {users[RoleCode.CHEF_ENTREPRISE].email, users[RoleCode.GESTIONNAIRE_STOCK].email}
    assert AlertLog.objects.filter(status=AlertLogStatus.SENT).count() == 2

    # Second alert within cooldown (qty=6 > 0) MUST BE SKIPPED
    mail.outbox.clear()
    p.stock_qty = Decimal("6.000")
    p.save(update_fields=["stock_qty"])
    enqueue_stock_alert(p.id, p.stock_qty, p.alert_threshold)
    stats2 = process_pending_alert_jobs()
    assert stats2["skipped_cooldown"] == 1
    assert len(mail.outbox) == 0

    # Rupture totale (qty=0) MUST SEND IMMEDIATELY even inside cooldown
    p.stock_qty = Decimal("0.000")
    p.save(update_fields=["stock_qty"])
    enqueue_stock_alert(p.id, p.stock_qty, p.alert_threshold)
    stats3 = process_pending_alert_jobs()
    assert stats3["sent"] == 2
    assert len(mail.outbox) == 2

    # Supplier entry rises above threshold -> re-arms alert
    mail.outbox.clear()
    record_supplier_entry(p.id, Decimal("30.000"), "CIMTOGO", "BL-REARM", users[RoleCode.GESTIONNAIRE_STOCK])
    p.refresh_from_db()
    assert p.alert_armed is True
    p.stock_qty = Decimal("9.000")
    p.save(update_fields=["stock_qty"])
    enqueue_stock_alert(p.id, p.stock_qty, p.alert_threshold)
    stats4 = process_pending_alert_jobs()
    assert stats4["sent"] == 2


@pytest.mark.django_db
def test_alert_exponential_backoff_5_retries(users, catalog):
    p = catalog["p1"]
    p.stock_qty = Decimal("5.000")
    p.save(update_fields=["stock_qty"])
    job = enqueue_stock_alert(p.id, p.stock_qty, p.alert_threshold)

    now = timezone.now()
    with patch("gestion.services.alerts.EmailMultiAlternatives.send", side_effect=OSError("SMTP timeout")):
        for expected_attempt, expected_backoff in enumerate([1, 5, 15, 30, 60], start=1):
            process_pending_alert_jobs(now=now)
            job.refresh_from_db()
            assert job.attempts == expected_attempt
            if expected_attempt < 5:
                assert job.status == AlertJobStatus.PENDING
                now = job.next_retry_at + timedelta(seconds=1)
            else:
                assert job.status == AlertJobStatus.FAILED


@pytest.mark.django_db
def test_internal_process_alerts_uses_cron_bearer_secret(client, settings):
    settings.CRON_SECRET = "test-cron-secret"
    url = "/api/v1/internal/process-alerts"
    assert client.post(url).status_code == 403
    assert client.post(url, HTTP_AUTHORIZATION="Bearer wrong-secret").status_code == 403
    assert client.get(url, HTTP_AUTHORIZATION="Bearer wrong-secret").status_code == 403
    with patch("gestion.api_views.process_pending_alert_jobs", return_value={"processed": 0}) as process:
        response = client.post(url, HTTP_AUTHORIZATION="Bearer test-cron-secret")
        assert response.status_code == 200
        assert response.json() == {"processed": 0}
        response = client.get(url, HTTP_AUTHORIZATION="Bearer test-cron-secret")
        assert response.status_code == 200
        assert process.call_count == 2
