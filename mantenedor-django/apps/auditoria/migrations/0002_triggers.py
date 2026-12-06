"""
Crea en MySQL los procedimientos y triggers de auditoría inmutable y de
aislamiento (ver apps/auditoria/sql.py). Requiere MySQL 8.0.16 o superior.
"""
from django.db import migrations

from apps.auditoria.sql import sentencias_borrar, sentencias_crear


class Migration(migrations.Migration):
    dependencies = [
        ("auditoria", "0001_initial"),
        ("calificaciones", "0002_initial"),
        ("cuentas", "0001_initial"),
        ("catalogo", "0002_initial"),
    ]

    operations = [
        migrations.RunSQL(sql=sentencias_crear(), reverse_sql=sentencias_borrar()),
    ]
