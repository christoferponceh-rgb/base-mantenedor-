from django.contrib import admin

from .models import Instrumento, Mercado


@admin.register(Mercado)
class MercadoAdmin(admin.ModelAdmin):
    list_display = ("codigo_mercado", "nombre", "activo")


@admin.register(Instrumento)
class InstrumentoAdmin(admin.ModelAdmin):
    list_display = ("codigo_instrumento", "mercado", "propietario", "descripcion", "activo")
    list_filter = ("mercado", "propietario")
    search_fields = ("codigo_instrumento", "descripcion")
