"""
En /admin/ las calificaciones son de SOLO LECTURA: toda escritura debe pasar
por la API (servicios.py), que valida las reglas y fija el contexto de auditoría.
"""
from django.contrib import admin

from .models import Calificacion, CalificacionHistorial


class SoloLectura(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Calificacion)
class CalificacionAdmin(SoloLectura):
    list_display = ("propietario", "ejercicio", "mercado", "instrumento", "secuencia_evento", "fecha_pago",
                    "metodo_actualizacion", "modificado_en")
    list_filter = ("propietario", "ejercicio", "mercado", "metodo_actualizacion")


@admin.register(CalificacionHistorial)
class HistorialAdmin(SoloLectura):
    list_display = ("id_propietario_dato", "ejercicio", "codigo_mercado", "codigo_instrumento",
                    "secuencia_evento", "version", "operacion", "vigente_hasta", "cambiado_por")
