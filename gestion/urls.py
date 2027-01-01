from django.urls import path
from gestion import views

urlpatterns = [
    path("", views.home_redirect_view, name="home"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
    path("facturation/", views.facturation_view, name="facturation"),
    path("facturation/search-products/", views.product_search_partial, name="product_search_partial"),
    path("caisse/", views.caisse_view, name="caisse"),
    path("caisse/facture/<uuid:pk>/", views.caisse_invoice_detail_view, name="caisse_invoice_detail"),
    path("clients/", views.clients_view, name="clients"),
    path("stocks/", views.stocks_view, name="stocks"),
    path("livraisons/", views.livraisons_view, name="livraisons"),
    path("audit/", views.audit_logs_view, name="audit_logs"),
    path("system/override/", views.system_override_view, name="system_override"),
    path("parametres/", views.parametres_view, name="parametres"),
    # 6 PDFs + Excel export
    path("pdf/facture/<uuid:pk>/", views.pdf_invoice_view, name="pdf_invoice"),
    path("pdf/recu/<uuid:pk>/", views.pdf_receipt_view, name="pdf_receipt"),
    path("pdf/livraison/<uuid:pk>/", views.pdf_delivery_note_view, name="pdf_delivery_note"),
    path("pdf/releve/<uuid:pk>/", views.pdf_customer_statement_view, name="pdf_customer_statement"),
    path("pdf/cloture/<uuid:pk>/", views.pdf_cash_closing_view, name="pdf_cash_closing"),
    path("export/commissions/<uuid:partner_id>/", views.transport_commissions_export_view, name="export_commissions"),
    # Recherche globale (Ctrl+K) & PWA
    path("api/search/", views.global_search_view, name="global_search"),
    path("manifest.webmanifest", views.pwa_manifest_view, name="pwa_manifest"),
    path("sw.js", views.pwa_sw_view, name="pwa_sw"),
    path("offline/", views.offline_view, name="offline"),
]
