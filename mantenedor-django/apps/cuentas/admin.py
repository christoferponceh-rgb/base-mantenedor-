"""Administración de usuarios e instituciones desde /admin/ (RF-08)."""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Institucion, Usuario


@admin.register(Institucion)
class InstitucionAdmin(admin.ModelAdmin):
    list_display = ("id_institucion", "nombre", "tipo_institucion", "activa")
    list_filter = ("tipo_institucion", "activa")


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    list_display = ("username", "first_name", "last_name", "rol", "institucion", "is_active")
    list_filter = ("rol", "institucion", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("Mantenedor", {"fields": ("rol", "institucion", "intentos_fallidos", "bloqueado_hasta")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Mantenedor", {"fields": ("rol", "institucion")}),
    )
