"""Filas rechazadas de una carga masiva (informe de errores de la carga)."""
from django.db import models


class CargaRechazo(models.Model):
    id_lote = models.BigIntegerField()  # apunta a auditoria_lote_carga (sin FK, como en el DDL)
    numero_fila = models.PositiveIntegerField()  # fila del archivo; la 1 es el encabezado
    codigo_error = models.CharField(max_length=40)
    detalle = models.CharField(max_length=500)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "carga_rechazo"
        ordering = ["id_lote", "numero_fila"]
        indexes = [models.Index(fields=["id_lote", "numero_fila"], name="ix_rechazo_lote_fila")]
