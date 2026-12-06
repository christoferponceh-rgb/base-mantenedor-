"""
Módulo de auditoría inmutable (HU-09).

Estas tablas las escribe MySQL, no Django:
- Los triggers de la tabla calificacion (y calificacion_monto) llaman al
  procedimiento sp_registrar_evento, que inserta en auditoria_evento dentro
  de la MISMA transacción del cambio. Si falla el evento, falla el cambio.
- Cada evento guarda el hash SHA-256 del evento anterior (cadena de hashes).
  Si alguien altera o borra un evento, la cadena se rompe desde ese punto.
- Otros triggers rechazan cualquier UPDATE o DELETE sobre las tablas de
  auditoría (solo inserción).

Ver apps/auditoria/sql.py para el SQL exacto.
"""
from django.db import models


class SoloLecturaMixin:
    """Impide que el código Python modifique o borre filas de auditoría."""

    def save(self, *args, **kwargs):  # noqa: D401
        if self.pk is not None and type(self).objects.filter(pk=self.pk).exists():
            raise PermissionError("Los registros de auditoría no se pueden modificar.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Los registros de auditoría no se pueden eliminar.")


class LoteCarga(models.Model):
    """Una carga masiva (un archivo). Agrupa los eventos que generó."""

    PREVISUALIZADO = "PREVISUALIZADO"
    CONFIRMADO = "CONFIRMADO"
    DESCARTADO = "DESCARTADO"
    ESTADOS = [(PREVISUALIZADO, "Previsualizado"), (CONFIRMADO, "Confirmado"), (DESCARTADO, "Descartado")]

    id_lote = models.BigAutoField(primary_key=True)
    usuario = models.CharField(max_length=150)
    id_institucion = models.CharField(max_length=20)  # dueño de los datos del lote
    nombre_archivo = models.CharField(max_length=255)
    formato_archivo = models.CharField(max_length=10, default="CSV")
    version_lector = models.CharField(max_length=20, default="csv-1.0")
    modalidad = models.CharField(max_length=10)  # FACTORES o MONTOS
    hash_archivo = models.CharField(max_length=64)  # huella SHA-256 del archivo
    estado = models.CharField(max_length=15, choices=ESTADOS, default=PREVISUALIZADO)
    total_filas = models.PositiveIntegerField(default=0)
    filas_validas = models.PositiveIntegerField(default=0)
    filas_rechazadas = models.PositiveIntegerField(default=0)
    insertadas = models.PositiveIntegerField(default=0)
    actualizadas = models.PositiveIntegerField(default=0)
    # Filas ya validadas, guardadas entre la vista previa y la confirmación.
    filas_preparadas = models.JSONField(default=list)
    creado_en = models.DateTimeField(auto_now_add=True)
    cerrado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "auditoria_lote_carga"
        ordering = ["-id_lote"]


class EventoAuditoria(SoloLecturaMixin, models.Model):
    """Un alta, modificación o baja. Lo inserta el trigger de MySQL."""

    id_evento = models.BigIntegerField(primary_key=True)  # correlativo sin huecos
    ocurrido_en = models.DateTimeField()  # hora del servidor de base de datos (UTC)
    usuario = models.CharField(max_length=150)
    rol = models.CharField(max_length=12, blank=True)
    id_institucion_usuario = models.CharField(max_length=20, blank=True)
    metodo = models.CharField(max_length=12)  # MANUAL, CARGA o SQL_DIRECTO
    id_lote = models.BigIntegerField(null=True, blank=True)
    tabla = models.CharField(max_length=30)
    operacion = models.CharField(max_length=12)  # ALTA, MODIFICACION, BAJA
    id_propietario_dato = models.CharField(max_length=20)
    clave_registro = models.CharField(max_length=200)
    codigo_instrumento = models.CharField(max_length=50, blank=True)
    valores_antes = models.TextField(blank=True)
    valores_despues = models.TextField(blank=True)
    hash_anterior = models.CharField(max_length=64)
    hash_evento = models.CharField(max_length=64)

    class Meta:
        db_table = "auditoria_evento"
        ordering = ["-id_evento"]
        indexes = [
            models.Index(fields=["ocurrido_en"], name="ix_evt_fecha"),
            models.Index(fields=["usuario"], name="ix_evt_usuario"),
            models.Index(fields=["codigo_instrumento"], name="ix_evt_instrumento"),
            models.Index(fields=["id_propietario_dato"], name="ix_evt_dueno"),
        ]


class CabezaCadena(models.Model):
    """Una sola fila (id = 1) con el último id y el último hash de la cadena."""

    id = models.PositiveSmallIntegerField(primary_key=True)
    ultimo_id = models.BigIntegerField(default=0)
    ultimo_hash = models.CharField(max_length=64)

    class Meta:
        db_table = "auditoria_cabeza_cadena"


class ConsultaAuditoria(SoloLecturaMixin, models.Model):
    """
    Cada consulta que hace un auditor a la bitácora queda registrada aquí.
    Los administradores NUAM la pueden ver ("testigos").
    """

    id_consulta = models.BigAutoField(primary_key=True)
    consultado_en = models.DateTimeField(auto_now_add=True)
    usuario = models.CharField(max_length=150)
    rol = models.CharField(max_length=12)
    filtros = models.TextField(blank=True)  # filtros usados, en JSON
    resultados = models.PositiveIntegerField(default=0)
    ip = models.CharField(max_length=45, blank=True)

    class Meta:
        db_table = "auditoria_consulta"
        ordering = ["-id_consulta"]
