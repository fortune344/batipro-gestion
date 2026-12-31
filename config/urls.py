from django.urls import path, include
from gestion import views as web_views

urlpatterns = [
    path("api/v1/", include("gestion.api_urls")),
    path("", include("gestion.urls")),
]

handler403 = "gestion.views.error_403_view"
handler404 = "gestion.views.error_404_view"
