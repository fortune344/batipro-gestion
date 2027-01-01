import logging
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone
from gestion.models import (
    AlertJob,
    AlertJobStatus,
    AlertLog,
    AlertLogStatus,
    CompanySettings,
    Product,
    RoleCode,
    User,
)

logger = logging.getLogger(__name__)

# CDCT §5.1 exponential backoff in minutes: 1, 5, 15, 30, 60
RETRY_BACKOFF_MINUTES = [1, 5, 15, 30, 60]


def _format_qty(q: Decimal) -> str:
    q = Decimal(str(q))
    if q == q.to_integral():
        return f"{int(q):,}".replace(",", " ")
    return f"{q.normalize():f}".replace(".", ",")


def get_exclusive_alert_recipients() -> list[User]:
    """
    CDCF §5.2 & CDCT §5.1 IMPERATIVE RULE:
    Recipients are STRICTLY active CHEF_ENTREPRISE and GESTIONNAIRE_STOCK accounts with a valid email.
    Never CC/BCC or include FACTURIER, CAISSIER, or ADMIN.
    """
    return list(
        User.objects.select_related("role")
        .filter(
            is_active=True,
            role__code__in=[RoleCode.CHEF_ENTREPRISE, RoleCode.GESTIONNAIRE_STOCK],
            email__isnull=False,
        )
        .exclude(email="")
    )


def should_send_alert(product: Product, now=None) -> bool:
    """
    CDCT §5.1 anti-spam cooldown logic:
    - Only if product.stock_qty <= product.alert_threshold
    - Send immediately if stock == 0 (rupture totale)
    - Send immediately if product.alert_armed is True (never sent or re-armed after rising above threshold)
    - Otherwise send only if cooldown window (default 12h) has elapsed since last_alert_sent_at
    """
    if now is None:
        now = timezone.now()
    if product.stock_qty > product.alert_threshold:
        return False
    if product.stock_qty <= Decimal("0.000"):
        return True
    if product.alert_armed or product.last_alert_sent_at is None:
        return True
    cooldown_hours = CompanySettings.get_solo().alert_cooldown_hours
    return (now - product.last_alert_sent_at) >= timedelta(hours=cooldown_hours)


def enqueue_stock_alert(product_id, stock_qty: Decimal, threshold: Decimal) -> AlertJob:
    return AlertJob.objects.create(
        product_id=product_id,
        stock_qty_at_trigger=stock_qty,
        threshold_at_trigger=threshold,
        status=AlertJobStatus.PENDING,
        next_retry_at=timezone.now(),
    )


def build_alert_email(product: Product, qty: Decimal, threshold: Decimal, triggered_at):
    local_dt = timezone.localtime(triggered_at)
    dt_str = local_dt.strftime("%d/%m/%Y à %H:%M") + " (heure de Lomé)"
    qty_str = _format_qty(qty)
    thresh_str = _format_qty(threshold)
    company = CompanySettings.get_solo()
    product_url = f"{settings.APP_BASE_URL}/stocks/?q={product.sku}"
    is_rupture = qty <= Decimal("0.000")

    # Exact CDCT §5.2 subject format:
    subject = f"[ALERTE STOCK] Seuil critique atteint — {product.name} (Reste : {qty_str} {product.unit})"

    text_body = (
        f"ALERTE RÉAPPROVISIONNEMENT — {company.company_name}\n"
        f"{'RUPTURE TOTALE DE STOCK' if is_rupture else 'SEUIL CRITIQUE ATTEINT'}\n\n"
        f"Référence : {product.sku}\n"
        f"Article : {product.name}\n"
        f"Quantité restante : {qty_str} {product.unit}\n"
        f"Seuil critique configuré : {thresh_str} {product.unit}\n"
        f"Date et heure : {dt_str}\n\n"
        f"Consulter la fiche article : {product_url}\n"
    )

    badge_text = "Rupture de stock" if is_rupture else "Seuil critique atteint"
    accent_color = "#9F2519" if is_rupture else "#A63E20"
    badge_bg = "#F9E6E4" if is_rupture else "#F6E5DE"
    html_body = f"""<!DOCTYPE html>
<html lang="fr">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:24px 12px;background:#F3ECE1;font-family:-apple-system,BlinkMacSystemFont,'Plus Jakarta Sans','Segoe UI',Roboto,sans-serif;color:#1D1916;-webkit-font-smoothing:antialiased;">
  <div style="max-width:540px;margin:0 auto;background:#FAF6EF;border:1px solid #DDD0BC;border-radius:12px;overflow:hidden;">
    <table role="presentation" style="width:100%;border-collapse:collapse;height:5px;table-layout:fixed;">
      <tr>
        <td style="background:#16233E;height:5px;padding:0;width:24%;"></td>
        <td style="background:#A63E20;height:5px;padding:0;width:18%;"></td>
        <td style="background:#C88A2E;height:5px;padding:0;width:10%;"></td>
        <td style="background:#16233E;height:5px;padding:0;width:18%;"></td>
        <td style="background:#E5D9C7;height:5px;padding:0;width:10%;"></td>
        <td style="background:#A63E20;height:5px;padding:0;width:20%;"></td>
      </tr>
    </table>
    <div style="background:#16233E;color:#FAF6EF;padding:20px 24px;">
      <table role="presentation" style="width:100%;border-collapse:collapse;">
        <tr>
          <td style="width:36px;vertical-align:middle;padding-right:12px;">
            <table role="presentation" cellpadding="0" cellspacing="0" style="width:36px;height:36px;background:#0F182D;border:1px solid rgba(255,255,255,0.18);border-radius:7px;border-collapse:separate;"><tr><td align="center" valign="middle" style="padding:7px 5px;"><table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:separate;border-spacing:0;"><tr><td style="width:14px;height:6px;background:#FAF6EF;border-radius:1px;font-size:0;line-height:0;">&nbsp;</td><td style="width:2px;font-size:0;line-height:0;">&nbsp;</td><td style="width:8px;height:6px;background:#A63E20;border-radius:1px;font-size:0;line-height:0;">&nbsp;</td></tr><tr><td style="height:2px;font-size:0;line-height:0;">&nbsp;</td></tr><tr><td style="width:8px;height:6px;background:#C88A2E;border-radius:1px;font-size:0;line-height:0;">&nbsp;</td><td style="width:2px;font-size:0;line-height:0;">&nbsp;</td><td style="width:14px;height:6px;background:#FAF6EF;border-radius:1px;font-size:0;line-height:0;">&nbsp;</td></tr><tr><td style="height:2px;font-size:0;line-height:0;">&nbsp;</td></tr><tr><td style="width:14px;height:6px;background:#A63E20;border-radius:1px;font-size:0;line-height:0;">&nbsp;</td><td style="width:2px;font-size:0;line-height:0;">&nbsp;</td><td style="width:8px;height:6px;background:#FAF6EF;border-radius:1px;font-size:0;line-height:0;">&nbsp;</td></tr></table></td></tr></table>
          </td>
          <td style="vertical-align:middle;">
            <div style="font-size:11px;color:#C1CDE0;font-weight:600;text-transform:uppercase;letter-spacing:0.08em;">{company.company_name}</div>
            <div style="font-size:17px;font-weight:700;margin-top:2px;letter-spacing:-0.01em;color:#FAF6EF;">Alerte réapprovisionnement</div>
          </td>
        </tr>
      </table>
    </div>
    <div style="padding:24px;">
      <div style="display:inline-block;background:{badge_bg};color:{accent_color};font-size:12px;font-weight:700;padding:4px 11px;border-radius:99px;margin-bottom:14px;">{badge_text}</div>
      <p style="margin:0 0 18px 0;font-size:14px;line-height:1.55;color:#4C453E;">L'article ci-dessous vient de passer sous son seuil critique au dépôt :</p>
      <table style="width:100%;border-collapse:collapse;font-size:13.5px;">
        <tr>
          <td style="padding:10px 0;color:#6B6258;border-bottom:1px solid #DDD0BC;">Article</td>
          <td style="padding:10px 0;font-weight:700;color:#16233E;text-align:right;border-bottom:1px solid #DDD0BC;">{product.name}</td>
        </tr>
        <tr>
          <td style="padding:10px 0;color:#6B6258;border-bottom:1px solid #DDD0BC;">Référence</td>
          <td style="padding:10px 0;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;color:#4C453E;text-align:right;border-bottom:1px solid #DDD0BC;">{product.sku}</td>
        </tr>
        <tr>
          <td style="padding:10px 0;color:#6B6258;border-bottom:1px solid #DDD0BC;">Stock restant</td>
          <td style="padding:10px 0;font-weight:800;font-size:17px;color:{accent_color};text-align:right;border-bottom:1px solid #DDD0BC;">{qty_str} {product.unit}</td>
        </tr>
        <tr>
          <td style="padding:10px 0;color:#6B6258;border-bottom:1px solid #DDD0BC;">Seuil d'alerte</td>
          <td style="padding:10px 0;font-weight:600;color:#16233E;text-align:right;border-bottom:1px solid #DDD0BC;">{thresh_str} {product.unit}</td>
        </tr>
        <tr>
          <td style="padding:10px 0;color:#6B6258;">Constaté le</td>
          <td style="padding:10px 0;color:#4C453E;text-align:right;">{dt_str}</td>
        </tr>
      </table>
      <div style="margin-top:22px;">
        <a href="{product_url}" style="display:block;text-align:center;background:#A63E20;color:#FAF6EF;text-decoration:none;padding:12px 18px;border-radius:8px;font-weight:700;font-size:13.5px;">Consulter la fiche stock →</a>
      </div>
    </div>
    <div style="background:#F3ECE1;padding:13px 24px;font-size:11px;color:#6B6258;border-top:1px solid #DDD0BC;">
      {company.company_name} · Notification réservée à la direction et au gestionnaire de stock.
    </div>
  </div>
</body>
</html>"""

    return subject, text_body, html_body


def process_pending_alert_jobs(now=None, limit: int = 20) -> dict:
    """
    Processes pending AlertJobs due at or before now.
    Safe to invoke both right after transaction.on_commit and from a scheduled cron endpoint.
    """
    if now is None:
        now = timezone.now()
    stats = {"processed": 0, "sent": 0, "skipped_cooldown": 0, "failed": 0}

    jobs = list(
        AlertJob.objects.select_related("product")
        .filter(status=AlertJobStatus.PENDING, next_retry_at__lte=now)
        .order_by("created_at")[:limit]
    )

    for job in jobs:
        product = job.product
        stats["processed"] += 1

        if not should_send_alert(product, now=now):
            job.status = AlertJobStatus.DONE
            job.processed_at = now
            job.last_error = "Ignoré par cooldown anti-spam ou stock remonté au-dessus du seuil."
            job.save(update_fields=["status", "processed_at", "last_error"])
            stats["skipped_cooldown"] += 1
            continue

        recipients = get_exclusive_alert_recipients()
        if not recipients:
            job.status = AlertJobStatus.FAILED
            job.last_error = "Aucun destinataire actif (CHEF_ENTREPRISE / GESTIONNAIRE_STOCK) avec e-mail."
            job.processed_at = now
            job.save(update_fields=["status", "last_error", "processed_at"])
            stats["failed"] += 1
            continue

        subject, text_body, html_body = build_alert_email(
            product=product,
            qty=job.stock_qty_at_trigger,
            threshold=job.threshold_at_trigger,
            triggered_at=job.created_at,
        )

        any_failure = False
        last_err = ""
        for recip in recipients:
            try:
                msg = EmailMultiAlternatives(
                    subject=subject,
                    body=text_body,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[recip.email],
                )
                msg.attach_alternative(html_body, "text/html")
                msg.send(fail_silently=False)
                AlertLog.objects.create(
                    product=product,
                    stock_qty_at_trigger=job.stock_qty_at_trigger,
                    threshold_at_trigger=job.threshold_at_trigger,
                    recipient_email=recip.email,
                    recipient_role=recip.role_code,
                    status=AlertLogStatus.SENT,
                )
                stats["sent"] += 1
            except Exception as exc:
                any_failure = True
                last_err = str(exc)
                logger.exception("SMTP alert send failed for %s: %s", recip.email, exc)
                AlertLog.objects.create(
                    product=product,
                    stock_qty_at_trigger=job.stock_qty_at_trigger,
                    threshold_at_trigger=job.threshold_at_trigger,
                    recipient_email=recip.email,
                    recipient_role=recip.role_code,
                    status=AlertLogStatus.FAILED,
                    error_message=last_err[:1000],
                )

        if any_failure:
            job.attempts += 1
            job.last_error = last_err[:1000]
            if job.attempts >= job.max_attempts:
                job.status = AlertJobStatus.FAILED
                job.processed_at = now
            else:
                backoff_min = RETRY_BACKOFF_MINUTES[min(job.attempts - 1, len(RETRY_BACKOFF_MINUTES) - 1)]
                job.next_retry_at = now + timedelta(minutes=backoff_min)
            job.save(update_fields=["attempts", "last_error", "status", "next_retry_at", "processed_at"])
            stats["failed"] += 1
        else:
            job.status = AlertJobStatus.DONE
            job.processed_at = now
            job.save(update_fields=["status", "processed_at"])
            Product.objects.filter(pk=product.pk).update(
                last_alert_sent_at=now,
                alert_armed=False,
            )

    return stats


def schedule_post_commit_alert(product_id, new_qty: Decimal, threshold: Decimal):
    """Registers post-commit alert job creation & immediate non-blocking worker run."""
    def _on_commit():
        try:
            enqueue_stock_alert(product_id, new_qty, threshold)
            process_pending_alert_jobs()
        except Exception as exc:
            logger.exception("Post-commit stock alert error: %s", exc)

    transaction.on_commit(_on_commit)
