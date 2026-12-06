"""
Permisos por rol (matriz de roles y permisos de la Fase II).

| Acción                         | Corredor              | Admin NUAM          | Auditor      |
|--------------------------------|-----------------------|---------------------|--------------|
| Consultar calificaciones       | propias + Bolsa       | todas               | todas        |
| Crear/modificar/eliminar       | propias               | de la Bolsa         | no           |
| Carga masiva                   | de su corredora       | de la Bolsa         | no           |
| Bitácora de auditoría          | Bolsa + su corredora* | completa*           | completa     |
| Ver consultas del auditor      | no                    | sí (testigo)        | no           |

(*) configurable en settings.MANTENEDOR, porque el informe se contradice.
"""
from django.conf import settings
from rest_framework.permissions import SAFE_METHODS, BasePermission


class PuedeOperar(BasePermission):
    """Lectura: cualquier rol. Escritura: corredor o administrador NUAM."""

    message = "Su rol no permite modificar calificaciones."

    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        return u.es_corredor or u.es_admin_nuam


class PuedeCargar(BasePermission):
    message = "Su rol no permite cargas masivas."

    def has_permission(self, request, view):
        u = request.user
        return u.is_authenticated and (u.es_corredor or u.es_admin_nuam)


class PuedeVerBitacora(BasePermission):
    message = "Su rol no tiene acceso a la bitácora de auditoría."

    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if u.es_auditor:
            return True
        if u.es_admin_nuam:
            return settings.MANTENEDOR["ADMIN_VE_BITACORA"]
        if u.es_corredor:
            return settings.MANTENEDOR["CORREDOR_VE_BITACORA"]
        return False


class EsAdminNuam(BasePermission):
    message = "Solo el administrador NUAM puede ver esta información."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.es_admin_nuam
