"""
Catálogos: mercados e instrumentos.

Un instrumento cuyo dueño es la Bolsa está "inscrito". Un instrumento cuyo
dueño es una corredora es "no inscrito" (HU-02) y solo lo ve esa corredora.
"""
from django.db import models

from apps.cuentas.models import Institucion


class Mercado(models.Model):
    codigo_mercado = models.CharField("código", max_length=3, primary_key=True)
    nombre = models.CharField(max_length=80)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "mercado"
        ordering = ["codigo_mercado"]

    def __str__(self):
        return f"{self.codigo_mercado} - {self.nombre}"


class Instrumento(models.Model):
    mercado = models.ForeignKey(Mercado, on_delete=models.PROTECT, db_column="codigo_mercado")
    codigo_instrumento = models.CharField("nemotécnico", max_length=50)
    propietario = models.ForeignKey(
        Institucion, on_delete=models.PROTECT, db_column="id_propietario_dato",
        related_name="instrumentos",
    )
    descripcion = models.CharField(max_length=120, blank=True, default="")
    activo = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "instrumento"
        ordering = ["mercado_id", "codigo_instrumento"]
        constraints = [
            # Incluye al dueño: si dos corredoras crean el mismo instrumento no
            # inscrito, ninguna recibe un error que le revele que la otra lo tiene.
            models.UniqueConstraint(
                fields=["propietario", "mercado", "codigo_instrumento"],
                name="uq_instrumento_dueno_mercado_codigo",
            ),
        ]

    def __str__(self):
        return f"{self.mercado_id}/{self.codigo_instrumento}"

    @property
    def inscrito(self):
        """Inscrito = su dueño es la Bolsa. No se guarda: se deriva."""
        return self.propietario.tipo_institucion == Institucion.BOLSA
