"""
Modelo de datos de las calificaciones tributarias.

Tablas:
- calificacion: la versión vigente de cada calificación, con los 30 factores
  (factor_08 a factor_37) a 8 decimales.
- calificacion_monto: los montos con que se calcularon los factores. Es
  opcional (0 o 1 fila por calificación), porque una calificación puede
  registrarse solo con factores.
- calificacion_historial: una copia de cada versión que fue reemplazada o
  eliminada (RF-07).

Clave única (decisión del equipo, 23-11-2026):
    dueño del dato + ejercicio + mercado + instrumento + secuencia de evento.
Se implementa como restricción UNIQUE sobre esos 5 campos, más un id interno
(autoincremental) que usa Django como clave primaria técnica.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.lookups import LessThanOrEqual

from apps.catalogo.models import Instrumento, Mercado
from apps.cuentas.models import Institucion

# Números de los factores y montos: del 8 al 37 (30 en total).
NUMEROS_FACTOR = list(range(8, 38))
# Los factores 8 a 19 forman la "base": su suma no puede superar 1.
NUMEROS_BASE = list(range(8, 20))

CAMPOS_FACTOR = [f"factor_{n:02d}" for n in NUMEROS_FACTOR]
CAMPOS_MONTO = [f"monto_{n:02d}" for n in NUMEROS_FACTOR]
CAMPOS_FACTOR_BASE = [f"factor_{n:02d}" for n in NUMEROS_BASE]


def _suma_base():
    """Expresión SQL: factor_08 + factor_09 + ... + factor_19."""
    expr = F(CAMPOS_FACTOR_BASE[0])
    for campo in CAMPOS_FACTOR_BASE[1:]:
        expr = expr + F(campo)
    return expr


class Calificacion(models.Model):
    MANUAL = "MANUAL"
    CARGA = "CARGA"
    METODOS = [(MANUAL, "Ingreso manual"), (CARGA, "Carga masiva")]

    TIPOS_SOCIEDAD = [("A", "Abierta"), ("C", "Cerrada")]

    # --- Clave de negocio (5 campos) ---
    propietario = models.ForeignKey(
        Institucion, on_delete=models.PROTECT, db_column="id_propietario_dato",
        related_name="calificaciones", verbose_name="dueño del dato",
    )
    ejercicio = models.PositiveSmallIntegerField()
    mercado = models.ForeignKey(Mercado, on_delete=models.PROTECT, db_column="codigo_mercado")
    instrumento = models.ForeignKey(Instrumento, on_delete=models.PROTECT, related_name="calificaciones")
    secuencia_evento = models.PositiveBigIntegerField()

    # --- Datos del evento ---
    fecha_pago = models.DateField()
    descripcion = models.CharField(max_length=50, blank=True, default="")
    numero_dividendo = models.PositiveBigIntegerField(default=0)  # "dividendo toma 0 por defecto"
    tipo_sociedad = models.CharField(max_length=1, choices=TIPOS_SOCIEDAD, blank=True, default="")

    # --- Trazabilidad básica (la auditoría completa está en apps.auditoria) ---
    metodo_actualizacion = models.CharField(max_length=10, choices=METODOS, default=MANUAL)
    version = models.PositiveIntegerField(default=1)  # bloqueo optimista
    id_lote = models.BigIntegerField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", db_column="creado_por"
    )
    modificado_en = models.DateTimeField(auto_now=True)
    modificado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", db_column="modificado_por"
    )

    class Meta:
        db_table = "calificacion"
        ordering = ["-ejercicio", "mercado_id", "instrumento__codigo_instrumento", "secuencia_evento"]
        constraints = [
            models.UniqueConstraint(
                fields=["propietario", "ejercicio", "mercado", "instrumento", "secuencia_evento"],
                name="uq_calificacion_clave_5",
            ),
            models.CheckConstraint(
                condition=Q(ejercicio__gte=2000) & Q(ejercicio__lte=2100), name="ck_cal_ejercicio"
            ),
            models.CheckConstraint(condition=Q(secuencia_evento__gt=0), name="ck_cal_secuencia"),
            # Regla principal (RF-05): suma de factores 8 a 19 <= 1.
            models.CheckConstraint(condition=LessThanOrEqual(_suma_base(), 1), name="ck_cal_suma_8_19"),
        ] + [
            models.CheckConstraint(
                condition=Q(**{f"{c}__gte": 0}) & Q(**{f"{c}__lte": 1}), name=f"ck_cal_{c}"
            )
            for c in CAMPOS_FACTOR
        ]
        indexes = [
            models.Index(fields=["propietario", "ejercicio", "mercado"], name="ix_cal_dueno_ejercicio"),
            models.Index(fields=["fecha_pago"], name="ix_cal_fecha_pago"),
        ]

    def __str__(self):
        return (f"{self.propietario_id} {self.ejercicio} {self.mercado_id}/"
                f"{self.instrumento.codigo_instrumento} #{self.secuencia_evento}")

    # ---- utilidades ----
    def factores(self):
        """Diccionario {'factor_08': Decimal, ...}."""
        return {c: getattr(self, c) for c in CAMPOS_FACTOR}

    def suma_base(self):
        return sum((getattr(self, c) for c in CAMPOS_FACTOR_BASE), Decimal("0"))

    @property
    def origen(self):
        """'Bolsa' o 'Corredor'. No se guarda: se deriva del dueño del dato."""
        return "Bolsa" if self.propietario.tipo_institucion == Institucion.BOLSA else "Corredor"


# Los 30 factores se agregan con un ciclo para no escribir 30 líneas iguales.
# DECIMAL(9,8): 1 entero y 8 decimales (HU-04).
for _campo in CAMPOS_FACTOR:
    Calificacion.add_to_class(
        _campo, models.DecimalField(max_digits=9, decimal_places=8, default=Decimal("0"))
    )


class CalificacionMonto(models.Model):
    """Montos (en pesos) de una calificación. Opcional."""

    calificacion = models.OneToOneField(
        Calificacion, on_delete=models.CASCADE, primary_key=True, related_name="montos"
    )
    modificado_en = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "calificacion_monto"
        constraints = [
            models.CheckConstraint(
                condition=Q(**{f"{c}__isnull": True}) | Q(**{f"{c}__gte": 0}), name=f"ck_mon_{c}"
            )
            for c in CAMPOS_MONTO
        ]

    def montos(self):
        return {c: getattr(self, c) for c in CAMPOS_MONTO}


for _campo in CAMPOS_MONTO:
    CalificacionMonto.add_to_class(
        _campo, models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    )


class CalificacionHistorial(models.Model):
    """
    Copia de una versión que dejó de estar vigente (modificada o eliminada).
    No tiene claves foráneas a calificacion para sobrevivir a su borrado.
    La foto completa de la versión se guarda como texto JSON.
    """

    MODIFICACION = "MODIFICACION"
    BAJA = "BAJA"

    id_propietario_dato = models.CharField(max_length=20)
    ejercicio = models.PositiveSmallIntegerField()
    codigo_mercado = models.CharField(max_length=3)
    codigo_instrumento = models.CharField(max_length=50)
    secuencia_evento = models.PositiveBigIntegerField()
    version = models.PositiveIntegerField()
    operacion = models.CharField(max_length=12, choices=[(MODIFICACION, "Modificación"), (BAJA, "Baja")])
    vigente_desde = models.DateTimeField()
    vigente_hasta = models.DateTimeField(auto_now_add=True)
    cambiado_por = models.CharField(max_length=150)
    datos = models.JSONField()

    class Meta:
        db_table = "calificacion_historial"
        ordering = ["-vigente_hasta"]
        indexes = [
            models.Index(
                fields=["id_propietario_dato", "ejercicio", "codigo_mercado",
                        "codigo_instrumento", "secuencia_evento"],
                name="ix_hist_clave",
            ),
        ]
