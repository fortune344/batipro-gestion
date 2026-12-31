from django.urls import path
from gestion import api_views

urlpatterns = [
    path("auth/login", api_views.AuthLoginAPIView.as_view(), name="api_login"),
    path("auth/refresh", api_views.AuthRefreshAPIView.as_view(), name="api_refresh"),
    path("auth/logout", api_views.AuthLogoutAPIView.as_view(), name="api_logout"),
    path("invoices", api_views.InvoiceListCreateAPIView.as_view(), name="api_invoices"),
    path("invoices/<uuid:pk>/pdf", api_views.InvoicePdfAPIView.as_view(), name="api_invoice_pdf"),
    path("invoices/<uuid:pk>/cancel", api_views.InvoiceCancelAPIView.as_view(), name="api_invoice_cancel"),
    path("invoices/<uuid:pk>/pay", api_views.InvoicePayAPIView.as_view(), name="api_invoice_pay"),
    path("cash-sessions/open", api_views.CashSessionOpenAPIView.as_view(), name="api_cash_open"),
    path("cash-sessions/close", api_views.CashSessionCloseAPIView.as_view(), name="api_cash_close"),
    path("customers/<uuid:pk>/statement", api_views.CustomerStatementAPIView.as_view(), name="api_customer_statement"),
    path("customers/<uuid:pk>/settlements", api_views.CustomerSettlementAPIView.as_view(), name="api_customer_settlements"),
    path("stocks/entries", api_views.StockEntryAPIView.as_view(), name="api_stock_entries"),
    path("stocks/inventory-adjust", api_views.StockInventoryAdjustAPIView.as_view(), name="api_stock_adjust"),
    path("stocks/movements", api_views.StockMovementsListAPIView.as_view(), name="api_stock_movements"),
    path("deliveries", api_views.DeliveriesListAPIView.as_view(), name="api_deliveries"),
    path("deliveries/<uuid:pk>/status", api_views.DeliveryStatusUpdateAPIView.as_view(), name="api_delivery_status"),
    path("partner-settlements", api_views.PartnerSettlementAPIView.as_view(), name="api_partner_settlements"),
    path("reports/dashboard", api_views.ReportsDashboardAPIView.as_view(), name="api_reports_dashboard"),
    path("reports/treasury", api_views.ReportsTreasuryAPIView.as_view(), name="api_reports_treasury"),
    path("system/direct-override", api_views.SystemDirectOverrideAPIView.as_view(), name="api_direct_override"),
    path("audit-logs", api_views.AuditLogsAPIView.as_view(), name="api_audit_logs"),
    path("internal/process-alerts", api_views.InternalProcessAlertsAPIView.as_view(), name="api_process_alerts"),
]
