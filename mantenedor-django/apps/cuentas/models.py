"""
Instituciones y usuarios.

- Institucion: la Bolsa (una sola fila de tipo BOLSA) y cada corredora.
- Usuario: cada persona pertenece a una institución y tiene un rol.
  El rol y la institución se leen siempre desde aquí en el servidor; nunca se
  aceptan desde el navegador.
"""
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Case, Value, When


class Institucion(models.Model):
    BOLSA = "BOLSA"
    CORREDORA = "CORREDORA"
    TIPOS = [(BOLSA, "Bolsa"), (CORREDORA, "Corredora")]

    id_institucion = models.CharField("código", max_length=20, primary_key=True)
    tipo_institucion = models.CharField("tipo", max_length=10, choices=TIPOS)
    nombre = models.CharField(max_length=120)
    activa = models.BooleanField(default=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    # Solo puede existir una institución de tipo BOLSA. MySQL no permite UNIQUE con
    # condición, así que se usa una columna calculada: vale 1 para la Bolsa y NULL
    # para las corredoras; UNIQUE ignora los NULL (igual que en el DDL del equipo).
    bolsa_unica = models.GeneratedField(
        expression=Case(When(tipo_institucion="BOLSA", then=Value(1)), default=None),
        output_field=models.SmallIntegerField(null=True),
        db_persist=True,
        unique=True,
    )

    class Meta:
        db_table = "institucion"
        verbose_name = "institución"
        verbose_name_plural = "instituciones"

    def __str__(self):
        return f"{self.id_institucion} - {self.nombre}"

    @property
    def es_bolsa(self):
        return self.tipo_institucion == self.BOLSA

    @classmethod
    def bolsa(cls):
        return cls.objects.get(tipo_institucion=cls.BOLSA)


class Usuario(AbstractUser):
    """Usuario del sistema. Extiende el usuario estándar de Django."""

    CORREDOR = "CORREDOR"
    ADMIN_NUAM = "ADMIN_NUAM"
    AUDITOR = "AUDITOR"
    ROLES = [
        (CORREDOR, "Corredor"),
        (ADMIN_NUAM, "Administrador NUAM"),
        (AUDITOR, "Auditor"),
    ]

    institucion = models.ForeignKey(
        Institucion, on_delete=models.PROTECT, related_name="usuarios", null=True, blank=True
    )
    rol = models.CharField(max_length=12, choices=ROLES, default=CORREDOR)
    # Protección contra fuerza bruta (CP-SEC-04)
    intentos_fallidos = models.PositiveSmallIntegerField(default=0)
    bloqueado_hasta = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "usuario"
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"

    def __str__(self):
        return f"{self.username} ({self.get_rol_display()})"

    @property
    def es_corredor(self):
        return self.rol == self.CORREDOR

    @property
    def es_admin_nuam(self):
        return self.rol == self.ADMIN_NUAM

    @property
    def es_auditor(self):
        return self.rol == self.AUDITOR
