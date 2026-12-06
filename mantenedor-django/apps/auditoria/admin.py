from django.contrib import admin

from .models import ConsultaAuditoria, EventoAuditoria, LoteCarga


class SoloLectura(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(EventoAuditoria)
class EventoAdmin(SoloLectura):
    list_display = ("id_evento", "ocurrido_en", "usuario", "metodo", "tabla", "operacion", "clave_registro")
    list_filter = ("operacion", "metodo", "tabla")


@admin.register(ConsultaAuditoria)
class ConsultaAdmin(SoloLectura):
    list_display = ("id_consulta", "consultado_en", "usuario", "filtros", "resultados")


@admin.register(LoteCarga)
class LoteAdmin(SoloLectura):
    list_display = ("id_lote", "creado_en", "usuario", "nombre_archivo", "estado", "insertadas", "actualizadas",
                    "filas_rechazadas")
