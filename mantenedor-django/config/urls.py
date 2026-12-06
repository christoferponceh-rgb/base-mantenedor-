"""Rutas principales. Toda la API vive bajo /api/v1/; la SPA se sirve en /."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.cuentas.urls")),
    path("api/v1/catalogo/", include("apps.catalogo.urls")),
    path("api/v1/calificaciones/", include("apps.calificaciones.urls")),
    path("api/v1/cargas/", include("apps.cargas.urls")),
    path("api/v1/auditoria/", include("apps.auditoria.urls")),
    path("", include("frontend.urls")),
]
